"""Local transport observations correlated by verified run UUID.

Never accept arbitrary log fields, payload text or credentials.
"""
import json
import logging
import os
from datetime import UTC, datetime
from time import monotonic
from uuid import UUID

_LOG = logging.getLogger("uvicorn.error")
_EVENTS = {"gateway": {"execution_started", "execution_finished"},
           "mcp": {"request_started", "request_finished"}}
_OUTCOMES = {"completed", "cancelled", "error"}


def emit(component, event, run_id, *, elapsed_ms=None, outcome=None):
    if os.getenv("DATACONTROL_RUN_TELEMETRY", "1") != "1":
        return
    if event not in _EVENTS.get(component, set()) or (outcome is not None and outcome not in _OUTCOMES):
        return
    try:
        record = {"schemaVersion": 1, "component": component, "event": event,
                  "runId": str(UUID(run_id)), "timestamp": datetime.now(UTC).isoformat()}
        if elapsed_ms is not None:
            record["elapsedMs"] = max(0, int(elapsed_ms))
    except (ValueError, TypeError, AttributeError, OverflowError):
        return
    if outcome is not None:
        record["outcome"] = outcome
    _LOG.info("%s", json.dumps(record, separators=(",", ":")))


def elapsed(start):
    return max(0, round((monotonic() - start) * 1000))
