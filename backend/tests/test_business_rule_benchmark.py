from scripts.evaluate_business_rules import evaluate


def test_synthetic_rule_retrieval_benchmark():
    report = evaluate()
    assert report["syntheticOnly"] and not report["modelInvoked"]
    assert len(report["cases"]) == 16
    assert all(row["passed"] for row in report["cases"]), [
        row for row in report["cases"] if not row["passed"]
    ]
    assert report["summary"]["all"]["recall"] == 1
    assert report["summary"]["all"]["forbiddenVersionCount"] == 0
