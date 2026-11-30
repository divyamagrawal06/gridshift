from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint():
    assert client.get("/api/health").json()["status"] == "ok"


def test_invalid_workflow_returns_actionable_422():
    response = client.post("/api/optimize", json={"tasks": []})
    assert response.status_code == 422
    assert "horizon_start" in response.json()["detail"]


def test_historical_summary_endpoint_returns_provenance():
    response = client.get("/api/data-summary")
    assert response.status_code == 200
    assert response.json()["rows"] == 32697
    assert "not a forecast" in response.json()["semantics"]
