"""Working Memory 激活测试（Fake 知识库，无外部依赖）。"""

from __future__ import annotations

import pytest
from langchain_core.messages import HumanMessage

from agents.supervisor import SupervisorNode, create_supervisor_graph
from memory.working_memory import WorkingMemory


class FakeLibrary:
    def ask(self, question, history):
        return {
            "answer": f"知识库回答：{question}",
            "outcome": "policy",
            "mode": "policy_fallback",
            "route": "售前范围",
            "citations": [],
            "release": "v1",
        }


@pytest.mark.asyncio
async def test_route_decision_injects_wm_context(mock_llm, working_memory, base_state):
    working_memory.update("test-session", {"last_intent": "ticket_handler"})
    supervisor = SupervisorNode(mock_llm, working_memory)
    out = await supervisor.route_decision(base_state)

    wm = out.get("sub_results", {}).get("_wm_context", {})
    assert wm.get("last_intent") == "ticket_handler"
    assert "accumulated_entities" in wm
    assert "turn_count" in wm


@pytest.mark.asyncio
async def test_intent_router_accumulates_entities(mock_llm, working_memory, base_state):
    working_memory.update("test-session", {
        "accumulated_entities": {"module": "inventory"},
        "turn_count": 1,
    })
    graph = create_supervisor_graph(
        llm=mock_llm,
        working_memory=working_memory,
        enable_checkpointing=False,
        knowledge_library=FakeLibrary(),
    )
    base_state["messages"] = [HumanMessage(content="如何创建订单？")]
    result = await graph.ainvoke(base_state)

    ctx = working_memory.get_context("test-session")
    assert ctx.get("turn_count", 0) >= 2
    assert "accumulated_entities" in ctx
    wm = result.get("sub_results", {}).get("_wm_context", {})
    assert "accumulated_entities" in wm


@pytest.mark.asyncio
async def test_export_for_persistence_exports_context():
    wm = WorkingMemory()
    wm.update("persist-test", {
        "last_intent": "knowledge_rag",
        "accumulated_entities": {"module": "库存"},
        "turn_count": 1,
    })
    exported = wm.export_for_persistence("persist-test")
    assert exported["context"]["last_intent"] == "knowledge_rag"
    assert exported["context"]["accumulated_entities"]["module"] == "库存"


@pytest.mark.asyncio
async def test_synthesize_excludes_wm_context_from_output(working_memory):
    supervisor = SupervisorNode(object(), working_memory)
    state = {
        "compliance_passed": True,
        "needs_clarification": False,
        "sub_results": {
            "intent_router": {"label": "knowledge", "confidence": 0.9},
            "_wm_context": {"last_intent": "knowledge_rag", "accumulated_entities": {"module": "库存"}},
            "knowledge_rag": "库存盘点回答",
        },
    }
    out = await supervisor.synthesize_response(state)
    assert "last_intent" not in out["final_response"]
    assert "accumulated_entities" not in out["final_response"]
    assert "库存盘点回答" in out["final_response"]
