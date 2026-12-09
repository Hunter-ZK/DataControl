from fastapi.testclient import TestClient
from dataagent_gateway.app import app
from dataagent_gateway import access_policy


def test_gateway_rejects_missing_and_wrong_service_token(monkeypatch):
    monkeypatch.setenv("DATACONTROL_ENV", "development")
    monkeypatch.setenv("DATACONTROL_GATEWAY_SERVICE_TOKEN", "g" * 48)
    monkeypatch.delenv("DATACONTROL_ALLOW_EXTERNAL_TEST", raising=False)
    client = TestClient(app)
    body = {"question": "synthetic", "modelMode": "deepseek"}
    assert client.post("/v1/query", json=body).status_code == 401
    assert client.post("/v1/query", json=body, headers={"X-DataControl-Service": "wrong"}).status_code == 401
    assert client.post("/v1/query", json=body, headers={"X-DataControl-Service": "g" * 48}).status_code == 403
    assert client.post("/v1/query/stream", json=body).status_code == 401
    assert client.get("/v1/debug/config").status_code == 401


def test_gateway_formal_startup_blocked(monkeypatch):
    import pytest
    monkeypatch.setenv("DATACONTROL_ENV", "production")
    with pytest.raises(RuntimeError, match="release gate"):
        access_policy.check_startup()
