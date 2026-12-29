"""Allowlisted, local worker events. No prompt, SQL, credentials or response text.

Correlation uses server-generated task/run UUIDs, not model-supplied trace data.
These events are not an OpenTelemetry exporter or an immutable audit log.
"""
import json
import logging
import os
from datetime import UTC, datetime
from time import monotonic
from uuid import UUID

LOGGER_NAME = "datacontrol.worker"
_LOG = logging.getLogger(LOGGER_NAME)
_EVENTS = {"attempt_started", "attempt_finished", "stage_started", "stage_finished",
           "checkpoint_saved", "checkpoint_reused"}
_STAGES = {"general", "scope", "design", "delivery"}
_OUTCOMES = {"error", "result_received", "cancelled", "capacity_unavailable",
             "draft_saved", "knowledge_changed", "waiting_for_capacity",
             "attempt_failed_or_superseded"}


def elapsed(start):
    return max(0, round((monotonic() - start) * 1000))


def emit(event, claim, *, stage=None, run_id=None, outcome=None, elapsed_ms=None):
    if os.getenv("DATACONTROL_RUN_TELEMETRY", "1") != "1":
        return
    if event not in _EVENTS or (stage is not None and stage not in _STAGES):
        return
    if outcome is not None and outcome not in _OUTCOMES:
        return
    try:
        record = {"schemaVersion": 1, "component": "business_worker", "event": event,
                  "timestamp": datetime.now(UTC).isoformat(),
                  "taskId": str(UUID(claim["taskId"])),
                  "attempt": int(claim["attempt"]),
                  "fenceVersion": int(claim["fence"]),
                  "planRevision": int(claim["planRevision"])}
        if run_id is not None:
            record["runId"] = str(UUID(run_id))
        if elapsed_ms is not None:
            record["elapsedMs"] = max(0, int(elapsed_ms))
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        return
    if stage is not None:
        record["stage"] = stage
    if outcome is not None:
        record["outcome"] = outcome
    _LOG.info("%s", json.dumps(record, separators=(",", ":")))
