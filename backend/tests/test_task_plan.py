from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.app.agent import business_tasks as tasks, task_plan
from backend.tests.test_business_tasks import db  # noqa: F401


def stage_result():
    return {"answer": "synthetic scope", "sqlExecuted": False, "hiddenReasoningExposed": False,
            "events": [{"type": "tool_call", "tool": "build_task_context", "callId": "ctx"},
                       {"type": "tool_result", "tool": "build_task_context", "callId": "ctx", "status": "completed"}],
            "evidence": {"taskContext": {"status": "assembled", "tableCount": 1, "sourceCallId": "ctx"}}}


def test_stage_dependencies_and_recovery(db):  # noqa: F811
    task = tasks.create(db, 1, str(uuid4()), "extraction request", "extraction")
    first = tasks.claim(db)
    with pytest.raises(ValueError, match="dependencies"):
        tasks.save_checkpoint(db, task.id, first["fence"], "design", stage_result())
    tasks.save_checkpoint(db, task.id, first["fence"], "scope", stage_result())
    row = tasks.owned(db, 1, task.id)
    row.lease_until = tasks.now() - timedelta(seconds=1)
    db.commit()
    second = tasks.claim(db)
    with pytest.raises(HTTPException):
        tasks.save_checkpoint(db, task.id, first["fence"], "design", stage_result())
    row = tasks.owned(db, 1, task.id)
    assert set(tasks.checkpoints(db, row)) == {"scope"}
    tasks.save_checkpoint(db, task.id, second["fence"], "design", stage_result())
    tasks.publish_draft(db, task.id, second["fence"], stage_result(), stage="delivery")
    row = tasks.owned(db, 1, task.id)
    a = tasks.latest_artifact(db, row)
    with pytest.raises(HTTPException):
        tasks.decide(db, 1, task.id, row.version, "approve", "review", a.id)
    row = tasks.decide(db, 1, task.id, row.version, "revise", "correct scope", a.id)
    assert row.plan_revision == 2
    assert tasks.checkpoints(db, row) == {}


def test_stage_requires_successful_bound_context():
    result = stage_result()
    assert task_plan.stage_issues("scope", result) == []
    result["events"].pop()
    assert "missing_assembled_asset_context" in task_plan.stage_issues("scope", result)
