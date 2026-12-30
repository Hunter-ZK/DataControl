"""Business use, dictionary lookup and filing links are always department-scoped."""
from datetime import date

from fastapi import HTTPException
import pytest
from sqlalchemy import select

from backend.app.api import scoped_references as api
from backend.app.core import access_policy
from backend.app.db.models import Column, Dataset, User
from backend.app.db.report_models import ReportVersion
from backend.tests.test_demo_directory import demo  # noqa: F401
from backend.tests.test_scoped_reports import NOV, SEP, directory, factory  # noqa: F401

BASE = "/api/v1/scoped/references"


def test_standard_filters_find_whole_groups_and_contract_variants(demo):  # noqa: F811
    db, _, _ = demo
    actor = db.get(User, 1)
    for key, feature in (("DC-CURRENCY", "coded"), ("DC-STAT_DATE", "temporal"), ("DC-GREEN_BALANCE", "measured")):
        rows = api.standards(actor, db, domain="green", feature=feature, q=key, facets=True)
        assert {d["name"] for d in rows["domains"]} >= {"各项存款", "绿色贷款", "地区贷款"}
        assert rows["data"][0]["key"] == key
    assert api.standards(actor, db, q="DC-GREEN_BALANCE", domain="loan")["total"] == 0
    assert api.standards(actor, db, q="DC-GREEN_BALANCE", feature="coded")["total"] == 0
    assert api.standards(actor, db, q="DC-CURRENCY", domain="green")["data"][0]["bindings"] == 184
    assert api.standards(db.get(User, 6), db, facets=True)["domains"] == [{"code": "test", "name": "地区贷款"}]
    assert not api.standards(actor, db, departmentId="a2", facets=True)["domains"]
    row = db.scalar(select(Column).where(Column.dataset_id == "demo-green-report",
                                         Column.standard_no == "DC-GREEN_BALANCE"))
    row.unit = None
    db.flush()
    index = api.standards(actor, db, domain="green", q="DC-GREEN_BALANCE", differencesOnly=True)
    assert index["data"][0]["units"] == 2
    attrs = dict(kind="standards", key="DC-GREEN_BALANCE", departmentId="a1", actor=actor, db=db, profile=True)
    filtered = api.bindings(**attrs, attribute="unit", variant="")
    assert filtered["total"] == 1 and filtered["data"][0]["domainName"] == "绿色贷款"
    profile = filtered["profile"]
    assert profile["unit"]["items"] == [{"value": "元", "fields": 6}, {"value": "", "fields": 1}]
    assert api.bindings(**attrs, limit=1)["profile"] == profile
    assert api.bindings(**attrs, q="找不到的字段")["profile"] == profile
    for args in (dict(attribute="standard", variant=""), dict(attribute="unit"), dict(variant="")):
        with pytest.raises(HTTPException) as invalid:
            api.bindings(**attrs, **args)
        assert invalid.value.status_code == 422


def test_codes_resolve_both_directions_only_inside_authorized_fixture(demo, monkeypatch):  # noqa: F811
    db, _, _ = demo
    actor = db.get(User, 1)
    monkeypatch.delenv("DATACONTROL_DESKTOP_FIXTURE", raising=False)
    assert not api.codes(actor, db, q="人民币")["data"]
    monkeypatch.setenv("DATACONTROL_DESKTOP_FIXTURE", "1")
    for term in ("cNy", "人民币"):
        result = api.codes(actor, db, q=term, limit=1, domain="green")
        assert result["total"] == 1
        group = result["data"][0]
        assert group["key"] == "DC-CURRENCY" and group["valueMatches"] == 1 and group["valueCount"] == 3
        assert api.codes(actor, db, q=term, departmentId="a2")["total"] == 0
    assert api.codes(db.get(User, 6), db, q="已确认")["total"] == 0
    assert api.codes(actor, db, q="演练东区")["data"][0]["key"] == "DC-AREA"
    # Y also occurs in CNY and MONTHLY. A full code match must be the first result.
    assert api.codes(actor, db, q="Y", limit=1)["data"][0]["key"] == "DC-CHECK"
    args = dict(kind="codes", key="DC-CURRENCY", departmentId="a1", actor=actor, db=db, profile=True)
    assert len(api.bindings(**args, q="找不到的字段")["values"]) == 3
    # The first page and a narrowed query may both hide this non-fixture binding.
    db.get(Dataset, "visible-092").biz_definition = "非演示"
    db.flush()
    assert api.codes(actor, db, q="人民币")["total"] == 0
    assert api.bindings(**args, q="ADS_GREEN_REPORT")["values"] == []
    monkeypatch.setattr(access_policy, "ENV", "staging")
    assert api.codes(actor, db, q="演练东区")["total"] == 0


def test_policy_maps_multiple_topics_and_retains_effective_dates(directory, factory):  # noqa: F811
    clients, ids = directory
    client = clients["reader"]
    with factory.begin() as db:
        current = db.scalar(select(ReportVersion).where(ReportVersion.item_id == ids["monthly"],
                                                       ReportVersion.version == 2))
        current.topic = "客户地域统计"
    params = dict(q="客户地域统计", period=NOV, departmentId="a1")
    result = client.get(BASE + "/definitions", params=params).json()["data"][0]
    assert result["topics"] == 2 and not result["topicName"] and result["reports"] == 2
    for override in (dict(period=SEP), dict(departmentId="a2")):
        assert not client.get(BASE + "/definitions", params={**params, **override}).json()["data"]
    visible = client.get(BASE + "/clauses",
                         params={"key": result["key"], "departmentId": "a1", "period": date.fromisoformat(NOV)})
    monthly = next(x for x in visible.json()["data"] if x["reportCode"] == "M01")
    assert monthly["topic"] == "客户地域统计" and monthly["geography"] == "客户所在地"
    assert client.get(BASE + "/standards", params={"feature": "madeup"}).status_code == 422
