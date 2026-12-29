"""Correlate a single run from local log files. Never echo unrecognized fields."""
import argparse
from datetime import datetime, UTC
import json
from pathlib import Path
from uuid import UUID

EVENTS = {
    "portal": {"grant_issued", "grant_activated", "grant_revoked"},
    "business_worker": {"stage_started", "stage_finished", "checkpoint_saved"},
    "gateway": {"execution_started", "execution_finished"},
    "mcp": {"request_started", "request_finished"},
}
OUTCOMES = {"completed", "error", "cancelled", "capacity_unavailable", "result_received"}


def timeline(lines, run_id):
    key = str(UUID(run_id))
    events = []
    for line in lines:
        try:
            # Uvicorn prefixes JSON records with a log level.
            row = json.loads(line[line.index("{"):])
            if row.get("runId") != key or row.get("schemaVersion") != 1:
                continue
            name, kind = row["component"], row["event"]
            if kind not in EVENTS.get(name, ()):
                continue
            stamp = datetime.fromisoformat(row["timestamp"])
            if stamp.tzinfo is None:
                continue
            item = dict(at=stamp.astimezone(UTC).isoformat(timespec="microseconds"), component=name, event=kind)
            if type(row.get("elapsedMs")) is int and row["elapsedMs"] >= 0:
                item["elapsedMs"] = row["elapsedMs"]
            if row.get("outcome") in OUTCOMES:
                item["outcome"] = row["outcome"]
        except (KeyError, ValueError, OverflowError, AttributeError, TypeError):
            continue
        events.append(item)
    events.sort(key=lambda row: row["at"])
    return {"runId": key, "observed": sorted({row["component"] for row in events}), "events": events}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", type=UUID)
    parser.add_argument("logs", type=Path, nargs="+")
    args = parser.parse_args()

    def read():
        for path in args.logs:
            with path.open(encoding="utf-8", errors="replace") as source:
                yield from source

    print(json.dumps(timeline(read(), str(args.run_id)), indent=2))


if __name__ == "__main__":
    main()
