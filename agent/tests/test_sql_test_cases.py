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
