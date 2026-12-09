"""
会话回放 — 记录完整状态变更序列，支持按 session_id 回放与落盘
"""

from __future__ import annotations

import json
import os
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from api.response import ok

router = APIRouter(prefix="/api/replay", tags=["session-replay"])


class ReplayEventType(str, Enum):
    MESSAGE_RECEIVED = "message_received"
    AGENT_START = "agent_start"
    AGENT_END = "agent_end"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    COMPLIANCE_CHECK = "compliance_check"
    STATE_UPDATE = "state_update"
    RESPONSE_GENERATED = "response_generated"
    ERROR = "error"


@dataclass
class ReplayEvent:
    event_id: str = field(default_factory=lambda: str(uuid.uuid4())[:12])
    session_id: str = ""
    event_type: str = ""
    timestamp: float = field(default_factory=time.time)
    agent_name: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    duration_ms: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "session_id": self.session_id,
            "event_type": self.event_type,
            "timestamp": self.timestamp,
            "agent_name": self.agent_name,
            "data": self.data,
            "duration_ms": self.duration_ms,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> ReplayEvent:
        return cls(
            event_id=raw.get("event_id") or str(uuid.uuid4())[:12],
            session_id=raw.get("session_id", ""),
            event_type=raw.get("event_type", ""),
            timestamp=float(raw.get("timestamp") or time.time()),
            agent_name=raw.get("agent_name", ""),
            data=raw.get("data") or {},
            duration_ms=float(raw.get("duration_ms") or 0),
            metadata=raw.get("metadata") or {},
        )


