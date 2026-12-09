"""答案组织 Agent。

把知识检索返回的证据上下文组织成最终客服答复，保持引用与回答模式字段。
"""

from __future__ import annotations

from typing import Any

from agents.jackyun_generation import compose_answer


class AnswerComposer:
    """基于证据生成/组织答复；无模型时回退为证据摘要。"""

    async def compose(
        self,
        question: str,
        history: list[dict[str, str]],
        knowledge_context: dict[str, Any],
    ) -> dict[str, Any]:
        return await compose_answer(question, history, knowledge_context)
