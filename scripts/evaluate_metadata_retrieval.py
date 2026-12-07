"""Offline, reproducible metadata retrieval comparison using synthetic fixtures."""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.search.engine import SearchEngine
from backend.app.search.smart import SmartSearch, build_vector_index
from backend.app.search.vectors import configured_provider


def measure(rows, expected):
    ids = [row["asset_id"] for row in rows[:5]]
    gold = set(expected)
    if not gold:
        return {"top5": ids, "noCandidate": not ids}
    reciprocal = next((1 / rank for rank, asset_id in enumerate(ids, 1) if asset_id in gold), 0.0)
    matched = len(gold & set(ids))
    return {"top5": ids, "recall@5": matched / len(gold), "mrr@5": reciprocal,
            "precision_returned@5": matched / len(ids) if ids else 0.0}


def evaluate(*, vectors=False):
    fixture = json.loads((ROOT / "benchmarks/v2/metadata_retrieval.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="datacontrol-retrieval-") as directory:
        engine = SearchEngine(Path(directory) / "search.db")
        engine.rebuild(fixture["assets"])
        provider = configured_provider() if vectors else None
        if vectors and provider is None:
            raise SystemExit("--vectors requires an explicitly configured local embedding model")
        if provider:
            build_vector_index(engine, provider)
        smart = SmartSearch(engine, provider, use_configured_provider=False)
        records = []
        for case in fixture["cases"]:
            literal = engine.search(case["question"], limit=None)
            enhanced, state = smart.search(case["question"])
            kind = case["asset_type"]
            def scoped(rows):
                return [row for row in rows if not kind or row["asset_type"] == kind]
            records.append({
                "id": case["id"], "split": case["split"], "question": case["question"],
                "expected": case["expected"], "literal": measure(scoped(literal), case["expected"]),
                "smart": measure(scoped(enhanced), case["expected"]), "vectorStatus": state,
            })
        summary = {}
        for split in ("development", "validation", "all"):
            subset = [r for r in records if split == "all" or r["split"] == split]
            positive = [r for r in subset if r["expected"]]
            negative = [r for r in subset if not r["expected"]]
            summary[split] = {
                "positiveCases": len(positive), "negativeCases": len(negative),
                **{mode: {
                    metric: round(sum(r[mode][metric] for r in positive) / len(positive), 4)
                    for metric in ("recall@5", "mrr@5", "precision_returned@5")
                } | {"negativeNoCandidate": sum(r[mode]["noCandidate"] for r in negative)}
                    for mode in ("literal", "smart")},
            }
        return {"syntheticOnly": True, "vectorModelConfigured": bool(provider),
                "summary": summary, "cases": records}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--vectors", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(vectors=args.vectors)
    # ASCII JSON also works in legacy Windows console encodings.
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if args.output:
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
