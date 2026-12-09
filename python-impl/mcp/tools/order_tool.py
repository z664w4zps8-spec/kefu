"""
订单查询工具 — 对接订单中心

环境变量：ORDER_SERVICE_URL（默认 http://localhost:8001）
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import httpx

from tenacity import retry, stop_after_attempt, wait_exponential

ORDER_SERVICE_URL = os.getenv("ORDER_SERVICE_URL", "http://localhost:8001")


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=0.5, max=4.0))
async def _http_get_order(order_id: str, user_id: str = "") -> dict[str, Any]:
    """调用订单中心 HTTP 接口"""
    async with httpx.AsyncClient(timeout=5.0) as client:
        params: dict[str, str] = {}
        if order_id:
            params["order_id"] = order_id
        if user_id:
            params["user_id"] = user_id
        response = await client.get(f"{ORDER_SERVICE_URL}/api/orders", params=params)
        response.raise_for_status()
        return response.json()


async def order_query_handler(order_id: str = "", user_id: str = "") -> dict[str, Any]:
    """
    查询订单信息。
    真实模式：调用 ORDER_SERVICE_URL。
    Mock 模式：返回本地模拟数据。
    """
    if os.getenv("MCP_TOOLS_MODE", "mock").lower() == "real":
        try:
            return await _http_get_order(order_id, user_id)
        except Exception as e:
            return {
                "order_id": order_id or "unknown",
                "status": "error",
                "error": f"订单服务调用失败: {str(e)}",
            }

    # Mock 模式（保持向后兼容）
    return {
        "order_id": order_id or f"ORD-{uuid.uuid4().hex[:8].upper()}",
        "status": "shipped",
        "amount": 299.00,
        "product": "测试商品A",
        "created_at": "2026-04-01T10:00:00",
    }
