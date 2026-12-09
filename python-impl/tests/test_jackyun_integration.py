"""吉客云知识发布、问答和会话权限的端到端回归。"""

from collections import defaultdict
import asyncio
import json
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from agents import jackyun_generation
from api.auth import Role, create_access_token
from api.jackyun_knowledge import KnowledgeLibrary
from api.main import app, short_term_memory
from api.session_replay import recorder
from config import settings


@pytest.fixture
def assistant(tmp_path, monkeypatch):
    state = tmp_path / "knowledge"
    monkeypatch.setenv("JACKYUN_STATE_DIR", str(state))
    monkeypatch.setenv("JACKYUN_MODEL_DIR", str(tmp_path / "no-model"))
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "_ENV_PATH", str(tmp_path / "test.env"))
    monkeypatch.setattr(short_term_memory, "_get_redis", AsyncMock(return_value=None))
    monkeypatch.setattr(short_term_memory, "_fallback_store", {})
    monkeypatch.setattr(short_term_memory, "_session_meta", {})
    monkeypatch.setattr(recorder, "_persist_path", tmp_path / "replays.json")
    monkeypatch.setattr(recorder, "_sessions", defaultdict(list))
    monkeypatch.setattr(recorder, "_session_order", [])
    headers = {"Authorization": f"Bearer {create_access_token('integration-admin', Role.ADMIN)}"}
    with TestClient(app, headers=headers) as client:
        yield client, state


def _data(response):
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_stream_persists_sources_and_sessions_are_private(assistant):
    client, _ = assistant
    stream = client.post("/api/chat/stream", json={"message": "库存盘点怎么操作？"})
    assert stream.status_code == 200
    events = {}
    for frame in stream.text.strip().split("\n\n"):
        event, payload = frame.split("\n", 1)
        events.setdefault(event[7:], []).append(json.loads(payload[6:]))
    result = events["final"][0]
    assert events["done"] == [{"session_id": result["session_id"]}]
    assert result["citations"]
    assert result["knowledge_version"] == "v1"
    assert result["answer_mode"] == "evidence"
    assert any(event["agent"] == "reply_agent" for event in events["agent_start"])
    assert "盘点" in result["response"]
    assert not result["response"].startswith("我找到")
    assert "「" not in result["response"]
    assert "".join(token["text"] for token in events["token"]) == result["response"]
    sid = result["session_id"]
    history = _data(client.get(f"/api/history/{sid}"))["messages"]
    assert history[-1]["citations"] == result["citations"]
    assert history[-1]["answer_mode"] == result["answer_mode"]

    followup = _data(client.post("/api/chat", json={"message": "这个怎么操作？", "session_id": sid}))
    assert followup["citations"]
    assert any("盘点" in citation["quote"] for citation in followup["citations"])

    other = {"Authorization": f"Bearer {create_access_token('other-user', Role.USER)}"}
    assert client.get(f"/api/history/{sid}", headers=other).status_code == 404
    assert client.delete(f"/api/sessions/{sid}", headers=other).status_code == 404
    assert client.post("/api/chat", json={"message": "你好", "session_id": sid}, headers=other).status_code == 404
    assert _data(client.get("/api/sessions?user_id=integration-admin", headers=other))["sessions"] == []
    assert client.get(f"/api/history/{sid}", headers={"Authorization": ""}).status_code == 401


def test_publish_updates_chat_and_mcp_then_rolls_back(assistant, tmp_path):
    client, state = assistant
    question = "吉客云星河盘点验收流程是什么？"
    marker = "星河盘点验收"
    added = _data(client.post("/api/kb/upload", files={
        "file": ("integration-kb.md", f"吉客云{marker}流程：先录入盘点结果，再由仓库主管复核。".encode()),
    }))
    doc_id = added["doc_ids"][0]

    def search():
        return _data(client.post("/api/kb/search", json={"query": question}))["results"]

    def chat():
        return _data(client.post("/api/chat", json={"message": question}))

    assert all(hit["id"] != doc_id for hit in search())
    assert all(hit["chunk_id"] != doc_id for hit in chat().get("citations", []))
    staged = _data(client.get("/api/kb/documents"))["documents"][0]
    assert staged["id"] == doc_id and staged["metadata"]["pending"] is True

    agent = {"Authorization": f"Bearer {create_access_token('integration-agent', Role.AGENT)}"}
    assert client.post("/api/kb/publish", headers=agent).status_code == 403
    published = _data(client.post("/api/kb/publish"))
    assert published["pending"] == 0 and published["version"] != "v1"
    assert search()[0]["id"] == doc_id
    answer = chat()
    assert answer["knowledge_version"] == published["version"]
    assert any(hit["chunk_id"] == doc_id for hit in answer["citations"])
    mcp = _data(client.post("/api/tools/call", json={
        "name": "knowledge_search", "arguments": {"query": question, "top_k": 5},
    }))
    assert mcp["success"] and mcp["result"][0]["id"] == doc_id
    assert KnowledgeLibrary(state, tmp_path / "no-model").status()["version"] == published["version"]

    assert _data(client.post("/api/kb/rollback"))["version"] == "v1"
    assert all(hit["id"] != doc_id for hit in search())
    assert all(hit["chunk_id"] != doc_id for hit in chat().get("citations", []))


