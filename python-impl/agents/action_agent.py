"""业务数据 Agent。

ERP 实时数据只能通过受控接口读取；当前部署没有接入客户 ERP 数据源，
因此这里明确告知边界，绝不返回 mock 订单/库存，也不承诺代操作。
"""

from __future__ import annotations

from typing import Any

from config.logging_config import get_logger
from tracing.otel_config import trace_agent_call

log = get_logger(__name__)

_BOUNDARY = (
    "当前助手无法直接读取或修改吉客云里的实时订单、库存等业务数据，"
    "不能替你查询具体单据或执行退款、改库存等操作。"
    "你可以在吉客云对应单据页面按单号查看；如需人工协助，请回复「转人工」。"
)


class ActionAgent:
    """数据查询/业务操作请求的边界处理。"""

    @trace_agent_call("action_agent_process")
    async def respond(self, state: dict[str, Any]) -> dict[str, Any]:
        entities = state.get("entities") or {}
        log.info(
            "action.boundary",
            session_id=state.get("session_id"),
            entity_keys=sorted(entities),
        )
        return {
            **state,
            "sub_results": {**state.get("sub_results", {}), "action_agent": _BOUNDARY},
            "answer_mode": "policy",
            "citations": [],
            "knowledge_version": None,
        }
