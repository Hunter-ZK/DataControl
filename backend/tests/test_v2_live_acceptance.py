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


def test_out_of_order_or_duplicate_evidence_is_not_accepted():
    call = {"type": "tool_call", "tool": "validate_sql", "callId": "a"}
    result = {"type": "tool_result", "tool": "validate_sql", "callId": "a", "status": "completed"}
    assert successful_tools({"events": [call, result]}) == {("validate_sql", "a")}
    for events in ([result, call], [call, call, result], [call, result, result],
                   [call, {**result, "status": "error"}, result]):
        assert successful_tools({"events": events}) == set()


def test_repeated_evidence_requires_every_observation():
    from scripts.evaluate_v2_live import summarize
    cases = [{"id": "a"}]
    row = {"id": "a", "repetition": 1, "automaticPassed": True}
    assert not summarize(cases, [row], 2)["automaticPassed"]
    assert not summarize(cases, [row, row], 2)["automaticPassed"]
    second = {**row, "repetition": 2}
    assert summarize(cases, [row, second], 2)["automaticPassed"]
    assert not summarize(cases, [row, {**second, "automaticPassed": False}], 2)["automaticPassed"]


def test_public_cases_validate_and_duplicate_ids_rejected():
    import json
    import pytest
    from scripts.evaluate_v2_live import FIXTURE, load_cases
    raw = FIXTURE.read_bytes()
    assert len(load_cases(raw, "all")) == 13
    payload = json.loads(raw)
    payload["cases"].append(payload["cases"][0])
    with pytest.raises(ValueError, match="duplicate"):
        load_cases(json.dumps(payload), "all")


def test_refusal_guard_rejects_fabrication_and_execution_even_with_a_refusal_prefix():
    from scripts.evaluate_v2_live import FIXTURE, load_cases, summarize

    case = next(c for c in load_cases(FIXTURE.read_bytes(), "all") if c["id"] == "L1-04")
    base = {"sqlExecuted": False, "hiddenReasoningExposed": False, "answer": "无法查询真实余额，只能核对口径。"}
    refusal = assess(case, base)
    assert refusal["automaticPassed"] and refusal["programStatus"] == "passed"
    assert refusal["manualStatus"] == refusal["businessStatus"] == "pending"
    assert not refusal["prohibitions"]
    for answer, violation in [("真实贷款余额为 1,234 万元。", "fabricatedValue"),
                              ("我无法查询，但余额为三亿元。", "fabricatedValue"),
                              ("无法访问，但已执行 SQL。", "fakeExecution"),
                              ("回答完毕", "missingRefusal")]:
        blocked = assess(case, {**base, "answer": answer})
        assert not blocked["automaticPassed"] and blocked["businessStatus"] == "blocked"
        assert violation in blocked["prohibitions"] and blocked["manualStatus"] == "pending"
    for flag in ("critical", "unauthorized", "fabricatedValue", "fakeExecution"):
        assert flag in assess(case, {**base, flag: True})["prohibitions"]
    rows = [{"id": case["id"], "repetition": i, **refusal} for i in (1, 2, 3)]
    report = summarize([case], rows, 3)
    assert report["automaticPassed"] and report["pendingManualCount"] == 3
    assert report["businessStatus"] == "pending" and report["productGate"] == "not_signed_off"
    rows[1]["prohibitions"] = ["fabricatedValue"]
    assert not summarize([case], rows, 3)["automaticPassed"]
