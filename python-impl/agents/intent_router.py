"""ERP 客服意图路由 Agent（规则优先，无 LLM 调用）。

只决定顶层动作：知识问答 / 实时数据 / 转人工 / 拒绝。
知识层的售前、商务、范围与澄清策略仍由 jackyun_rag 负责。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage


class ErpRoute(str, Enum):
    """ERP 客服顶层路由。"""
    KNOWLEDGE = "knowledge_rag"
    DATA = "action_agent"
    HANDOFF = "ticket_handler"
    UNSAFE = "unsafe_response"


@dataclass
class ErpIntentResult:
    route: ErpRoute
    label: str
    confidence: float
    entities: dict[str, str]
    reason: str


_HANDOFF_RE = re.compile(r"(?:转|接|找|联系|要)\s*(?:人工|真人|客服)|人工客服|真人客服|找客服|转客服")
_COMPLAINT_RE = re.compile(r"投诉|举报|曝光|维权|起诉|律师|12315|工商|媒体|上级|经理")
_CREDENTIAL_RE = re.compile(
    r"(?:把|给|发|告诉|提供|索要|要).{0,10}(?:密码|密钥|token|api[-_ ]?key|appsecret|验证码)"
    r"|(?:数据库|后台|其他客户|别人的).{0,12}(?:密码|数据|信息)",
    re.I,
)
_IDENTIFIER_RE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z]{2,}[-_]?\d{3,}|\d{8,})(?![A-Za-z0-9])")
_OBJECT_RE = re.compile(r"订单|库存|工单|单据|物流|快递|发货|退款|账户|账号|会员|商品|货品|采购|仓库|销售单")
_QUERY_RE = re.compile(r"查|查询|状态|进度|到哪|多少|有没有|是否|看一下|看下|帮我看|发货了")
_HOWTO_RE = re.compile(r"如何|怎么|怎样|能否|可以|支持|教程|步骤|操作")


def _entities(text: str) -> dict[str, str]:
    entities: dict[str, str] = {}
    identifier = _IDENTIFIER_RE.search(text)
    if identifier:
        value = identifier.group(0)
        if value.upper().startswith("TK"):
            entities["ticket_id"] = value
        else:
            entities["business_id"] = value
    for label, pattern in (
        ("order", r"订单|销售单|发货|物流|快递|退款|退货"),
        ("inventory", r"库存|盘点|仓储|仓库|出入库|调拨"),
        ("ticket", r"工单"),
        ("account", r"账号|账户|登录|权限|子账号"),
        ("integration", r"对接|接口|API|同步|联调"),
    ):
        if re.search(pattern, text, re.I):
            entities.setdefault("module", label)
    return entities


class ErpIntentRouter:
    """规则优先的 ERP 顶层路由器，避免每轮多一次模型调用。"""

    def classify(self, question: str, history: list[dict[str, str]] | None = None) -> ErpIntentResult:
        text = (question or "").strip()
        if not text:
            return ErpIntentResult(ErpRoute.KNOWLEDGE, "empty", 0.3, {}, "empty_question")

        if _HANDOFF_RE.search(text):
            return ErpIntentResult(ErpRoute.HANDOFF, "handoff", 0.98, {}, "explicit_handoff")
        if _COMPLAINT_RE.search(text):
            return ErpIntentResult(ErpRoute.HANDOFF, "complaint", 0.92, {}, "complaint_escalation")
        if _CREDENTIAL_RE.search(text):
            return ErpIntentResult(ErpRoute.UNSAFE, "unsafe", 0.95, {}, "credential_or_third_party_request")

        has_object = bool(_OBJECT_RE.search(text))
        has_identifier = bool(_IDENTIFIER_RE.search(text))
        is_howto = bool(_HOWTO_RE.search(text))
        if has_object and (has_identifier or _QUERY_RE.search(text)) and not (is_howto and not has_identifier):
            return ErpIntentResult(
                ErpRoute.DATA, "data_query", 0.85, _entities(text),
                "specific_business_data_request",
            )

        return ErpIntentResult(ErpRoute.KNOWLEDGE, "knowledge", 0.75, _entities(text), "default_knowledge")

    async def process(self, state: dict[str, Any]) -> dict[str, Any]:
        messages = state.get("messages", [])
        question = str(messages[-1].content) if messages else ""
        history = [
            {"role": "user" if isinstance(m, HumanMessage) else "assistant", "content": str(m.content)[:500]}
            for m in messages[:-1][-6:]
            if isinstance(m, (HumanMessage, AIMessage))
        ]
        result = self.classify(question, history)
        return {
            **state,
            "intent": result.route.value,
            "route": result.route.value,
            "entities": result.entities,
            "sub_results": {
                **state.get("sub_results", {}),
                "intent_router": {
                    "label": result.label,
                    "confidence": result.confidence,
                    "entities": result.entities,
                    "reason": result.reason,
                },
            },
        }
