"""Synthetic monthly and quarterly definitions shared by the isolated browser and API tests."""
from datetime import date, datetime, timedelta
import os
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from backend.app.core import auth_sessions, report_service, scoped_permissions as policy
from backend.app.db.application_models import AuditLog
from backend.app.db.models import Base, Catalog, Column, Dataset, User
from backend.app.db.organization_models import AssetScope, Department, Membership, OrganizationAudit, RoleBinding, Tenant

from backend.app.db.report_models import ReportDecision, ReportItem, ReportVersion


def seed_report_demo(db, tenant_id, department_id, dataset_id, column_name,
                     other_column_name, author_id, reviewer_id, publisher_id):
    """Only in a throwaway test DB. Caller supplies three fixture actors and owns the transaction."""
    assert len({author_id, reviewer_id, publisher_id}) == 3
    db.flush()
    dataset = db.get(Dataset, dataset_id)
    assert dataset.owner_tenant_id == tenant_id
    keys = {}
    for label, code, title in (("monthly", "M01", "地区贷款月报"), ("quarterly", "Q01", "地区贷款季报")):
        item = ReportItem(id=str(uuid4()), tenant_id=tenant_id, department_id=department_id,
                          report_code=code, item_code="LOAN")
        db.add(item)
        db.flush()
        keys[label] = item.id
        for n in range(1, 3 if label == "monthly" else 2):
            stamp = datetime(2026, 8 if n == 1 else 10, 15, 8)
            geography = "机构所在地" if n == 1 else "客户所在地"
            field = column_name if n == 1 else other_column_name
            column = db.scalars(select(Column).where(Column.dataset_id == dataset_id,
                                                       Column.column_name == field)).one()
            row = ReportVersion(id=str(uuid4()), item_id=item.id, version=n, revision=4, status="PUBLISHED",
                                topic="金融统计", report_name=title, form_version=f"2026.{n}",
                                position="B12" if n == 1 else "C13", name="地区贷款余额",
                                definition="按期末贷款余额汇总，地区归属依据当期制度。",
                                geography=geography, unit="万元", grain="地区×期末",
                                aggregation="先按地区汇总，时点余额不可跨期相加", filters="期末有效贷款",
                                null_policy="地区缺失单列待核", join_contract="仅限本表，禁止跨表关联",
                                reconciliation="各地区之和与同口径合计核对",
                                source_title="合成报送指引（演练）", source_clause=f"第{n}条 按{geography}归属。",
                                dataset_id=dataset_id, table_name=dataset.table_name,
                                column_id=column.asset_id, column_name=field,
                                valid_from=date(2026, 1 if n == 1 else 11, 1),
                                author_id=author_id, reviewer_id=reviewer_id, publisher_id=publisher_id,
                                review_note="合成样例依据已核对", published_at=stamp, updated_at=stamp)
            db.add(row)
            db.flush()
            for i, (action, actor) in enumerate((("create", author_id), ("submit", author_id),
                                                    ("approve", reviewer_id), ("publish", publisher_id)), start=1):
                db.add(ReportDecision(version_id=row.id, revision=i, action=action, actor_id=actor,
                                      note=row.review_note if action == "approve" else "",
                                      recorded_at=stamp - timedelta(minutes=4-i)))
                audit_action = "REPORT_" + action.upper()
                db.add(OrganizationAudit(tenant_id=tenant_id, actor_id=actor, action=audit_action,
                                         object_id=row.id, created_at=stamp - timedelta(minutes=4-i)))
                db.add(AuditLog(user_id=actor, action=audit_action, target_type="ORGANIZATION", target_id=row.id))
    db.flush()
    return keys


PORTAL = "/api/v1/scoped/reports"
ADMIN = "/api/v1/admin/organization/reports"
NOV = "2026-11-30"
SEP = "2026-09-30"
PG_URL = os.environ.get("DATACONTROL_TEST_POSTGRES_URL")


@pytest.fixture(params=["sqlite", "pg"] if PG_URL else ["sqlite"])
def factory(request, tmp_path):
    if request.param == "pg":
        target = make_url(PG_URL)
        assert target.drivername == "postgresql+psycopg" and target.database.startswith("dc_test_")
        assert target.host in {"127.0.0.1", "localhost", "::1"}
        engine = create_engine(target)
        try:
            with engine.connect() as conn:
                tx = conn.begin()
                try:
                    assert conn.scalar(text("SELECT current_schema()")).startswith("dc_case_")
                    yield sessionmaker(conn, expire_on_commit=False, join_transaction_mode="create_savepoint")
                finally:
                    tx.rollback()
        finally:
            engine.dispose()
        return
    engine = create_engine(f"sqlite:///{tmp_path / 'report.db'}", connect_args={"check_same_thread": False})
    try:
        Base.metadata.create_all(engine)
        yield sessionmaker(engine, expire_on_commit=False)
    finally:
        engine.dispose()


