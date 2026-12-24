"""Independently stated acceptance oracles for the artificial reporting examples."""
from pathlib import Path
import hashlib
import json

import pytest
from pydantic import ValidationError

from agent3.evaluation.sql_test_cases import SQLTestCase, evaluate_case, evaluate_input


CASES = Path(__file__).resolve().parents[2] / "deploy" / "sql-test" / "cases"


def read_case(stem):
    return (CASES / (stem + ".json")).read_bytes()


@pytest.mark.parametrize(("stem", "expected"), [
    ("institution_first", [[0]]),
    ("customer_first", [[1]]),
    ("threshold_boundary", [["A", 10], ["C", 11]]),
    ("duplicates_and_nulls", [["A", 3, 2, 10], ["B", 1, 0, None], ["C", 1, 1, 0]]),
    ("fixed_precision", [["A", "10.00"], ["C", "9007199254740992.01"]]),
])
def test_reporting_examples(stem, expected):
    raw = read_case(stem)
    report, code = evaluate_input(raw)
    assert code == 0, report
    assert report["status"] == "completed"
    assert report["assertion"] == "passed"
    assert report["syntheticOnly"] is True and report["productionExecution"] is False
    assert report["inputSha256"] == hashlib.sha256(raw).hexdigest()
    assert sorted(report["rows"]) == sorted(expected)


def test_threshold_example_changes_only_aggregation_order():
    institution = json.loads(read_case("institution_first"))
    customer = json.loads(read_case("customer_first"))
    assert institution["tables"] == customer["tables"]
    assert institution["tables"][0]["rows"] == [["A", "X", 6], ["A", "Y", 8]]
    result = evaluate_case(SQLTestCase.model_validate({**customer, "sql": institution["sql"]}))
    assert result["status"] == "completed" and result["assertion"] == "failed"
    assert result["comparison"]["missingSamples"] == [{"row": [1], "count": 1}]
    assert result["comparison"]["unexpectedSamples"] == [{"row": [0], "count": 1}]


@pytest.mark.parametrize(("stem", "before", "after"), [
    ("threshold_boundary", ">= 10", "> 10"),
    ("duplicates_and_nulls", "SUM(amount)", "SUM(DISTINCT amount)"),
    ("duplicates_and_nulls", "SUM(amount)", "SUM(COALESCE(amount, 0))"),
    ("fixed_precision", "DECIMAL(20,2)", "DOUBLE"),
])
def test_reporting_examples_distinguish_mutations(stem, before, after):
    payload = json.loads(read_case(stem))
    payload["sql"] = payload["sql"].replace(before, after)
    result = evaluate_case(SQLTestCase.model_validate(payload))
    assert result["status"] == "completed", result
    assert result["assertion"] == "failed"
    assert result["comparison"]["missingRowCount"] > 0


def test_unavailable_dialect_is_rejected_before_execution():
    payload = json.loads(read_case("customer_first"))
    with pytest.raises(ValidationError) as exc:
        SQLTestCase.model_validate({**payload, "dialect": "unknown"})
    assert exc.value.errors()[0]["loc"] == ("dialect",)
