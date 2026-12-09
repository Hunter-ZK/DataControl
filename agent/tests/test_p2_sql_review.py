from agent3.contracts.authz import AuthzContext
from agent3.services.factory import build_demo_core


def test_review_separates_static_checks_from_business_correctness():
    core = build_demo_core()
    auth = AuthzContext.system()
    report = core.review_sql(auth, "SELECT org_id FROM dw.dim_org")
    assert report["grade"] == "static_checked", report
    assert report["businessCorrectness"] == "not_verified"
    assert report["executionAllowed"] is False
    blocked = core.review_sql(auth, "SELECT imaginary FROM dw.dim_org")
    assert blocked["grade"] == "blocked"
    assert blocked["repair"] is None
    mismatch = core.review_sql(auth, "SELECT region_code, COUNT(*) FROM dw.dim_org GROUP BY region_code",
                               expected_grain=("org_id",))
    assert mismatch["grade"] == "review_required"


def test_review_repairs_only_explicit_keyword_omission():
    core = build_demo_core()
    auth = AuthzContext.system()
    sql = "INSERT OVERWRITE dw.dwd_loan_snapshot SELECT * FROM dw.dwd_loan_snapshot WHERE dt='2026-08-31'"
    result = core.review_sql(auth, sql, propose_repair=True)
    assert result["grade"] == "blocked", result
    assert result["repair"] is not None, result
    assert result["repair"]["sql"].startswith("INSERT OVERWRITE TABLE ")
    assert result["repair"]["validation"]["valid"] is True
    assert result["repair"]["sqlFingerprint"] != result["sqlFingerprint"]
    assert result["repair"]["executionAllowed"] is False
    unknown = core.review_sql(auth, "INSERT OVERWRITE dw.unknown SELECT * FROM dw.dim_org", propose_repair=True)
    assert unknown["repair"] is None


def test_review_does_not_retry_oversized_input_or_auto_change_business_logic():
    core = build_demo_core()
    auth = AuthzContext.system()
    result = core.review_sql(auth, "SELECT " + "x"*40001, propose_repair=True)
    assert result["grade"] == "not_verified"
    assert result["validation"] is None
    metric = core.review_sql(auth, "SELECT SUM(balance_amt) FROM dw.dwd_loan_snapshot",
                             metric_id="loan_balance", propose_repair=True)
    assert metric["grade"] == "blocked" and metric["repair"] is None
