"""Cross-session admission contracts, also run in the PostgreSQL CI schema."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from backend.app.agent import business_task_worker as worker, business_tasks as tasks, run_grants
from backend.app.core import access_policy
from backend.app.db.application_models import AgentRunGrant
from backend.app.db.models import User
from backend.app.db.organization_models import Tenant
from backend.tests.test_business_tasks import result
from backend.tests.test_scoped_work import sessions  # noqa: F401


@pytest.fixture
def queue(sessions, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DATACONTROL_AGENT_POSTGRES", "1")
    monkeypatch.delenv("DATACONTROL_SCOPED_PILOT", raising=False)
    with sessions() as db:
        db.add_all(User(id=i, username=f"agent{i}", display_name="Synthetic") for i in range(1, 7))
        db.commit()
    return sessions


def race(queue, operation):
    barrier = Barrier(6)

    def call(index):
        with queue() as db:
            barrier.wait(timeout=15)
            return operation(db, index)

    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(call, range(6)))


def test_competing_creates_respect_global_quota_and_idempotency(queue, monkeypatch):
    monkeypatch.setattr(tasks, "MAX_ACTIVE_TASKS_GLOBAL", 2)
    key = str(uuid4())
    ids = race(queue, lambda db, _: tasks.create(db, 1, key, "same").id)
    assert len(set(ids)) == 1

    def submit(db, i):
        try:
            tasks.create(db, 1 + i, str(uuid4()), "second")
            return 200
        except HTTPException as exc:
            return exc.status_code

    assert sorted(race(queue, submit)) == [200, 429, 429, 429, 429, 429]


def test_workers_share_limit_skip_busy_owner_and_fence_expired_attempt(queue, monkeypatch):
    monkeypatch.setattr(access_policy, "business_model_mode", lambda: "deepseek")
    with queue() as db:
        pg = db.get_bind().dialect.name == "postgresql"
        stamp = tasks.now(db)
        for index, owner in enumerate((1, 1, 2, 3)):
            row = tasks.create(db, owner, str(uuid4()), "fixture")
            row.created_at = stamp + timedelta(seconds=index)
            db.commit()
    claimed = [item for item in race(queue, lambda db, _: tasks.claim(db)) if item]
    assert len(claimed) == (2 if pg else 1)
    assert {item["userId"] for item in claimed} == ({1, 2} if pg else {1})
    first = next(item for item in claimed if item["userId"] == 1)
    with queue() as db:
        row = tasks.owned(db, 1, first["taskId"])
        row.lease_until = tasks.now(db) - timedelta(seconds=1)
        db.commit()
    recovered = [item for item in race(queue, lambda db, _: tasks.claim(db)) if item]
    assert len(recovered) == 1 and recovered[0]["taskId"] == first["taskId"]
    assert recovered[0]["fence"] > first["fence"]
    with queue() as db:
        with pytest.raises(HTTPException) as stale:
            tasks.publish_draft(db, first["taskId"], first["fence"], result())
        assert stale.value.status_code == 409
        tasks.renew(db, first["taskId"], recovered[0]["fence"])
        tasks.publish_draft(db, first["taskId"], recovered[0]["fence"], result())


@pytest.mark.parametrize(("mode", "limit"), [("local-deepseek", 1), ("deepseek", 4)])
def test_grant_activation_and_lease_replacement(queue, mode, limit):
    batch = []
    with queue() as db:
        for i in range(6):
            identity = dict(run_id=str(uuid4()), model_mode=mode, task_tier="standard")
            token = run_grants.issue(db, user_id=i + 1, purpose="one_shot", **identity)
            batch.append((token, identity))

    def activate(db, index):
        token, identity = batch[index]
        try:
            run_grants.activate(db, token, **identity)
            return True
        except run_grants.CapacityUnavailable:
            return False

    outcomes = race(queue, activate)
    assert sum(outcomes) == limit
    stale = batch[outcomes.index(True)][0]
    with queue() as db:
        row = db.get(AgentRunGrant, run_grants.digest(stale))
        row.execution_lease_until = tasks.now(db) - timedelta(seconds=1)
        db.commit()
        assert activate(db, outcomes.index(False))
        with pytest.raises(run_grants.GrantDenied):
            run_grants.heartbeat(db, stale)


def test_gate_and_organization_exclusion(queue, monkeypatch):
    with queue() as db:
        if db.get_bind().dialect.name == "postgresql":
            monkeypatch.delenv("DATACONTROL_AGENT_POSTGRES")
            with pytest.raises(HTTPException) as closed:
                tasks.create(db, 1, str(uuid4()), "closed")
            assert closed.value.status_code == 503
            monkeypatch.setenv("DATACONTROL_AGENT_POSTGRES", "1")
            db.rollback()
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
            with pytest.raises(RuntimeError, match="READ COMMITTED"):
                tasks.claim(db)
            db.rollback()
        assert tasks.running_limit(db) == 1
        db.add(Tenant(id="test", name="Synthetic"))
        db.commit()
        with pytest.raises(HTTPException) as unavailable:
            tasks.claim(db)
        assert unavailable.value.status_code == 503


def test_worker_service_refuses_parallel_local_execution(queue, monkeypatch):
    monkeypatch.setattr(worker, "SessionLocal", queue)
    with pytest.raises(ValueError, match="Two workers"):
        asyncio.run(worker.serve(1, concurrency=2))
    monkeypatch.setattr(access_policy, "ENV", "production")
    assert asyncio.run(worker.run_once(object())) == "environment_worker_disabled"


def test_parallel_pollers_release_database_before_model_wait(queue, monkeypatch):
    monkeypatch.setattr(worker, "SessionLocal", queue)
    monkeypatch.setattr(access_policy, "business_model_mode", lambda: "deepseek")
    with queue() as db:
        if db.get_bind().dialect.name == "sqlite":
            # Exercise the service loop without PG locally. SQLite's actual
            # one-slot policy is independently asserted in the tests above.
            monkeypatch.setattr(tasks, "running_limit", lambda _: 2)
        ids = [tasks.create(db, user, str(uuid4()), "parallel").id for user in (1, 2)]

    class Gateway:
        async def status(self, mode, tier):
            return SimpleNamespace(ready=True, modelMode=mode)

        async def stream(self, prompt, **kwargs):
            await barrier.wait()  # Both leases must be committed before either can finish.
            yield json.dumps({"type": "result", "result": result()})

        async def cancel(self, run_id):
            return True

    async def once(poll_seconds, runtime):
        assert await worker.run_once(runtime) == "draft_saved"

    monkeypatch.setattr(worker, "_poll", once)
    barrier = asyncio.Barrier(2)
    asyncio.run(asyncio.wait_for(worker.serve(1, Gateway(), concurrency=2), timeout=15))
    with queue() as db:
        assert [tasks.owned(db, i, key).status for i, key in enumerate(ids, 1)] == ["waiting_review"] * 2
