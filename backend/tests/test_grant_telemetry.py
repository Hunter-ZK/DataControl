import json
import logging
from uuid import uuid4

from backend.app.agent import grant_telemetry as telemetry


def test_grant_observations_do_not_log_arbitrary_input(caplog):
    run_id = str(uuid4())
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        telemetry.emit("grant_issued", run_id)
        telemetry.emit("grant_activated", run_id)
        telemetry.emit("grant_revoked", run_id)
        telemetry.emit("grant_issued", "not a UUID")
        telemetry.emit("token content", run_id)
    events = [json.loads(r.getMessage()) for r in caplog.records]
    assert [r["event"] for r in events] == ["grant_issued", "grant_activated", "grant_revoked"]
    assert all(r["runId"] == run_id and r["component"] == "portal" for r in events)
    assert "token content" not in caplog.text


def test_optional_trace_and_redaction(monkeypatch, caplog):
    from backend.app.agent import worker_telemetry
    from scripts.trace_run import timeline
    run_id = str(uuid4())
    with caplog.at_level(logging.INFO):
        monkeypatch.setenv("DATACONTROL_RUN_TELEMETRY", "0")
        telemetry.emit("grant_issued", run_id)
        worker_telemetry.emit("stage_started", dict(taskId=run_id, attempt=1, fence=1, planRevision=1),
                              run_id=run_id)
    assert run_id not in caplog.text
    row = dict(runId=run_id, component="gateway", event="execution_finished", schemaVersion=1,
               timestamp="2026-01-01T00:00:10Z", elapsedMs=900, outcome="completed", question="secret")
    lines = ["bad", json.dumps(row), json.dumps(row | {"runId": str(uuid4())}),
             "INFO: " + json.dumps(row | dict(component="mcp", event="request_finished",
                                              timestamp="2026-01-01T00:00:00Z", outcome="secret"))]
    report = timeline(lines, run_id)
    assert [r["component"] for r in report["events"]] == ["mcp", "gateway"]
    assert "secret" not in str(report)
