import json
from uuid import uuid4

from scripts.summarize_worker_events import summarize


def test_summary_distinguishes_reused_attempt_numbers_by_fence():
    task, run = str(uuid4()), str(uuid4())
    base = {"schemaVersion": 1, "component": "business_worker", "taskId": task,
            "attempt": 1, "planRevision": 1}
    def event(name, fence, **extra):
        return json.dumps({**base, "event": name, "fenceVersion": fence, **extra})
    result = summarize([
        event("attempt_started", 2),
        event("attempt_finished", 2, elapsedMs=20, outcome="waiting_for_capacity"),
        event("attempt_started", 4),
        event("stage_started", 4, stage="general", runId=run),
        event("stage_finished", 4, stage="general", runId=run, elapsedMs=50,
              outcome="result_received"),
        event("attempt_finished", 4, elapsedMs=60, outcome="draft_saved"),
        event("attempt_started", 6),
        "ordinary process output",
    ])
    assert result["attemptsMatched"] == 2
    assert result["attemptsIncomplete"] == 1
    assert result["attemptLatencyMs"] == {"count": 2, "p50": 20, "p95": 60}
    assert result["stageLatencyMs"]["general"]["p95"] == 50
    assert result["attemptOutcomes"] == {"draft_saved": 1, "waiting_for_capacity": 1}
    assert result["ignoredLines"] == 1 and result["capacityVerified"] is False
    assert task not in json.dumps(result) and run not in json.dumps(result)
