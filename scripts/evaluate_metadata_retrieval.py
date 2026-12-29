"""Offline, reproducible metadata retrieval comparison using synthetic fixtures."""
from __future__ import annotations

import argparse
import hashlib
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
    return {"top5": ids, "hit@1": int(bool(ids and ids[0] in gold)),
            "recall@5": matched / len(gold), "mrr@5": reciprocal,
            "precision_returned@5": matched / len(ids) if ids else 0.0}


def summarize(subset, modes=("literal", "smart")):
    positive = [r for r in subset if r["expected"]]
    negative = [r for r in subset if not r["expected"]]
    summary = {"positiveCases": len(positive), "negativeCases": len(negative)}
    for mode in modes:
        summary[mode] = {
            metric: round(sum(r[mode][metric] for r in positive) / len(positive), 4) if positive else None
            for metric in ("hit@1", "recall@5", "mrr@5", "precision_returned@5")
        }
        summary[mode]["negativeNoCandidate"] = sum(r[mode]["noCandidate"] for r in negative)
    return summary


def dictionary_experiment(smart, raw):
    """Explicit ablation only. Never insert supplied aliases or codes into application metadata."""
    extension = json.loads(raw)
    mapping = {**extension["synonyms"], **extension["codes"]}
    rows = []
    for item in extension["cases"]:
        text = item["question"]
        rewritten = mapping.get(text, text)
        result = {**item, "mappedQuestion": rewritten}
        for mode, query in (("smart", text), ("withSyntheticDictionary", rewritten)):
            matches, _ = smart.search(query)
            typed = [r for r in matches if r["asset_type"] == item["asset_type"]]
            result[mode] = measure(typed, item["expected"])
        rows.append(result)
    return {"cases": rows, "fixtureSha256": hashlib.sha256(raw).hexdigest(),
            "summary": summarize(rows, ("smart", "withSyntheticDictionary"))}


def evaluate(*, vectors=False, challenge=False):
    base = ROOT / "benchmarks/v2"
    raw = (base / "metadata_retrieval.json").read_bytes()
    fixture = json.loads(raw)
    if challenge:
        # Add distractors to the corpus, but never pool their scores with the baseline.
        extra = (base / "metadata_challenge.json").read_bytes()
        supplement = json.loads(extra)
        raw += b"\0" + extra
        fixture["assets"].extend(supplement["assets"])
        fixture["cases"] = supplement["cases"]
    types = {a["asset_id"]: a["asset_type"] for a in fixture["assets"]}
    if len(types) != len(fixture["assets"]):
        raise ValueError("Duplicate benchmark asset")
    for case in fixture["cases"]:
        if any(key not in types or case["asset_type"] not in (None, types[key]) for key in case["expected"]):
            raise ValueError("Benchmark target missing or inconsistent with asset type")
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
                "id": case["id"], "kind": case["kind"], "split": case["split"], "question": case["question"],
                "expected": case["expected"], "literal": measure(scoped(literal), case["expected"]),
                "smart": measure(scoped(enhanced), case["expected"]), "vectorStatus": state,
            })
        summary = {split: summarize([r for r in records if split == "all" or r["split"] == split])
                   for split in ("development", "validation", "all")}
        groups = {kind: summarize([r for r in records if r["kind"] == kind])
                  for kind in sorted({r["kind"] for r in records})}
        report = {"syntheticOnly": True, "vectorModelConfigured": bool(provider),
                  "suite": "challenge" if challenge else "baseline", "assetCount": len(types),
                  "fixtureSha256": hashlib.sha256(raw).hexdigest(),
                  "summary": summary, "byKind": groups, "cases": records}
        if challenge:
            report["dictionaryExperiment"] = dictionary_experiment(
                smart, (base / "assistant_retrieval_extension.json").read_bytes())
        return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--vectors", action="store_true")
    parser.add_argument("--challenge", action="store_true",
                        help="Score confusable metadata separately from the baseline")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(vectors=args.vectors, challenge=args.challenge)
    # ASCII JSON also works in legacy Windows console encodings.
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if args.output:
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
