"""Run the fixed 30 + 20 probes. Optional DuckDB is offline and synthetic only."""
import argparse
import json
from pathlib import Path

from agent3.evaluation.metadata_tasks import evaluate_metadata_tasks

AGENT = Path(__file__).resolve().parents[1]
BENCH = AGENT.parent / "benchmarks" / "v2"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-synthetic", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate_metadata_tasks(load(BENCH / "agent_task_specs.json")["cases"],
        load(AGENT / "evaluation" / "metadata_tasks.json"), load(BENCH / "metadata_retrieval.json")["assets"],
        load(BENCH / "complex_sql_regression.json"), with_synthetic=args.with_synthetic)
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({**report, "cases":[r for r in report["cases"] if r["status"]=="failed"]},
                     ensure_ascii=False, indent=2))
    if any(r["status"] == "failed" for r in report["cases"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
