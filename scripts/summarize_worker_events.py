"""Summarize local allowlisted worker JSONL without emitting task IDs or content.

This is descriptive timing for observed events, not a capacity or SLA test.
"""
import argparse
import json
import math
from collections import Counter
from pathlib import Path
from uuid import UUID

STAGES = ("general", "scope", "design", "delivery")
OUTCOMES = {"error", "result_received", "cancelled", "capacity_unavailable",
            "draft_saved", "knowledge_changed", "waiting_for_capacity",
            "attempt_failed_or_superseded"}
EVENTS = {"attempt_started", "attempt_finished", "stage_started", "stage_finished",
          "checkpoint_saved", "checkpoint_reused"}
MAX_LINES = 100_000


def percentiles(values):
    ordered = sorted(values)
    def rank(p):
        return ordered[max(0, math.ceil(p * len(ordered)) - 1)] if ordered else None
    return {"count": len(ordered), "p50": rank(.5), "p95": rank(.95)}


def summarize(lines):
    starts, ends, stage_starts, stage_ends = set(), {}, set(), {}
    counters = Counter()
    for index, line in enumerate(lines):
        if index >= MAX_LINES:
            raise ValueError("Event log exceeds observation limit")
        try:
            if len(line) > 16_384:
                raise ValueError("oversized line")
            item = json.loads(line)
            if not isinstance(item, dict) or item.get("schemaVersion") != 1 or item.get("component") != "business_worker":
                raise ValueError("unexpected schema")
            event = item.get("event")
            if event not in EVENTS:
                raise ValueError("unexpected event")
            fence = item["fenceVersion"]
            if type(fence) is not int or fence < 1:
                raise ValueError("invalid fence")
            key = (str(UUID(item["taskId"])), fence)
            stage = item.get("stage")
            if event.startswith("stage_") or event.startswith("checkpoint_"):
                if stage not in STAGES:
                    raise ValueError("unexpected stage")
            if event.startswith("stage_"):
                key = (*key, stage, str(UUID(item["runId"])))
            if event.endswith("_finished"):
                duration, outcome = item["elapsedMs"], item["outcome"]
                if type(duration) is not int or not 0 <= duration <= 3_600_000_000 or outcome not in OUTCOMES:
                    raise ValueError("invalid timing")
            if event in {"attempt_started", "stage_started"}:
                target = starts if event == "attempt_started" else stage_starts
                if key in target:
                    counters["duplicateEvents"] += 1
                target.add(key)
            elif event in {"attempt_finished", "stage_finished"}:
                target = ends if event == "attempt_finished" else stage_ends
                if key in target:
                    counters["duplicateEvents"] += 1
                else:
                    target[key] = (duration, outcome)
            else:
                counters[event] += 1
        except (ValueError, KeyError, TypeError, AttributeError):
            counters["ignoredLines"] += 1
    complete = starts & ends.keys()
    stages_complete = stage_starts & stage_ends.keys()
    return {
        "schemaVersion": 1, "scope": "local_worker_observations",
        "attemptsStarted": len(starts), "attemptsMatched": len(complete),
        "attemptsIncomplete": len(starts - ends.keys()),
        "orphanAttemptFinishes": len(ends.keys() - starts),
        "stageStarts": len(stage_starts), "stageFinishesMatched": len(stages_complete),
        "stagesIncomplete": len(stage_starts - stage_ends.keys()),
        "orphanStageFinishes": len(stage_ends.keys() - stage_starts),
        "attemptOutcomes": dict(sorted(Counter(ends[k][1] for k in complete).items())),
        "attemptLatencyMs": percentiles([ends[k][0] for k in complete]),
        "stageLatencyMs": {stage: percentiles([stage_ends[k][0] for k in stages_complete if k[2] == stage])
                           for stage in STAGES},
        "checkpointSavedEvents": counters["checkpoint_saved"],
        "checkpointReusedEvents": counters["checkpoint_reused"],
        "ignoredLines": counters["ignoredLines"], "duplicateEvents": counters["duplicateEvents"],
        "capacityVerified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    if args.file.stat().st_size > 32_000_000:
        parser.error("Use an event log of at most 32 MB")
    with args.file.open(encoding="utf-8-sig") as file:
        print(json.dumps(summarize(file), indent=2))


if __name__ == "__main__":
    main()
