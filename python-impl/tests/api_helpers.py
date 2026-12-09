"""API 测试辅助 — 解包统一响应 {code, message, data}"""

from __future__ import annotations

from typing import Any

from httpx import Response


def api_data(resp: Response) -> Any:
    """取出成功响应的 data；兼容旧版裸 JSON"""
    body = resp.json()
    if isinstance(body, dict) and "code" in body and "data" in body:
        assert body["code"] == 0, f"API error: {body.get('message')}"
        return body["data"]
    return body


def api_error(resp: Response) -> dict[str, Any]:
    """取出错误响应体"""
    body = resp.json()
    assert isinstance(body, dict)
    return body
