"""Staging must opt in and reject unsafe combinations before accepting traffic."""
from collections import OrderedDict

import pytest
from fastapi.testclient import TestClient

from backend.app.core import access_policy, login_throttle, portal_runtime
from backend.app.main import app

PORTAL = "https://portal.example.invalid"
ADMIN = "https://admin.example.invalid"


@pytest.fixture
def staging(monkeypatch):
    monkeypatch.setattr(access_policy, "ENV", "staging")
    monkeypatch.setattr(portal_runtime, "DATABASE_URL", "postgresql+psycopg://test@localhost/test")
    for key in ("DEEPSEEK_API_KEY", access_policy.PORTAL_KEY, access_policy.GATEWAY_KEY,
                "DATACONTROL_ALLOW_EXTERNAL_TEST", "DATACONTROL_OFFICIAL_DEEPSEEK_DEV",
                "AGENT3_MCP_POC_MODE", "AGENT3_DEMO_MODE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("DATACONTROL_PORTAL_ORIGIN", PORTAL)
    monkeypatch.setenv("DATACONTROL_ADMIN_ORIGIN", ADMIN)
    monkeypatch.setenv("DATACONTROL_STAGING_PORTAL", "1")
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "1")
    access_policy.check_startup()


@pytest.mark.parametrize(("key", "value"), [
    ("DATACONTROL_SCOPED_METRICS", "true"),
    ("DATACONTROL_ENV", "production"), ("DATACONTROL_SCOPED_PILOT", "0"),
    ("DATACONTROL_STAGING_PORTAL", "0"), ("DATACONTROL_ALLOW_EXTERNAL_TEST", "1"),
    ("DATACONTROL_ADMIN_ORIGIN", PORTAL), ("DATACONTROL_PORTAL_ORIGIN", "http://portal.example.invalid"),
    ("DATACONTROL_ADMIN_ORIGIN", ADMIN + "/unsafe"), ("DATACONTROL_ADMIN_ORIGIN", "https://*.test"),
    ("DATACONTROL_PORTAL_SERVICE_TOKEN", "not-a-credential"), ("AGENT3_MCP_POC_MODE", "1"),
    ("DATABASE_URL", "sqlite:///dev.db"), ("DATABASE_URL", "postgresql+psycopg://test@remote.invalid/app"),
    ("DATABASE_URL", "postgresql+psycopg://u@localhost/a?host=other.invalid"),
])
def test_startup_refuses_unsafe_configuration(staging, monkeypatch, key, value):
    if key == "DATACONTROL_ENV":
        monkeypatch.setattr(access_policy, "ENV", value)
    elif key == "DATABASE_URL":
        monkeypatch.setattr(portal_runtime, key, value)
    else:
        monkeypatch.setenv(key, value)
    with pytest.raises(RuntimeError):
        access_policy.check_startup()


def test_lifespan_required_and_surfaces_separate(staging, monkeypatch):
    client = TestClient(app, base_url=PORTAL)
    assert client.get("/health").status_code == 503
    monkeypatch.setattr(app.state, "scoped_staging_ready", True, raising=False)
    assert client.get("/health").status_code == 200
    for path in ("/api/v1/admin/auth/me", "/api/v1/admin/organization/context"):
        assert client.get(path).status_code == 403
    for header in ("X-DataControl-Service", "Authorization", "X-DataControl-Run"):
        assert client.get("/api/v1/scoped/datasets", headers={header: "fake"}).status_code == 403
    assert client.get("/api/v1/scoped/datasets", headers={"Origin": ADMIN}).status_code == 403
    assert client.get("/api/v1/agent/query").status_code == 404
    assert client.get("/prototype").status_code == 404
    assert client.get("http://portal.example.invalid/health").status_code == 403
    assert client.get(ADMIN + "/api/v1/scoped/datasets").status_code == 403


def test_shared_exit_local_window_is_still_bounded(monkeypatch):
    monkeypatch.setattr(login_throttle, "_attempts", OrderedDict())
    monkeypatch.setattr(login_throttle, "monotonic", lambda: 100)
    assert all(login_throttle.admit("nat", shared_exit=True) for _ in range(80))
    assert not login_throttle.admit("nat", shared_exit=True)


def test_standalone_staging_does_not_require_agent_catalog(staging, tmp_path, monkeypatch):
    from backend.app.agent import history
    monkeypatch.setattr(history, "__file__", str(tmp_path / "backend/app/agent/history.py"))
    assert history._allowed_tools() == frozenset()
    monkeypatch.setattr(access_policy, "ENV", "development")
    assert history._allowed_tools() == frozenset()
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "0")
    with pytest.raises(FileNotFoundError):
        history._allowed_tools()


def test_metric_rollout_explicit_in_staging(staging, monkeypatch):
    monkeypatch.delenv("DATACONTROL_SCOPED_METRICS", raising=False)
    assert not access_policy.metrics_enabled()
    for enabled in ("1", "0"):
        monkeypatch.setenv("DATACONTROL_SCOPED_METRICS", enabled)
        access_policy.check_startup()
        assert access_policy.metrics_enabled() is (enabled == "1")
