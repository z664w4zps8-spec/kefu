"""
审计日志中间件 — 记录写操作到数据库
"""

from __future__ import annotations

import json
import time
from typing import Any

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest

from db.repository.ticket_repository import AuditRepository


class AuditMiddleware(BaseHTTPMiddleware):
    """
    审计中间件：记录 API 写操作（POST/PUT/DELETE/PATCH）。
    """

    # 审计 /api 下写操作；精确排除噪音路径
    AUDIT_PREFIXES = ("/api/",)
    EXCLUDE_EXACT = {
        "/api/auth/me",
        "/api/tools",
        "/api/tools/logs",
        "/api/metrics",
        "/api/runtime/info",
        "/api/audit/logs",
    }
    EXCLUDE_PREFIXES = (
        "/api/health",
    )

    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        path = request.url.path
        method = request.method.upper()
        should = method in ("POST", "PUT", "DELETE", "PATCH") and self._should_audit(path)

        body_bytes = b""
        if should and method != "DELETE":
            try:
                body_bytes = await request.body()

                async def receive():
                    return {"type": "http.request", "body": body_bytes, "more_body": False}

                request = StarletteRequest(request.scope, receive)
            except Exception:
                body_bytes = b""

        user_id = self._user_id_from_header(request)
        response = await call_next(request)

        if should:
            duration_ms = (time.time() - start_time) * 1000
            meta = self._extract_body_meta(path, body_bytes)
            # 登录成功后把用户名记到 user_id，便于检索
            if path == "/api/auth/login" and response.status_code < 400:
                user_id = meta.get("username") or user_id

            session_id = (
                meta.get("session_id")
                or request.query_params.get("session_id")
                or request.headers.get("x-session-id")
                or response.headers.get("x-session-id")
            )
            detail = {
                "status_code": response.status_code,
                "duration_ms": round(duration_ms, 2),
                "path": path,
                "method": method,
            }
            if meta.get("summary"):
                detail["summary"] = meta["summary"]
            if meta.get("tool_name"):
                detail["tool_name"] = meta["tool_name"]
            if meta.get("username") and path == "/api/auth/login":
                detail["username"] = meta["username"]

            await self._log(
                user_id=user_id,
                session_id=session_id,
                action=method,  # 短字段，避免超长 path 撑爆 action(64)
                resource=(path or "")[:128],
                detail=json.dumps(detail, ensure_ascii=False),
                ip_address=self._get_client_ip(request),
            )

        return response

    def _should_audit(self, path: str) -> bool:
        if path in self.EXCLUDE_EXACT:
            return False
        if any(path.startswith(p) for p in self.EXCLUDE_PREFIXES):
            return False
        return any(path.startswith(p) for p in self.AUDIT_PREFIXES)

    @staticmethod
    def _user_id_from_header(request: Request) -> str | None:
        auth_header = request.headers.get("authorization", "")
        if not auth_header.startswith("Bearer "):
            return None
        try:
            from api.auth import decode_access_token
            user = decode_access_token(auth_header[7:])
            return user.user_id if user else None
        except Exception:
            return None

    @staticmethod
    def _extract_body_meta(path: str, body_bytes: bytes) -> dict[str, Any]:
        if not body_bytes:
            return {}
        try:
            data = json.loads(body_bytes.decode("utf-8", errors="replace"))
        except Exception:
            return {}
        if not isinstance(data, dict):
            return {}

        meta: dict[str, Any] = {}
        if data.get("session_id"):
            meta["session_id"] = str(data["session_id"])[:64]
        if data.get("username"):
            meta["username"] = str(data["username"])[:64]

        if path == "/api/auth/login":
            if meta.get("username"):
                meta["summary"] = f"login={meta['username']}"
        elif path.startswith("/api/chat"):
            msg = str(data.get("message") or "")
            if msg:
                meta["summary"] = msg[:120]
        elif path == "/api/tools/call":
            name = str(data.get("name") or "")
            if name:
                meta["tool_name"] = name
                meta["summary"] = f"tool={name}"
        elif path.startswith("/api/kb"):
            src = data.get("source") or data.get("content")
            if src:
                meta["summary"] = str(src)[:120]
        elif path.startswith("/api/experiments"):
            name = data.get("name")
            if name:
                meta["summary"] = f"experiment={name}"
        elif path.startswith("/api/replay"):
            meta["summary"] = "replay"
        return meta

    @staticmethod
    def _get_client_ip(request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        if request.client:
            return request.client.host
        return "unknown"

    @staticmethod
    async def _log(
        user_id: str | None,
        session_id: str | None,
        action: str,
        resource: str,
        detail: str,
        ip_address: str,
    ) -> None:
        try:
            async for repo in AuditRepository.create():
                await repo.log(
                    user_id=user_id,
                    session_id=session_id,
                    action=action[:64],
                    resource=resource,
                    detail=detail,
                    ip_address=ip_address,
                )
                break
        except Exception:
            pass


class AuditLogger:
    """手动审计日志记录器（供业务代码直接调用）"""

    @staticmethod
    async def log(
        action: str,
        user_id: str | None = None,
        session_id: str | None = None,
        resource: str | None = None,
        detail: str | None = None,
        ip_address: str | None = None,
    ) -> None:
        try:
            async for repo in AuditRepository.create():
                await repo.log(
                    user_id=user_id,
                    session_id=session_id,
                    action=action[:64],
                    resource=resource,
                    detail=detail,
                    ip_address=ip_address,
                )
                break
        except Exception:
            pass
