"""Tests for directory grouping, reverse lookups and the authorization boundary."""
from datetime import date

from fastapi import HTTPException
import pytest
from sqlalchemy import select

from backend.app.api import scoped_references as refs
from backend.app.core import access_policy
from backend.app.db.models import CodeTable, CodeValue, Column, DataStandard, Dataset, User
from backend.app.db.organization_models import RoleBinding
from backend.app.db.report_models import ReportVersion
from backend.tests.test_demo_directory import demo  # noqa: F401
from backend.tests.test_scoped_reports import NOV, SEP, directory, factory  # noqa: F401

ROOT = "/api/v1/scoped/references"
DAY = date.fromisoformat(NOV)
TITLE = "合成报送指引（演练）"


def test_standards_reverse_lookup_uses_all_visible_bindings_including_non_report_fields(demo):  # noqa: F811
    db, _, _ = demo
    actor = db.get(User, 1)
    first = refs.standards(actor, db, q="DC-GREEN_BALANCE")["data"][0]
    assert first["key"] == "DC-GREEN_BALANCE"
    assert first["tables"] == first["bindings"] == 7
    assert first["name"] == "绿色贷款余额"
    assert refs.standards(actor, db, q="ADS_GREEN_REPORT")["data"]
    assert refs.standards(actor, db, q="hidden-only")["total"] == 0
    assert refs.standards(actor, db, q="%")["total"] == 1
    assert refs.standards(actor, db, q="__")["total"] == 0
    assert not refs.standards(actor, db, departmentId="b1")["data"]
    rows = refs.bindings("standards", first["key"], first["departmentId"], actor, db, limit=2)
    assert rows["nextOffset"] == 2 and rows["total"] == 7
    last = refs.bindings("standards", first["key"], first["departmentId"], actor, db, offset=2)
    assert last["nextOffset"] is None and len(last["data"]) == 5
    assert len({r["columnId"] for r in rows["data"] + last["data"]}) == 7
    only_ads = refs.bindings("standards", first["key"], "a1", actor, db, q="ADS_GREEN_REPORT")
    assert only_ads["total"] == 1 and only_ads["data"][0]["datasetId"] == "demo-green-report"
    assert refs.standards(actor, db, offset=500)["total"] > 0
    assert refs.standards(actor, db, offset=500)["data"] == []
    db.get(Dataset, "demo-green-report").status = "OFFLINE"
    db.commit()
    assert refs.bindings("standards", first["key"], "a1", actor, db)["total"] == 6
    for dept in ("a2", "b1"):
        with pytest.raises(HTTPException) as denied:
            refs.bindings("standards", first["key"], dept, actor, db)
        assert denied.value.status_code == 404
    with pytest.raises(HTTPException) as denied:
        refs.bindings("standards", first["key"], "a1", db.get(User, 7), db)
    assert denied.value.status_code == 404


def test_same_number_global_dictionary_must_never_supply_a_scoped_name_or_value(demo, monkeypatch):  # noqa: F811
    db, _, _ = demo
    actor = db.get(User, 1)
    db.add(CodeTable(asset_id="unsafe", code_table_no="DC-CURRENCY", code_table_name="其他单位币种"))
    db.add(DataStandard(asset_id="other", standard_no="DC-CURRENCY", standard_name="其他单位标准"))
    db.flush()
    db.add(CodeValue(code_table_no="DC-CURRENCY", code_value="SECRET", code_name="受限"))
    db.commit()
    monkeypatch.delenv("DATACONTROL_DESKTOP_FIXTURE", raising=False)
    assert "其他单位" not in str(refs.standards(actor, db))
    assert "其他单位" not in str(refs.codes(actor, db))
    assert refs.codes(actor, db, q="DC-CURRENCY")["total"] == 1
    assert refs.bindings("codes", "DC-CURRENCY", "a1", actor, db)["values"] == []
    monkeypatch.setenv("DATACONTROL_DESKTOP_FIXTURE", "1")
    values = refs.bindings("codes", "DC-CURRENCY", "a1", actor, db)["values"]
    assert {"value": "CNY", "name": "人民币"} in values
    assert "SECRET" not in str(values)
    assert refs.bindings("codes", "DC-CURRENCY", "a1", actor, db, q="absent")["values"] == []
    monkeypatch.setattr(access_policy, "ENV", "staging")
    assert refs.bindings("codes", "DC-CURRENCY", "a1", actor, db)["values"] == []


