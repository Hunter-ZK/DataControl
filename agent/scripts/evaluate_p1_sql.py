from __future__ import annotations

import argparse
import json
from pathlib import Path

from agent3.evaluation.standard_sql import evaluate_standard_sql

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description="Evaluate deterministic P1 SQL validation and compilation")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    fixture = json.loads((ROOT / "benchmarks/v2/standard_sql_ablation.json").read_text(encoding="utf-8"))
    report = evaluate_standard_sql(fixture)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
