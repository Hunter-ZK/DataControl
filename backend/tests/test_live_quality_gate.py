import sys
from types import SimpleNamespace

import pytest

from scripts import agent_quality_gate as gate
from scripts.p3_agent_question_suite import evaluate


def test_question_suite_requires_bound_successful_validation():
    result = {"answer": "ok", "sql": "SELECT 1", "sqlExecuted": False,
              "hiddenReasoningExposed": False,
              "events": [{"type": "tool_call", "tool": name}
                         for name in ("resolve_metric", "compile_query", "validate_sql")]}
    assert "missing or invalid SQL validation" in evaluate({"kind": "query"}, result)
    result.update(validation={"valid": True, "execution_allowed": False},
                  validationState="passed", sqlSourceCallId="a", validationCallId="b")
    assert "SQL and validation are not bound to one call" in evaluate({"kind": "query"}, result)
    result["validationCallId"] = "a"
    result["events"].append({"type": "tool_result", "tool": "validate_sql",
                             "callId": "a", "status": "completed"})
    assert evaluate({"kind": "query"}, result) == []


def test_failed_startup_cannot_reuse_old_report_or_baseline(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "REPORT_DIR", tmp_path)
    baseline = tmp_path / "baseline.json"
    baseline.write_text("old baseline", encoding="utf-8")
    monkeypatch.setattr(gate, "BASELINE", baseline)
    (tmp_path / "p3-question-suite-report.json").write_text('{"passRate":1}', encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["agent_quality_gate.py", "--mode", "real", "--set-baseline"])
    monkeypatch.setattr(gate.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1))
    with pytest.raises(SystemExit, match="No fresh real-model"):
        gate.main()
    assert baseline.read_text(encoding="utf-8") == "old baseline"
