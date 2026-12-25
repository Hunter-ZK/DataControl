"""Offline controls for date, cell and grain compatibility. Never access a business database."""
from datetime import datetime

from pydantic import ValidationError
import pytest

from backend.app.core.metric_contract import MetricSpec, ResultSpec, ReuseNeed, assess

CELL = dict(datasetId="demo-green-report", columnId="demo-green-report-7", formCode="G01",
            itemCode="GREEN", position="C06", formVersion="2026.1", frequency="MONTH",
            dimensions=["机构", "绿色分类"], additiveDimensions=["绿色分类"],
            conditions="按表号、表项及核准主分类定位，排除小计")
SPEC = dict(code="GREEN_BAL", name="绿色贷款余额", topic="绿色金融", kind="BASE",
            definition="期末绿色贷款本金", geography="客户所在地", unit="元",
            timeBehavior="SNAPSHOT", validFrom="2026-01-01", sourceTitle="合成月报",
            sourceClause="第二条", aggregation="同一月末按主分类汇总", nullPolicy="缺报待核",
            filters="已核准绿色贷款")
NEED = dict(period="2026-09-30", dimensions=["绿色分类", "机构"], frequency="MONTH",
            unit="元", geography="客户所在地")


def decide(*, cell=None, spec=None, **need):
    contract = MetricSpec(**{**SPEC, **(spec or {})}, results=[{**CELL, **(cell or {})}])
    return assess(contract, contract.results[0], ReuseNeed(**{**NEED, **need}))


def test_normal_binding_matches_contract_not_a_data_value():
    result = decide()
    assert result["decision"] == "DIRECT"
    assert "C06" in result["reasons"][0] and "元数据" in result["reasons"][-1]
    assert set(result) == {"decision", "reasons"}
    metric = MetricSpec(**SPEC)
    assert metric.results == []
    assert assess(metric, ResultSpec(**CELL), ReuseNeed(**NEED))["decision"] == "REJECT"


@pytest.mark.parametrize("override,reason", [
    (dict(period="2025-12-31"), "生效日"), (dict(period="2026-09-25"), "月末"),
    (dict(period="2026-08-31", frequency="QUARTER"), "季末"),
    (dict(frequency="YEAR"), "年末"), (dict(frequency="DAY"), "更细"),
    (dict(geography="机构所在地"), "地区归属"), (dict(unit="万元"), "单位"),
    (dict(dimensions=["机构", "行业"]), "缺少维度"),
    (dict(dimensions=["绿色分类"]), "未批准"), (dict(dimensions=[]), "机构"),
])
def test_incompatibility_overrides_missing_metadata(override, reason):
    decision = decide(spec={"filters": ""}, **override)
    assert decision["decision"] == "REJECT"
    assert reason in "".join(decision["reasons"])


@pytest.mark.parametrize("day,expected", [
    ("2028-02-28", "REJECT"), ("2028-02-29", "DIRECT"), ("2027-02-28", "DIRECT"),
])
def test_month_end_is_calendar_aware(day, expected):
    assert decide(period=day)["decision"] == expected


def test_explicitly_additive_dimensions_only():
    assert decide(dimensions=["机构"])["decision"] == "AGGREGATE"
    assert decide(dimensions=[], cell={"additiveDimensions": CELL["dimensions"]})["decision"] == "AGGREGATE"
    assert decide(dimensions=["机构"], cell={"conditions": ""})["decision"] == "REVIEW"
    assert decide(spec={"sourceClause": "未登记"})["decision"] == "REVIEW"


@pytest.mark.parametrize("behavior", ["RATIO", "AVERAGE"])
def test_never_reaggregate_non_additive_values(behavior):
    with pytest.raises(ValidationError):
        decide(spec={"timeBehavior": behavior})
    args = dict(spec={"timeBehavior": behavior}, cell={"additiveDimensions": []})
    assert decide(**args)["decision"] == "DIRECT"
    assert decide(**args, dimensions=["机构"])["decision"] == "REJECT"
    assert decide(**args, frequency="QUARTER")["decision"] == "REJECT"


def test_cross_frequency_never_claims_coverage():
    assert decide(frequency="QUARTER")["decision"] == "REVIEW"
    assert decide(frequency="QUARTER", spec={"timeBehavior": "FLOW"})["decision"] == "REVIEW"
    assert decide(spec={"timeBehavior": "FLOW", "validFrom": "2026-09-15"})["decision"] == "REVIEW"
    assert decide(frequency="DAY", period="2026-09-29")["decision"] == "REJECT"


@pytest.mark.parametrize("patch", [
    {"position": "B00"}, {"position": "C$1"}, {"position": "D6:E7"}, {"formCode": ""},
    {"itemCode": "M 1"}, {"formVersion": "\t"}, {"dimensions": ["机构", " 机构 "]},
    {"additiveDimensions": ["城市"]}, {"conditions": "SELECT 1"},
    {"conditions": "取本表 SELECT * FROM ads"}, {"value": 1}, {"dimensions": [""]},
])
def test_reject_invalid_result_metadata(patch):
    with pytest.raises(ValidationError):
        ResultSpec.model_validate({**CELL, **patch})


def test_coordinates_are_unique_within_form_and_edition():
    with pytest.raises(ValidationError, match="行列位置重复"):
        MetricSpec(**SPEC, results=[CELL, {**CELL, "position": "c6", "itemCode": "OTHER"}])
    metric = MetricSpec(**SPEC, results=[CELL, {**CELL, "formVersion": "2026.2"}])
    assert MetricSpec.model_validate(metric.model_dump(mode="json")) == metric


@pytest.mark.parametrize("kind,deps,formula", [
    ("BASE", ["A"], ""), ("DERIVED", [], "计算"), ("COMPOSITE", ["A"], "计算"),
    ("DERIVED", ["A"], ""), ("DERIVED", ["green_bal"], "计算"),
    ("COMPOSITE", ["A", "a"], "计算"),
])
def test_invalid_dependencies(kind, deps, formula):
    with pytest.raises(ValidationError):
        MetricSpec(**{**SPEC, "kind": kind}, formula=formula, dependencies=deps)


def test_descriptive_formulas_not_evaluated():
    for kind, deps in (("DERIVED", ["A"]), ("COMPOSITE", ["A", "B"])):
        spec = MetricSpec(**{**SPEC, "kind": kind}, formula="演练公式", dependencies=deps)
        assert spec.formula == "演练公式"


@pytest.mark.parametrize("value", ["2026-09-31", "20260930", 1789948800, datetime(2026, 9, 30)])
def test_no_implicit_period_conversion(value):
    with pytest.raises(ValidationError):
        ReuseNeed.model_validate({**NEED, "period": value})
