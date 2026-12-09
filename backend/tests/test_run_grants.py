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


def test_concurrent_local_admission_uses_one_durable_slot(db):  # noqa: F811
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy.orm import Session

    requests = []
    for _ in range(4):
        run_id = str(uuid4())
        token = run_grants.issue(db, user_id=1, run_id=run_id, purpose="one_shot",
                                 model_mode="local-deepseek", task_tier="standard")
        requests.append((run_id, token))
    engine = db.get_bind()
    barrier = Barrier(len(requests))

    def compete(item):
        with Session(engine) as session:
            barrier.wait(timeout=10)
            try:
                run_grants.activate(session, item[1], run_id=item[0],
                                    model_mode="local-deepseek", task_tier="standard")
                return True
            except run_grants.CapacityUnavailable:
                return False

    with ThreadPoolExecutor(max_workers=len(requests)) as pool:
        outcomes = list(pool.map(compete, requests))
    assert sum(outcomes) == 1
