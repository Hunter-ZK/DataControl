from agent3.contracts.authz import AuthzContext
from agent3.services.factory import build_demo_core


def test_join_count_and_grain_diagnostics_are_not_business_proofs():
    sql = """SELECT a.region_code, COUNT(*) AS n
             FROM dw.dwd_loan_snapshot a LEFT JOIN dw.dim_org b ON a.org_id=b.org_id
             WHERE b.region_code='440000' GROUP BY a.region_code"""
    result = build_demo_core().diagnose_sql(AuthzContext.system(), sql, expected_grain=("org_id",))
    codes = {x["code"] for x in result["findings"]}
    assert {"JOIN_CARDINALITY_UNVERIFIED", "LEFT_JOIN_RIGHT_FILTER", "ROW_COUNT_NOT_ENTITY_COUNT",
            "OUTPUT_GROUP_GRAIN_MISMATCH"} <= codes
    assert result["businessCorrectness"] == "not_verified"
    assert not result["executionPerformed"]


def test_explicit_group_contract_can_match_without_proving_cardinality():
    result = build_demo_core().diagnose_sql(AuthzContext.system(),
        "SELECT region_code, SUM(balance_amt) FROM dw.dwd_loan_snapshot GROUP BY region_code",
        expected_grain=("region_code",))
    assert any(x["code"] == "OUTPUT_GROUP_GRAIN_MATCH" for x in result["findings"])
    assert result["businessCorrectness"] == "not_verified"


def test_metric_validation_checks_cross_period_and_filter():
    result = build_demo_core().diagnose_sql(AuthzContext.system(),
        "SELECT SUM(balance_amt) FROM dw.dwd_loan_snapshot", metric_id="loan_balance")
    validation = result["standardMetricValidation"]
    assert not validation["valid"]
    assert {"MISSING_MANDATORY_FILTER", "NON_ADDITIVE_OVER_TIME"} <= {x["code"] for x in validation["issues"]}
