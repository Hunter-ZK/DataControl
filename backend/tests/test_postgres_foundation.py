"""Run via scripts/check_postgres.py only. No real data."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import secrets
import os
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.organization import lock_tenant
from backend.app.core import knowledge_epoch, shared_login_limit, scoped_permissions
from backend.app.db.models import Dataset, User, Catalog
from backend.app.db.organization_models import AssetScope, Tenant, Department

URL = os.getenv("DATACONTROL_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not URL, reason="requires disposable PostgreSQL test schema")


@pytest.fixture(scope="module")
def pg():
    from sqlalchemy.engine import make_url
    target = make_url(URL)
    assert target.drivername == "postgresql+psycopg" and target.database.startswith("dc_test_")
    assert target.host in {"127.0.0.1", "localhost", "::1"}
    engine = create_engine(URL)
    with engine.connect() as conn:
        assert conn.scalar(text("select current_schema()")).startswith("dc_case_")
        assert conn.scalar(text("select version_num from alembic_version")) == "20261229_0033"
    try:
        yield engine
    finally:
        engine.dispose()


def test_transactional_epoch_and_tenant_constraints(pg):
    with Session(pg) as db:
        before = knowledge_epoch.current(db)
        db.add_all([Tenant(id=t, name=t) for t in ("u1", "u2")])
        db.add(Catalog(catalog_code="fc", catalog_name="fixture"))
        db.flush()
        for t in ("u1", "u2"):
            db.add(Department(id=t, tenant_id=t, name=t))
            db.add(Dataset(asset_id=t, table_name="shared", owner_tenant_id=t, biz_name=t,
                           workspace_code="w", layer_code="ODS", catalog_code="fc"))
        db.flush()
        assert knowledge_epoch.current(db) > before
        with pytest.raises(IntegrityError), db.begin_nested():
            db.add(AssetScope(dataset_id="u1", tenant_id="u2", department_id="u2"))
            db.flush()
        db.rollback()
        assert knowledge_epoch.current(db) == before


def test_migrated_business_task_admission(pg, monkeypatch):
    """Use the Alembic schema before organization fixtures add tenants."""
    from backend.app.agent import business_tasks as tasks, run_grants
    from backend.tests.test_business_tasks import result

    monkeypatch.setenv("DATACONTROL_AGENT_POSTGRES", "1")
    monkeypatch.delenv("DATACONTROL_SCOPED_PILOT", raising=False)
    with pg.connect() as conn, Session(conn, expire_on_commit=False, join_transaction_mode="create_savepoint") as db:
        conn.begin()  # Session commits release savepoints. Connection close rolls back the legacy user.
        owner = User(username="task_owner", display_name="Synthetic")
        db.add(owner)
        db.commit()
        revision = knowledge_epoch.current(db)
        assert revision > 0
        task = tasks.create(db, owner.id, str(uuid4()), "fixture")
        claim = tasks.claim(db)
        assert claim and claim["taskId"] == task.id
        identity = dict(run_id=str(uuid4()), model_mode="local-deepseek", task_tier="multi")
        token = run_grants.issue(db, user_id=owner.id, purpose="business", resource_id=task.id,
                                 fence=claim["fence"], **identity)
        assert run_grants.activate(db, token, **identity)["knowledgeRevision"] == revision
        assert run_grants.heartbeat(db, token)["runId"] == identity["run_id"]
        run_grants.revoke(db, token)
        with pytest.raises(run_grants.GrantDenied):
            run_grants.verify(db, token, require_active=True)
        tasks.publish_draft(db, task.id, claim["fence"], result(knowledgeRevision=revision))
        assert tasks.owned(db, owner.id, task.id).status == "waiting_review"


def test_organization_writer_serialization(pg):
    with Session(pg) as db:
        db.add(Tenant(id="lock", name="lock"))
        db.add(User(username="operator", display_name="Operator", role="ADMIN", status="ENABLED"))
        db.commit()
    barrier = Barrier(2)

    def append_to_name():
        with Session(pg) as db:
            actor = db.scalar(select(User).where(User.username == "operator"))
            barrier.wait(timeout=10)
            lock_tenant(db, actor, "lock")
            db.get(Tenant, "lock").name += "-x"
            db.commit()

    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(lambda _: append_to_name(), range(2)))
    with Session(pg) as db:
        assert db.get(Tenant, "lock").name == "lock-x-x"
        scoped_permissions.initialize_roles(db, "lock")
        db.commit()


def test_distributed_account_limit(pg, monkeypatch):
    monkeypatch.setattr(shared_login_limit, "WINDOW", 86400)

    def attempt(i):
        with Session(pg) as db:
            return shared_login_limit.admit(db, f"origin-{i}", "fixture")

    with ThreadPoolExecutor(max_workers=6) as executor:
        assert sum(executor.map(attempt, range(16))) == shared_login_limit.ACCOUNT_LIMIT


def test_shared_exit_many_accounts(pg, monkeypatch):
    monkeypatch.setattr(shared_login_limit, "WINDOW", 86400)
    with Session(pg) as db:
        assert all(shared_login_limit.admit(db, "nat", f"user{i}", shared_exit=True)
                   for i in range(50))
        assert all(shared_login_limit.admit(db, "nat", "one", shared_exit=True)
                   for _ in range(10))
        assert not shared_login_limit.admit(db, "nat", "one", shared_exit=True)


@pytest.fixture
def staged_api(pg, monkeypatch):
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import sessionmaker
    import backend.app.main as main
    from backend.app.api.assets import get_db
    from backend.app.core import access_policy, portal_runtime
    from backend.app.core.security import hash_password

    # Test isolated schema via a session override. Validate the deployment URL
    # separately because runtime configuration forbids custom search paths.
    factory = sessionmaker(pg, expire_on_commit=False)
    monkeypatch.setattr(main, "SessionLocal", factory)

    def get_session():
        with factory() as db:
            yield db

    monkeypatch.setitem(main.app.dependency_overrides, get_db, get_session)
    monkeypatch.setattr(access_policy, "ENV", "staging")
    monkeypatch.setattr(portal_runtime, "DATABASE_URL", str(make_url(URL).set(query={})))
    admin = "https://admin.example.invalid"
    for name, value in (("STAGING_PORTAL", "1"), ("SCOPED_PILOT", "1"),
                        ("PORTAL_ORIGIN", "https://portal.example.invalid"), ("ADMIN_ORIGIN", admin)):
        monkeypatch.setenv("DATACONTROL_" + name, value)
    password = secrets.token_urlsafe(30)
    with factory() as db:
        user = db.scalar(select(User).where(User.username == "stage_operator"))
        if user is None:
            user = User(username="stage_operator", display_name="Operator", role="ADMIN", status="ENABLED")
            db.add(user)
        user.password_hash = hash_password(password)
        db.commit()
    return main, factory, admin, password


def test_staging_https_and_postgres_session(staged_api):
    from fastapi.testclient import TestClient
    main, factory, admin, password = staged_api
    headers = {"Origin": admin, "X-DataControl-Client": "browser"}
    login = "/api/v1/admin/auth/login"
    payload = {"username": "stage_operator", "password": password, "transport": "cookie"}
    with TestClient(main.app, base_url=admin) as client:
        assert client.get("https://portal.example.invalid/ready").status_code == 200
        assert client.post(login, json=payload).status_code == 403
        response = client.post(login, headers=headers, json=payload)
        assert response.status_code == 200, response.text
        assert "Secure" in response.headers["set-cookie"]
        assert "HttpOnly" in response.headers["set-cookie"]
        prefix = "/api/v1/admin/organization"
        assert client.post(prefix + "/tenants", headers=headers, json={"name": "Test unit"}).status_code == 201
        assert client.get(prefix + "/context").status_code == 200
        assert client.post("/api/v1/admin/auth/logout", headers=headers).status_code == 200
        assert client.get(prefix + "/context").status_code == 401


def test_shared_exit_50_cookie_sessions(staged_api):
    """One ASGI process, private schema, synthetic clients. No proxy or live load claim."""
    import httpx
    from backend.app.core.security import hash_password
    from backend.app.db.models import Column
    from backend.app.db.organization_models import Membership, RoleBinding

    main, factory, _, _ = staged_api
    origin = "https://portal.example.invalid"
    password = secrets.token_urlsafe(30)
    digest = hash_password(password)
    with factory() as db:
        db.add_all([Tenant(id="burst", name="Test burst"),
                    Catalog(catalog_code="burst", catalog_name="Synthetic")])
        db.flush()
        db.add(Department(id="burst", name="Synthetic", tenant_id="burst"))
        scoped_permissions.initialize_roles(db, "burst")
        db.add(Dataset(asset_id="target", table_name="synthetic", owner_tenant_id="burst",
                       workspace_code="w", catalog_code="burst", layer_code="ODS", biz_name="Synthetic"))
        db.flush()
        db.add(Column(asset_id="field", column_name="region_id", cn_name="地区编号",
                      data_type="STRING", ordinal_no=1, dataset_id="target"))
        db.add(AssetScope(dataset_id="target", tenant_id="burst", department_id="burst"))
        for i in range(50):
            user = User(username=f"synthetic_{i}", role="SCOPED", display_name="Fixture", password_hash=digest)
            db.add(user)
            db.flush()
            db.add(Membership(user_id=user.id, tenant_id="burst"))
            db.flush()
            db.add(RoleBinding(id=str(i), tenant_id="burst", user_id=user.id,
                               role_code="BASIC", department_id="burst"))
        db.commit()

    async def journey(i):
        transport = httpx.ASGITransport(app=main.app, client=("192.0.2.8", 1234))
        headers = {"Origin": origin, "X-DataControl-Client": "browser"}
        async with httpx.AsyncClient(transport=transport, base_url=origin, headers=headers) as client:
            data = {"username": f"synthetic_{i}", "password": password, "transport": "cookie"}
            res = await client.post("/api/v1/auth/login", json=data)
            assert res.status_code == 200
            old = res.cookies["dc_session"]
            path = "/api/v1/scoped/datasets"
            rows = await client.get(path, params={"q": "region_id"})
            assert rows.status_code == 200 and rows.json()["total"] == 1
            assert rows.json()["data"][0]["assetId"] == "target"
            assert (await client.post("/api/v1/auth/logout")).status_code == 200
            stale = await client.get(path, headers={"Cookie": "dc_session=" + old})
            assert stale.status_code == 401

    async def run():
        async with main.lifespan(main.app):
            await asyncio.gather(*(journey(i) for i in range(50)))

    asyncio.run(run())
