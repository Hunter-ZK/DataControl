from uuid import uuid4

import pytest
from sqlalchemy.orm import Session
from backend.app.core import account_management, auth_sessions, shared_login_limit
from backend.app.core.security import hash_password, verify_password
from backend.app.db.models import User
from backend.app.agent import run_grants
from backend.tests.test_business_tasks import db  # noqa: F401


def test_password_reset_revokes_sessions_and_active_grant(db):  # noqa: F811
    user = db.get(User, 1)
    user.password_hash = hash_password("old-password-for-test")
    db.commit()
    token = auth_sessions.issue(db, user)
    grant = run_grants.issue(db, user_id=user.id, run_id=str(uuid4()), purpose="one_shot",
                             model_mode="local-deepseek", task_tier="standard",
                             auth_session_digest=auth_sessions.token_digest(token))
    account_management.replace_password(db, user, "new-strong-test-passphrase!", actor_id=user.id,
                                        previous_hash=user.password_hash)
    assert auth_sessions.live_user(db, auth_sessions.token_digest(token)) is None
    with pytest.raises(run_grants.GrantDenied):
        run_grants.verify(db, grant)
    db.refresh(user)
    assert verify_password("new-strong-test-passphrase!", user.password_hash)


def test_shared_login_limit_across_sessions(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(shared_login_limit, "ACCOUNT_LIMIT", 2)
    with Session(db.get_bind()) as other:
        assert shared_login_limit.admit(db, "source-a", "account")
        assert shared_login_limit.admit(other, "source-b", "ACCOUNT")
        assert not shared_login_limit.admit(db, "source-c", "account")
        assert shared_login_limit.admit(other, "source-a", "other-account")


def test_disable_last_admin_is_rejected(db):  # noqa: F811
    row = db.get(User, 1)
    row.role = "ADMIN"
    db.commit()
    with pytest.raises(account_management.AccountConflict):
        account_management.set_status(db, row, "DISABLED", actor_id=None)
    assert db.get(User, 1).status == "ENABLED"