@pytest.fixture
def directory(factory, monkeypatch):
    import backend.app.main as main
    from backend.app.api.assets import get_db
    from backend.app.db.application_models import KnowledgeEpoch

    clients = {}
    with factory() as db:
        if db.get(KnowledgeEpoch, 1) is None:
            db.add(KnowledgeEpoch(id=1, revision=1))
        db.add_all([Tenant(id=t, name=t) for t in ("reports-a", "reports-b")])
        db.add(Catalog(catalog_code="reports", catalog_name="Synthetic"))
        db.flush()
        for tenant in ("reports-a", "reports-b"):
            policy.initialize_roles(db, tenant)
        for dept in ("a1", "a2", "b1"):
            tenant = "reports-" + dept[0]
            db.add(Department(id=dept, name=dept, tenant_id=tenant))
            db.add(Dataset(asset_id=dept, owner_tenant_id=tenant, catalog_code="reports",
                           table_name="same" if dept != "a2" else "hidden",
                           biz_name="合成表", workspace_code="a", layer_code="ODS"))
            db.flush()
            db.add(AssetScope(dataset_id=dept, tenant_id=tenant, department_id=dept))
            for i, col in enumerate(("org", "customer")):
                db.add(Column(asset_id=dept+col, dataset_id=dept, column_name=col, ordinal_no=i,
                              cn_name=col, data_type="VARCHAR"))
        users = {}
        for username, dept, roles in (
            ("author", "a1", ["BASIC", "AUTHOR", "REVIEWER", "PUBLISHER"]),
            ("review", "a1", ["BASIC", "REVIEWER", "PUBLISHER"]),
            ("publish", "a1", ["BASIC", "PUBLISHER"]),
            ("reader", "a1", ["BASIC"]),
            ("other", "b1", ["BASIC", "REVIEWER"]),
            ("hidden", "a2", ["BASIC", "AUTHOR"]),
        ):
            actor = User(username="reports_"+username, display_name=username, role="SCOPED", status="ENABLED")
            db.add(actor)
            db.flush()
            users[username] = actor
            tenant = "reports-" + dept[0]
            db.add(Membership(user_id=actor.id, tenant_id=tenant))
            db.flush()
            for role in roles:
                db.add(RoleBinding(id="reports-"+username+"-"+role, tenant_id=tenant, department_id=dept,
                                   user_id=actor.id, role_code=role))
        keys = seed_report_demo(db, "reports-a", "a1", "a1", "org", "customer",
                                users["author"].id, users["review"].id, users["publish"].id)
        for username, user in users.items():
            for audience in ("portal", "admin") if username != "reader" else ("portal",):
                token = auth_sessions.issue(db, user, audience=audience)
                clients[username + ("" if audience == "portal" else "_admin")] = TestClient(
                    main.app, headers={"Authorization": "Bearer " + token})

    def override():
        with factory() as session:
            yield session

    monkeypatch.setattr(main, "SessionLocal", factory)
    monkeypatch.setattr(main.access_policy, "ENV", "test")
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "1")
    monkeypatch.setitem(main.app.dependency_overrides, get_db, override)
    try:
        yield clients, keys
    finally:
        for client in clients.values():
            client.close()


def _get(client, path, **params):
    response = client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def _post(client, path, body, expected=200):
    response = client.post(path, json=body)
    assert response.status_code == expected, response.text
    if expected < 300:
        return response.json()["data"]


def _act(client, row, action, expected=200, note="已核实合成制度条款"):
    return _post(client, ADMIN + "/versions/" + row["versionId"] + "/transition",
                 {"action": action, "revision": row["revision"], "note": note}, expected)


def _draft(**extra):
    return {"departmentId": "a1", "reportCode": "M01", "itemCode": "OTHER", "topic": "金融统计",
            "reportName": "地区贷款月报", "name": "另一表项", "sourceTitle": "合成规则", "sourceClause": "第二条",
            "definition": "合成定义", "position": "D21", "validFrom": "2026-11-01", "validTo": None,
            "unit": "万元", "grain": "机构", "aggregation": "按机构汇总", "geography": "客户所在地",
            "formVersion": "2026.2", "datasetId": "a1", "columnName": "customer", **extra}


