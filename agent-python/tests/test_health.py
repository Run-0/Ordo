from fastapi.testclient import TestClient

from app.config import settings
from app.main import app

client = TestClient(app)


def test_internal_health_rejects_missing_token():
    resp = client.get("/internal/health")
    assert resp.status_code == 401
    body = resp.json()
    assert body["ok"] is False
    assert resp.headers.get("X-Trace-Id")


def test_internal_health_rejects_wrong_token():
    resp = client.get("/internal/health", headers={"X-Internal-Token": "wrong-token"})
    assert resp.status_code == 401


def test_internal_health_succeeds_with_token_and_trace_id():
    trace_id = "step0-test-trace-001"
    resp = client.get(
        "/internal/health",
        headers={
            "X-Internal-Token": settings.internal_token,
            "X-Trace-Id": trace_id,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["service"] == "ordo-agent-python"
    assert body["traceId"] == trace_id
    assert resp.headers.get("X-Trace-Id") == trace_id
