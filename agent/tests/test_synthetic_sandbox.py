import pytest

from agent3.evaluation.synthetic_sandbox import run_synthetic_query, translate_query, SandboxRejected


@pytest.mark.parametrize("sql", [
    "SELECT * FROM read_csv_auto('/etc/passwd')",
    "SELECT * FROM 'anything.parquet'",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM other_table",
    "SELECT * FROM range(1000000000)",
    "SELECT * FROM deposit_snapshot; DROP TABLE deposit_snapshot",
    "ATTACH 'file.db'",
    "COPY deposit_snapshot TO 'file.csv'",
    "INSTALL httpfs",
    "SELECT getenv('SECRET')",
    "WITH RECURSIVE r AS (SELECT 1 UNION ALL SELECT * FROM r) SELECT * FROM r",
])
def test_synthetic_sandbox_rejects_unsafe_or_unsupported_sql(sql):
    with pytest.raises(SandboxRejected):
        translate_query(sql, "duckdb")


def test_synthetic_sandbox_executes_only_fixed_fixture():
    result = run_synthetic_query("SELECT SUM(balance) AS n FROM deposit_snapshot WHERE period = '202610'")
    assert result["status"] == "completed", result
    assert result["rows"] == [[230]]
    assert result["syntheticOnly"] and result["syntheticExecuted"]
    assert result["productionExecution"] is False
    assert result["businessCorrectness"] == "not_verified"


def test_synthetic_sandbox_rejects_unsupported_dialect():
    assert run_synthetic_query("SELECT 1", dialect="other")["status"] == "rejected"


def test_synthetic_sandbox_bounded_result():
    result = run_synthetic_query("SELECT a.customer_id FROM deposit_snapshot a CROSS JOIN deposit_snapshot b")
    assert result["status"] == "row_limit", result
    assert "rows" not in result
