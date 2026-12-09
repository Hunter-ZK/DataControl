from uuid import uuid4

import pytest
from backend.app.agent import run_grants, business_tasks as tasks
from backend.tests.test_business_tasks import db  # noqa: F401
from backend.app.db.application_models import AgentRunGrant
from backend.app.db.models import User


def test_business_capability_is_bound_to_owner_and_fence(db):  # noqa: F811
    task = tasks.create(db, 1, str(uuid4()), "synthetic")
    claim = tasks.claim(db)
    identity = dict(run_id=str(uuid4()), purpose="business", resource_id=task.id,
                    fence=claim["fence"], model_mode="local-deepseek", task_tier="multi")
    with pytest.raises(run_grants.GrantDenied):
        run_grants.issue(db, user_id=2, **identity)
    token = run_grants.issue(db, user_id=1, **identity)
    stored = db.get(AgentRunGrant, run_grants.digest(token))
    assert stored and stored.token_sha256 != token
    assert run_grants.verify(db, token)["principal"] == "user:1"
    with pytest.raises(run_grants.GrantDenied):
        run_grants.issue(db, user_id=1, **identity)
    row = tasks.owned(db, 1, task.id)
    tasks.decide(db, 1, task.id, row.version, "cancel", "cancelled")
    with pytest.raises(run_grants.GrantDenied):
        run_grants.verify(db, token)


def test_one_shot_grant_revocation_and_disabled_user(db):  # noqa: F811
    def issue():
        return run_grants.issue(db, user_id=1, run_id=str(uuid4()), purpose="one_shot",
                                model_mode="local-deepseek", task_tier="standard")
    token = issue()
    run_grants.revoke(db, token)
    with pytest.raises(run_grants.GrantDenied):
        run_grants.verify(db, token)
    token = issue()
    user = db.get(User, 1)
    user.status = "DISABLED"
    db.commit()
    with pytest.raises(run_grants.GrantDenied):
        run_grants.verify(db, token)
