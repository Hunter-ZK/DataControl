from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.core import access_policy, auth_sessions
from backend.app.agent import run_grants
from backend.app.db.models import User
from backend.app.db.application_models import KnowledgeEpoch
from backend.app.main import app
from backend.tests.test_business_tasks import db  # noqa: F401


def test_session_logout_revokes_interactive_grant_not_other_session(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(access_policy, "ENV", "development")
    db.add(KnowledgeEpoch(id=1, revision=1))
    db.commit()
    user = db.get(User, 1)
    first = auth_sessions.issue(db, user)
    second = auth_sessions.issue(db, user)
    key = auth_sessions.token_digest(first)
    assert first != second and key != first
    grant = run_grants.issue(db, user_id=1, run_id=str(uuid4()), purpose="one_shot",
                             model_mode="local-deepseek", task_tier="standard", auth_session_digest=key)
    assert run_grants.verify(db, grant)["principal"] == "user:1"
    auth_sessions.revoke(db, key, user.id)
    assert auth_sessions.live_user(db, key) is None
    assert auth_sessions.live_user(db, auth_sessions.token_digest(second)).id == user.id
    with pytest.raises(run_grants.GrantDenied):
        run_grants.verify(db, grant)
    auth_sessions.revoke(db, auth_sessions.token_digest(second), user.id, all_sessions=True)
    assert auth_sessions.live_user(db, auth_sessions.token_digest(second)) is None


def test_protected_login_logout_roundtrip(monkeypatch):
    monkeypatch.setattr(access_policy, "ENV", "development")
    client = TestClient(app)
    result = client.post("/api/v1/auth/login", json={"username":"demo", "password":"DataControl123!"})
    assert result.status_code == 200
    token = result.json()["data"]["accessToken"]
    assert token.startswith("dc_session_")
    headers = {"Authorization": "Bearer " + token}
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
