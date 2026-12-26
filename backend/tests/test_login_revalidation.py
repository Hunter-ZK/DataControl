"""Login must release the only connection and refuse stale authorization."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Response
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

from backend.app.api import auth
from backend.app.core import access_policy, scoped_permissions, security
from backend.app.db.application_models import AuthSession, LoginThrottleBucket
from backend.app.db.models import Base, User
from backend.app.db.organization_models import Membership, RoleBinding, Tenant


@pytest.fixture
def account(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'login.db'}", poolclass=QueuePool,
                           pool_size=1, max_overflow=0, pool_timeout=0.2)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(access_policy, "ENV", "test")
    with factory.begin() as db:
        db.add_all([User(id=1, username="operator", role="SCOPED", display_name="Synthetic",
                         password_hash="fixture-only"), Tenant(id="t", name="Test")])
        db.flush()
        scoped_permissions.initialize_roles(db, "t")
        db.add(Membership(user_id=1, tenant_id="t"))
        db.flush()
        db.add(RoleBinding(id="r", tenant_id="t", user_id=1, role_code="UNIT_ADMIN"))
    try:
        yield engine, factory
    finally:
        engine.dispose()


def login(factory, name="operator", password="test-only-password", audience="portal"):
    payload = auth.LoginRequest(username=name, password=password)
    request = SimpleNamespace(client=SimpleNamespace(host="test"))
    with factory() as db:
        return auth._login(payload, request, Response(), db, audience=audience)


def test_verification_and_legacy_upgrade_release_connection(account, monkeypatch):
    engine, factory = account
    secret = "test-only-password"
    with factory.begin() as db:
        db.get(User, 1).password_hash = security._legacy_hash(secret)
    seen = []

    def verify(value, encoded):
        assert engine.pool.checkedout() == 0
        seen.append("verify")
        return security.verify_password(value, encoded)

    def upgrade(value):
        assert engine.pool.checkedout() == 0
        seen.append("upgrade")
        return security.hash_password(value)

    monkeypatch.setattr(auth, "verify_password", verify)
    monkeypatch.setattr(auth, "hash_password", upgrade)
    assert login(factory)["data"]["user"]["orgManage"]
    assert seen == ["verify", "upgrade"]
    with factory() as db:
        assert db.get(User, 1).password_hash.startswith("$argon2id$")
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 1


@pytest.mark.parametrize(("change", "status"), [
    ("password", 401), ("disable", 401), ("role", 401), ("rename", 401),
    ("tenant_disable", 403), ("membership", 403), ("must_change", 403),
    ("revoke_portal", 403), ("revoke_admin", 403),
])
def test_concurrent_change_refuses_session(account, monkeypatch, change, status):
    engine, factory = account

    def verify(*_):
        assert engine.pool.checkedout() == 0
        # A second transaction commits while the credential is being checked.
        with factory.begin() as other:
            if change == "password":
                other.get(User, 1).password_hash = "replacement"
            elif change == "disable":
                other.get(User, 1).status = "DISABLED"
            elif change == "role":
                other.get(User, 1).role = "ADMIN"
            elif change == "rename":
                other.get(User, 1).username = "newname"
            elif change == "tenant_disable":
                other.get(Tenant, "t").status = "DISABLED"
            elif change == "membership":
                other.delete(other.get(Membership, 1))
            elif change == "must_change":
                other.get(Membership, 1).must_change_password = True
            else:
                other.delete(other.get(RoleBinding, "r"))
        return True

    monkeypatch.setattr(auth, "verify_password", verify)
    monkeypatch.setattr(auth, "hash_password", lambda _: "must-not-commit")
    with pytest.raises(HTTPException) as denied:
        login(factory, audience="admin" if change == "revoke_admin" else "portal")
    assert denied.value.status_code == status
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(AuthSession)) == 0
        assert db.get(User, 1).password_hash == ("replacement" if change == "password" else "fixture-only")


def test_missing_user_still_consumes_admission_and_dummy_work(account, monkeypatch):
    engine, factory = account
    monkeypatch.setattr(access_policy, "ENV", "development")
    monkeypatch.setattr(auth.login_throttle, "_attempts", auth.login_throttle.OrderedDict())
    monkeypatch.setattr(auth.shared_login_limit, "ACCOUNT_LIMIT", 1)
    monkeypatch.setattr(auth.shared_login_limit.time, "time", lambda: 3000)
    calls = []

    def verify(value, encoded):
        assert engine.pool.checkedout() == 0
        calls.append(encoded)
        return False

    monkeypatch.setattr(auth, "verify_password", verify)
    for status in (401, 429):
        with pytest.raises(HTTPException) as denied:
            login(factory, name="unknown")
        assert denied.value.status_code == status
    assert calls == [auth._DUMMY_HASH]
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(LoginThrottleBucket)) == 2
