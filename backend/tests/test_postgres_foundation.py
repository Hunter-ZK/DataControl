"""Run via scripts/check_postgres.py only. No real data."""
from concurrent.futures import ThreadPoolExecutor
import os
from threading import Barrier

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
    engine = create_engine(URL)
    with engine.connect() as conn:
        assert conn.scalar(text("select current_schema()")).startswith("dc_case_")
        assert conn.scalar(text("select version_num from alembic_version")) == "20261224_0024"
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


def test_staging_https_and_postgres_session(pg, monkeypatch):
    from fastapi.testclient import TestClient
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
    password = "Synthetic-only-fixture-random-2026"
    with factory() as db:
        db.add(User(username="stage_operator", display_name="Operator", role="ADMIN",
                    status="ENABLED", password_hash=hash_password(password)))
        db.commit()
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
