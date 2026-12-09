"""
请求级上下文 — 通过 ContextVar + structlog.bind_contextvars 自动注入每行日志。

字段：request_id, session_id, user_id
在 RequestLoggingMiddleware 中 set，无需在每个 log 调用处手动传递。
"""
from __future__ import annotations

from contextvars import ContextVar
from uuid import uuid4

import structlog

# ── ContextVars（协程隔离，与 current_tenant 同模式）──
request_id_var: ContextVar[str] = ContextVar("request_id", default="")
session_id_var: ContextVar[str] = ContextVar("session_id", default="")
user_id_var: ContextVar[str] = ContextVar("user_id", default="")


def get_request_id() -> str:
    return request_id_var.get()


def get_session_id() -> str:
    return session_id_var.get()


def get_request_user_id() -> str:
    return user_id_var.get()


def set_request_context(
    request_id: str | None = None,
    session_id: str | None = None,
    user_id: str | None = None,
) -> str:
    """
    设置请求上下文并绑定到 structlog contextvars。
    返回 request_id（供响应头回传）。
    """
    rid = request_id or str(uuid4())
    request_id_var.set(rid)
    if session_id:
        session_id_var.set(session_id)
    if user_id:
        user_id_var.set(user_id)

    # 绑定到 structlog — 此后所有 log 自动携带这些字段
    structlog.contextvars.bind_contextvars(
        request_id=rid,
        session_id=session_id or "",
        user_id=user_id or "",
    )
    return rid


def clear_request_context() -> None:
    """请求结束后清理（防止协程复用导致串扰）"""
    request_id_var.set("")
    session_id_var.set("")
    user_id_var.set("")
    structlog.contextvars.clear_contextvars()
