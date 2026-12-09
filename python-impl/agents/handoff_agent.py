"""人工转接 Agent — 为 ERP 客服场景创建人工协助工单。

触发来源：用户明确要求转人工、投诉升级、越权数据请求或高风险问题。
只负责工单登记与上下文打包，不做意图分类或答复生成。
"""

from __future__ import annotations

import json
import re
from enum import Enum
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage

from config.logging_config import get_logger
from db.repository.ticket_repository import TicketRepository
from db.session import get_session
from tracing.otel_config import trace_agent_call

log = get_logger(__name__)


class HandoffReason(str, Enum):
    USER_REQUEST = "user_request"
    COMPLAINT = "complaint"
    RISK = "risk"
    OUT_OF_SCOPE = "out_of_scope"


class SkillGroup(str, Enum):
    ORDER = "order"
    INVENTORY = "inventory"
    TECHNICAL = "technical"
    ACCOUNT = "account"
    COMPLAINT = "complaint"
    GENERAL = "general"


_SKILL_PATTERNS: list[tuple[SkillGroup, re.Pattern[str]]] = [
    (SkillGroup.COMPLAINT, re.compile(r"投诉|举报|曝光|维权|起诉|律师|12315|工商|媒体|上级|经理")),
    (SkillGroup.ACCOUNT, re.compile(r"账号|账户|登录|密码|权限|子账号|员工|角色")),
    (SkillGroup.INVENTORY, re.compile(r"库存|盘点|仓储|仓库|出入库|调拨|批次|效期|货位")),
    (SkillGroup.ORDER, re.compile(r"订单|发货|物流|快递|售后|退款|退货|换货|面单|拆单|合单")),
    (SkillGroup.TECHNICAL, re.compile(r"报错|异常|故障|接口|API|对接|同步|数据不一致|打不开|慢")),
]

_COMPLAINT_RE = re.compile(r"投诉|举报|曝光|维权|起诉|律师|12315|工商|媒体")
_URGENT_RE = re.compile(r"资金|盗|骗|泄露|冻结|封号|紧急|马上|立刻")


def detect_skill(question: str) -> SkillGroup:
    for group, pattern in _SKILL_PATTERNS:
        if pattern.search(question):
            return group
    return SkillGroup.GENERAL


def detect_reason(question: str) -> HandoffReason:
    if _COMPLAINT_RE.search(question):
        return HandoffReason.COMPLAINT
    if _URGENT_RE.search(question):
        return HandoffReason.RISK
    return HandoffReason.USER_REQUEST


def _priority(reason: HandoffReason, question: str) -> str:
    if reason == HandoffReason.COMPLAINT:
        return "urgent"
    if reason == HandoffReason.RISK or _URGENT_RE.search(question):
        return "high"
    return "medium"


def _history(state: dict[str, Any]) -> list[dict[str, str]]:
    messages = state.get("messages", [])
    return [
        {
            "role": "user" if isinstance(message, HumanMessage) else "assistant",
            "content": str(message.content)[:500],
        }
        for message in messages[-6:]
        if isinstance(message, (HumanMessage, AIMessage))
    ]


class HandoffAgent:
    """登记人工协助工单，并把最近对话打包进工单详情。"""

    @trace_agent_call("handoff_process")
    async def handoff(self, state: dict[str, Any]) -> dict[str, Any]:
        messages = state.get("messages", [])
        question = str(messages[-1].content).strip() if messages else ""
        skill = detect_skill(question)
        reason = detect_reason(question)
        priority = _priority(reason, question)
        summary = (question or "用户请求人工协助")[:200]
        details = json.dumps(
            {
                "reason": reason.value,
                "skill_group": skill.value,
                "question": question,
                "recent_messages": _history(state),
            },
            ensure_ascii=False,
        )

        try:
            async for session in get_session():
                ticket = await TicketRepository(session).create_ticket(
                    ticket_type=skill.value,
                    priority=priority,
                    summary=summary,
                    details=details,
                    user_id=state.get("user_id") or "anonymous",
                    session_id=state.get("session_id"),
                )
                await session.commit()
                ticket_id = ticket.get("ticket_id") or ticket.get("id") or ""
                answer = (
                    f"已登记人工协助工单，编号为 {ticket_id}。"
                    "请尽量补充问题现象、操作路径和报错信息，便于客服更快处理。"
                )
                return {
                    **state,
                    "sub_results": {**state.get("sub_results", {}), "ticket_handler": answer},
                    "handoff": {
                        "ticket_id": ticket_id,
                        "skill_group": skill.value,
                        "reason": reason.value,
                        "priority": priority,
                    },
                }
        except Exception:  # noqa: BLE001 - 工单服务不可用时降级为提示
            log.exception("handoff.ticket_failed", session_id=state.get("session_id"))

        answer = "已收到转人工请求，但工单服务暂时不可用。请稍后重试，或通过吉客云客服入口联系我们。"
        return {
            **state,
            "sub_results": {**state.get("sub_results", {}), "ticket_handler": answer},
            "handoff": {
                "ticket_id": "",
                "skill_group": skill.value,
                "reason": reason.value,
                "priority": priority,
            },
        }
