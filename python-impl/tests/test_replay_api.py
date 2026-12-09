"""会话回放 API 集成测试"""

from __future__ import annotations

import os
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("OPENAI_API_KEY", "sk-test-mock-key")
os.environ["SEED_DEMO_DATA"] = "false"

from api.main import app
from api.auth import Role, create_access_token
from api.session_replay import recorder
from tests.api_helpers import api_data


@pytest.fixture
def client(tmp_path, monkeypatch):
    """独立落盘 + 清空全局 recorder（lifespan 之后再清一次）"""
    path = tmp_path / "replays_test.json"
    monkeypatch.setattr(recorder, "_persist_path", path)
    recorder._sessions.clear()
    recorder._session_order.clear()
    token = create_access_token("replay-test", Role.AGENT)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as c:
        recorder._sessions.clear()
        recorder._session_order.clear()
        yield c
    recorder._sessions.clear()
    recorder._session_order.clear()


class TestReplayAPI:
    """会话回放 API 测试"""

    def test_list_sessions_empty(self, client):
        response = client.get("/api/replay/sessions")
        assert response.status_code == 200
        assert api_data(response) == []

    def test_list_sessions_with_data(self, client):
        recorder.record("sess_1", "agent_start", "supervisor")
        recorder.record("sess_2", "agent_start", "supervisor")

        response = client.get("/api/replay/sessions")
        assert response.status_code == 200
        data = api_data(response)
        assert len(data) == 2

    def test_get_replay(self, client):
        recorder.record("sess_1", "message_received")
        recorder.record("sess_1", "agent_start", "supervisor")
        recorder.record("sess_1", "agent_end", "supervisor", duration_ms=100)

        response = client.get("/api/replay/sessions/sess_1")
        assert response.status_code == 200
        data = api_data(response)
        assert data["session_id"] == "sess_1"
        assert data["event_count"] == 3

    def test_get_replay_not_found(self, client):
        response = client.get("/api/replay/sessions/nonexistent")
        assert response.status_code == 404

    def test_get_timeline(self, client):
        recorder.record("sess_1", "message_received")
        recorder.record("sess_1", "agent_start", "supervisor")
        recorder.record("sess_1", "response_generated")

        response = client.get("/api/replay/sessions/sess_1/timeline")
        assert response.status_code == 200
        data = api_data(response)
        assert data["session_id"] == "sess_1"
        assert len(data["events"]) == 3

    def test_get_timeline_not_found(self, client):
        response = client.get("/api/replay/sessions/nonexistent/timeline")
        assert response.status_code == 404

    def test_export_session(self, client):
        recorder.record("sess_1", "message_received")

        response = client.get("/api/replay/sessions/sess_1/export")
        assert response.status_code == 200
        data = api_data(response)
        assert data["session_id"] == "sess_1"
        assert "json" in data

    def test_export_not_found(self, client):
        response = client.get("/api/replay/sessions/nonexistent/export")
        assert response.status_code == 404

    def test_clear_session(self, client):
        recorder.record("sess_1", "message_received")

        response = client.delete("/api/replay/sessions/sess_1")
        assert response.status_code == 200

        get_resp = client.get("/api/replay/sessions/sess_1")
        assert get_resp.status_code == 404

    def test_clear_not_found(self, client):
        response = client.delete("/api/replay/sessions/nonexistent")
        assert response.status_code == 404

    def test_list_sessions_limit(self, client):
        for i in range(5):
            recorder.record(f"sess_{i}", "message_received")

        response = client.get("/api/replay/sessions?limit=3")
        assert response.status_code == 200
        assert len(api_data(response)) == 3
