"""测试公共 fixture：Mock LLM 与初始 AgentState。"""

from __future__ import annotations

import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from memory.working_memory import WorkingMemory


def _collect_text(messages: list[BaseMessage]) -> tuple[str, str]:
    system, human = "", ""
    for m in messages:
        if isinstance(m, SystemMessage):
            system += m.content
        elif isinstance(m, HumanMessage):
            human += m.content
    return system, human


class MockLLM:
    """按 Prompt 关键词返回预设 JSON/文本，避免真实 API 调用。"""

    def __init__(self, overrides: dict[str, Any] | None = None):
        self.overrides = overrides or {}
        self.call_count = 0
        self.call_log: list[tuple[str, str]] = []

    async def ainvoke(self, messages: list[BaseMessage]) -> AIMessage:
        self.call_count += 1
        system, human = _collect_text(messages)
        self.call_log.append((system[:80], human[:80]))

        return AIMessage(content=self.overrides.get("default", "ok"))


@pytest.fixture
def working_memory() -> WorkingMemory:
    return WorkingMemory()


@pytest.fixture
def mock_llm() -> MockLLM:
    return MockLLM()


@pytest.fixture
def base_state() -> dict[str, Any]:
    return {
        "messages": [HumanMessage(content="我的订单什么时候到？")],
        "user_id": "test-user",
        "session_id": "test-session",
        "intent": "",
        "sub_results": {},
        "compliance_passed": True,
        "final_response": "",
        "current_agent": "",
        "retry_count": 0,
        "needs_clarification": False,
    }
