"""
工单创建工具 — 对接工单系统

环境变量：TICKET_SERVICE_URL（默认 http://localhost:8002）
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import httpx

from tenacity import retry, stop_after_attempt, wait_exponential

TICKET_SERVICE_URL = os.getenv("TICKET_SERVICE_URL", "http://localhost:8002")


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=0.5, max=4.0))
async def _http_create_ticket(title: str, description: str, priority: str, category: str) -> dict[str, Any]:
    """调用工单系统 HTTP 接口"""
    async with httpx.AsyncClient(timeout=5.0) as client:
        payload = {
            "title": title,
            "description": description,
            "priority": priority,
            "category": category,
        }
        response = await client.post(f"{TICKET_SERVICE_URL}/api/tickets", json=payload)
        response.raise_for_status()
        return response.json()


async def ticket_create_handler(
    title: str,
    description: str,
    priority: str = "medium",
    category: str = "general",
) -> dict[str, Any]:
    """
    创建客服工单。
    真实模式：调用 TICKET_SERVICE_URL。
    Mock 模式：返回本地模拟数据。
    """
    if os.getenv("MCP_TOOLS_MODE", "mock").lower() == "real":
        try:
            return await _http_create_ticket(title, description, priority, category)
        except Exception as e:
            return {
                "ticket_id": f"TK-{uuid.uuid4().hex[:8].upper()}",
                "title": title,
                "status": "created_locally",
                "priority": priority,
                "error": f"工单服务调用失败，已本地创建: {str(e)}",
            }

    # Mock 模式
    return {
        "ticket_id": f"TK-{uuid.uuid4().hex[:8].upper()}",
        "title": title,
        "status": "created",
        "priority": priority,
    }
