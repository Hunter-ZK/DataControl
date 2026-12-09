"""Deterministic regression for complex SQL. No model and no production database."""
from __future__ import annotations

from agent3.contracts.authz import AuthzContext
from agent3.evaluation.synthetic_sandbox import run_synthetic_query
from agent3.services.factory import build_demo_core


def evaluate_complex_sql(fixture: dict) -> dict:
    core = build_demo_core()
    authz = AuthzContext.system()
    static = []
    for case in fixture["staticCases"]:
        baseline = core.validate_sql(authz, case["sql"], metric_id=case.get("metricId"))
        review = core.review_sql(authz, case["sql"], metric_id=case.get("metricId"),
                                 expected_grain=tuple(case["expectedGrain"]) if "expectedGrain" in case else None)
        findings = {x["code"] for x in review["diagnostic"]["findings"]}
        codes = findings | {x["code"] for x in (review["validation"] or {}).get("issues", [])}
        expected_review = case["expectedReview"]
        baseline_review = not baseline["valid"]
        enriched_review = review["grade"] != "static_checked"
        static.append({"id": case["id"], "baselineReview": baseline_review, "enrichedReview": enriched_review,
                       "expectedReview": expected_review, "grade": review["grade"], "codes": sorted(codes),
                       "passed": enriched_review == expected_review
                                 and set(case.get("expectedCodes", [])).issubset(codes)
                                 and review["executionAllowed"] is False})
    summary = {}
    for key in ("baselineReview", "enrichedReview"):
        summary[key] = {"correctDecisions": sum(x[key] == x["expectedReview"] for x in static),
                        "missedReviews": sum(not x[key] and x["expectedReview"] for x in static),
                        "unnecessaryReviews": sum(x[key] and not x["expectedReview"] for x in static),
                        "count": len(static)}

    synthetic = []
    for case in fixture["syntheticPairs"]:
        reference = run_synthetic_query(case["reference"], dialect=case.get("dialect", "maxcompute"))
        variant = run_synthetic_query(case["variant"], dialect=case.get("dialect", "maxcompute"))
        # Expected scalar counts are independently authored. Do not treat a mismatch
        # caused by parser/worker failure as a successful counterexample.
        passed = (reference["status"] == variant["status"] == "completed"
                  and reference.get("rows") == [[case["expectedReference"]]]
                  and variant.get("rows") == [[case["expectedVariant"]]]
                  and reference["rows"] != variant["rows"]
                  and not reference["productionExecution"] and not variant["productionExecution"])
        synthetic.append({"id": case["id"], "referenceStatus": reference["status"],
                          "variantStatus": variant["status"], "referenceRows": reference.get("rows"),
                          "variantRows": variant.get("rows"), "expectedReference": case["expectedReference"],
                          "expectedVariant": case["expectedVariant"], "passed": passed})
    return {"syntheticOnly": True, "modelInvoked": False, "productionExecution": False,
            "businessCorrectness": "not_verified", "summary": summary,
            "staticCases": static, "syntheticPairs": synthetic,
            "passed": all(x["passed"] for x in static + synthetic)}
