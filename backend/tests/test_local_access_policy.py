"""Negative access tests run in protected local mode against the seeded fixture DB."""
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.core import access_policy


def test_default_api_denies_anonymous_and_service_cannot_impersonate(monkeypatch):
    monkeypatch.setattr(access_policy, "ENV", "development")
    monkeypatch.setenv("DATACONTROL_PORTAL_SERVICE_TOKEN", "synthetic-service-token-" + "a" * 32)
    client = TestClient(app)
    for path in ("/api/v1/tables", "/api/v1/search?q=test", "/api/v1/metrics",
                 "/api/v1/agent-assets/business-rules", "/api/v1/agent/tasks"):
        assert client.get(path).status_code == 401
    token = {"X-DataControl-Service": "synthetic-service-token-" + "a" * 32}
    assert client.get("/api/v1/tables", headers=token).status_code == 200
    assert client.get("/api/v1/agent/tasks", headers=token).status_code == 401
    assert client.get("/api/v1/admin/metadata/overview", headers=token).status_code == 401
    assert client.post("/api/v1/agent/tasks", headers=token, json={}).status_code == 401
    assert client.get("/health").status_code == 200
    login = client.post("/api/v1/auth/login", json={"username":"demo", "password":"DataControl123!"})
    assert login.status_code == 200
    user = {"Authorization": "Bearer " + login.json()["data"]["accessToken"]}
    assert client.get("/api/v1/tables", headers=user).status_code == 200
    assert client.get("/api/v1/admin/metadata/overview", headers=user).status_code == 401
    monkeypatch.delenv("DATACONTROL_ALLOW_EXTERNAL_TEST", raising=False)
    assert client.post("/api/v1/agent/query", headers=user, json={"question":"test","modelMode":"deepseek"}).status_code == 403


def test_release_gate_denies_formal_startup(monkeypatch):
    import pytest
    monkeypatch.setattr(access_policy, "ENV", "production")
    with pytest.raises(RuntimeError, match="release gate"):
        access_policy.check_startup()


def test_official_deepseek_dev_opt_in_does_not_enable_public_or_local_modes(monkeypatch):
    monkeypatch.setattr(access_policy, "ENV", "development")
    monkeypatch.delenv("DATACONTROL_SCOPED_PILOT", raising=False)
    monkeypatch.delenv("DATACONTROL_OFFICIAL_DEEPSEEK_DEV", raising=False)
    monkeypatch.setenv("DATACONTROL_ALLOW_EXTERNAL_TEST", "0")
    assert not access_policy.model_allowed("deepseek")
    monkeypatch.setenv("DATACONTROL_OFFICIAL_DEEPSEEK_DEV", "1")
    assert access_policy.model_allowed("deepseek")
    assert access_policy.business_model_mode() == "deepseek"
    assert not access_policy.model_allowed("free-test")
    assert not access_policy.model_allowed("local-deepseek")
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "1")
    assert not access_policy.model_allowed("deepseek")
