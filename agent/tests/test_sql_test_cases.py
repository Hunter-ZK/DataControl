import pytest
from pydantic import ValidationError
from agent3.evaluation.sql_test_cases import SQLTestCase, evaluate_case


def case(sql, expected_rows=None):
    return SQLTestCase.model_validate({
        "sql": sql, "dialect": "duckdb",
        "tables": [{"name": "sample", "columns": [{"name": "n", "type": "BIGINT"}],
                    "rows": [[1], [2], [2]]}],
        "expected_columns": ["total"],
        "expected_rows": [[5]] if expected_rows is None else expected_rows,
    })


def test_fixture_assertions_distinguish_execution_and_correctness():
    assert evaluate_case(case("SELECT SUM(n) AS total FROM sample"))["assertion"] == "passed"
    result = evaluate_case(case("SELECT COUNT(n) AS total FROM sample"))
    assert result["status"] == "completed"
    assert result["assertion"] == "failed"


def test_fixture_does_not_expand_allowed_tables():
    result = evaluate_case(case("SELECT SUM(balance) AS total FROM deposit_snapshot"))
    assert result["status"] == "rejected"
    assert result["assertion"] == "not_run"


def test_invalid_fixture_identifier_rejected():
    payload = case("SELECT 1").model_dump()
    payload["tables"][0]["name"] = 'sample"; DROP TABLE sample; --'
    with pytest.raises(ValidationError):
        SQLTestCase.model_validate(payload)


def test_comparison_preserves_duplicate_multiplicity():
    payload = case("SELECT n AS total FROM sample", [[1], [2]]).model_dump()
    result = evaluate_case(SQLTestCase.model_validate(payload))
    assert result["assertion"] == "failed"
    assert result["comparison"]["missingRowCount"] == 0
    assert result["comparison"]["unexpectedSamples"] == [{"row": [2], "count": 1}]


def test_ordered_comparison_reports_first_mismatch():
    payload = case("SELECT n AS total FROM sample ORDER BY n DESC", [[1], [2], [2]]).model_dump()
    payload["ordered"] = True
    result = evaluate_case(SQLTestCase.model_validate(payload))
    assert result["assertion"] == "failed"
    assert result["comparison"]["firstMismatchIndex"] == 0
    assert result["comparison"]["missingRowCount"] == 0
    assert result["comparison"]["unexpectedRowCount"] == 0


@pytest.mark.parametrize("bad", ["2", 2.5, True, float("inf"), float("nan")])
def test_fixture_rejects_implicit_bigint_conversion(bad):
    payload = case("SELECT 1").model_dump()
    payload["tables"][0]["rows"] = [[bad]]
    with pytest.raises(ValidationError):
        SQLTestCase.model_validate(payload)


def test_expected_nonfinite_rejected():
    payload = case("SELECT 1").model_dump()
    payload["expected_rows"] = [[float("nan")]]
    with pytest.raises(ValidationError):
        SQLTestCase.model_validate(payload)


def test_customer_growth_fixture_catches_wrong_grain_and_missing_history():
    # A grows after aggregation across institutions; B falls; C has no history;
    # D is history-only; E is below the threshold; F is unchanged.
    table = {"name": "sample_deposit", "columns": [
        {"name": "period", "type": "VARCHAR"},
        {"name": "customer", "type": "VARCHAR"},
        {"name": "balance", "type": "BIGINT"}],
        "rows": [["current", "A", 6], ["current", "A", 8], ["previous", "A", 10],
                 ["current", "B", 20], ["previous", "B", 30], ["current", "C", 12],
                 ["previous", "D", 100], ["current", "E", 9],
                 ["current", "F", 10], ["previous", "F", 10]]}
    prefix = """WITH c AS (
        SELECT customer, SUM(balance) AS bal FROM sample_deposit
        WHERE period = 'current' GROUP BY customer
    ), p AS (
        SELECT customer, SUM(balance) AS bal FROM sample_deposit
        WHERE period = 'previous' GROUP BY customer
    ) """
    correct = prefix + """SELECT COUNT(*) AS total FROM c LEFT JOIN p
        ON c.customer = p.customer WHERE c.bal >= 10 AND c.bal > COALESCE(p.bal, 0)"""
    variants = [correct, correct.replace("LEFT JOIN", "INNER JOIN"),
                correct.replace("c.bal > COALESCE", "c.bal >= COALESCE")]
    for query, expected_assertion in zip(variants, ["passed", "failed", "failed"]):
        result = evaluate_case(SQLTestCase.model_validate({
            "sql": query, "dialect": "duckdb", "tables": [table],
            "expected_columns": ["total"], "expected_rows": [[2]],
        }))
        assert result["status"] == "completed", result
        assert result["assertion"] == expected_assertion
        assert result["productionExecution"] is False


def test_report_fingerprint_binds_exact_input_bytes():
    import hashlib
    from agent3.evaluation.sql_test_cases import evaluate_input
    raw = case("SELECT SUM(n) AS total FROM sample").model_dump_json().encode("utf-8")
    report, code = evaluate_input(raw)
    assert code == 0
    assert report["inputSha256"] == hashlib.sha256(raw).hexdigest()
    assert report["schemaVersion"] == 1
    changed, _ = evaluate_input(raw + b" ")
    assert changed["inputSha256"] != report["inputSha256"]
