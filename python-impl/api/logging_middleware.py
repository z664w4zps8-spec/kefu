"""
请求/响应日志中间件 — 记录所有 HTTP 请求的生命周期。

输出两个 JSON 事件：
- request.received  (INFO)  — 请求到达时
- request.completed (INFO)  — 响应返回时（含 duration_ms + status_code）

同时设置 request_id 上下文，使同一请求的所有下游日志自动携带 request_id。
"""
from __future__ import annotations

import time

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from api.request_context import set_request_context, clear_request_context
from config.logging_config import get_logger

log = get_logger(__name__)

# 不记录日志的路径（健康检查、指标等高频路径）
SILENT_PATHS = {"/health", "/health/live", "/health/ready", "/api/metrics"}


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """请求日志中间件"""

    async def dispatch(self, request: Request, call_next):
        # ── 提取或生成 request_id ──
        incoming_rid = request.headers.get("x-request-id")
        session_id = request.query_params.get("session_id")

        rid = set_request_context(
            request_id=incoming_rid,
            session_id=session_id,
        )

        # ── 请求到达日志 ──
        if request.url.path not in SILENT_PATHS:
            log.info(
                "request.received",
                method=request.method,
                path=request.url.path,
                query=str(request.query_params),
                client_ip=_get_client_ip(request),
            )

        start = time.time()
        try:
            response = await call_next(request)
        except Exception as exc:
            duration_ms = (time.time() - start) * 1000
            log.error(
                "request.failed",
                method=request.method,
                path=request.url.path,
                duration_ms=round(duration_ms, 2),
                error=str(exc),
            )
            raise
        finally:
            clear_request_context()

        duration_ms = (time.time() - start) * 1000

        # ── 响应完成日志 ──
        if request.url.path not in SILENT_PATHS:
            log.info(
                "request.completed",
                method=request.method,
                path=request.url.path,
                status_code=response.status_code,
                duration_ms=round(duration_ms, 2),
            )

        # 回传 request_id
        response.headers["X-Request-Id"] = rid
        return response


def _get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"
