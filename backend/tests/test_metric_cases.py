# ruff: noqa: F401, F811
"""Case recommendations must survive real identity, report-version and scope changes."""
from uuid import uuid4

from sqlalchemy import delete, select

from backend.app.db.metric_case_models import MetricCase
from backend.app.db.models import Column
from backend.app.db.organization_models import OrganizationAudit, RoleBinding
from backend.tests.test_demo_directory import demo
from backend.tests.test_scoped_metrics import publish, spec, users, read, ok
from backend.tests.test_scoped_reports import directory, factory, SEP, NOV

PORTAL = "/api/v1/scoped/metric-cases"
ADMIN = "/api/v1/admin/organization/metric-cases"


def proposal(users, **updates):
    publish(users, spec())
    first, = read(users)
    result = first["results"][0]
    binding = {k: result[k] for k in ("formCode", "formVersion", "position", "itemCode", "datasetId", "columnId")}
    return dict(requestKey=str(uuid4()), title="地区贷款按期末汇总", scope="期末有效地区贷款，按机构所在地核算。",
                rationale="剔除重复小计和合计行，沿地区汇总，不跨月累加。",
                target=dict(period=SEP, dimensions=[], unit="万元", frequency="MONTH",
                            timeBehavior="SNAPSHOT", geography="机构所在地"),
                selected=dict(id=first["id"], versionId=first["versionId"], **binding), excluded=[]) | updates


def save(c, body):
    response = c.post(PORTAL, json=body)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def review(c, row, action="approve"):
    return c.post(ADMIN + "/" + row["id"] + "/decision", params={"departmentId": "a1"},
                  json=dict(action=action, revision=row["revision"], note="已核对范围与可汇总粒度。"))


def listing(c, **args):
    return ok(c.get(PORTAL, params={"period": SEP, **args}))


def test_approval_review_audit_and_visibility(users, factory):
    request = proposal(users)
    reader = users["reader"]
    row = save(reader, request)
    assert save(reader, request) == row and row["status"] == "PENDING"
    assert reader.post(PORTAL, json=request | {"title": "改过的标题"}).status_code == 409
    assert not listing(reader) and listing(reader, mine=True)[0]["method"] == "AGGREGATE"
    assert not listing(users["author"], mine=True)
    path = PORTAL + "/" + row["id"]
    assert users["author"].get(path, params={"period": SEP}).status_code == 404
    assert review(users["publish_admin"], row).status_code == 403
    assert review(users["hidden_admin"], row).status_code == 404
    reviewer = users["review_admin"]
    assert ok(reviewer.get(ADMIN, params=dict(departmentId="a1", status="PENDING")))[0]["id"] == row["id"]
    projection = ok(reviewer.get(ADMIN + "/" + row["id"], params=dict(departmentId="a1")))
    assert not projection["canUse"] and projection["rollup"] == ["地区"]
    row2 = ok(review(reviewer, row))
    assert review(reviewer, row).status_code == 409
    assert listing(users["author"], q="贷款 LOAN")[0]["canUse"]
    assert not listing(users["author"], q="其他")
    detail = ok(reader.get(path, params={"period": SEP}))
    assert detail["cell"]["position"] == "B12" and detail["method"] == "AGGREGATE" and detail["canUse"]
    assert len(detail["events"]) == 2
    for who in ("hidden", "other"):
        assert not listing(users[who])
        assert users[who].get(path, params={"period": SEP}).status_code == 404
    assert ok(review(reviewer, row2, "retire"))["status"] == "RETIRED"
    assert not listing(reader) and listing(reader, mine=True)[0]["status"] == "RETIRED"
    with factory() as db:
        assert len(list(db.scalars(select(OrganizationAudit).where(OrganizationAudit.object_id == row["id"])))) == 3


