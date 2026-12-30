"""Real commits and independent DB sessions for workers, API clients and reviewers."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

import backend.app.main as main
from backend.app.api.assets import get_db
from backend.app.core import access_policy, auth_sessions, scoped_permissions, work_analysis, work_queue as work
from backend.app.db.application_models import AuditLog, KnowledgeEpoch
from backend.app.db.models import Base, Catalog, Column, Dataset, User
from backend.app.db.organization_models import AssetScope, Department, Membership, RoleBinding, Tenant
from backend.app.db.report_models import ReportVersion
from backend.app.db.work_models import WorkArtifact, WorkItem
from backend.tests.test_scoped_reports import seed_report_demo

URL = "/api/v1/scoped/work"
PG = os.getenv("DATACONTROL_TEST_POSTGRES_URL")


@pytest.fixture(params=["sqlite", "postgresql"] if PG else ["sqlite"])
def sessions(request, tmp_path):
    # Real multi-session commits cannot be isolated with a single transaction.
    if request.param == "postgresql":
        target = make_url(PG)
        assert target.drivername == "postgresql+psycopg"
        assert target.host in {"127.0.0.1", "localhost", "::1"} and target.database.startswith("dc_test_")
        parent = create_engine(target)
        schema = "dc_case_work_" + uuid4().hex
        with parent.begin() as conn:
            assert conn.scalar(text("SELECT current_schema()")).startswith("dc_case_")
            conn.execute(text("SELECT id FROM sys_scoped_work LIMIT 0"))
            conn.execute(text(f"CREATE SCHEMA {schema}"))
        engine = create_engine(target.update_query_dict({"options": "-csearch_path=" + schema}))
    else:
        engine = create_engine(f"sqlite:///{tmp_path / 'work.db'}")
    try:
        Base.metadata.create_all(engine)
        yield sessionmaker(engine, expire_on_commit=False)
    finally:
        engine.dispose()
        if request.param == "postgresql":
            with parent.begin() as conn:
                conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
            parent.dispose()


@pytest.fixture
def setup(sessions, monkeypatch):
    users = [User(id=i, username=f"worker{i}", display_name="Reader", status="ENABLED", role="SCOPED")
             for i in (1, 2, 3)]
    with sessions() as db:
        db.add_all([*users, Tenant(id="t", name="Unit"), Catalog(catalog_code="test", catalog_name="Test"),
                    KnowledgeEpoch(id=1, revision=1)])
        db.flush()
        db.add_all([Membership(user_id=u.id, tenant_id="t") for u in users])
        db.add_all([Department(id=d, name=d, tenant_id="t") for d in ("d", "other")])
        scoped_permissions.initialize_roles(db, "t")
        for user in users:
            for code in ("BASIC", "AGENT"):
                dept = "other" if user.id == 3 and code == "AGENT" else "d"
                db.add(RoleBinding(id=f"{code}{user.id}", user_id=user.id, tenant_id="t",
                                   role_code=code, department_id=dept))
        db.add(Dataset(asset_id="target", table_name="loans", biz_name="贷款", workspace_code="ws",
                       layer_code="ODS", catalog_code="test", owner_tenant_id="t"))
        db.flush()
        db.add(AssetScope(dataset_id="target", tenant_id="t", department_id="d"))
        for i, name in enumerate(("region", "amount", "customer_id")):
            db.add(Column(asset_id=f"field{i}", dataset_id="target", column_name=name,
                          data_type="INT", ordinal_no=i))
        tokens = [auth_sessions.issue(db, user) for user in users]

    def override():
        with sessions() as db:
            yield db

    monkeypatch.setattr(main, "SessionLocal", sessions)
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "1")
    monkeypatch.setenv("DATACONTROL_SCOPED_WORK", "1")
    monkeypatch.setitem(main.app.dependency_overrides, get_db, override)
    clients = [TestClient(main.app, headers={"Authorization": f"Bearer {token}"}) for token in tokens]
    try:
        yield (*clients, sessions)
    finally:
        for client in clients:
            client.close()


def key():
    return str(uuid4())


def body(**options):
    return {"requestKey": key(), "kind": "extraction", "datasetId": "target", "question": "想查看贷款金额",
            "fields": ["amount"], **options}


def ok(response):
    assert response.is_success, response.text
    return response.json()["data"]


def change(client, row, action, **opts):
    return client.post(f"{URL}/{row['id']}/decisions", json={"action": action, "version": row["version"],
                                                              "requestKey": key(), **opts})


def test_scope_confirmation_and_replay(setup, monkeypatch):
    client, peer, split, factory = setup
    monkeypatch.delenv("DATACONTROL_SCOPED_WORK")
    assert client.get(URL).status_code == 404
    monkeypatch.setenv("DATACONTROL_SCOPED_WORK", "1")
    assert split.get(URL).status_code == 403
    assert client.post(URL, json=body(datasetId="none")).status_code == 404
    initial = body(fields=[])
    row = ok(client.post(URL, json=initial))
    assert row["status"] == "awaiting_input"
    assert ok(client.post(URL, json=initial)) == row
    assert client.post(URL, json={**initial, "fields": ["amount"]}).status_code == 409
    path = URL + "/" + row["id"]
    assert ok(peer.get(URL)) == []
    assert peer.get(path).status_code == 404
    assert change(peer, row, "cancel").status_code == 404
    assert change(client, row, "revise", fields=["secret"]).status_code == 422
    queued = ok(change(client, row, "revise", fields=["amount"]))
    assert queued["status"] == "queued" and queued["revision"] == 2
    assert work.run_once(factory) == "awaiting_review"
    assert change(client, queued, "approve").status_code == 409
    review = ok(client.get(path + "?after=2"))
    assert [e["seq"] for e in review["events"]] == [3, 4]
    assert review["result"]["sqlExecuted"] is False
    assert review["result"]["sql"] == "SELECT `amount` FROM `loans`"
    assert review["result"]["mappings"][0]["field"] == "amount"
    request_key = key()
    final = ok(change(client, review, "approve", requestKey=request_key))
    assert final["status"] == "completed"
    assert ok(change(client, review, "approve", requestKey=request_key)) == final
    assert change(client, review, "cancel", requestKey=request_key).status_code == 409
    assert len(ok(client.get(URL))) == 1
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "WORK_COMPLETED")) == 1
    monkeypatch.setattr(access_policy, "ENV", "production")
    with pytest.raises(HTTPException) as err:
        work.run_once(factory)
    assert err.value.status_code == 404


def test_private_reminders_page_before_slicing(setup):
    client, peer, split, _ = setup
    ids = {ok(client.post(URL, json=body(fields=[])))["id"] for _ in range(2)}
    # The most recent task is queued and must not hide earlier actionable ones.
    ok(client.post(URL, json=body()))
    query = {"reminders": "true", "limit": 1}
    pages = [ok(client.get(URL, params={**query, "offset": start})) for start in range(3)]
    assert pages[-1] == [] and {page[0]["id"] for page in pages[:2]} == ids
    assert set(pages[0][0]) == {"id", "kind", "status", "revision", "updatedAt"}
    assert ok(peer.get(URL, params=query)) == []
    assert split.get(URL, params=query).status_code == 403


def test_two_workers_crash_recovery_and_cancel(setup):
    client, _, _, factory = setup
    ids = {ok(client.post(URL, json=body()))["id"] for _ in range(2)}

    def claim(_=None):
        with factory() as db:
            return work.claim(db)

    with ThreadPoolExecutor(max_workers=2) as pool:
        old, live = pool.map(claim, range(2))
    assert {old.task_id, live.task_id} == ids and claim() is None
    with factory() as db:
        db.get(WorkItem, old.task_id).lease_until = auth_sessions.now() - timedelta(seconds=3)
        db.commit()
    newer = claim()
    assert newer.task_id == old.task_id and newer.fence > old.fence
    job = ok(client.get(URL + "/" + live.task_id))
    assert ok(change(client, job, "cancel"))["status"] == "cancelled"
    result = work_analysis.analyze(newer.plan, newer.source)
    with factory() as db:
        assert work.finish(db, newer, result) == "awaiting_review"
    for expired in (old, live, newer):
        with factory() as db, pytest.raises(HTTPException) as err:
            work.finish(db, expired, result)
        assert err.value.status_code == 409
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(WorkArtifact)) == 1


def test_duplicate_admission_quota_failure_budget_and_sweep(setup, monkeypatch):
    client, _, _, factory = setup
    monkeypatch.setattr(work, "MAX_USER", 1)
    request = body()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = list(pool.map(lambda _: ok(client.post(URL, json=request)), range(2)))
    assert jobs[0]["id"] == jobs[1]["id"]
    assert client.post(URL, json=body()).status_code == 429
    for state in ("queued", "queued", "failed"):
        with factory() as db:
            lease = work.claim(db)
            assert work.fail(db, lease) == state
            assert work.claim(db) is None
            db.get(WorkItem, lease.task_id).available_at = auth_sessions.now() - timedelta(seconds=1)
            db.commit()
    job = ok(client.get(URL + "/" + lease.task_id))
    retry = ok(change(client, job, "retry"))
    assert retry["revision"] == 2 and retry["attempt"] == 0
    assert work.run_once(factory) == "awaiting_review"
    with factory() as db:
        db.get(WorkItem, lease.task_id).updated_at = auth_sessions.now() - timedelta(days=8)
        db.commit()
        assert work.sweep(db) == 1
    assert ok(client.get(URL + "/" + lease.task_id))["status"] == "stale"
    assert ok(client.post(URL, json=body()))["status"] == "queued"


def test_revocation_and_regrant_require_new_review(setup):
    client, _, _, factory = setup
    path = URL + "/" + ok(client.post(URL, json=body()))["id"]
    assert work.run_once(factory) == "awaiting_review"
    pending = ok(client.get(path))
    ok(client.post(URL, json=body()))
    with factory() as db:
        lease = work.claim(db)
        db.delete(db.get(RoleBinding, "AGENT1"))
        db.commit()
        assert work.finish(db, lease, work_analysis.analyze(lease.plan, lease.source)) == "stale"
    assert client.get(path).status_code == 403
    with factory() as db:
        db.add(RoleBinding(id="replacement", user_id=1, tenant_id="t", role_code="AGENT", department_id="d"))
        db.commit()
    assert ok(client.get(path))["result"] is None
    assert change(client, pending, "approve").status_code == 409
    assert ok(change(client, pending, "retry"))["revision"] == 2
    assert work.run_once(factory) == "awaiting_review"
    with factory() as db:
        db.get(Column, "field0").cn_name = "新名称"
        db.commit()
    stale = ok(client.get(path))
    assert stale["status"] == "stale" and stale["result"] is None


def test_report_binding_and_withdrawal(setup):
    client, _, _, factory = setup
    with factory() as db:
        item = seed_report_demo(db, "t", "d", "target", "region", "customer_id", 1, 2, 3)["monthly"]
        db.commit()
    request = body(itemId=item, period="2026-09-30")
    assert client.post(URL, json=request).status_code == 422
    job = ok(client.post(URL, json={**request, "fields": ["region"]}))
    assert work.run_once(factory) == "awaiting_review"
    path = URL + "/" + job["id"]
    review = ok(client.get(path))
    assert "机构所在地" in str(review["result"]["evidence"])
    with factory() as db:
        version = db.scalar(select(ReportVersion).where(ReportVersion.item_id == item, ReportVersion.version == 1))
        version.status = "WITHDRAWN"
        version.withdrawn_at = auth_sessions.now()
        db.commit()
    assert ok(client.get(path))["result"] is None
    assert change(client, review, "approve").status_code == 409


def test_sql_structure_and_unsupported_input(setup):
    client, _, _, factory = setup
    sql = "SELECT region, SUM(amount) FROM loans "
    before = sql + "WHERE amount >= 10 GROUP BY region"
    after = sql + "GROUP BY region HAVING SUM(amount) >= 10"
    request = body(kind="sql_diff", fields=[], sqlBefore=before, sqlAfter=after)
    for invalid in ("SELECT * FROM loans", "SELECT missing FROM loans", "SELECT amount FROM other",
                    "DELETE FROM loans", before + ";" + after, sql + "WHERE region = 'private'",
                    "SELECT region FROM loans JOIN other USING (region)", "SELECT custom(amount) FROM loans",
                    "SELECT amount FROM loans -- text", "SELECT amount FROM loans LIMIT 4; DROP TABLE loans"):
        assert client.post(URL, json={**request, "sqlBefore": invalid}).status_code == 422
    assert ok(client.get(URL)) == []
    job = ok(client.post(URL, json=request))
    assert work.run_once(factory) == "awaiting_review"
    current = ok(client.get(URL + "/" + job["id"]))
    result = current["result"]
    assert result["sqlExecuted"] is False
    assert [d["stage"] for d in result["differences"]] == ["行过滤", "聚合后过滤"]
    assert "人工反例" in str(result["steps"]) and "14" in str(result["steps"])
    ok(change(client, current, "revise", sqlBefore=before, sqlAfter=before))
    assert work.run_once(factory) == "awaiting_review"
    assert ok(client.get(URL + "/" + job["id"]))["result"]["differences"] == []


def test_isolated_worker_processes_resume_persisted_jobs(setup):
    from pathlib import Path
    import subprocess
    import sys

    client, _, _, factory = setup
    tasks = [ok(client.post(URL, json=body()))["id"] for _ in range(2)]
    with factory() as db:
        target = db.get_bind().url.render_as_string(hide_password=False)

    def worker(_):
        result = subprocess.run([sys.executable, "scripts/scoped_worker.py", "--once"],
                                cwd=Path(__file__).resolve().parents[2], capture_output=True,
                                timeout=40, text=True,
                                env={**os.environ, "DATACONTROL_ENV": "test",
                                     "DATACONTROL_DATABASE_URL": target})
        assert result.returncode == 0, f"worker exit {result.returncode}: {result.stdout} {result.stderr}"
        return result.stdout.strip()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(worker, range(2))) == ["scoped work awaiting_review"] * 2
    for key_id in tasks:
        row = ok(client.get(URL + "/" + key_id))
        assert [event["status"] for event in row["events"]] == ["queued", "running", "awaiting_review"]
        assert row["attempt"] == 1 and row["result"]["sqlExecuted"] is False


def test_eight_withdrawn_reviews_free_quota_and_allow_idempotent_cancel(setup):
    client, peer, _, factory = setup
    with factory() as db:
        item = seed_report_demo(db, "t", "d", "target", "region", "customer_id", 1, 2, 3)["monthly"]
        db.commit()
    for _ in range(8):
        job = ok(client.post(URL, json=body(itemId=item, period="2026-09-30", fields=["region"])))
        assert work.run_once(factory) == "awaiting_review"
    assert client.post(URL, json=body()).status_code == 429
    with factory() as db:
        version = db.scalar(select(ReportVersion).where(ReportVersion.item_id == item, ReportVersion.version == 1))
        version.status, version.withdrawn_at = "WITHDRAWN", auth_sessions.now()
        db.commit()
    assert all(t["status"] == "stale" for t in ok(client.get(URL)))
    # No worker sweep runs between the withdrawal and admission.
    assert ok(client.post(URL, json=body()))["status"] == "queued"
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(WorkItem).where(WorkItem.status == "stale")) == 8
    task = ok(client.get(URL + "/" + job["id"]))
    assert task["canCancel"] and not task["result"] and not task["fields"]
    assert change(peer, task, "cancel").status_code == 404
    cancelled = ok(change(client, task, "cancel"))
    assert cancelled["status"] == "cancelled" and not cancelled["canCancel"]
    assert ok(change(client, task, "cancel")) == cancelled
    assert not cancelled["result"] and not cancelled["fields"]
    assert change(client, cancelled, "retry").status_code == 409


def test_sweep_under_changed_grants_fences_leases_without_touching_other_owners(setup, monkeypatch):
    client, peer, _, factory = setup
    first = ok(client.post(URL, json=body()))
    with factory() as db:
        lease = work.claim(db)
        assert lease.task_id == first["id"]
        db.delete(db.get(RoleBinding, "AGENT1"))
        db.commit()
    assert client.get(URL).status_code == 403
    monkeypatch.setattr(work, "MAX_TENANT", 1)
    second = ok(peer.post(URL, json=body()))
    assert second["status"] == "queued"
    with factory() as db:
        assert db.get(WorkItem, first["id"]).status == "stale"
        with pytest.raises(HTTPException) as rejected:
            work.finish(db, lease, work_analysis.analyze(lease.plan, lease.source))
        assert rejected.value.status_code == 409
    assert work.run_once(factory) == "awaiting_review"
    with factory() as db:
        assert work.sweep(db) == 0
        db.get(Column, "field0").cn_name = "新地区"
        db.commit()
        assert work.sweep(db) == 1
        assert work.sweep(db) == 0
    assert not ok(peer.get(URL + "/" + second["id"]))["result"]


def test_field_review_has_seven_explicit_gaps_even_after_approval(setup):
    client, _, _, factory = setup
    with factory() as db:
        item = seed_report_demo(db, "t", "d", "target", "region", "customer_id", 1, 2, 3)["monthly"]
        db.commit()
    job = ok(client.post(URL, json=body(fields=["region"], itemId=item, period="2026-09-30")))
    assert work.run_once(factory) == "awaiting_review"
    review = ok(client.get(URL + "/" + job["id"]))
    final = ok(change(client, review, "approve"))
    assert "字段定位已复核" in final["events"][-1]["message"]
    for row in [review, final]:
        result = row["result"]
        assert result["sqlExecuted"] is False and result["reviewScope"] == "fields_only"
        checks = result["reviewChecklist"]
        assert [c["label"] for c in checks] == ["度量", "日期", "单位", "过滤", "去重", "汇总", "空值"]
        assert all(c["gap"] for c in checks) and checks[1]["reference"] == "2026-09-30"
        assert checks[2]["reference"] == "万元"


def test_artifact_collection_rechecks_completed_items_before_delivery(setup):
    client, peer, split, factory = setup
    job = ok(client.post(URL, json=body()))
    assert work.run_once(factory) == "awaiting_review"
    review = ok(client.get(URL + "/" + job["id"]))
    assert not ok(client.get(URL, params={"bucket": "done"}))
    ok(change(client, review, "approve"))
    other = ok(client.post(URL, json=body(fields=[])))
    running = ok(client.post(URL, json=body()))
    query = {"bucket": "done", "limit": 1, "kind": "extraction"}
    records = ok(client.get(URL, params=query))
    assert len(records) == 1 and records[0]["id"] == job["id"]
    assert records[0]["sourceTable"] == "loans" and "result" not in records[0]
    assert ok(client.get(URL, params={"bucket": "active"}))[0]["id"] == running["id"]
    assert ok(client.get(URL, params={"bucket": "todo"}))[0]["id"] == other["id"]
    assert not ok(client.get(URL, params=query | {"kind": "sql_diff"}))
    assert not ok(peer.get(URL, params=query))
    assert split.get(URL, params=query).status_code == 403
    with factory() as db:
        db.get(Column, "field1").cn_name = "已修改"
        db.commit()
    assert not ok(client.get(URL, params=query))
    stale = ok(client.get(URL, params={"bucket": "todo"}))
    assert len(stale) == 3 and all(x["status"] == "stale" and "sourceTable" not in x for x in stale)
    assert all(x["question"] == "原任务依据已变化" for x in stale)


def test_history_cursor_skips_non_matching_tasks_and_keeps_scope(setup):
    client, _, _, _ = setup
    ids = {ok(client.post(URL, json=body(fields=[])))["id"] for _ in range(3)}
    ok(client.post(URL, json=body()))
    seen = set()
    cursor = 0
    for _ in range(3):
        page = client.get(URL, params={"bucket": "todo", "limit": 1, "offset": cursor}).json()
        seen.add(page["data"][0]["id"])
        cursor = page["nextOffset"]
    assert cursor is None and seen == ids
    assert client.get(URL, params={"bucket": "published"}).status_code == 422
