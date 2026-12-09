"""操作风险检查工具 — 对接内部风险服务。

环境变量：RISK_SERVICE_URL（默认 http://localhost:8004）
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from tenacity import retry, stop_after_attempt, wait_exponential

RISK_SERVICE_URL = os.getenv("RISK_SERVICE_URL", "http://localhost:8004")

_HIGH_RISK = ("删除", "批量", "导出", "权限", "改价", "覆盖", "重置", "关闭")
_MEDIUM_RISK = ("审核", "退款", "调拨", "库存调整", "取消", "作废")


@retry(stop=stop_after_attempt(2), wait=wait_exponential(min=0.3, max=2.0))
async def _http_risk_check(user_id: str, action: str) -> dict[str, Any]:
    """调用内部风险服务接口。"""
    async with httpx.AsyncClient(timeout=3.0) as client:
        response = await client.post(
            f"{RISK_SERVICE_URL}/api/risk/evaluate",
            json={"user_id": user_id, "action": action},
        )
        response.raise_for_status()
        return response.json()


async def risk_check_handler(user_id: str, action: str) -> dict[str, Any]:
    """检查 ERP 操作风险。

    真实模式调用 RISK_SERVICE_URL；Mock 模式按操作类型返回低/中/高。
    """
    if os.getenv("MCP_TOOLS_MODE", "mock").lower() == "real":
        try:
            return await _http_risk_check(user_id, action)
        except Exception as error:  # noqa: BLE001 - 外部服务失败时返回 unknown
            return {
                "user_id": user_id,
                "action": action,
                "risk_level": "unknown",
                "error": f"风险服务调用失败: {error}",
            }

    risk_level = "low"
    if any(term in action for term in _HIGH_RISK):
        risk_level = "high"
    elif any(term in action for term in _MEDIUM_RISK):
        risk_level = "medium"

    return {
        "user_id": user_id,
        "action": action,
        "risk_level": risk_level,
        "requires_manual_review": risk_level == "high",
    }
