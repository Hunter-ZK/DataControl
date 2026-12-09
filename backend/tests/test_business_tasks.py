from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.agent import business_tasks as tasks
from backend.app.db.models import Base, User


@pytest.fixture
def db(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "tasks.db"))
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as session:
        session.add_all([User(id=1, username="u1", display_name="One", status="ENABLED"),
                         User(id=2, username="u2", display_name="Two", status="ENABLED")])
        session.commit()
        yield session
    engine.dispose()


def result(**extra):
    return {"answer": "synthetic draft", "sqlExecuted": False, "hiddenReasoningExposed": False,
            "events": [{"type": "tool_call", "tool": "search_assets", "callId": "x"},
                       {"type": "tool_result", "tool": "search_assets", "callId": "x", "status": "completed"}],
            **extra}


def test_request_idempotency_and_owner(db):
    key = str(uuid4())
    row = tasks.create(db, 1, key, "question")
    assert tasks.create(db, 1, key, "question").id == row.id
    with pytest.raises(HTTPException):
        tasks.create(db, 1, key, "changed")
    with pytest.raises(HTTPException) as exc:
        tasks.owned(db, 2, row.id)
    assert exc.value.status_code == 404


def test_expired_worker_cannot_publish_and_review_is_explicit(db):
    row = tasks.create(db, 1, str(uuid4()), "question")
    first = tasks.claim(db)
    row = tasks.owned(db, 1, row.id)
    row.lease_until = tasks.now() - timedelta(seconds=1)
    db.commit()
    second = tasks.claim(db)
    assert second["attempt"] == 2
    with pytest.raises(HTTPException):
        tasks.publish_draft(db, row.id, first["fence"], result())
    tasks.publish_draft(db, row.id, second["fence"], result())
    row = tasks.owned(db, 1, row.id)
    assert row.status == "waiting_review"
    artifact = tasks.latest_artifact(db, row)
    approved = tasks.decide(db, 1, row.id, row.version, "approve", "Reviewed", artifact.id)
    assert approved.status == "completed"
    assert len(tasks.serialize(db, approved, detail=True)["artifacts"]) == 1


def test_clarify_and_cancel_fence_late_result(db):
    row = tasks.create(db, 1, str(uuid4()), "question")
    first = tasks.claim(db)
    tasks.publish_draft(db, row.id, first["fence"], result(clarification={"question": "which grain?"}))
    row = tasks.owned(db, 1, row.id)
    assert row.status == "waiting_input"
    artifact = tasks.latest_artifact(db, row)
    row = tasks.decide(db, 1, row.id, row.version, "clarify", "customer", artifact.id)
    second = tasks.claim(db)
    row = tasks.owned(db, 1, row.id)
    tasks.decide(db, 1, row.id, row.version, "cancel", "Stop")
    with pytest.raises(HTTPException):
        tasks.publish_draft(db, row.id, second["fence"], result())
    assert tasks.owned(db, 1, row.id).status == "cancelled"


def test_unvalidated_sql_cannot_be_approved(db):
    row = tasks.create(db, 1, str(uuid4()), "question")
    worker = tasks.claim(db)
    tasks.publish_draft(db, row.id, worker["fence"], result(sql="SELECT 1"))
    row = tasks.owned(db, 1, row.id)
    artifact = tasks.latest_artifact(db, row)
    with pytest.raises(HTTPException):
        tasks.decide(db, 1, row.id, row.version, "approve", "review", artifact.id)


def test_recovery_cannot_steal_renewed_lease(db):
    row = tasks.create(db, 1, str(uuid4()), "question")
    claim = tasks.claim(db)
    row = tasks.owned(db, 1, row.id)
    # Model the race in which a recovery worker read an expired row but the
    # current database lease is still live at the time of its update.
    with pytest.raises(HTTPException) as exc:
        tasks._cas(db, row, require_expired=True, status="running",
                   attempt=row.attempt + 1)
    assert exc.value.status_code == 409
    tasks.renew(db, claim["taskId"], claim["fence"])
    assert tasks.claim(db) is None


def test_failed_attempts_are_bounded(db):
    row = tasks.create(db, 1, str(uuid4()), "question")
    for index in range(3):
        claim = tasks.claim(db)
        assert claim["attempt"] == index + 1
        tasks.fail(db, row.id, claim["fence"])
    assert tasks.owned(db, 1, row.id).status == "failed"
    assert tasks.claim(db) is None
