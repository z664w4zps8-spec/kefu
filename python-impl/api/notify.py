"""
运行时告警 — 读取 ENABLE_WEBHOOK / ENABLE_EMAIL / ALERT_THRESHOLD
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from config.logging_config import get_logger
from config.settings import RuntimeSettings

log = get_logger(__name__)


def _truthy(key: str) -> bool:
    return RuntimeSettings.get(key).lower() in ("true", "1", "yes")


async def send_alert(event: str, detail: dict[str, Any] | None = None) -> None:
    """按配置发送 webhook / 邮件告警（邮件无 SMTP 时写日志）"""
    payload = {"event": event, "detail": detail or {}}
    if _truthy("ENABLE_WEBHOOK"):
        url = (RuntimeSettings.get("WEBHOOK_URL") or "").strip()
        if url:
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.post(url, json=payload)
                log.info("notify.webhook_sent", event=event, status=resp.status_code)
            except Exception as e:
                log.warning("notify.webhook_failed", event=event, error=str(e))
        else:
            log.warning("notify.webhook_skipped", reason="WEBHOOK_URL empty")

    if _truthy("ENABLE_EMAIL"):
        # 演示环境无 SMTP：落日志即可证明开关生效
        log.info("notify.email_alert", event=event, payload=json.dumps(payload, ensure_ascii=False)[:500])


async def maybe_alert_on_metrics(metrics: Any) -> None:
    """根据 AgentMetrics 请求错误率判断是否告警"""
    try:
        threshold = int(RuntimeSettings.get("ALERT_THRESHOLD") or "5")
    except ValueError:
        threshold = 5
    overview = metrics.get_overview() if hasattr(metrics, "get_overview") else {}
    total = int(overview.get("total_requests") or 0)
    errors = int(overview.get("request_error") or 0)
    err_pct = (errors / total * 100) if total else 0.0
    if total >= 5 and err_pct >= threshold:
        await send_alert(
            "error_rate_threshold",
            {"error_rate_pct": round(err_pct, 2), "threshold_pct": threshold, "total": total, "errors": errors},
        )
