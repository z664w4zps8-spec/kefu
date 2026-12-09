"""API 集成测试 — FastAPI TestClient"""

from __future__ import annotations

import os
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("OPENAI_API_KEY", "sk-test-mock-key")
os.environ.setdefault("OPENAI_BASE_URL", "https://api.openai.com/v1")

from api.main import app
from api.auth import Role, create_access_token
from tests.api_helpers import api_data, api_error


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


class TestHealth:
    def test_health_returns_200(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "healthy"


class TestAuth:
    def test_login_success(self, client):
        resp = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert resp.status_code == 200
        data = api_data(resp)
        assert "access_token" in data
        assert data["user"]["role"] == "admin"

    def test_login_failure(self, client):
        resp = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
        assert resp.status_code == 401
        err = api_error(resp)
        assert err["code"] == 401
        assert "密码" in err["message"] or "用户名" in err["message"]

    def test_get_me_requires_auth(self, client):
        resp = client.get("/api/auth/me")
        assert resp.status_code == 401

    def test_get_me_with_token(self, client):
        login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        token = api_data(login)["access_token"]
        resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert api_data(resp)["user_id"] == "admin"


class TestTools:
    def test_list_tools(self, client):
        token = create_access_token("tools-test", Role.AGENT)
        resp = client.get("/api/tools", headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        tools = api_data(resp)["tools"]
        assert len(tools) > 0

    def test_call_tool_mock(self, client):
        token = create_access_token("tools-test", Role.AGENT)
        resp = client.post(
            "/api/tools/call", headers={"Authorization": f"Bearer {token}"},
            json={"name": "order_query", "arguments": {"order_id": "123"}},
        )
        assert resp.status_code == 200
        data = api_data(resp)
        assert data["success"] is True
        assert data["tool_name"] == "order_query"
        assert "timestamp" in data


class TestMetrics:
    def test_get_metrics(self, client):
        resp = client.get("/api/metrics")
        assert resp.status_code == 200
        data = api_data(resp)
        assert "overview" in data
        assert "agent_metrics" in data
        assert "tool_call_log" in data
        ov = data["overview"]
        for key in ("total_requests", "avg_latency_ms", "success_rate", "registered_tools", "active_tools"):
            assert key in ov
        assert ov["registered_tools"] >= 1

    def test_record_request_updates_overview(self):
        from tracing.otel_config import AgentMetrics
        m = AgentMetrics()
        m.record_request(1200.0, success=True)
        m.record_request(800.0, success=False)
        m.record_call("knowledge_rag_process", 500.0, True)
        m.record_call("rag_generate", 400.0, True)
        dash = m.get_dashboard(registered_tools=4, tool_call_log=[
            {"tool_name": "order_query"},
            {"tool_name": "order_query"},
            {"tool_name": "ticket_create"},
        ])
        assert dash["overview"]["total_requests"] == 2
        assert dash["overview"]["success_rate"] == 0.5
        assert dash["overview"]["avg_latency_ms"] == 1000.0
        assert dash["overview"]["active_tools"] == 2
        assert dash["overview"]["registered_tools"] == 4
        assert "knowledge_rag" in dash["agent_metrics"]
        assert "rag_generate" not in dash["agent_metrics"]


class TestRateLimiterFallback:
    """Redis 时限流降级 — 不应出现 500（fail-open with limits）"""

    def test_limiter_has_in_memory_fallback_enabled(self):
        from api.rate_limit import limiter
        assert limiter._in_memory_fallback_enabled is True, "in_memory_fallback_enabled 应为 True"
        assert limiter._swallow_errors is True, "swallow_errors 应为 True"
        assert len(limiter._in_memory_fallback) > 0, "应配置 fallback 限流规则"
        assert limiter._fallback_limiter is not None, "fallback_limiter 应已初始化"

    def test_unlimited_endpoint_always_works(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
