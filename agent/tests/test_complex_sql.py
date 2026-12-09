from agent3.contracts.authz import AuthzContext
from agent3.services.factory import build_demo_core


def test_cte_scope_and_value_lineage():
    core = build_demo_core()
    sql = """WITH base AS (SELECT org_id, balance_amt FROM dw.dwd_loan_snapshot WHERE dt='2026-08-31')
             SELECT org_id, SUM(balance_amt) AS total FROM base GROUP BY org_id"""
    result = core.analyze_sql(AuthzContext.system(), sql)
    stmt = result["statements"][0]
    assert stmt["status"] == "analyzed", result
    assert len(stmt["scopes"]) == 2
    assert [x["name"] for x in stmt["physicalSources"]] == ["dw.dwd_loan_snapshot"]
    total = next(x for x in stmt["lineage"] if x["output"] == "total")
    assert {"table":"dw.dwd_loan_snapshot","column":"balance_amt"} in total["sources"]
    assert result["executionPerformed"] is False


def test_missing_or_ambiguous_metadata_never_gets_analyzed_lineage():
    core = build_demo_core()
    for sql in (
        "SELECT x FROM dw.unknown",
        "SELECT nonexistent FROM dw.dwd_loan_snapshot",
        "SELECT org_id FROM dw.dwd_loan_snapshot a JOIN dw.dim_org b ON a.org_id=b.org_id",
    ):
        result = core.analyze_sql(AuthzContext.system(), sql)
        assert result["status"] != "analyzed", result


def test_diff_reports_filter_and_group_change_not_equivalence():
    core = build_demo_core()
    a = "SELECT SUM(balance_amt) AS total FROM dw.dwd_loan_snapshot WHERE dt='2026-08-31'"
    b = "SELECT org_id, SUM(balance_amt) AS total FROM dw.dwd_loan_snapshot WHERE dt='2026-07-31' GROUP BY org_id"
    result = core.compare_sql(AuthzContext.system(), a, b)
    assert {"where", "groupBy", "projections"} <= {x["kind"] for x in result["changes"]}
    assert result["equivalence"] == "not_proven"
    assert result["astEdits"]
    assert result["executionPerformed"] is False


def test_program_and_unsupported_statement_limits():
    core = build_demo_core()
    report = core.analyze_sql(AuthzContext.system(), "SELECT org_id FROM dw.dim_org; SELECT org_name FROM dw.dim_org")
    assert len(report["statements"]) == 2
    assert core.analyze_sql(AuthzContext.system(), "DROP TABLE dw.dim_org")["status"] == "partial"
    assert core.analyze_sql(AuthzContext.system(), "SELECT " + "x"*40001)["status"] == "not_verified"


def test_group_clause_diff_preserves_special_grouping():
    core = build_demo_core()
    ordinary = "SELECT org_id, COUNT(*) AS n FROM dw.dim_org GROUP BY org_id"
    rollup = "SELECT org_id, COUNT(*) AS n FROM dw.dim_org GROUP BY ROLLUP (org_id)"
    result = core.compare_sql(AuthzContext.system(), ordinary, rollup)
    assert any(x["kind"] == "groupClause" for x in result["changes"]), result
    assert result["equivalence"] == "not_proven"
