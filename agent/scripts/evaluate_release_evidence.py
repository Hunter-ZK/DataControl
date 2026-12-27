"""Offline microbenchmarks with synthetic inputs only. Never registered as tools."""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, is_dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Timer
from time import perf_counter_ns

from agent3.contracts.authz import AuthzContext
from agent3.evaluation.relationship_cases import evaluate_relationship_cases
from agent3.metadata.models import ColumnMetadata, TableMetadata
from agent3.metadata.projection import (
    MetadataProjection, MetadataUnavailable, ProjectionProvider, RequestBinding,
)
from agent3.semantic.models import QueryIR
from agent3.services.factory import build_demo_core
from agent3.services.projected import ProjectedMetadata

ROOT = Path(__file__).resolve().parents[1]
TABLE = "dw.dwd_loan_snapshot"
SQL = "SELECT org_id FROM dw.dwd_loan_snapshot WHERE dt='2026-07-01'"
SIX = {"search_tables", "get_schema", "resolve_metric", "get_semantic_model", "compile_query", "review_sql"}


def latency(samples):
    ordered = sorted(samples)
    return {"n": len(samples), **{
        f"p{p}Ms": round(ordered[math.ceil(len(samples) * p / 100) - 1] / 1e6, 4)
        for p in (50, 95, 99)}}


def timed(callback, count):
    samples = []
    for _ in range(count):
        start = perf_counter_ns()
        callback()
        samples.append(perf_counter_ns() - start)
    return latency(samples)


def json_bytes(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                          default=lambda item: asdict(item) if is_dataclass(item) else str(item)).encode())


def trace(count):
    """A direct dispatch comparison. It cannot estimate agent behaviour."""
    tools = set(json.loads((ROOT / "tool-catalog.json").read_text())["tools"]) - {"submit_ddl"}
    core = build_demo_core()
    auth = AuthzContext("user:synthetic", purpose="evaluation")
    cases = [
        ("search_tables", "贷款快照", lambda r: r["tables"][0]["full_name"] == TABLE),
        ("get_schema", TABLE, lambda r: r["found"]),
        ("resolve_metric", "贷款余额", lambda r: r["metric"]["id"] == "loan_balance"),
        ("get_semantic_model", "loan_balance", lambda r: r["found"]),
        ("compile_query", QueryIR(metric_id="loan_balance", dimensions=("org_id",),
                                  time_values=("2026-08-31",)), lambda r: r["validation"]["valid"]),
        ("review_sql", SQL, lambda r: r["grade"] == "static_checked"),
        ("diagnose_sql", SQL, lambda r: r["executionPerformed"] is False),
        ("check_naming", "dt", lambda r: r["validFormat"]),
    ]
    rows = []
    for name, arg, passed in cases:
        fn = getattr(core, name)
        samples = []
        success = 0
        result_sizes = []
        for _ in range(count):
            t = perf_counter_ns()
            result = fn(auth, arg)
            samples.append(perf_counter_ns() - t)
            success += int(passed(result))
            result_sizes.append(json_bytes(result))
        rows.append({"tool": name, "inFull": name in tools, "inSix": name in SIX, "calls": count,
                     "passed": success, "argumentBytes": json_bytes(arg),
                     "totalResultBytes": sum(result_sizes), "duration": latency(samples)})
    return {"inputFormat": "UTF-8 compact JSON, application arguments only; no model prompt",
            "catalogWithoutSubmission": len(tools), "hypotheticalSubset": sorted(SIX), "traces": rows,
            "directRouteCoverage": {key: sum(r[key] for r in rows) / len(rows) for key in ("inFull", "inSix")},
            "modelCompletion": None, "modelMisuse": None, "agentRounds": None, "modelTokens": None,
            "modelCost": None, "parallelToolSettingChanged": False}


