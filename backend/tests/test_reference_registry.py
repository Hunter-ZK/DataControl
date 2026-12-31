# ruff: noqa: F811
"""Real isolated admin/portal sessions. The same fixture runs in the disposable PostgreSQL job."""
from sqlalchemy import delete, select

from backend.app.core.reference_registry import current_codes
from backend.app.db.models import Column, User
from backend.app.db.organization_models import OrganizationAudit, RoleBinding
from backend.tests.test_scoped_reports import directory, factory, NOV, SEP  # noqa: F401


ADMIN = "/api/v1/admin/organization/registry"
PUBLIC = "/api/v1/scoped/registry"
LOOKUP = "/api/v1/scoped/references"
BASE = dict(kind="codes", code="ORG", name="机构类型", domain="机构", scope="参与报送的机构", source="合成规范",
            validFrom="2026-01-01", definition="按登记类别填报", values=[dict(value="001", name="机构甲")])
STANDARD = {**BASE, "kind": "standards", "values": [], "dataType": "VARCHAR", "codeTable": "ORG"}


def ok(res):
    assert res.status_code == 200, res.text
    return res.json()["data"]


def create(c, spec, previous=None):
    return c["author_admin"].post(ADMIN, json=dict(departmentId="a1", baseVersionId=previous, spec=spec))


def act(c, row, action, user, text="已核对编号、来源、范围和适用日期。"):
    return c[user + "_admin"].post(ADMIN + "/" + row["id"] + "/actions",
                                    json=dict(action=action, revision=row["revision"], note=text))


def publish(c, spec, previous=None):
    row = ok(create(c, spec, previous))
    for step, user in (("submit", "author"), ("approve", "review"), ("publish", "publish")):
        row = ok(act(c, row, step, user))
    return row["id"]


def read(c, key="", kind="codes", period=NOV, **params):
    return c["reader"].get(PUBLIC + ("/" + key if key else ""), params=dict(kind=kind, period=period, **params))


def test_review_locks_revision_and_audits(directory, factory):
    c, _ = directory
    assert c["hidden_admin"].get(ADMIN, params=dict(departmentId="a1", kind="codes")).status_code == 404
    assert create(c, {**BASE, "values": BASE["values"] * 2}).status_code == 422
    assert create(c, {**BASE, "scope": "客户明细"}).status_code == 422
    row = ok(create(c, BASE))
    assert create(c, BASE).status_code == 409
    assert not ok(read(c, archive=True))
    pending = ok(act(c, row, "submit", "author"))
    assert act(c, row, "submit", "author").status_code == 409
    assert act(c, pending, "approve", "author").status_code == 403
    assert act(c, pending, "approve", "review", "同意").status_code == 422
    back = ok(act(c, pending, "reject", "review"))
    payload = dict(spec=BASE | {"scope": "合成目录的报送机构"}, revision=back["revision"])
    row = ok(c["author_admin"].put(ADMIN + "/" + row["id"], json=payload))
    pending = ok(act(c, row, "submit", "author"))
    approved = ok(act(c, pending, "approve", "review"))
    assert act(c, approved, "publish", "review").status_code == 403
    assert not ok(read(c, archive=True))
    done = ok(act(c, approved, "publish", "publish"))
    assert len(done["events"]) == 7
    assert done["spec"]["scope"] == payload["spec"]["scope"]
    assert read(c, row["id"]).status_code == 200
    assert "events" not in ok(read(c, row["id"]))
    assert c["other"].get(PUBLIC + "/" + row["id"], params={"kind": "codes", "period": NOV}).status_code == 404
    with factory.begin() as db:
        assert len(list(db.scalars(select(OrganizationAudit).filter_by(object_id=row["id"])))) == 7
        db.execute(delete(RoleBinding).where(RoleBinding.user_id == select(User.id).where(
            User.username == "reports_reader").scalar_subquery()))
    assert read(c, row["id"]).status_code == 404
    assert not ok(read(c))


def test_effective_changes_expiry_retirement_and_cutoff(directory):
    c, _ = directory
    first = publish(c, BASE)
    cutoff = ok(read(c))[0]["publishedAt"]
    assert create(c, BASE | dict(reason="修订"), "unknown").status_code == 409
    update = dict(BASE, validFrom="2026-11-01", validTo="2027-01-01", reason="统一分类",
                  values=[dict(value="001", name="新类别"), dict(value="002", name="新类别")])
    second = publish(c, update, first)
    assert ok(read(c, period=SEP))[0]["id"] == first
    assert not ok(read(c, q="机构甲"))
    assert ok(read(c, q="机构甲", asOf=cutoff))[0]["id"] == first
    assert not ok(read(c, period="2027-01-01"))
    detail = ok(read(c, second))
    assert detail["active"] and detail["previousValues"] == BASE["values"]
    assert [r["active"] for r in detail["versions"]] == [True, False]
    end = publish(c, BASE | dict(validFrom="2026-12-01", retirement=True, reason="演练停止"), second)
    assert not ok(read(c, period="2026-12-01"))
    assert ok(read(c, period="2026-12-01", archive=True))[0]["id"] == end
    assert ok(read(c))[0]["id"] == second
    assert ok(read(c, first))["active"] is False
    assert ok(c["publish_admin"].get(f"{ADMIN}/{end}/previous"))["id"] == second


