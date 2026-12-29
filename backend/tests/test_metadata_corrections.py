from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from backend.app.api import corrections as api, auth, scoped_metrics
from backend.app.db.models import User, Column, Dataset
from backend.app.db.organization_models import OrganizationAudit, RoleBinding
from backend.app.demo_directory import add_demo_maintainer
from backend.tests.test_scoped_reports import directory, factory  # noqa: F401
from backend.tests.test_demo_directory import demo  # noqa: F401


@pytest.fixture
def actors(demo, monkeypatch):  # noqa: F811
    db, _, _ = demo
    monkeypatch.setenv("DATACONTROL_SCOPED_CORRECTIONS", "1")
    monkeypatch.setenv("DATACONTROL_SCOPED_WORK", "1")
    monkeypatch.setenv("DATACONTROL_SCOPED_GUIDANCE", "1")
    staff = add_demo_maintainer(db, "fixture-hash")
    db.commit()
    return db, db.get(User, 1), staff


def form(kind="table", key="demo-green", **kwargs):
    return api.Submission(kind=kind, targetId=key, attribute="口径", description="定义未说明统计期",
                          proposal="补充期末时点", **kwargs)


def rejected(code, fn, *args):
    with pytest.raises(HTTPException) as exc:
        fn(*args)
    assert exc.value.status_code == code


def test_lifecycle_scope_revision_and_revocation(actors, monkeypatch):
    db, author, staff = actors
    assert auth._identity(db, staff)["correctionManage"] and auth._admin_allowed(db, staff)
    assert not auth._identity(db, author)["correctionManage"]
    rejected(404, api.submit, form("table", "hidden-111"), author, db)
    rejected(422, api.submit, form().model_copy(update={"proposal": "密码: private"}), author, db)
    first = api.submit(form(), author, db)["data"]
    key = first["id"]
    assert api.mine(db.get(User, 5), db)["data"] == []
    assert api.inbox(staff, db, "OPEN")["data"][0]["departmentName"]
    rejected(403, api.inbox, author, db)
    reply = api.Reply(revision=1, note="见当期说明")
    api.reply(key, reply, staff, db)
    rejected(409, api.reply, key, reply, staff, db)
    assert api.mine(author, db, "ANSWERED")["data"][0]["events"][1]["note"] == reply.note
    rejected(404, api.decide, key, api.Decision(revision=2, action="close"), db.get(User, 5), db)
    api.decide(key, api.Decision(revision=2, action="reopen", note="缺少依据"), author, db)
    api.reply(key, api.Reply(revision=3, note="见修订条款第三条"), staff, db)
    closed = api.decide(key, api.Decision(revision=4, action="close"), author, db)["data"]
    assert closed["status"] == "CLOSED" and len(closed["events"]) == 5
    assert len(db.scalars(select(OrganizationAudit).where(OrganizationAudit.object_id == key)).all()) == 5
    own = api.submit(form("lineage"), staff, db)["data"]
    rejected(403, api.reply, own["id"], reply, staff, db)
    db.delete(db.get(RoleBinding, "demo-maintainer"))
    db.commit()
    assert not auth._admin_allowed(db, staff)
    rejected(403, api.inbox, staff, db)
    db.get(Dataset, "demo-green").status = "OFFLINE"
    db.commit()
    assert api.mine(author, db)["data"] == []
    monkeypatch.setenv("DATACONTROL_SCOPED_CORRECTIONS", "0")
    rejected(404, api.mine, author, db)


def test_references_require_authorized_bindings_and_department(actors):
    db, author, staff = actors
    field = db.get(Column, "visible-001-0")
    field.standard_no, field.code_table_no = "STD-T", "CODE-T"
    db.commit()
    for kind, key in [("standard", "STD-T"), ("code", "CODE-T")]:
        rejected(404, api.submit, form(kind, key, departmentId="a2"), author, db)
        api.submit(form(kind, key, departmentId="a1"), author, db)
    api.submit(form("field", field.asset_id), author, db)
    first = api.inbox(staff, db, limit=2)
    assert first["nextOffset"] == 2 and len(api.inbox(staff, db, offset=2)["data"]) == 1
    field.standard_no, field.code_table_no = None, None
    db.commit()
    assert [row["kind"] for row in api.mine(author, db)["data"]] == ["field"]


def test_metric_version_is_resolved_from_authorized_projection(actors):
    from backend.app.demo_metrics import seed_metrics
    from backend.app.demo_scenarios import seed_scenarios
    db, author, staff = actors
    seed_scenarios(db)
    db.commit()
    seed_metrics(db)
    db.commit()
    day = date(2026, 11, 30)
    row = scoped_metrics.browse(day, author, db)["data"][0]
    rejected(409, api.submit, form("metric", row["id"], period=day, versionId="wrong"), author, db)
    api.submit(form("metric", row["id"], period=day, versionId=row["versionId"]), author, db)
    assert row["code"] in api.inbox(staff, db)["data"][0]["label"]


def test_real_session_inbox_and_department_pair(directory, factory, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DATACONTROL_SCOPED_CORRECTIONS", "1")
    users = directory[0]
    user, staff = users["reader"], users["author_admin"]
    assert staff.get(api.ADMIN).status_code == 403
    with factory.begin() as db:
        uid = db.scalar(select(User.id).where(User.username == "reports_author"))
        db.add(RoleBinding(id="asset-maintain", user_id=uid, tenant_id="reports-a", department_id="a1",
                           role_code="MAINTAINER"))
    new = user.post(api.PORTAL, json=form("field", "a1org").model_dump())
    assert new.status_code == 201, new.text
    key = new.json()["data"]["id"]
    assert users["other"].get(api.PORTAL).json()["data"] == []
    assert staff.get(api.ADMIN).json()["data"][0]["id"] == key
    assert staff.get(api.ADMIN + "?status=ANSWERED").json()["data"] == []
    assert user.get(api.ADMIN).status_code in (401, 403)
    assert staff.post(f"{api.ADMIN}/{key}/reply", json=dict(revision=1, note="请核对本期说明")).is_success
    assert user.get(api.PORTAL+"?status=ANSWERED").json()["data"][0]["revision"] == 2
    assert user.post(f"{api.PORTAL}/{key}/decision", json=dict(revision=2, action="close")).is_success
    assert staff.get(api.ADMIN+"?status=CLOSED").json()["data"][0]["id"] == key
    with factory.begin() as db:
        db.get(RoleBinding, "asset-maintain").department_id = "a2"
    assert staff.get(api.ADMIN).json()["data"] == []