def projection(index, change=None):
    """Two independent projection reads bracket each response, including in flight changes."""
    binding = RequestBinding(f"user:{index}", "synthetic", f"d{index}", f"s{index}", f"r{index}",
                             "evaluation", "v1", "k1", datetime.now(timezone.utc) + timedelta(minutes=1),
                             frozenset({"schema"}))
    field_id = f"C{index}"
    table = TableMetadata("dw.example", asset_id="T", columns=(
        ColumnMetadata("synthetic_id", "string", asset_id=field_id),))
    reads = 0

    def read(b, operation):
        nonlocal reads
        reads += 1
        view = MetadataProjection(b, operation, approved=True, tables=(table,))
        if reads == 2:
            if change == "revoke":
                return replace(view, approved=False)
            if change == "delete":
                return replace(view, tables=())
            if change == "authorization":
                return replace(view, binding=replace(b, authorization_revision="v2"))
            if change == "knowledge":
                return replace(view, binding=replace(b, knowledge_revision="k2"))
            if change == "unavailable":
                raise TimeoutError()
        return view

    start = perf_counter_ns()
    try:
        result = ProjectedMetadata(ProjectionProvider(read)).fields(binding, "T")
        ok = not change and [f["asset_id"] for f in result["fields"]] == [field_id]
    except MetadataUnavailable:
        ok = bool(change)
    return ok and reads == 2, perf_counter_ns() - start


def capacity(count, workers):
    def task(index, submitted):
        start = perf_counter_ns()
        ok, duration = projection(index)
        return ok, start - submitted, duration, perf_counter_ns() - submitted

    begin = perf_counter_ns()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = [pool.submit(task, i, perf_counter_ns()) for i in range(count)]
        rows = [job.result() for job in pending]
    return {"workers": workers, "requests": count, "failed": sum(not r[0] for r in rows),
            "wallMs": round((perf_counter_ns() - begin) / 1e6, 4),
            "executorQueue": latency([r[1] for r in rows]), "projection": latency([r[2] for r in rows]),
            "submitToValidatedFields": latency([r[3] for r in rows])}


def lock_cost(count):
    # An artificial writer collision calibrates this host only. The demo
    # metadata provider is in-memory and does not use this SQLite database.
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory) / "synthetic.db")
        with closing(sqlite3.connect(path, check_same_thread=False)) as owner, closing(
                sqlite3.connect(path, timeout=2)) as waiter:
            def acquire():
                waiter.execute("BEGIN IMMEDIATE")
                waiter.rollback()

            def collision():
                owner.execute("BEGIN IMMEDIATE")
                timer = Timer(.004, owner.rollback)
                timer.start()
                try:
                    acquire()
                finally:
                    timer.join()
            return {"sqliteSyntheticWriterHoldMs": 4, "uncontended": timed(acquire, count),
                    "contendedIncludingSetup": timed(collision, count), "actualPortalLockWait": None}


def run(count):
    launch = ("import sys; sys.path.insert(0, sys.argv[1]); "
              "from agent3.services.factory import build_demo_core; build_demo_core()")
    child_env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TEMP", "TMPDIR") if k in os.environ}
    startup = timed(lambda: subprocess.run([sys.executable, "-IB", "-c", launch, str(ROOT / "src")],
                                           env=child_env, check=True, timeout=30), min(5, count))
    invalidations = {}
    for event in ("authorization", "knowledge", "delete", "revoke", "unavailable"):
        results = [projection(i, event) for i in range(count)]
        invalidations[event] = {"staleResultsRejected": sum(ok for ok, _ in results),
                                "duration": latency([t for _, t in results])}
    return {
        "scope": "Local synthetic metadata microbenchmarks only. No portal, harness or model inference.",
        "productionExecution": False, "modelInvoked": False, "python": platform.python_version(),
        "platform": platform.system(), "architecture": platform.machine(), "repeats": count,
        "percentiles": "nearest rank", "toolComparison": trace(count),
        "inProcessDemoRebuild": timed(build_demo_core, count),
        "freshPythonImportAndDemoBuild": startup, "orchestratorShare": None,
        "invalidations": invalidations, "lockCalibration": lock_cost(count),
        "independentSyntheticFields": [capacity(max(32, count), n) for n in (1, 2, 4, 8)],
        "streamFirstPacket": None, "firstUsefulEvent": None, "firstVisibleAnswer": None,
        "finalAgentArtifact": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--relationships", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 500 or args.relationships.resolve() == args.output.resolve():
        parser.error("Use 1–500 repetitions and distinct output paths")
    results = run(args.repeats)
    pairs = evaluate_relationship_cases(ROOT.parent / "benchmarks/v2/relationship_counterexamples.json")
    for path, record in ((args.output, results), (args.relationships, pairs)):
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if (pairs["failed"] or pairs["unsupportedDialect"]
            or any(r["failed"] for r in results["independentSyntheticFields"])
            or any(r["staleResultsRejected"] != args.repeats for r in results["invalidations"].values())
            or any(not r["inFull"] or r["passed"] != args.repeats for r in results["toolComparison"]["traces"])):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