def test_authorized_search_timeline_and_comparison(directory, factory):
    clients, ids = directory
    reader = clients["reader"]
    path = PORTAL + "/items"
    facets = _get(reader, path, period=SEP, includeTopics=True, limit=1, q="没有命中")
    assert facets["total"] == 0 and sum(topic["count"] for topic in facets["topics"]) == 2
    assert not _get(clients["hidden"], path, period=SEP, includeTopics=True)["topics"]
    assert not _get(reader, path, period=SEP, includeTopics=True, datasetId="a2")["topics"]
    pair = {"leftId": ids["monthly"], "rightId": ids["quarterly"]}
    assert _post(reader, PORTAL + "/comparisons", {**pair, "period": SEP})["comparable"]
    compared = _post(reader, PORTAL + "/comparisons", {**pair, "period": NOV})
    assert not compared["comparable"]
    assert compared["left"]["columnName"] == "customer"
    assert compared["right"]["geography"] == "机构所在地"
    assert any(f["key"] == "geography" and f["status"] == "different" for f in compared["dimensions"])
    assert compared["left"]["versionId"] in compared["left"]["citation"]
    prior = _get(reader, path + "/" + ids["monthly"], period=SEP)["data"]
    assert prior["validTo"] == "2026-11-01" and prior["version"] == 1
    assert _get(reader, path, period=NOV, q="第二条")["total"] == 0
    assert _get(reader, path, period=NOV, q="客户所在地")["total"] == 1
    assert _get(reader, path, period=NOV, q="org")["total"] == 1
    assert _get(reader, path, period=NOV, q="合成报送指引")["total"] == 2
    assert _get(reader, path, period=NOV, q="%")["total"] == 0
    assert _get(reader, path, period=NOV, topic="金融统计", datasetId="a1", limit=1)["nextOffset"] == 1
    assert _get(reader, path, period=NOV, offset=3) == {"code": "OK", "data": [], "nextOffset": None, "total": 2}
    old = _get(reader, path + "/" + ids["monthly"], period=NOV, asOf="2026-09-20T00:00:00+08:00")
    assert old["data"]["version"] == 1 and old["data"]["validTo"] is None
    assert reader.get(path, params={"period": NOV, "asOf": "2026-09-20T01:00:00"}).status_code == 422
    for wrong in ("hidden", "other"):
        assert _get(clients[wrong], path, period=NOV)["total"] == 0
        assert clients[wrong].get(path + "/" + ids["monthly"], params={"period": NOV}).status_code == 404
        _post(clients[wrong], PORTAL + "/comparisons", {**pair, "period": NOV}, 404)
        _post(clients[wrong], PORTAL + "/issues", {"versionId": prior["versionId"], "reason": "不可见版本"}, 404)
    with factory() as db:
        actor = db.scalar(select(User).where(User.username == "reports_reader"))
        assert report_service.search(db, actor, NOV, department_ids=set())["total"] == 0
        assert report_service.search(db, actor, NOV, department_ids={"a2"})["total"] == 0
        db.execute(delete(RoleBinding).where(RoleBinding.user_id == actor.id))
        db.commit()
    assert _get(reader, path, period=NOV)["total"] == 0
    assert reader.get(path + "/" + ids["monthly"], params={"period": SEP}).status_code == 404


