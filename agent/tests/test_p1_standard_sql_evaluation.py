import json
from pathlib import Path

from agent3.evaluation.standard_sql import evaluate_standard_sql


def test_standard_sql_deterministic_ablation():
    fixture = json.loads((Path(__file__).resolve().parents[2] /
                          "benchmarks/v2/standard_sql_ablation.json").read_text(encoding="utf-8"))
    report = evaluate_standard_sql(fixture)
    assert report["passed"], report
    assert report["summary"]["metricChecked"]["falseAccepts"] == 0
    assert report["summary"]["metricChecked"]["falseRejects"] == 0
    assert report["summary"]["metricChecked"]["correctDecisions"] > report["summary"]["metadataChecked"]["correctDecisions"]
    assert report["modelInvoked"] is False and report["sqlExecuted"] is False
