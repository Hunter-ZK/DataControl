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
