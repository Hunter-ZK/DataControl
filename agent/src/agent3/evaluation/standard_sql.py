"""Deterministic SQL check ablation. No language model or database execution."""
from __future__ import annotations

from agent3.contracts.authz import AuthzContext
from agent3.semantic.compiler import SemanticCompileError
from agent3.semantic.models import QueryIR
from agent3.services.factory import build_demo_core


def evaluate_standard_sql(fixture: dict) -> dict:
    authz = AuthzContext.system()
    core = build_demo_core()
    metric_id = fixture["metricId"]
    rows = []
    for case in fixture["cases"]:
        plain = core.validate_sql(authz, case["sql"])
        governed = core.validate_sql(authz, case["sql"], metric_id=metric_id)
        codes = [x["code"] for x in governed["issues"]]
        expected = case["expected"]
        rows.append({
            "id": case["id"], "split": case["split"], "expectedAccept": expected,
            "unchecked": True, "metadataChecked": plain["valid"],
            "metricChecked": governed["valid"], "metricIssueCodes": codes,
            "passed": governed["valid"] == expected
                      and (not case.get("expectedIssue") or case["expectedIssue"] in codes)
                      and plain["execution_allowed"] is False and governed["execution_allowed"] is False,
        })
    summary = {}
    for key in ("unchecked", "metadataChecked", "metricChecked"):
        summary[key] = {
            "correctDecisions": sum(row[key] == row["expectedAccept"] for row in rows),
            "falseAccepts": sum(row[key] and not row["expectedAccept"] for row in rows),
            "falseRejects": sum(not row[key] and row["expectedAccept"] for row in rows),
            "count": len(rows),
        }

    compiled = []
    for spec in fixture["compileCases"]:
        ir = QueryIR(metric_id=spec["metricId"], dimensions=tuple(spec["dimensions"]),
                     time_values=tuple(spec["timeValues"]))
        context = core.build_task_context(authz, "合成指标评估", task_type="metric_query",
            metric_ids=(ir.metric_id,), dimensions=ir.dimensions, time_values=ir.time_values)
        try:
            result = core.compile_query(authz, ir)
            accepted = result["validation"]["valid"] and result["semanticValidation"]["valid"]
            sql = result["sql"]
            if "LATEST" in ir.time_values:
                accepted = accepted and "${dt}" in sql and "MAX_PT" not in sql.upper()
            accepted = accepted and result["validation"]["execution_allowed"] is False
        except SemanticCompileError:
            accepted = False
            sql = None
        compiled.append({"id": spec["id"], "expectedAccept": spec["expected"],
                         "accepted": bool(accepted), "contextStatus": context["status"],
                         "sql": sql, "passed": bool(accepted) == spec["expected"]
                         and (context["status"] == "assembled") == spec["expected"]})
    return {"syntheticOnly": True, "modelInvoked": False, "sqlExecuted": False,
            "ablationType": "deterministic_validation_only", "summary": summary,
            "cases": rows, "compileCases": compiled,
            "passed": all(row["passed"] for row in rows + compiled)}
