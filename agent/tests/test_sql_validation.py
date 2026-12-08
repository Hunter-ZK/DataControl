from agent3.contracts.authz import AuthzContext
from agent3.services.factory import build_demo_core


def codes(result):
    return {issue["code"] for issue in result["issues"]}


def test_valid_metric_sql_passes():
    sql = """
    SELECT org_id, SUM(balance_amt) AS loan_balance
    FROM dw.dwd_loan_snapshot
    WHERE status <> 'cancelled' AND dt = '2026-08-31'
    GROUP BY org_id
    """
    result = build_demo_core().validate_sql(
        AuthzContext.system(),
        sql,
        metric_id="loan_balance",
    )
    assert result["valid"] is True
    assert result["operation"] == "query"
    assert result["risk_level"] == "low"
    assert result["execution_allowed"] is False


def test_unknown_table_and_column_fail_closed():
    core = build_demo_core()
    assert "UNKNOWN_COLUMN" in codes(
        core.validate_sql(
            AuthzContext.system(),
            "select imaginary from dw.dwd_loan_snapshot where dt='2026-08-31'",
        )
    )
    assert "UNKNOWN_TABLE" in codes(
        core.validate_sql(AuthzContext.system(), "select x from dw.no_such_table")
    )


def test_multi_statement_program_is_still_rejected_per_validate_call():
    result = build_demo_core().validate_sql(
        AuthzContext.system(),
        "SELECT 1; DROP TABLE dw.dwd_loan_snapshot",
    )
    assert codes(result) == {"MULTI_STATEMENT_NOT_ALLOWED"}
    assert result["valid"] is False


def test_insert_is_validated_as_dml_but_never_marked_executable():
    sql = """
    INSERT INTO TABLE dw.dwd_loan_snapshot
    SELECT dt, org_id, region_code, product_id, balance_amt, status
    FROM dw.dwd_loan_snapshot
    WHERE dt = '2026-08-31'
    """
    result = build_demo_core().validate_sql(AuthzContext.system(), sql)
    assert result["valid"] is True
    assert result["operation"] == "dml"
    assert result["risk_level"] == "high"
    assert result["execution_allowed"] is False
    assert "MUTATING_STATEMENT_GENERATION_ONLY" in codes(result)


def test_create_table_as_select_allows_new_target_and_validates_source_metadata():
    sql = """
    CREATE TABLE dw.tmp_loan_snapshot AS
    SELECT org_id, balance_amt
    FROM dw.dwd_loan_snapshot
    WHERE dt = '2026-08-31'
    """
    result = build_demo_core().validate_sql(AuthzContext.system(), sql)
    assert result["valid"] is True
    assert result["operation"] == "ddl"
    assert result["risk_level"] == "medium"
    assert result["execution_allowed"] is False
    assert "UNKNOWN_TABLE" not in codes(result)
    assert "MUTATING_STATEMENT_GENERATION_ONLY" in codes(result)


def test_drop_is_high_risk_generation_only_not_confused_with_execution_permission():
    result = build_demo_core().validate_sql(
        AuthzContext.system(),
        "DROP TABLE dw.dwd_loan_snapshot",
    )
    assert result["valid"] is True
    assert result["operation"] == "ddl"
    assert result["risk_level"] == "critical"
    assert result["execution_allowed"] is False
    assert "DESTRUCTIVE_STATEMENT_GENERATION_ONLY" in codes(result)


def test_non_additive_metric_rejects_two_snapshot_or_branches():
    sql = """
    SELECT org_id, SUM(balance_amt) AS loan_balance
    FROM dw.dwd_loan_snapshot
    WHERE status <> 'cancelled'
      AND (dt = '2026-08-31' OR dt = '2026-07-31')
    GROUP BY org_id
    """
    result = build_demo_core().validate_sql(
        AuthzContext.system(),
        sql,
        metric_id="loan_balance",
    )
    assert result["valid"] is False
    assert "NON_ADDITIVE_OVER_TIME" in codes(result)


def test_non_additive_metric_accepts_single_value_in_snapshot():
    sql = """
    SELECT org_id, SUM(balance_amt) AS loan_balance
    FROM dw.dwd_loan_snapshot
    WHERE status <> 'cancelled' AND dt IN ('2026-08-31')
    GROUP BY org_id
    """
    result = build_demo_core().validate_sql(
        AuthzContext.system(),
        sql,
        metric_id="loan_balance",
    )
    assert result["valid"] is True
    assert "NON_ADDITIVE_OVER_TIME" not in codes(result)


def test_cte_name_is_not_mistaken_for_a_physical_table():
    sql = """
    WITH base AS (
      SELECT org_id, balance_amt
      FROM dw.dwd_loan_snapshot
      WHERE dt = '2026-08-31'
    )
    SELECT base.org_id, SUM(base.balance_amt)
    FROM base
    GROUP BY base.org_id
    """
    result = build_demo_core().validate_sql(AuthzContext.system(), sql)
    assert result["valid"] is True
    assert "UNKNOWN_TABLE" not in codes(result)
    assert "UNKNOWN_COLUMN" not in codes(result)


def test_unknown_cte_output_column_is_rejected():
    sql = """
    WITH base AS (
      SELECT org_id, balance_amt
      FROM dw.dwd_loan_snapshot
      WHERE dt = '2026-08-31'
    )
    SELECT base.not_a_column
    FROM base
    """
    result = build_demo_core().validate_sql(AuthzContext.system(), sql)
    assert result["valid"] is False
    assert "UNKNOWN_CTE_COLUMN" in codes(result)


def test_mandatory_filter_must_hold_across_all_boolean_branches():
    core = build_demo_core()
    base = "SELECT SUM(balance_amt) FROM dw.dwd_loan_snapshot WHERE dt='2026-08-31' AND "
    bad = core.validate_sql(AuthzContext.system(), base + "(status <> 'cancelled' OR org_id='A')", metric_id="loan_balance")
    assert not bad["valid"]
    assert "MISSING_MANDATORY_FILTER" in codes(bad)
    good = core.validate_sql(AuthzContext.system(), base + "((status <> 'cancelled' AND org_id='A') OR (status <> 'cancelled' AND org_id='B'))", metric_id="loan_balance")
    assert good["valid"], good["issues"]


def test_nested_filter_does_not_satisfy_outer_governed_metric():
    sql = """SELECT SUM(balance_amt) FROM dw.dwd_loan_snapshot
             WHERE dt='2026-08-31' AND org_id IN
             (SELECT org_id FROM dw.dwd_loan_snapshot WHERE status <> 'cancelled')"""
    result = build_demo_core().validate_sql(AuthzContext.system(), sql, metric_id="loan_balance")
    assert "MISSING_MANDATORY_FILTER" in codes(result)


def test_metric_aggregate_must_use_exact_measure_not_expression():
    core = build_demo_core()
    for measure in ("balance_amt * 2", "DISTINCT balance_amt"):
        sql = f"SELECT SUM({measure}) FROM dw.dwd_loan_snapshot WHERE dt='2026-08-31' AND status <> 'cancelled'"
        result = core.validate_sql(AuthzContext.system(), sql, metric_id="loan_balance")
        assert not result["valid"]
        assert "METRIC_MISMATCH" in codes(result)
