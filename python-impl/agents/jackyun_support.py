# LEGACY: 生产链路已拆分为 KnowledgeAgent + HandoffAgent；保留作兼容参考。
"""客服编排内的吉客云知识问答与人工工单入口。"""

from __future__ import annotations

import asyncio
import re

from langchain_core.messages import AIMessage, HumanMessage

from agents.jackyun_generation import compose_answer
from config.logging_config import get_logger
from db.repository.ticket_repository import TicketRepository
from db.session import get_session
from tracing.otel_config import trace_agent_call


log = get_logger(__name__)
HANDOFF = re.compile(r"(?:请|我要|我想|帮我|请帮我)?(?:转(?:接)?人工(?:客服)?|联系人工(?:客服)?|找人工(?:客服)?|人工(?:客服)?)[！!。\s]*$")


def support_intent(state: dict) -> str:
    messages = state.get("messages", [])
    question = str(messages[-1].content).strip() if messages else ""
    return "ticket_handler" if HANDOFF.fullmatch(question) else "knowledge_rag"


def _question_history(state: dict) -> tuple[str, list[dict]]:
    messages = state.get("messages", [])
    question = str(messages[-1].content) if messages else ""
    history = [
        {"role": "user" if isinstance(message, HumanMessage) else "assistant",
         "content": str(message.content)[:3000]}
        for message in messages[:-1][-6:]
        if isinstance(message, (HumanMessage, AIMessage))
    ]
    return question, history


class JackyunSupport:
    def __init__(self, library):
        self.library = library

    @trace_agent_call("knowledge_rag_process")
    async def retrieve(self, state: dict) -> dict:
        question, history = _question_history(state)
        try:
            result = await asyncio.to_thread(self.library.ask, question[:2000], history)
        except (OSError, ValueError, KeyError, RuntimeError):
            log.exception("jackyun.knowledge_unavailable")
            result = {"answer": "知识库暂时不可用，请稍后重试。需要协助时，可发送「转人工」。"}
        return {"knowledge_context": result}

    @trace_agent_call("reply_agent_process")
    async def reply(self, state: dict) -> dict:
        question, history = _question_history(state)
        result = state.get("knowledge_context") or {}
        result = await compose_answer(question, history, result)

        return {
            "knowledge_context": None,
            "sub_results": {**state.get("sub_results", {}), "knowledge_rag": result["answer"]},
            "citations": result.get("citations", []),
            "knowledge_version": result.get("release"),
            "answer_mode": result["answer_mode"],
        }

    @trace_agent_call("ticket_handler_process")
    async def handoff(self, state: dict) -> dict:
        async for session in get_session():
            ticket = await TicketRepository(session).create_ticket(
                ticket_type="human_handoff",
                summary="客服人工协助",
                user_id=state["user_id"],
                session_id=state["session_id"],
            )
            await session.commit()
            answer = f"已登记人工协助工单，编号为 {ticket['ticket_id']}。"
            return {
                **state,
                "sub_results": {**state.get("sub_results", {}), "ticket_handler": answer},
            }
        raise RuntimeError("工单服务未初始化")