def test_workflow_correction_snapshot_and_withdrawal(directory):
    clients, ids = directory
    reader = clients["reader"]
    author, review, publish = (clients[k + "_admin"] for k in ("author", "review", "publish"))
    versions = ADMIN + "/versions"
    path = PORTAL + "/items/" + ids["monthly"]
    old = _get(reader, path, period=NOV)["data"]
    issue = {"versionId": old["versionId"], "period": NOV, "reason": "重新核实十一月地区口径"}
    case = _post(reader, PORTAL + "/issues", issue, 201)
    assert _post(reader, PORTAL + "/issues", issue, 201)["id"] == case["id"]
    assert _get(reader, PORTAL + "/issues")["total"] == 1
    assert _get(clients["author"], PORTAL + "/issues")["total"] == 0
    assert _get(review, ADMIN + "/issues", departmentId="a1")["total"] == 1
    inbox = PORTAL + "/issues"
    assert _get(reader, inbox, issueId=case["id"])["data"][0]["reason"] == issue["reason"]
    assert _get(clients["author"], inbox, issueId=case["id"])["total"] == 0
    assert _get(clients["other"], inbox, issueId=case["id"], reminders="OPEN")["data"] == []
    pending = _get(reader, inbox, reminders="OPEN")["data"][0]
    assert set(pending) == {"id", "name", "stage", "status", "period", "updatedAt"}
    assert pending["id"] == case["id"] and pending["stage"] == "OPEN"
    assert _get(reader, inbox, reminders="RESOLVED")["total"] == 0
    close = ADMIN + "/issues/" + case["id"] + "/resolve"
    resolution = {"resolution": "归属字段已更正", "revision": 1, "versionId": old["versionId"]}
    _post(publish, close, resolution, 409)
    body = _draft(itemCode="LOAN", baseVersionId=old["versionId"], position="C14", geography="新口径")
    _post(author, versions, {**body, "sourceClause": " "}, 422)
    _post(author, versions, {**body, "baseVersionId": "obsolete"}, 409)
    _post(author, versions, {**body, "datasetId": "a2"}, 404)
    _post(author, versions, {**body, "columnName": "missing"}, 409)
    created = _post(author, versions, body, 201)
    assert created["itemId"] == ids["monthly"] and created["version"] == 3
    assert created["changes"]["geography"] == ["客户所在地", "新口径"]
    assert _get(author, versions, departmentId="a1")["total"] == 4
    _post(author, versions, body, 409)
    pending = _act(author, created, "submit")
    _act(author, created, "submit", 409)
    _act(author, pending, "approve", 409)
    _act(clients["other_admin"], pending, "approve", 404)
    _act(review, pending, "approve", 422, "太短")
    rejected = _act(review, pending, "reject")
    edit = author.put(versions + "/" + created["versionId"],
                      json={**body, "revision": rejected["revision"], "geography": "重核后的地区"})
    assert edit.status_code == 200, edit.text
    submitted = _act(author, edit.json()["data"], "submit")
    accepted = _act(review, submitted, "approve")
    _act(author, accepted, "publish", 409)
    _act(review, accepted, "publish", 409)
    assert _get(reader, path, period=NOV)["data"]["version"] == 2
    published = _act(publish, accepted, "publish")
    assert _get(reader, path, period=NOV)["data"]["version"] == 3
    candidate = ADMIN + "/items/" + ids["monthly"]
    assert _get(publish, candidate, period=NOV)["data"]["versionId"] == published["versionId"]
    assert clients["other_admin"].get(candidate, params={"period": NOV}).status_code == 404
    assert _get(reader, path, period=NOV, asOf=old["asOf"])["data"]["version"] == 2
    assert _get(reader, path, period=SEP)["data"]["version"] == 1
    closed = _post(publish, close, {**resolution, "versionId": published["versionId"]})
    assert closed["status"] == "RESOLVED" and closed["revision"] == 2
    assert _get(reader, inbox, reminders="OPEN")["total"] == 0
    resolved = _get(reader, inbox, reminders="RESOLVED")["data"][0]
    assert resolved["id"] == case["id"] and resolved["stage"] == "CORRECTED"
    assert resolved["updatedAt"] == closed["events"][-1]["recordedAt"]
    assert _get(reader, inbox, issueId=case["id"])["data"][0]["resolution"] == resolution["resolution"]
    assert _get(reader, PORTAL + "/issues")["data"][0]["resolvedVersionId"] == published["versionId"]
    _act(publish, published, "withdraw")
    assert reader.get(path, params={"period": NOV}).status_code == 404
    assert _get(reader, path, period=SEP)["data"]["version"] == 1
    decisions = _get(author, versions + "/" + published["versionId"] + "/decisions")["data"]
    assert [entry["action"] for entry in decisions] == [
        "create", "submit", "reject", "edit", "submit", "approve", "publish", "withdraw"]


