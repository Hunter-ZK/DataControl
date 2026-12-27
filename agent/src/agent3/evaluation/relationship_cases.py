"""Offline-only fixed assertion pairs; never an Agent or Portal action."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from agent3.evaluation.sql_test_cases import SQLTestCase, evaluate_case


def evaluate_relationship_cases(path: Path) -> dict:
    raw = path.read_bytes()
    fixture = json.loads(raw)
    if fixture["schemaVersion"] != 1 or not fixture["pairs"]:
        raise ValueError("Expected a non-empty version 1 counterexample set")
    records = []
    seen = set()
    for pair in fixture["pairs"]:
        if not pair["id"] or pair["id"] in seen:
            raise ValueError("Each pair must have a unique ID")
        seen.add(pair["id"])
        case = {key: pair[key] for key in ("id", "dialect", "invariant")}
        if pair["dialect"] not in {"hive", "maxcompute", "duckdb"}:
            records.append({**case, "status": "unsupported_dialect"})
            continue
        if pair["reference"]["expected"] == pair["variant"]["expected"]:
            raise ValueError("A counterexample needs distinct independently declared expectations")
        unsupported = False
        for side in ("reference", "variant"):
            expected = pair[side]
            test = SQLTestCase(
                sql=expected["sql"], dialect=pair["dialect"], tables=fixture["tables"],
                expected_columns=pair["columns"], expected_rows=expected["expected"], ordered=True,
            )
            result = evaluate_case(test)
            case[side] = {k: result.get(k) for k in (
                "status", "assertion", "syntheticExecuted", "rows", "columns", "comparison")}
            case[side]["expected"] = test.expected_rows
            if result.get("status") == "rejected" and result.get("error") == "Dialect translation is not supported":
                unsupported = True
                case[side]["reason"] = "unsupported_dialect"
            if result.get("productionExecution") is not False or result.get("syntheticOnly") is not True:
                raise RuntimeError("Synthetic-only execution is mandatory")
        complete = all(case[s]["syntheticExecuted"] is True and case[s]["status"] == "completed"
                       and case[s]["assertion"] == "passed" for s in ("reference", "variant"))
        case["status"] = "passed" if complete and case["reference"]["rows"] != case["variant"]["rows"] else "failed"
        if unsupported:
            case["status"] = "unsupported_dialect"
        records.append(case)
    return {
        "syntheticOnly": True, "productionExecution": False, "modelInvoked": False,
        "inputSha256": hashlib.sha256(raw).hexdigest(),
        "passed": sum(row["status"] == "passed" for row in records),
        "failed": sum(row["status"] == "failed" for row in records),
        "unsupportedDialect": sum(row["status"] == "unsupported_dialect" for row in records),
        "cases": records,
    }
