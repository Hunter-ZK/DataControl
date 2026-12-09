import hashlib

from scripts.evaluate_v2_live import assess, successful_tools


def test_failed_or_unpaired_tool_is_not_evidence():
    events = [
        {"type": "tool_call", "tool": "review_sql", "callId": "a"},
        {"type": "tool_result", "tool": "review_sql", "callId": "a", "status": "error"},
        {"type": "tool_result", "tool": "review_sql", "callId": "b", "status": "completed"},
    ]
    assert successful_tools({"events": events}) == set()
    row = assess({"tools": ["review_sql"]}, {"answer": "ok", "events": events,
                 "sqlExecuted": False, "hiddenReasoningExposed": False})
    assert not row["automaticPassed"] and row["manualStatus"] == "pending"


def test_live_suite_requires_bound_sql_and_fingerprint():
    sql = "SELECT 1"
    result = {"answer": "draft", "sql": sql, "sqlExecuted": False,
              "hiddenReasoningExposed": False, "validationState": "passed",
              "sqlSourceCallId": "a", "validationCallId": "a",
              "validation": {"valid": True, "execution_allowed": False},
              "semanticValidation": {"valid": True},
              "events": [{"type": "tool_call", "tool": "validate_sql", "callId": "a"},
                         {"type": "tool_result", "tool": "validate_sql", "callId": "a",
                          "status": "completed"}],
              "evidence": {"sqlTrust": {
                  "sqlSha256": hashlib.sha256(sql.encode()).hexdigest(),
                  "contextState": "assembled", "status": "static_checked",
                  "semanticPlanBound": True, "finalTextMismatch": False,
                  "laterDraftNotSelected": False}}}
    row = assess({"boundSql": True}, result)
    assert row["automaticPassed"] and row["manualStatus"] == "pending"
    result["sql"] = "SELECT 2"
    assert "incomplete_sql_trust" in assess({"boundSql": True}, result)["failures"]
    result["validationCallId"] = "b"
    assert "unbound_validation" in assess({"boundSql": True}, result)["failures"]
