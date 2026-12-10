import json
import logging
from uuid import uuid4

from agent3.adapters import transport_telemetry as telemetry


def test_transport_events_are_allowlisted_and_correlate(caplog):
    run_id = str(uuid4())
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        telemetry.emit("gateway", "execution_started", run_id)
        telemetry.emit("mcp", "request_finished", run_id, elapsed_ms=3, outcome="completed")
        telemetry.emit("mcp", "request_finished", "private payload", outcome="completed")
        telemetry.emit("mcp", "request_finished", run_id, outcome="raw exception")
        telemetry.emit("unknown", "execution_finished", run_id)
    events = [json.loads(r.getMessage()) for r in caplog.records]
    assert len(events) == 2
    assert {r["runId"] for r in events} == {run_id}
    assert events[1]["elapsedMs"] == 3
    assert "private payload" not in caplog.text
    assert "raw exception" not in caplog.text