def test_policy_index_groups_by_title_and_effective_date_and_does_not_revive_old_clauses(directory, factory):  # noqa: F811
    _, ids = directory
    with factory() as db:
        reader = db.scalar(select(User).where(User.username == "reports_reader"))
        other = db.scalar(select(User).where(User.username == "reports_other"))
        row = refs.definitions(DAY, reader, db, q="M01")["data"][0]
        assert row["key"] == TITLE and row["reports"] == row["bindings"] == row["clauses"] == 2
        assert refs.definitions(DAY, reader, db, q="第2条")["total"] == 1
        assert refs.definitions(date.fromisoformat(SEP), reader, db, q="第2条")["total"] == 0
        assert refs.definitions(DAY, other, db)["total"] == 0
        assert refs.definitions(DAY, reader, db, q="%")["total"] == 0
        september = refs.clauses(date.fromisoformat(SEP), TITLE, "a1", reader, db)
        assert all("机构所在地" in x["clause"] for x in september["data"])
        assert any(x["validTo"] == date(2026, 11, 1) for x in september["data"])
        november = refs.clauses(DAY, TITLE, "a1", reader, db, limit=1)
        assert november["total"] == 2 and november["nextOffset"] == 1
        assert refs.clauses(DAY, TITLE, "a1", reader, db, offset=1)["nextOffset"] is None
        stale = db.scalar(select(ReportVersion).where(ReportVersion.item_id == ids["monthly"],
                                                       ReportVersion.version == 2))
        stale.status = "WITHDRAWN"
        db.commit()
        left = refs.clauses(DAY, TITLE, "a1", reader, db)
        assert [x["reportCode"] for x in left["data"]] == ["Q01"]
        assert refs.definitions(DAY, reader, db, q="M01")["total"] == 0
        with pytest.raises(HTTPException) as denied:
            refs.clauses(DAY, TITLE, "a1", other, db)
        assert denied.value.status_code == 404


def test_reference_http_rechecks_grants_and_filters_departments(directory, factory):  # noqa: F811
    clients, _ = directory
    with factory.begin() as db:
        for dept in ("a1", "a2", "b1"):
            field = db.get(Column, dept + "org")
            field.standard_no = "S01"
            field.code_table_no = "C01"
    reader = clients["reader"]
    std = reader.get(ROOT + "/standards", params={"q": "S01"})
    assert std.status_code == 200 and std.json()["data"][0]["bindings"] == 1
    assert reader.get(ROOT + "/codes").json()["total"] == 1
    assert reader.get(ROOT + "/codes", params={"limit": 101}).status_code == 422
    assert reader.get(ROOT + "/standards", params={"departmentId": "a2"}).json()["total"] == 0
    assert reader.get(ROOT + "/definitions", params={"period": NOV}).json()["total"] == 1
    params = {"period": NOV, "key": TITLE, "departmentId": "a1"}
    assert reader.get(ROOT + "/clauses", params=params).json()["total"] == 2
    assert reader.get(ROOT + "/clauses", params={**params, "asOf": "2099-03-03T01:00:00Z"}).status_code == 422
    fields = {"departmentId": "a1", "kind": "codes", "key": "C01"}
    assert reader.get(ROOT + "/bindings", params=fields).json()["total"] == 1
    assert reader.get(ROOT + "/bindings", params={**fields, "q": "absent"}).json()["total"] == 0
    with factory.begin() as db:
        db.delete(db.get(RoleBinding, "reports-reader-BASIC"))
    assert reader.get(ROOT + "/bindings", params=fields).status_code == 404
    assert reader.get(ROOT + "/bindings", params={**fields, "q": "absent"}).status_code == 404
    assert reader.get(ROOT + "/clauses", params=params).status_code == 404


def test_whole_form_is_exact_per_department_and_effective_version(directory, factory):  # noqa: F811
    clients, _ = directory
    reader = clients["reader"]
    path = "/api/v1/scoped/reports/forms"
    params = {"period": NOV, "departmentId": "a1", "reportCode": "M01", "formVersion": "2026.2"}
    result = reader.get(path, params=params).json()
    assert result["total"] == 1 and result["data"][0]["position"] == "C13"
    assert reader.get(path, params={**params, "offset": 1}).json()["data"] == []
    assert reader.get(path, params={**params, "limit": 101}).status_code == 422
    for changed in ({"departmentId": "a2"}, {"reportCode": "M0"}, {"formVersion": "2026.1"}, {"period": SEP}):
        assert reader.get(path, params={**params, **changed}).status_code == 404
    old = {**params, "asOf": "2026-09-30T12:00:00Z", "formVersion": "2026.1"}
    assert reader.get(path, params=old).json()["data"][0]["position"] == "B12"
    with factory.begin() as db:
        db.delete(db.get(RoleBinding, "reports-reader-BASIC"))
    assert reader.get(path, params=params).status_code == 404
