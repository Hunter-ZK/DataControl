import json
from pathlib import Path
import runpy

import pytest

from agent3.evaluation import relationship_cases

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT.parent / "benchmarks/v2/relationship_counterexamples.json"


def test_independent_relationship_expectations():
    report = relationship_cases.evaluate_relationship_cases(FIXTURE)
    assert report["passed"] == len(report["cases"]) == 7
    assert report["failed"] == report["unsupportedDialect"] == 0
    assert report["syntheticOnly"] and not report["productionExecution"] and not report["modelInvoked"]
    for case in report["cases"]:
        for side in ("reference", "variant"):
            assert case[side]["comparison"]["ordered"] and case[side]["comparison"]["columnsMatch"]
            assert case[side]["comparison"]["rowsMatch"]
        assert case["reference"]["rows"] != case["variant"]["rows"]


def test_unsupported_and_missing_proof_never_pass(tmp_path, monkeypatch):
    fixture = json.loads(FIXTURE.read_bytes())
    fixture["pairs"] = fixture["pairs"][:2]
    fixture["pairs"][0]["dialect"] = "unsupported"
    path = tmp_path / "probe.json"
    path.write_text(json.dumps(fixture))
    monkeypatch.setattr(relationship_cases, "evaluate_case", lambda c: {
        "syntheticOnly": True, "productionExecution": False, "status": "timeout", "assertion": "not_run"})
    report = relationship_cases.evaluate_relationship_cases(path)
    assert report["unsupportedDialect"] == report["failed"] == 1 and report["passed"] == 0
    monkeypatch.setattr(relationship_cases, "evaluate_case", lambda c: {
        "syntheticOnly": True, "productionExecution": False, "status": "rejected",
        "error": "Dialect translation is not supported", "assertion": "not_run"})
    report = relationship_cases.evaluate_relationship_cases(path)
    assert report["unsupportedDialect"] == 2 and report["passed"] == report["failed"] == 0
    fixture["pairs"][1]["variant"]["expected"] = fixture["pairs"][1]["reference"]["expected"]
    path.write_text(json.dumps(fixture))
    with pytest.raises(ValueError):
        relationship_cases.evaluate_relationship_cases(path)


def test_hypothetical_subset_never_invents_model_scores():
    runtime = runpy.run_path(str(ROOT / "scripts/evaluate_release_evidence.py"))
    report = runtime["trace"](1)
    assert all(r["passed"] == 1 and r["argumentBytes"] and r["totalResultBytes"] for r in report["traces"])
    assert report["directRouteCoverage"] == {"inFull": 1.0, "inSix": 0.75}
    assert all(report[k] is None for k in ("modelCompletion", "modelMisuse", "agentRounds", "modelTokens", "modelCost"))
    for event in ("authorization", "knowledge", "delete", "revoke", "unavailable"):
        assert runtime["projection"](1, event)[0]
    assert not runtime["capacity"](8, 2)["failed"]


def test_scoring_keeps_missed_positive_and_negative_cases_separate():
    script = runpy.run_path(str(ROOT / "scripts/compare_metadata_search.py"))
    report = script["_summary"]([
        {"expected": ["a"], "top5": [], "timings": [1_000_000]},
        {"expected": ["b"], "top5": ["x", "b"], "timings": [2_000_000]},
        {"expected": [], "top5": ["z"], "timings": [3_000_000]},
    ])
    assert report["recallAt5"] == .5
    assert report["missed"] == report["wrongFirstCandidate"] == report["negativeWithHits"] == 1
    assert report["searchMs"] == {"p50Ms": 2.0, "p95Ms": 3.0, "p99Ms": 3.0}