def test_presales_request_does_not_execute_customer_business(assistant):
    client, _ = assistant
    result = _data(client.post("/api/chat", json={"message": "帮我查询订单 SO2026120801 发货了没"}))
    assert result["intent"] == "action_agent"
    assert not result.get("citations")
    assert result["answer_mode"] == "policy"
    assert "SO2026120801" not in result["response"]
    ticket = _data(client.post("/api/chat", json={"message": "转人工"}))
    assert ticket["intent"] == "ticket_handler"
    assert "人工协助工单" in ticket["response"]


class SimulatedProvider:
    def __init__(self, *, bad_source=False, bad_control=False):
        self.bad_source = bad_source
        self.bad_control = bad_control
        self.calls = []

    async def ainvoke(self, messages):
        context = json.loads(messages[-1].content)
        self.calls.append(context)
        source = context["sources"][0]
        return AIMessage(content=json.dumps({
            "paragraphs": [{
                "text": "通过【不存在的库存入口】录入盘点数量。" if self.bad_control else "先完成库存盘点录入，再提交审核。",
                "sources": ["not-in-context" if self.bad_source else source["id"]],
            }],
        }))


def test_grounded_model_answer_visible_and_risk_router_bypasses_model(assistant, monkeypatch):
    client, _ = assistant
    calls = []

    def handler(request):
        assert str(request.url) == "https://model.test/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer configured-test-key"
        body = json.loads(request.content)
        assert body["model"] == "configured-test-model"
        assert not body.get("stream")
        context = json.loads(body["messages"][-1]["content"])
        calls.append(context)
        source = next(s for s in context["sources"] if "盘点审核后才能生效" in s["passage"])
        reply = {"paragraphs": [{
            "text": "库存盘点录入之后，要先通过审核才会生效。",
            "sources": [source["id"]],
        }]}
        return httpx.Response(200, json={
            "id": "chatcmpl-test", "object": "chat.completion", "created": 1,
            "model": body["model"], "choices": [{
                "index": 0, "message": {"role": "assistant", "content": json.dumps(reply)},
                "finish_reason": "stop",
            }],
        })

    transport_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    create_llm = jackyun_generation.create_llm
    monkeypatch.setattr(jackyun_generation, "create_llm", lambda **kw: create_llm(
        **kw, http_async_client=transport_client,
    ))
    monkeypatch.setenv("OPENAI_API_KEY", "configured-test-key")
    monkeypatch.setenv("MODEL_NAME", "configured-test-model")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://model.test/v1")
    try:
        stream = client.post("/api/chat/stream", json={"message": "库存盘点怎么操作？"})
        assert stream.status_code == 200
        result, = [json.loads(frame.split("\n", 1)[1][6:])
                   for frame in stream.text.split("\n\n") if frame.startswith("event: final\n")]
        assert result["response"].startswith("库存盘点录入之后")
        assert result["answer_mode"] == "model"
        assert "盘点审核后才能生效" in result["citations"][0]["quote"]
        assert len(calls) == 1
        history = _data(client.get(f"/api/history/{result['session_id']}"))["messages"]
        assert history[-1]["answer_mode"] == "model"

        risky = _data(client.post("/api/chat", json={"message": "帮我查询订单 SO2026120801 发货了没"}))
        assert risky["answer_mode"] == "policy"
        assert len(calls) == 1
    finally:
        asyncio.run(transport_client.aclose())


@pytest.mark.parametrize("provider", [SimulatedProvider(bad_source=True), SimulatedProvider(bad_control=True)])
def test_unverified_model_reverts_to_evidence(assistant, monkeypatch, provider):
    client, _ = assistant
    monkeypatch.setattr(jackyun_generation, "create_llm", Mock(return_value=provider))
    monkeypatch.setenv("OPENAI_API_KEY", "configured-test-key")
    result = _data(client.post("/api/chat", json={"message": "库存盘点怎么操作？"}))
    assert result["answer_mode"] == "evidence"
    assert result["citations"]
    assert "不存在的库存入口" not in result["response"]
    assert len(provider.calls) == 1


def test_unavailable_model_reverts_to_evidence(assistant, monkeypatch):
    client, _ = assistant
    async def timed_out(_messages):
        raise TimeoutError
    monkeypatch.setattr(jackyun_generation, "create_llm", Mock(return_value=Mock(ainvoke=timed_out)))
    monkeypatch.setenv("OPENAI_API_KEY", "configured-test-key")
    result = _data(client.post("/api/chat", json={"message": "期初入库"}))
    assert result["answer_mode"] == "evidence"
    assert result["citations"]
    assert result["response"].startswith("已有库存可通过期初库存批量录入")
    assert "未列出完整菜单路径" in result["response"]
    assert result["response"].index("批量录入") < result["response"].index("如需查看")


def test_stock_conversation_answers_without_asking_again(assistant):
    client, _ = assistant
    sid = None
    for message, expected in [
        ("如何设置商品库存？", ("库存预警", "同步")),
        ("调整实际库存", ("期初库存", "盘点")),
        ("期初入库", ("批量录入", "未列出完整菜单")),
    ]:
        result = _data(client.post("/api/chat", json={"message": message, "session_id": sid}))
        sid = result["session_id"]
        assert all(text in result["response"] for text in expected)
        assert "你想" not in result["response"]
