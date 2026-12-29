"""Minimal allowlisted Portal grant observations, not an immutable audit store."""
import json
import logging
import os
from datetime import UTC, datetime
from uuid import UUID

_LOG = logging.getLogger("uvicorn.error")
_EVENTS = {"grant_issued", "grant_activated", "grant_revoked"}


def emit(event, run_id):
    if os.getenv("DATACONTROL_RUN_TELEMETRY", "1") != "1":
        return
    if event not in _EVENTS:
        return
    try:
        run_id = str(UUID(run_id))
    except (ValueError, TypeError, AttributeError):
        return
    _LOG.info("%s", json.dumps({"schemaVersion": 1, "component": "portal",
                              "event": event, "runId": run_id,
                              "timestamp": datetime.now(UTC).isoformat()}, separators=(",", ":")))
