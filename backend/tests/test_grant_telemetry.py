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
