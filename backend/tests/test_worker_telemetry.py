import asyncio
import json
import logging
from uuid import uuid4

from sqlalchemy.orm import sessionmaker

from backend.app.agent import business_task_worker as worker, business_tasks as tasks
from backend.app.agent import worker_telemetry as telemetry
from backend.tests.test_business_tasks import db  # noqa: F401
from backend.tests.test_business_task_worker import FakeGateway


def test_worker_events_correlate_without_business_payload(db, monkeypatch, caplog):  # noqa: F811
    monkeypatch.setattr(worker, "SessionLocal", sessionmaker(db.get_bind(), expire_on_commit=False))
    row = tasks.create(db, 1, str(uuid4()), "private synthetic marker")
    with caplog.at_level(logging.INFO, logger=telemetry.LOGGER_NAME):
        assert asyncio.run(worker.run_once(FakeGateway())) == "draft_saved"
    records = [json.loads(r.getMessage()) for r in caplog.records if r.name == telemetry.LOGGER_NAME]
    assert [r["event"] for r in records] == [
        "attempt_started", "stage_started", "stage_finished", "attempt_finished"]
    assert all(r["taskId"] == row.id and r["attempt"] == 1 for r in records)
    assert len({r["fenceVersion"] for r in records}) == 1
    assert records[1]["runId"] == records[2]["runId"]
    assert records[-1]["outcome"] == "draft_saved"
    assert records[-1]["elapsedMs"] >= 0
    assert "private synthetic marker" not in caplog.text
    assert "draft" not in records[2] and "question" not in records[0]


def test_event_rejects_unknown_labels(caplog):
    claim = {"taskId": str(uuid4()), "attempt": 1, "planRevision": 1, "fence": 2,
             "question": "never log"}
    with caplog.at_level(logging.INFO, logger=telemetry.LOGGER_NAME):
        telemetry.emit("unknown event", claim)
        telemetry.emit("stage_started", claim, stage="arbitrary payload")
        telemetry.emit("attempt_finished", claim, outcome="raw exception message")
        telemetry.emit("stage_started", claim, stage="general", run_id="secret")
    assert not caplog.records
