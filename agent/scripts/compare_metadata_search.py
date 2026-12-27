"""Read the two frozen artificial fixtures. Use only a new temporary FTS database.

Run offline from the repository checkout, not from the Agent tool registry.
No embedding client is constructed, even if a provider is configured elsewhere.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "benchmarks" / "v2"
MODES = ("literal", "lexical", "synonyms", "codes", "bm25")


def _latencies(ns: list[int]) -> dict:
    ordered = sorted(ns)
    return {f"p{p}Ms": round(ordered[math.ceil(len(ns) * p / 100) - 1] / 1e6, 4) for p in (50, 95, 99)}


def _summary(rows: list[dict]) -> dict:
    positives = [r for r in rows if r["expected"]]
    negatives = [r for r in rows if not r["expected"]]
    return {
        "positiveCases": len(positives),
        "negativeCases": len(negatives),
        "recallAt5": round(sum(len(set(r["top5"]) & set(r["expected"])) / len(r["expected"])
                                for r in positives) / len(positives), 4) if positives else None,
        "wrongFirstCandidate": sum(bool(r["top5"]) and r["top5"][0] not in r["expected"] for r in positives),
        "missed": sum(not r["top5"] for r in positives),
        "negativeWithHits": sum(bool(r["top5"]) for r in negatives),
        "searchMs": _latencies([t for r in rows for t in r["timings"]]),
    }


def _run(directory: Path, base: dict, extra: dict, repeats: int) -> dict:
    from backend.app.search.engine import SearchEngine
    from backend.app.search.smart import SmartSearch, snapshot, tokens

    engine = SearchEngine(directory / "fixture.db")
    engine.rebuild(base["assets"])
    smart = SmartSearch(engine, use_configured_provider=False)
    docs, _ = snapshot(engine)
    # The candidate-only comparator uses the same token set as the shipped
    # lexical ranker. SQLite FTS5 supplies the BM25 scoring function offline.
    with closing(sqlite3.connect(":memory:")) as cx:
        cx.execute("CREATE VIRTUAL TABLE comparison USING fts5(asset_id UNINDEXED, kind UNINDEXED, title, body)")
        cx.executemany("INSERT INTO comparison VALUES (?, ?, ?, ?)", [
            (doc["asset_id"], doc["asset_type"],
             " ".join(sorted(tokens(doc["title"] + " " + doc["technical_name"]))),
             " ".join(sorted(tokens(doc["body"] + " " + doc["fields"])))) for doc in docs])
        exact = {(d["asset_type"], word.casefold()) for d in docs
                 for word in (d["title"], d["technical_name"]) if word}
        visible_codes = {d["technical_name"] for d in docs if d["asset_type"] == "CODE_TABLE"}

        def search(mode: str, case: dict) -> list[str]:
            term, kind = case["question"], case["asset_type"]
            if (kind, term.casefold()) not in exact:
                if mode in ("synonyms", "codes", "bm25"):
                    term = extra["synonyms"].get(term, term)
                if mode in ("codes", "bm25"):
                    code = extra["codes"].get(term)
                    if code in visible_codes:
                        term = code
            if mode == "literal":
                rows = engine.search(term, limit=None)
            else:
                rows, state = smart.search(term)
                if state != "not_configured":
                    raise RuntimeError("Embedding access is disabled in this benchmark")
            candidates = [r["asset_id"] for r in rows if not kind or kind == r["asset_type"]]
            if mode == "bm25" and (kind, term.casefold()) not in exact:
                # Preserve the same candidate pool and exact-name priority.
                expr = " OR ".join('"' + token.replace('"', '""') + '"' for token in sorted(tokens(term)))
                if expr:
                    rank = {key: i for i, (key,) in enumerate(cx.execute(
                        "SELECT asset_id FROM comparison WHERE comparison MATCH ? AND (?='' OR kind=?) "
                        "ORDER BY bm25(comparison,0,0,3,1),asset_id", (expr, kind or "", kind or "")))}
                    candidates.sort(key=lambda key: rank.get(key, len(rank)))
            return candidates[:5]

        reports = {}
        for name, cases in (("frozen20", base["cases"]), ("supplement8", extra["cases"])):
            reports[name] = {}
            for mode in MODES:
                entries = []
                for case in cases:
                    expected = search(mode, case)  # One warm-up per method and question.
                    durations = []
                    for _ in range(repeats):
                        start = perf_counter_ns()
                        current = search(mode, case)
                        durations.append(perf_counter_ns() - start)
                        if current != expected:
                            raise RuntimeError("Unstable candidate ranking")
                    entries.append({"id": case["id"], "kind": case["kind"], "expected": case["expected"],
                                    "top5": current, "timings": durations})
                reports[name][mode] = {
                    **_summary(entries),
                    "byKind": {k: _summary([r for r in entries if r["kind"] == k])
                               for k in sorted({r["kind"] for r in entries})},
                    "cases": [{k: v for k, v in r.items() if k != "timings"} for r in entries],
                }

        # Changed-visibility probes rebuild a temporary index from the already
        # reduced corpus. Neither a deleted asset nor its code may reappear.
        engine.rebuild([d for d in base["assets"] if d["asset_id"] != "K02"])
        reduced, _ = snapshot(engine)
        visible_codes = {d["technical_name"] for d in reduced if d["asset_type"] == "CODE_TABLE"}
        removed, _ = smart.search("CD_CURRENCY")
        if ("CD_CURRENCY" in visible_codes or any(d["asset_id"] == "K02" for d in removed)
                or search("codes", {"question": "CNY", "asset_type": "CODE_TABLE"})):
            raise RuntimeError("Rebuild retained a withdrawn dictionary")
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--repeats", type=int, default=5, choices=range(1, 21))
    args = parser.parse_args()
    raw, supplemental = [(BENCH / name).read_bytes() for name in
                         ("metadata_retrieval.json", "assistant_retrieval_extension.json")]
    sys.path.insert(0, str(ROOT))
    with tempfile.TemporaryDirectory(prefix="synthetic-catalog-") as folder:
        os.environ.update(DATACONTROL_STATE_DIR=folder, DATACONTROL_ENV="test",
                          DATACONTROL_DATABASE_URL="sqlite:///:memory:")
        reports = _run(Path(folder), json.loads(raw), json.loads(supplemental), args.repeats)
    report = {
        "syntheticOnly": True, "blindTest": False, "vector": {"measured": False, "reason": "model_disabled"},
        "productionExecution": False, "modelInvoked": False, "inputSha256": sha256(raw).hexdigest(),
        "supplementSha256": sha256(supplemental).hexdigest(), "repeats": args.repeats,
        "scope": "Cumulative ablation. BM25 reranks lexical candidates after dictionary expansion. No automatic binding.",
        "removedDictionaryAbsentAfterRebuild": True, "cases": reports,
    }
    if args.output:
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for cohort, methods in reports.items():
        for mode, summary in methods.items():
            print(cohort, mode, {k: v for k, v in summary.items() if k not in ("byKind", "cases")})


if __name__ == "__main__":
    main()
