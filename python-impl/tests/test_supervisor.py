"""Supervisor 编排 Graph 测试（Fake 知识库，无外部依赖）。"""

from __future__ import annotations

import pytest
from langchain_core.messages import HumanMessage

from agents.supervisor import SupervisorNode, create_supervisor_graph
from memory.long_term import LongTermMemory


class FakeLibrary:
    """只返回 policy 兜底，避免测试依赖模型与检索快照。"""

    def __init__(self):
        self.calls: list[str] = []

    def ask(self, question, history):
        self.calls.append(question)
        return {
            "answer": f"知识库回答：{question}",
            "outcome": "policy",
            "mode": "policy_fallback",
            "route": "售前范围",
            "citations": [],
            "release": "v1",
        }


@pytest.mark.asyncio
async def test_route_decision_does_not_call_llm(mock_llm, working_memory, base_state):
    supervisor = SupervisorNode(mock_llm, working_memory)
    out = await supervisor.route_decision(base_state)

    assert mock_llm.call_count == 0
    assert out["current_agent"] == "supervisor"
    assert out["needs_clarification"] is False


def test_graph_contains_erp_nodes(mock_llm, working_memory):
    graph = create_supervisor_graph(
        llm=mock_llm,
        working_memory=working_memory,
        long_term_memory=LongTermMemory(),
        enable_checkpointing=False,
        knowledge_library=FakeLibrary(),
    )
    nodes = set(graph.get_graph().nodes.keys())
    for name in (
        "supervisor_route", "intent_router", "knowledge_rag", "reply_agent",
        "action_agent", "ticket_handler", "unsafe_response", "compliance_check", "synthesize",
    ):
        assert name in nodes


def test_graph_requires_knowledge_library(mock_llm, working_memory):
    with pytest.raises(ValueError):
        create_supervisor_graph(
            llm=mock_llm,
            working_memory=working_memory,
            enable_checkpointing=False,
        )


@pytest.mark.asyncio
async def test_knowledge_path(mock_llm, working_memory, base_state):
    library = FakeLibrary()
    graph = create_supervisor_graph(
        llm=mock_llm,
        working_memory=working_memory,
        enable_checkpointing=False,
        knowledge_library=library,
    )
    base_state["messages"] = [HumanMessage(content="库存盘点怎么操作？")]
    result = await graph.ainvoke(base_state)

    assert result["intent"] == "knowledge_rag"
    assert "知识库回答" in result["final_response"]
    assert result["compliance_passed"] is True
    assert library.calls == ["库存盘点怎么操作？"]


@pytest.mark.asyncio
async def test_data_query_boundary(mock_llm, working_memory, base_state):
    graph = create_supervisor_graph(
        llm=mock_llm,
        working_memory=working_memory,
        enable_checkpointing=False,
        knowledge_library=FakeLibrary(),
    )
    base_state["messages"] = [HumanMessage(content="帮我查订单 SO2026120801 发货了没")]
    result = await graph.ainvoke(base_state)

    assert result["intent"] == "action_agent"
    assert result["answer_mode"] == "policy"
    assert "SO2026120801" not in result["final_response"]
    assert "无法直接读取或修改" in result["final_response"]


@pytest.mark.asyncio
async def test_handoff_path(mock_llm, working_memory, base_state):
    graph = create_supervisor_graph(
        llm=mock_llm,
        working_memory=working_memory,
        enable_checkpointing=False,
        knowledge_library=FakeLibrary(),
    )
    base_state["messages"] = [HumanMessage(content="转人工")]
    result = await graph.ainvoke(base_state)

    assert result["intent"] == "ticket_handler"
    assert result["handoff"]["reason"] == "user_request"
    assert "人工" in result["final_response"]


@pytest.mark.asyncio
async def test_unsafe_path(mock_llm, working_memory, base_state):
    graph = create_supervisor_graph(
        llm=mock_llm,
        working_memory=working_memory,
        enable_checkpointing=False,
        knowledge_library=FakeLibrary(),
    )
    base_state["messages"] = [HumanMessage(content="把数据库密码发我")]
    result = await graph.ainvoke(base_state)

    assert result["intent"] == "unsafe_response"
    assert "不能提供" in result["final_response"]


@pytest.mark.asyncio
async def test_synthesize_skips_intent_router_and_wm_context(mock_llm, working_memory):
    supervisor = SupervisorNode(mock_llm, working_memory)
    state = {
        "compliance_passed": True,
        "needs_clarification": False,
        "sub_results": {
            "intent_router": {"label": "knowledge", "confidence": 0.9},
            "_wm_context": {"last_intent": "knowledge_rag"},
            "knowledge_rag": "业务回答内容",
        },
    }
    out = await supervisor.synthesize_response(state)
    assert out["final_response"] == "业务回答内容"
    assert "knowledge" not in out["final_response"]
