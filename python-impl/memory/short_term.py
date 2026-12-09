"""
短期记忆 — 基于Redis的会话级记忆
存储最近N轮对话上下文，设置TTL自动过期。
适合维护多轮对话的连续性。
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None


class ShortTermMemory:
    """
    短期记忆：基于Redis的会话缓存。

    特点：
    - Redis存储，支持分布式部署
    - TTL自动过期（默认30分钟）
    - 保留最近N轮对话
    - 支持滑动窗口淘汰
    """

    def __init__(
        self,
        redis_url: str = "redis://localhost:6379/0",
        max_turns: int = 20,
        ttl_seconds: int = 1800,
    ):
        self.max_turns = max_turns
        self.ttl_seconds = ttl_seconds
        self._redis_url = redis_url
        self._redis: Any = None
        self._fallback_store: dict[str, list] = {}
        # session_id -> meta（Redis 不可用时的会话列表）
        self._session_meta: dict[str, dict[str, Any]] = {}

    def _effective_ttl(self) -> int:
        try:
            from config.settings import RuntimeSettings
            return max(60, int(RuntimeSettings.get("SESSION_TTL") or self.ttl_seconds))
        except Exception:
            return self.ttl_seconds

    def _effective_max_turns(self) -> int:
        try:
            from config.settings import RuntimeSettings
            return max(2, int(RuntimeSettings.get("MAX_MESSAGES_PER_SESSION") or self.max_turns))
        except Exception:
            return self.max_turns

    def apply_redis_url(self, redis_url: str) -> None:
        """设置页更新 REDIS_URL 后重连"""
        self._redis_url = redis_url
        self._redis = None

    async def _get_redis(self):
        """懒加载Redis连接"""
        if self._redis is None:
            if aioredis is None:
                return None
            try:
                self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
                await self._redis.ping()
            except Exception:
                self._redis = None
        return self._redis

    def _session_key(self, session_id: str) -> str:
        return f"smartcs:short_term:{session_id}"

    async def add_message(
        self, session_id: str, role: str, content: str, *, metadata: dict | None = None,
    ) -> None:
        """添加一条对话消息"""
        message = {
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat(),
        }
        if metadata:
            message.update(metadata)

        r = await self._get_redis()

        max_turns = self._effective_max_turns()
        ttl = self._effective_ttl()
        if r is not None:
            key = self._session_key(session_id)
            await r.rpush(key, json.dumps(message, ensure_ascii=False))
            await r.ltrim(key, -max_turns, -1)
            await r.expire(key, ttl)
        else:
            if session_id not in self._fallback_store:
                self._fallback_store[session_id] = []
            self._fallback_store[session_id].append(message)
            if len(self._fallback_store[session_id]) > max_turns:
                self._fallback_store[session_id] = self._fallback_store[session_id][-max_turns:]

    async def get_history(self, session_id: str, last_n: int | None = None) -> list[dict]:
        """获取对话历史"""
        r = await self._get_redis()

        if r is not None:
            key = self._session_key(session_id)
            n = last_n or self.max_turns
            raw = await r.lrange(key, -n, -1)
            return [json.loads(item) for item in raw]
        else:
            history = self._fallback_store.get(session_id, [])
            if last_n:
                return history[-last_n:]
            return list(history)

    async def clear(self, session_id: str) -> None:
        """清除指定session的短期记忆"""
        r = await self._get_redis()
        if r is not None:
            await r.delete(self._session_key(session_id))
        else:
            self._fallback_store.pop(session_id, None)

    async def get_context_window(self, session_id: str, max_tokens: int = 4000) -> str:
        """获取适配上下文窗口大小的对话历史文本"""
        history = await self.get_history(session_id)

        context_parts = []
        estimated_tokens = 0

        for msg in reversed(history):
            msg_text = f"{msg['role']}: {msg['content']}"
            msg_tokens = len(msg_text) // 2  # 粗略估算
            if estimated_tokens + msg_tokens > max_tokens:
                break
            context_parts.insert(0, msg_text)
            estimated_tokens += msg_tokens

        return "\n".join(context_parts)

    def _sessions_zset_key(self, user_id: str) -> str:
        return f"smartcs:sessions:z:{user_id or 'anonymous'}"

    def _session_meta_key(self, session_id: str) -> str:
        return f"smartcs:session:meta:{session_id}"

    async def get_session_meta(self, session_id: str) -> dict[str, Any] | None:
        r = await self._get_redis()
        if r is not None:
            raw = await r.get(self._session_meta_key(session_id))
            return json.loads(raw) if raw else None
        return self._session_meta.get(session_id)

    async def upsert_session(
        self,
        session_id: str,
        user_id: str = "anonymous",
        title: str | None = None,
        last_message: str = "",
    ) -> dict[str, Any]:
        """更新会话元数据，供会话列表使用"""
        now = datetime.now().isoformat()
        history = await self.get_history(session_id)
        visible = [
            m for m in history
            if not (m.get("role") == "system" and str(m.get("content", "")).startswith("[wm_snapshot]"))
        ]
        user_msgs = [m for m in visible if m.get("role") == "user"]
        auto_title = (user_msgs[0]["content"][:24] if user_msgs else "新会话")
        if user_msgs and len(user_msgs[0]["content"]) > 24:
            auto_title += "…"

        prev = self._session_meta.get(session_id, {})
        meta = {
            "session_id": session_id,
            "user_id": user_id or "anonymous",
            "title": title or prev.get("title") or auto_title,
            "last_message": (last_message or (visible[-1]["content"] if visible else ""))[:120],
            "message_count": len(visible),
            "updated_at": now,
            "created_at": prev.get("created_at") or now,
        }
        self._session_meta[session_id] = meta

        r = await self._get_redis()
        if r is not None:
            try:
                import time as _time
                ttl = max(self._effective_ttl() * 4, 7200)
                await r.set(
                    self._session_meta_key(session_id),
                    json.dumps(meta, ensure_ascii=False),
                    ex=ttl,
                )
                await r.zadd(
                    self._sessions_zset_key(meta["user_id"]),
                    {session_id: _time.time()},
                )
                await r.expire(self._sessions_zset_key(meta["user_id"]), ttl)
            except Exception:
                pass
        return meta

    async def list_sessions(self, user_id: str = "anonymous", limit: int = 50) -> list[dict[str, Any]]:
        """按最近更新列出会话"""
        uid = user_id or "anonymous"
        r = await self._get_redis()
        if r is not None:
            try:
                ids = await r.zrevrange(self._sessions_zset_key(uid), 0, limit - 1)
                out: list[dict[str, Any]] = []
                for sid in ids:
                    raw = await r.get(self._session_meta_key(sid))
                    meta = json.loads(raw) if raw else None
                    if meta and meta.get("user_id") == uid:
                        out.append(meta)
                if out:
                    return out
            except Exception:
                pass

        items = [m for m in self._session_meta.values() if m.get("user_id") == uid]
        items.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        return items[:limit]

    async def delete_session(self, session_id: str, user_id: str | None = None) -> bool:
        """删除会话历史与元数据"""
        await self.clear(session_id)
        meta = self._session_meta.pop(session_id, None)
        r = await self._get_redis()
        if r is not None:
            try:
                await r.delete(self._session_meta_key(session_id))
                uid = (user_id or (meta or {}).get("user_id") or "anonymous")
                await r.zrem(self._sessions_zset_key(uid), session_id)
            except Exception:
                pass
        return True