class SessionRecorder:
    """会话记录器 — JSON 落盘"""

    def __init__(
        self,
        max_sessions: int = 10000,
        persist_path: str | None = None,
        *,
        auto_load: bool = True,
    ):
        self._sessions: dict[str, list[ReplayEvent]] = defaultdict(list)
        self._max_sessions = max_sessions
        self._session_order: list[str] = []
        self._persist_path = Path(
            persist_path or os.getenv("REPLAY_STORE_PATH", "./data/replays.json")
        )
        if auto_load:
            self.load()

    def load(self) -> None:
        if not self._persist_path.exists():
            return
        try:
            raw = json.loads(self._persist_path.read_text(encoding="utf-8"))
        except Exception:
            return
        sessions: dict[str, list[ReplayEvent]] = defaultdict(list)
        for sid, events in (raw.get("sessions") or {}).items():
            sessions[sid] = [ReplayEvent.from_dict(e) for e in events]
        order = [s for s in (raw.get("session_order") or []) if s in sessions]
        for sid in sessions:
            if sid not in order:
                order.append(sid)
        self._sessions = sessions
        self._session_order = order

    def save(self) -> None:
        self._persist_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "sessions": {
                sid: [e.to_dict() for e in events]
                for sid, events in self._sessions.items()
            },
            "session_order": list(self._session_order),
        }
        tmp = self._persist_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._persist_path)

    def record(
        self,
        session_id: str,
        event_type: ReplayEventType | str,
        agent_name: str = "",
        data: dict[str, Any] | None = None,
        duration_ms: float = 0.0,
        metadata: dict[str, Any] | None = None,
        *,
        persist: bool = True,
    ) -> ReplayEvent:
        if session_id not in self._sessions and len(self._sessions) >= self._max_sessions:
            if self._session_order:
                oldest = self._session_order.pop(0)
                self._sessions.pop(oldest, None)

        event = ReplayEvent(
            session_id=session_id,
            event_type=event_type.value if isinstance(event_type, ReplayEventType) else event_type,
            agent_name=agent_name,
            data=data or {},
            duration_ms=duration_ms,
            metadata=metadata or {},
        )
        self._sessions[session_id].append(event)
        if session_id not in self._session_order:
            self._session_order.append(session_id)
        elif session_id in self._session_order:
            # 有新事件时挪到末尾，列表按最近活跃排序
            self._session_order.remove(session_id)
            self._session_order.append(session_id)

        if persist:
            self.save()
        return event

    def get_events(self, session_id: str) -> list[ReplayEvent]:
        return list(self._sessions.get(session_id, []))

    def get_timeline(self, session_id: str) -> list[dict[str, Any]]:
        events = self._sessions.get(session_id, [])
        if not events:
            return []
        base_time = min(e.timestamp for e in events)
        return [
            {
                "event_id": e.event_id,
                "event_type": e.event_type,
                "agent_name": e.agent_name,
                "relative_time_ms": round((e.timestamp - base_time) * 1000, 1),
                "duration_ms": e.duration_ms,
                "data": e.data,
            }
            for e in sorted(events, key=lambda x: x.timestamp)
        ]

    def get_replay(self, session_id: str) -> dict[str, Any]:
        events = self._sessions.get(session_id, [])
        if not events:
            return {"session_id": session_id, "events": [], "summary": {}}

        sorted_events = sorted(events, key=lambda x: x.timestamp)
        total_duration = (sorted_events[-1].timestamp - sorted_events[0].timestamp) * 1000

        agent_counts: dict[str, int] = {}
        error_count = 0
        tool_call_count = 0
        preview = ""
        intent = ""
        for e in sorted_events:
            if e.agent_name:
                agent_counts[e.agent_name] = agent_counts.get(e.agent_name, 0) + 1
            if e.event_type == ReplayEventType.ERROR.value:
                error_count += 1
            if e.event_type == ReplayEventType.TOOL_CALL.value:
                tool_call_count += 1
            if e.event_type == ReplayEventType.MESSAGE_RECEIVED.value:
                preview = str((e.data or {}).get("message") or preview)
            if e.event_type == ReplayEventType.RESPONSE_GENERATED.value:
                intent = str((e.data or {}).get("intent") or intent)

        return {
            "session_id": session_id,
            "event_count": len(sorted_events),
            "total_duration_ms": round(total_duration, 1),
            "started_at": sorted_events[0].timestamp,
            "ended_at": sorted_events[-1].timestamp,
            "agent_counts": agent_counts,
            "error_count": error_count,
            "tool_call_count": tool_call_count,
            "preview": preview[:120],
            "intent": intent,
            "events": [e.to_dict() for e in sorted_events],
        }

    def list_sessions(self, limit: int = 50) -> list[dict[str, Any]]:
        """最近活跃的会话在前"""
        sessions = []
        for sid in reversed(list(self._session_order)[-limit:]):
            events = self._sessions.get(sid, [])
            if not events:
                continue
            sorted_events = sorted(events, key=lambda x: x.timestamp)
            preview = ""
            intent = ""
            for e in sorted_events:
                if e.event_type == ReplayEventType.MESSAGE_RECEIVED.value:
                    preview = str((e.data or {}).get("message") or "")
                if e.event_type == ReplayEventType.RESPONSE_GENERATED.value:
                    intent = str((e.data or {}).get("intent") or "")
            sessions.append({
                "session_id": sid,
                "event_count": len(sorted_events),
                "started_at": sorted_events[0].timestamp,
                "ended_at": sorted_events[-1].timestamp,
                "duration_ms": round(
                    (sorted_events[-1].timestamp - sorted_events[0].timestamp) * 1000, 1
                ),
                "preview": preview[:80],
                "intent": intent,
            })
        return sessions

    def export_session(self, session_id: str) -> str:
        replay = self.get_replay(session_id)
        return json.dumps(replay, ensure_ascii=False, indent=2, default=str)

    def clear_session(self, session_id: str) -> bool:
        if session_id in self._sessions:
            del self._sessions[session_id]
            if session_id in self._session_order:
                self._session_order.remove(session_id)
            self.save()
            return True
        return False

    def clear_all(self) -> None:
        self._sessions.clear()
        self._session_order.clear()
        self.save()


recorder = SessionRecorder()