def test_cell_conflicts_expiry_and_drift_fail_closed(directory, factory):
    clients, ids = directory
    author, review, publish = (clients[k + "_admin"] for k in ("author", "review", "publish"))
    reader = clients["reader"]
    versions = ADMIN + "/versions"
    path = PORTAL + "/items"
    fields = _get(author, ADMIN + "/columns", departmentId="a1", datasetId="a1")
    assert [f["columnName"] for f in fields["data"]] == ["org", "customer"]
    assert author.get(ADMIN + "/columns", params={"departmentId": "a1", "datasetId": "a2"}).status_code == 404
    body = _draft(validTo="2027-01-01", predecessorIds=[ids["monthly"]])
    _post(author, versions, {**body, "predecessorIds": ["missing"]}, 404)
    _post(author, versions, {**body, "validTo": "2026-11-01"}, 422)
    draft = _post(author, versions, {**body, "position": "C13"}, 201)
    assert draft["predecessorIds"] == [ids["monthly"]]
    approved = _act(review, _act(author, draft, "submit"), "approve")
    _act(publish, approved, "publish", 409)
    rejected = _act(review, approved, "reject")
    edit = author.put(versions + "/" + draft["versionId"], json={**body, "revision": rejected["revision"]})
    assert edit.status_code == 200, edit.text
    approved = _act(review, _act(author, edit.json()["data"], "submit"), "approve")
    with factory() as db:
        db.get(Column, "a1customer").column_name = "renamed"
        db.commit()
    _act(publish, approved, "publish", 409)
    assert reader.get(path + "/" + ids["monthly"], params={"period": NOV}).status_code == 404
    assert _get(reader, path + "/" + ids["monthly"], period=SEP)["data"]["version"] == 1
    with factory() as db:
        db.get(Column, "a1customer").column_name = "customer"
        db.commit()
    active = _act(publish, approved, "publish")
    assert _get(reader, path, period="2026-12-31")["total"] == 3
    assert _get(reader, path, period="2027-01-01")["total"] == 2
    _post(author, versions, _draft(baseVersionId=active["versionId"], validFrom="2026-12-01"), 409)
    with factory() as db:
        db.get(AssetScope, "a1").department_id = "a2"
        db.commit()
    assert _get(reader, path, period=NOV)["total"] == 0
    assert _get(author, versions, departmentId="a1")["total"] == 0


def test_cancelled_schedule_replaced_at_earlier_date_with_audited_history(directory, factory):
    from scripts import native_operations

    clients, _ = directory
    author, review, publish = (clients[k + "_admin"] for k in ("author", "review", "publish"))
    reader = clients["reader"]
    versions = ADMIN + "/versions"

    def release(**kwargs):
        row = _post(author, versions, _draft(**kwargs), 201)
        return _act(publish, _act(review, _act(author, row, "submit"), "approve"), "publish")

    original = release(validFrom="2098-01-01", validTo="2098-12-01")
    path = PORTAL + "/items/" + original["itemId"]
    future = release(validFrom="2099-01-01", baseVersionId=original["versionId"])
    replacement = _draft(validFrom="2098-12-01", baseVersionId=future["versionId"])
    _post(author, versions, replacement, 409)
    _act(publish, future, "withdraw")
    assert reader.get(path, params={"period": "2099-01-01"}).status_code == 404
    # Cancellation must not defeat the predecessor's explicit end date.
    _post(author, versions, {**replacement, "validFrom": "2098-11-30"}, 409)
    draft = _post(author, versions, replacement, 201)
    pending = _act(review, _act(author, draft, "submit"), "approve")
    before = _get(reader, path, period="2098-11-30")["data"]
    assert before["version"] == 1
    assert reader.get(path, params={"period": "2099-01-01"}).status_code == 404
    _act(publish, pending, "publish")
    assert _get(reader, path, period="2098-12-01")["data"]["version"] == 3
    assert _get(reader, path, period="2099-02-01")["data"]["version"] == 3
    assert reader.get(path, params={"period": "2099-02-01", "asOf": before["asOf"]}).status_code == 404
    events = _get(author, versions + "/" + future["versionId"] + "/decisions")["data"]
    assert [e["action"] for e in events][-2:] == ["withdraw", "supersede"]
    assert native_operations.run(factory)["status"] == "ok"


def test_report_withdrawal_after_effective_date_does_not_allow_backdating(directory):
    clients, _ = directory
    author, review, publish = (clients[k + "_admin"] for k in ("author", "review", "publish"))
    versions = ADMIN + "/versions"
    first = _post(author, versions, _draft(validFrom="2000-01-01"), 201)
    _act(publish, _act(review, _act(author, first, "submit"), "approve"), "publish")
    second = _post(author, versions, _draft(validFrom="2001-01-01", baseVersionId=first["versionId"]), 201)
    active = _act(publish, _act(review, _act(author, second, "submit"), "approve"), "publish")
    _act(publish, active, "withdraw")
    path = PORTAL + "/items/" + first["itemId"]
    assert clients["reader"].get(path, params={"period": "2001-01-01"}).status_code == 404
    _post(author, versions, _draft(validFrom="2000-12-31", baseVersionId=second["versionId"]), 409)
