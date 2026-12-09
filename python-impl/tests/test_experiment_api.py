"""实验管理 API 集成测试"""

from __future__ import annotations

import os
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("OPENAI_API_KEY", "sk-test-mock-key")

from api.main import app
from tests.api_helpers import api_data


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


class TestExperimentAPI:
    """实验管理 API 测试"""

    def test_create_experiment(self, client):
        response = client.post("/api/experiments", json={
            "name": "test_experiment",
            "description": "A/B test for new prompt",
            "arms": [
                {"name": "control", "traffic_percent": 50, "is_control": True},
                {"name": "treatment", "traffic_percent": 50},
            ],
            "metrics": ["conversion", "satisfaction"],
        })
        assert response.status_code == 200
        data = api_data(response)
        assert data["name"] == "test_experiment"
        assert data["status"] == "draft"
        assert len(data["arms"]) == 2
        assert data["id"].startswith("exp-")

    def test_create_experiment_default_arms(self, client):
        response = client.post("/api/experiments", json={
            "name": "default_arms_test",
        })
        assert response.status_code == 200
        data = api_data(response)
        assert len(data["arms"]) == 2

    def test_list_experiments(self, client):
        client.post("/api/experiments", json={"name": "list_test_1"})
        client.post("/api/experiments", json={"name": "list_test_2"})

        response = client.get("/api/experiments")
        assert response.status_code == 200
        data = api_data(response)
        assert isinstance(data, list)
        assert len(data) >= 2

    def test_get_experiment(self, client):
        create_resp = client.post("/api/experiments", json={"name": "detail_test"})
        exp_id = api_data(create_resp)["id"]

        response = client.get(f"/api/experiments/{exp_id}")
        assert response.status_code == 200
        data = api_data(response)
        assert data["name"] == "detail_test"
        assert data["status"] == "draft"
        assert "metrics" in data

    def test_get_nonexistent_experiment(self, client):
        response = client.get("/api/experiments/exp-nonexistent")
        assert response.status_code == 404

    def test_start_experiment(self, client):
        create_resp = client.post("/api/experiments", json={"name": "start_test"})
        exp_id = api_data(create_resp)["id"]

        response = client.post(f"/api/experiments/{exp_id}/start")
        assert response.status_code == 200
        assert api_data(response)["message"] == "实验已启动"

        detail = api_data(client.get(f"/api/experiments/{exp_id}"))
        assert detail["status"] == "running"

    def test_pause_experiment(self, client):
        create_resp = client.post("/api/experiments", json={"name": "pause_test"})
        exp_id = api_data(create_resp)["id"]
        client.post(f"/api/experiments/{exp_id}/start")

        response = client.post(f"/api/experiments/{exp_id}/pause")
        assert response.status_code == 200

        detail = api_data(client.get(f"/api/experiments/{exp_id}"))
        assert detail["status"] == "paused"

    def test_stop_experiment(self, client):
        create_resp = client.post("/api/experiments", json={"name": "stop_test"})
        exp_id = api_data(create_resp)["id"]
        client.post(f"/api/experiments/{exp_id}/start")

        response = client.post(f"/api/experiments/{exp_id}/stop")
        assert response.status_code == 200

        detail = api_data(client.get(f"/api/experiments/{exp_id}"))
        assert detail["status"] == "completed"

    def test_assign_arm(self, client):
        create_resp = client.post("/api/experiments", json={
            "name": "assign_test",
            "arms": [
                {"name": "control", "traffic_percent": 50, "is_control": True},
                {"name": "treatment", "traffic_percent": 50},
            ],
        })
        exp_id = api_data(create_resp)["id"]
        client.post(f"/api/experiments/{exp_id}/start")

        response = client.post(f"/api/experiments/{exp_id}/assign", json={
            "user_id": "user_123",
            "session_id": "sess_1",
        })
        assert response.status_code == 200
        data = api_data(response)
        assert data["experiment_id"] == exp_id
        assert data["arm_name"] in {"control", "treatment"}

    def test_assign_arm_not_running(self, client):
        create_resp = client.post("/api/experiments", json={"name": "not_running"})
        exp_id = api_data(create_resp)["id"]

        response = client.post(f"/api/experiments/{exp_id}/assign", json={
            "user_id": "user_123",
        })
        assert response.status_code == 400

    def test_record_metric(self, client):
        create_resp = client.post("/api/experiments", json={
            "name": "metric_test",
            "arms": [
                {"name": "control", "traffic_percent": 100, "is_control": True},
            ],
        })
        exp_id = api_data(create_resp)["id"]
        client.post(f"/api/experiments/{exp_id}/start")

        response = client.post(f"/api/experiments/{exp_id}/record", json={
            "arm_name": "control",
            "user_id": "user_1",
            "session_id": "sess_1",
            "metric_name": "conversion",
            "metric_value": 1.0,
        })
        assert response.status_code == 200

    def test_get_comparison(self, client):
        create_resp = client.post("/api/experiments", json={
            "name": "comparison_test",
            "arms": [
                {"name": "control", "traffic_percent": 100, "is_control": True},
            ],
            "metrics": ["satisfaction"],
        })
        exp_id = api_data(create_resp)["id"]
        client.post(f"/api/experiments/{exp_id}/start")

        for i in range(5):
            client.post(f"/api/experiments/{exp_id}/record", json={
                "arm_name": "control",
                "user_id": f"user_{i}",
                "session_id": f"sess_{i}",
                "metric_name": "satisfaction",
                "metric_value": float(i + 1),
            })

        response = client.get(f"/api/experiments/{exp_id}/comparison")
        assert response.status_code == 200
        data = api_data(response)
        assert data["experiment_id"] == exp_id
        assert isinstance(data["arms"], list)
        control = next(a for a in data["arms"] if a["name"] == "control")
        assert control["metrics"]["satisfaction"]["n"] == 5
        assert control["metrics"]["satisfaction"]["count"] == 5

    def test_lifecycle_full(self, client):
        create_resp = client.post("/api/experiments", json={"name": "lifecycle"})
        exp_id = api_data(create_resp)["id"]
        assert api_data(create_resp)["status"] == "draft"

        client.post(f"/api/experiments/{exp_id}/start")
        assert api_data(client.get(f"/api/experiments/{exp_id}"))["status"] == "running"

        assign_resp = client.post(f"/api/experiments/{exp_id}/assign", json={"user_id": "u1"})
        assert assign_resp.status_code == 200
        arm_name = api_data(assign_resp)["arm_name"]

        client.post(f"/api/experiments/{exp_id}/record", json={
            "arm_name": arm_name,
            "user_id": "u1",
            "metric_name": "conversion",
            "metric_value": 1.0,
        })

        client.post(f"/api/experiments/{exp_id}/pause")
        assert api_data(client.get(f"/api/experiments/{exp_id}"))["status"] == "paused"

        client.post(f"/api/experiments/{exp_id}/stop")
        assert api_data(client.get(f"/api/experiments/{exp_id}"))["status"] == "completed"