def test_scoped_dictionary_and_standard_application(directory, factory):
    c, _ = directory
    draft = ok(create(c, STANDARD))
    assert act(c, draft, "submit", "author").status_code == 409
    code = publish(c, BASE)
    for step, user in (("submit", "author"), ("approve", "review"), ("publish", "publish")):
        draft = ok(act(c, draft, step, user))
    key = draft["id"]
    with factory.begin() as db:
        for field in ("a1org", "a1customer", "a2org"):
            col = db.get(Column, field)
            col.standard_no = "ORG"
            if field != "a1customer":
                col.code_table_no = "ORG"
        db.flush()
        reader = db.scalar(select(User).where(User.username == "reports_reader"))
        assert current_codes(db, reader, "a1", {}) == {"ORG": [("001", "机构甲")]}
        assert current_codes(db, reader, "a2", {}) == {}
    detail = ok(read(c, key, kind="standards", mismatchOnly=True))
    assert detail["dictionaryId"] == code
    bindings = detail["bindings"]
    assert bindings["total"] == 2 and bindings["different"] == 1
    assert bindings["fields"][0]["columnId"] == "a1customer"
    assert bindings["fields"][0]["differences"] == [{"attribute": "码表", "expected": "ORG", "actual": ""}]
    r = c["reader"].get(LOOKUP + "/codes", params=dict(q="机构甲", registryPeriod=NOV)).json()
    assert r["data"][0]["valueMatches"] == 1 and r["official"]["data"][0]["id"] == code
    r = c["reader"].get(LOOKUP + "/bindings", params=dict(kind="codes", key="ORG", departmentId="a1")).json()
    assert r["values"] == BASE["values"] and r["officialValues"] is True


def test_official_policy_follows_visible_item_version_and_does_not_match_by_title_alone(directory, factory):
    c, ids = directory
    policy = BASE | dict(kind="definitions", name="合成报送指引（演练）", values=[], clauses=[
        dict(number="第1条", text="按机构所在地归属。", items=[
            dict(reportCode="M01", itemCode="LOAN"), dict(reportCode="Q01", itemCode="LOAN")])])
    key = publish(c, policy)
    sept = ok(read(c, key, kind="definitions", period=SEP))
    assert all(r["citationMatches"] for r in sept["reports"])
    nov = ok(read(c, key, kind="definitions"))
    assert {r["itemId"]: r["citationMatches"] for r in nov["reports"]} == {
        ids["monthly"]: False, ids["quarterly"]: True}
    assert "items" not in nov["spec"]["clauses"][0]
    with factory.begin() as db:
        from backend.app.db.models import Dataset
        db.get(Dataset, "a1").status = "OFFLINE"
    assert not ok(read(c, key, kind="definitions"))["reports"]


def test_source_picker_only_shows_valid_authorized_coordinates(directory):
    c, _ = directory
    publish(c, BASE)

    def get(kind, actor="author_admin", **params):
        return c[actor].get(ADMIN + "/sources", params=dict(kind=kind, period=NOV, departmentId="a1", **params))

    assert get("codes", "hidden_admin").status_code == 404
    assert get("codes", "reader").status_code in (401, 403)
    assert ok(get("codes", q="机构甲")) == [{"code": "ORG", "name": "机构类型", "version": 1}]
    item, = ok(get("definitions", q="M01/LOAN"))
    assert (item["reportCode"], item["itemCode"], item["version"]) == ("M01", "LOAN", 2)
    assert "datasetId" not in item and "definition" not in item


def test_multilevel_codes_round_trip(directory):
    c, _ = directory
    values = [dict(value="01", name="甲"), dict(value="02", name="乙", parentValue="01"),
              dict(value="03", name="丙", parentValue="02")]
    for parent in ("04", "01", "03"):
        invalid = [values[0] | dict(parentValue=parent), *values[1:]]
        assert create(c, BASE | dict(values=invalid)).status_code == 422
    row = publish(c, BASE | dict(values=values))
    assert ok(read(c, row))["spec"]["values"] == values