@router.get("/sessions")
async def list_sessions(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    return ok(recorder.list_sessions(limit=limit))


@router.get("/sessions/{session_id}")
async def get_replay(session_id: str) -> dict[str, Any]:
    replay = recorder.get_replay(session_id)
    if not replay.get("events"):
        raise HTTPException(status_code=404, detail="会话记录不存在")
    return ok(replay)


@router.get("/sessions/{session_id}/timeline")
async def get_timeline(session_id: str) -> dict[str, Any]:
    events = recorder.get_timeline(session_id)
    if not events:
        raise HTTPException(status_code=404, detail="会话记录不存在")
    return ok({"session_id": session_id, "events": events})


@router.get("/sessions/{session_id}/export")
async def export_session(session_id: str) -> dict[str, Any]:
    events = recorder.get_events(session_id)
    if not events:
        raise HTTPException(status_code=404, detail="会话记录不存在")
    return ok({"session_id": session_id, "json": recorder.export_session(session_id)})


@router.delete("/sessions/{session_id}")
async def clear_session(session_id: str) -> dict[str, Any]:
    if recorder.clear_session(session_id):
        return ok({"message": "会话记录已清除"})
    raise HTTPException(status_code=404, detail="会话记录不存在")


def record_message_received(
    session_id: str,
    message: str,
    user_id: str = "",
    *,
    persist: bool = True,
) -> ReplayEvent:
    return recorder.record(
        session_id=session_id,
        event_type=ReplayEventType.MESSAGE_RECEIVED,
        data={"message": (message or "")[:500], "user_id": user_id},
        persist=persist,
    )


def record_agent_start(
    session_id: str,
    agent_name: str,
    input_data: dict | None = None,
    *,
    persist: bool = True,
) -> ReplayEvent:
    return recorder.record(
        session_id=session_id,
        event_type=ReplayEventType.AGENT_START,
        agent_name=agent_name,
        data=input_data or {},
        persist=persist,
    )


def record_agent_end(
    session_id: str,
    agent_name: str,
    output_data: dict | None = None,
    duration_ms: float = 0,
    *,
    persist: bool = True,
) -> ReplayEvent:
    return recorder.record(
        session_id=session_id,
        event_type=ReplayEventType.AGENT_END,
        agent_name=agent_name,
        data=output_data or {},
        duration_ms=duration_ms,
        persist=persist,
    )


def record_tool_call(
    session_id: str,
    tool_name: str,
    arguments: dict | None = None,
    *,
    persist: bool = True,
) -> ReplayEvent:
    return recorder.record(
        session_id=session_id,
        event_type=ReplayEventType.TOOL_CALL,
        data={"tool": tool_name, "arguments": arguments or {}},
        persist=persist,
    )


def record_tool_result(
    session_id: str,
    tool_name: str,
    result: Any,
    duration_ms: float = 0,
    *,
    persist: bool = True,
) -> ReplayEvent:
    return recorder.record(
        session_id=session_id,
        event_type=ReplayEventType.TOOL_RESULT,
        data={"tool": tool_name, "result": str(result)[:500]},
        duration_ms=duration_ms,
        persist=persist,
    )


def record_compliance_check(
    session_id: str,
    passed: bool,
    details: dict | None = None,
    *,
    persist: bool = True,
) -> ReplayEvent:
    return recorder.record(
        session_id=session_id,
        event_type=ReplayEventType.COMPLIANCE_CHECK,
        agent_name="compliance_checker",
        data={"passed": passed, "details": details or {}},
        persist=persist,
    )


def record_response(
    session_id: str,
    response: str,
    intent: str = "",
    *,
    persist: bool = True,
) -> ReplayEvent:
    text = response or ""
    return recorder.record(
        session_id=session_id,
        event_type=ReplayEventType.RESPONSE_GENERATED,
        data={
            "intent": intent,
            "response_length": len(text),
            "response": text[:800],
        },
        persist=persist,
    )


def record_error(
    session_id: str,
    error: str,
    agent_name: str = "",
    *,
    persist: bool = True,
) -> ReplayEvent:
    return recorder.record(
        session_id=session_id,
        event_type=ReplayEventType.ERROR,
        agent_name=agent_name,
        data={"error": error},
        persist=persist,
    )


def flush_replay() -> None:
    """批量记事件后手动落盘"""
    recorder.save()
