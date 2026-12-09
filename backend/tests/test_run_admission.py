from datetime import timedelta
from uuid import uuid4

import pytest
from backend.app.agent import run_grants
from backend.app.db.application_models import AgentRunGrant
from backend.tests.test_business_tasks import db  # noqa: F401


def test_single_use_activation_and_shared_local_slot(db):  # noqa: F811
    def issue():
        identity = dict(run_id=str(uuid4()), model_mode="local-deepseek", task_tier="standard")
        return run_grants.issue(db, user_id=1, purpose="one_shot", **identity), identity
    first, a = issue()
    second, b = issue()
    with pytest.raises(run_grants.GrantDenied):
        run_grants.verify(db, first, require_active=True)
    with pytest.raises(run_grants.GrantDenied):
        run_grants.activate(db, first, **b)
    run_grants.activate(db, first, **a)
    with pytest.raises(run_grants.GrantDenied):
        run_grants.activate(db, first, **a)
    with pytest.raises(run_grants.CapacityUnavailable):
        run_grants.activate(db, second, **b)
    run_grants.heartbeat(db, first)
    row = db.get(AgentRunGrant, run_grants.digest(first))
    row.execution_lease_until = run_grants.now() - timedelta(seconds=1)
    db.commit()
    with pytest.raises(run_grants.GrantDenied):
        run_grants.heartbeat(db, first)
    run_grants.activate(db, second, **b)
    assert run_grants.verify(db, second, require_active=True)["runId"] == b["run_id"]