def test_recompute_from_server_and_separate_duties(users):
    request = proposal(users)
    actor = users["author"]
    for target in ({"timeBehavior": "FLOW"}, {"unit": "元"}, {"period": "2026-09-03"},
                   {"dimensions": ["不存在"]}, {"frequency": "QUARTER"}):
        assert actor.post(PORTAL, json=request | {"target": request["target"] | target}).status_code == 409
    for override in ({"versionId": "old"}, {"position": "B13"}, {"columnId": "hidden"}):
        assert actor.post(PORTAL, json=request | {"selected": request["selected"] | override}).status_code == 409
    for override in ({"method": "DIRECT"}, {"scope": "真实金额和客户明细"}, {"title": "密码=abc123"}):
        assert actor.post(PORTAL, json=request | override).status_code == 422
    assert actor.post(PORTAL, json=request | {"excluded": [{"id": "absent", "versionId": "v1",
                                                            "reason": "不符合本月范围"}]}).status_code == 404
    row = save(actor, request)
    assert review(users["author_admin"], row).status_code == 403
    assert ok(review(users["review_admin"], row, "return"))["status"] == "RETURNED"
    assert review(users["review_admin"], row).status_code == 409
    assert not listing(users["review"])
    revised = save(actor, request | {"requestKey": str(uuid4()), "sourceId": row["id"]})
    assert revised["id"] != row["id"]


def test_changed_binding_replay_and_revocation(users, factory):
    body = proposal(users)
    row = save(users["reader"], body)
    reviewer = users["review_admin"]
    ok(review(reviewer, row))
    current = listing(users["reader"], period=NOV)[0]
    assert current["flags"] and not current["canUse"]
    assert listing(users["reader"], period=SEP)[0]["canUse"]
    another = save(users["reader"], body | {"requestKey": str(uuid4())})
    with factory.begin() as db:
        db.get(Column, "a1org").data_type = "INT"
    assert review(reviewer, another).status_code == 409
    old = ok(users["reader"].get(PORTAL + "/" + row["id"], params={"period": SEP}))
    assert old["flags"] and not old["canUse"] and old["cell"] is None
    with factory.begin() as db:
        owner = db.get(MetricCase, row["id"]).author_id
        db.execute(delete(RoleBinding).where(RoleBinding.user_id == owner))
    assert not listing(users["reader"], mine=True)
    assert users["reader"].get(PORTAL + "/" + row["id"], params={"period": SEP}).status_code == 404


def test_excluded_candidate_change_blocks_old_recommendation(users):
    request = proposal(users)
    alt = publish(users, spec("OTHER", name="日均贷款", timeBehavior="AVERAGE", results=[]))
    excluded = dict(id=alt["id"], versionId=alt["versionId"], reason="日均值不同于期末时点值。")
    request["excluded"] = [excluded]
    row = save(users["reader"], request)
    ok(review(users["review_admin"], row))
    publish(users, spec("OTHER", name="日均贷款", results=[], validFrom="2026-10-01"), alt["versionId"])
    assert listing(users["reader"])[0]["canUse"]
    detail = ok(users["reader"].get(PORTAL + "/" + row["id"], params={"period": "2026-10-31"}))
    assert not detail["canUse"] and detail["canCompare"]
    assert "日均贷款" in str(detail["flags"]) and detail["excluded"][0]["changed"]
    assert detail["excluded"][0]["reason"] == excluded["reason"]


def test_fresh_sample_has_approved_reuse_and_explicit_impact(demo, monkeypatch):
    from datetime import date
    from backend.app.api import metric_cases
    from backend.app.db.models import User
    from backend.app.demo_metric_cases import seed_demo
    from backend.app.demo_metrics import seed_metrics
    from backend.app.demo_scenarios import seed_scenarios

    monkeypatch.setenv("DATACONTROL_SCOPED_WORK", "1")
    monkeypatch.setenv("DATACONTROL_SCOPED_GUIDANCE", "1")
    db, _, _ = demo
    seed_scenarios(db)
    db.commit()
    seed_metrics(db)
    db.commit()
    seed_demo(db)
    reader = db.get(User, 1)
    september = metric_cases.browse(reader, db, date(2026, 9, 30))["data"]
    assert len(september) == 2 and all(r["canUse"] for r in september)
    november = metric_cases.browse(reader, db, date(2026, 11, 30))["data"]
    assert [r["code"] for r in november if r["canUse"]] == ["LOAN_BALANCE"]
    assert "季末存款余额" in str(november)
    assert len(metric_cases.review_queue("a1", db.get(User, 3), db, status="PENDING")["data"]) == 1
