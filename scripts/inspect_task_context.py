"""Inspect actual deterministic context without a chat-model call."""
from __future__ import annotations

import argparse
import json

from agent3.contracts.authz import AuthzContext
from agent3.services.factory import build_datacontrol_core, build_demo_core


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portal", action="store_true", help="Use the running local Portal")
    parser.add_argument("--question", default="本期按地区统计贷款余额")
    parser.add_argument("--task-type", choices=["discovery", "metric_query", "sql_analysis"],
                        default="metric_query")
    parser.add_argument("--metric-id", action="append", default=None)
    parser.add_argument("--metric-phrase", action="append", default=None)
    parser.add_argument("--table", action="append", default=None)
    parser.add_argument("--dimension", action="append", default=None)
    parser.add_argument("--period", action="append", default=None)
    parser.add_argument("--comparison", choices=["none", "yoy", "mom"], default="none")
    parser.add_argument("--output", help="Optional UTF-8 JSON output file")
    args = parser.parse_args()
    core = build_datacontrol_core() if args.portal else build_demo_core()
    metric_ids = args.metric_id or []
    phrases = args.metric_phrase or []
    if args.task_type == "metric_query" and not metric_ids and not phrases:
        phrases = ["贷款余额"]
    result = core.build_task_context(AuthzContext.system(purpose="context-inspection"),
        args.question, task_type=args.task_type, metric_ids=tuple(metric_ids),
        metric_phrases=tuple(phrases), table_names=tuple(args.table or []),
        dimensions=tuple(args.dimension or []), time_values=tuple(args.period or []),
        comparison=args.comparison)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if args.output:
        from pathlib import Path
        Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
