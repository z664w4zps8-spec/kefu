"""知识检索 Agent。

只负责调用已发布的吉客云知识库并拿到证据上下文；答复组织交给 AnswerComposer。
"""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage

from agents.answer_composer import AnswerComposer
from config.logging_config import get_logger
from tracing.otel_config import trace_agent_call

log = get_logger(__name__)


def _question_history(state: dict[str, Any]) -> tuple[str, list[dict[str, str]]]:
    messages = state.get("messages", [])
    question = str(messages[-1].content) if messages else ""
    history = [
        {
            "role": "user" if isinstance(message, HumanMessage) else "assistant",
            "content": str(message.content)[:3000],
        }
        for message in messages[:-1][-6:]
        if isinstance(message, (HumanMessage, AIMessage))
    ]
    return question, history


class KnowledgeAgent:
    """包装 JackyunKnowledge，负责检索与证据上下文。"""

    def __init__(self, library: Any, composer: AnswerComposer | None = None):
        self.library = library
        self.composer = composer or AnswerComposer()

    @trace_agent_call("knowledge_rag_process")
    async def retrieve(self, state: dict[str, Any]) -> dict[str, Any]:
        question, history = _question_history(state)
        try:
            result = await asyncio.to_thread(self.library.ask, question[:2000], history)
        except (OSError, ValueError, KeyError, RuntimeError):
            log.exception("knowledge.unavailable")
            result = {
                "answer": "知识库暂时不可用，请稍后重试。需要协助时，可发送「转人工」。",
                "answer_mode": "evidence",
                "citations": [],
                "release": None,
            }
        return {"knowledge_context": result}

    @trace_agent_call("reply_agent_process")
    async def compose(self, state: dict[str, Any]) -> dict[str, Any]:
        question, history = _question_history(state)
        result = state.get("knowledge_context") or {}
        composed = await self.composer.compose(question, history, result)
        return {
            "knowledge_context": None,
            "sub_results": {
                **state.get("sub_results", {}),
                "knowledge_rag": composed["answer"],
            },
            "citations": composed.get("citations", []),
            "knowledge_version": composed.get("release"),
            "answer_mode": composed["answer_mode"],
        }
