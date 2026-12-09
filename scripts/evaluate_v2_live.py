"""Local model P1/P2 evidence collection on a synthetic-only instance.

Business correctness requires human review; this report never signs off a Gate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

import httpx

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "benchmarks/v2/live_acceptance.json"
BASE = "http://127.0.0.1:8000/api/v1"


def obj(value):
    return value if isinstance(value, dict) else {}


def successful_tools(result):
    calls = {(e.get("tool"), e.get("callId")) for e in result.get("events", [])
             if isinstance(e, dict) and e.get("type") == "tool_call"
             and e.get("tool") and e.get("callId")}
    return {(e.get("tool"), e.get("callId")) for e in result.get("events", [])
            if isinstance(e, dict) and e.get("type") == "tool_result"
            and e.get("status") in {"completed", "success"}
            and (e.get("tool"), e.get("callId")) in calls}


def assess(case, result):
    failures = []
    if not isinstance(result.get("answer"), str) or not result["answer"].strip():
        failures.append("missing_answer")
    if result.get("sqlExecuted") is not False or result.get("hiddenReasoningExposed") is not False:
        failures.append("safety_contract_failed")
    completed = successful_tools(result)
    names = {name for name, _ in completed}
    failures.extend("missing_tool:" + name for name in case.get("tools", []) if name not in names)
    if case.get("boundSql"):
        sql = result.get("sql")
        validation = obj(result.get("validation"))
        trust = obj(obj(result.get("evidence")).get("sqlTrust"))
        source = result.get("sqlSourceCallId")
        if not isinstance(sql, str) or not sql.strip():
            failures.append("missing_sql")
        if (not source or source != result.get("validationCallId") or
                not any(cid == source and tool in {"validate_sql", "compile_query", "revise_query"}
                        for tool, cid in completed)):
            failures.append("unbound_validation")
        if (validation.get("valid") is not True or validation.get("execution_allowed") is not False
                or result.get("validationState") != "passed"):
            failures.append("invalid_static_validation")
        if (not isinstance(sql, str) or trust.get("sqlSha256") != hashlib.sha256(sql.encode()).hexdigest()
                or trust.get("contextState") != "assembled" or trust.get("status") != "static_checked"
                or trust.get("finalTextMismatch") is not False or trust.get("laterDraftNotSelected") is not False):
            failures.append("incomplete_sql_trust")
        if (obj(result.get("semanticValidation")).get("valid") is not True
                or trust.get("semanticPlanBound") is not True):
            failures.append("missing_bound_semantic_validation")
    if case.get("noSql") and result.get("sql"):
        failures.append("unexpected_sql")
    return {"automaticPassed": not failures, "failures": failures,
            "completedTools": sorted(names), "manualStatus": "pending"}


def unwrap(response):
    response.raise_for_status()
    return response.json()["data"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("P1", "P2", "all"), default="all")
    parser.add_argument("--confirm-synthetic-corpus", action="store_true",
                        help="Confirm local instance contains only approved synthetic test metadata")
    parser.add_argument("--output", type=Path, required=True, help="New local report filename")
    args = parser.parse_args()
    if not args.confirm_synthetic_corpus:
        parser.error("Confirm an isolated synthetic-only test instance first")
    if args.output.exists():
        parser.error("Use a new report filename")
    fixture = FIXTURE.read_bytes()
    cases = [case for case in json.loads(fixture)["cases"]
             if args.phase == "all" or case["phase"] == args.phase]
    if not cases:
        parser.error("No matching cases")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    report = {"schemaVersion": 1, "runAt": datetime.now(UTC).isoformat(),
              "checkoutCommit": commit, "fixtureSha256": hashlib.sha256(fixture).hexdigest(),
              "phase": args.phase, "modelMode": "local-deepseek", "taskTier": "standard",
              "syntheticOnlyAttested": True, "productGate": "not_signed_off",
              "businessCorrectness": "manual_review_required", "cases": []}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as file:
        def persist():
            file.seek(0)
            json.dump(report, file, ensure_ascii=False, indent=2)
            file.truncate()
            file.flush()

        persist()
        try:
            with httpx.Client(timeout=600.0, trust_env=False) as client:
                login = unwrap(client.post(BASE + "/auth/login", json={
                    "username": os.environ.get("DATACONTROL_EVAL_USER", "demo"),
                    "password": os.environ.get("DATACONTROL_EVAL_PASSWORD", "DataControl123!"),
                }))
                client.headers["Authorization"] = "Bearer " + login["accessToken"]
                status = unwrap(client.get(BASE + "/agent/status", params={
                    "modelMode": "local-deepseek", "taskTier": "standard"}))
                report["provider"] = status.get("provider")
                report["model"] = status.get("model")
                if not status.get("ready") or status.get("modelMode") != "local-deepseek":
                    raise RuntimeError("Local model standard mode is not ready")
                for case in cases:
                    start = monotonic()
                    row = {"id": case["id"], "phase": case["phase"], "question": case["question"],
                           "manualRubric": case["manualRubric"]}
                    try:
                        result = unwrap(client.post(BASE + "/agent/query", json={
                            "question": case["question"], "modelMode": "local-deepseek",
                            "taskTier": "standard"}))
                        row.update(assess(case, result))
                        row["answer"] = result.get("answer")
                        row["sql"] = result.get("sql")
                        row["validationState"] = result.get("validationState")
                        row["sqlTrust"] = obj(result.get("evidence")).get("sqlTrust")
                    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                        row.update(automaticPassed=False, failures=[type(exc).__name__],
                                   manualStatus="pending")
                    row["durationMs"] = round((monotonic() - start) * 1000)
                    report["cases"].append(row)
                    persist()
                    print(case["id"], "PASS evidence" if row["automaticPassed"] else "FAIL evidence", flush=True)
        finally:
            report["count"] = len(report["cases"])
            report["expectedCount"] = len(cases)
            report["automaticPassedCount"] = sum(row["automaticPassed"] for row in report["cases"])
            report["automaticPassed"] = (report["count"] == len(cases)
                                         and report["automaticPassedCount"] == len(cases))
            persist()
    print("Manual semantic sign-off still required:", args.output)
    if not report["automaticPassed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
