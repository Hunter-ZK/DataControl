"""Exercise actual policy endpoints against synthetic SQLite data with foreign keys on."""
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from backend.app.api.agent_policy import router
from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.core import agent_policy as policy
from backend.app.db.agent_policy_models import AgentClassification, AgentToolGrant
from backend.app.db.models import Base, Catalog, Column, Dataset, User
from backend.app.db.organization_models import AssetScope, OrganizationAudit, RoleBinding
from backend.app.demo_directory import _accounts

ROOT = "/api/v1/admin/organization/tenants/a/agent-policy"
DEPT = ROOT + "/departments/a1"
MEMBER = DEPT + "/members/1"


@pytest.fixture()
def pilot(tmp_path, monkeypatch):
    for key in ("SCOPED_PILOT", "SCOPED_WORK", "SCOPED_GUIDANCE", "SCOPED_METRICS", "AGENT_V2"):
        monkeypatch.setenv("DATACONTROL_" + key, "1")
    for key in ("GUIDANCE", "WORK"):
        monkeypatch.delenv(f"DATACONTROL_{key}_COHORT", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'policy.db'}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def enable_fk(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as db:
        _accounts(db, "synthetic")
        db.add(User(id=90, username="independent", display_name="review", role="ADMIN", password_hash="synthetic"))
        db.add(Catalog(catalog_code="c", catalog_name="synthetic"))
        db.flush()
        for key, dept in (("table", "a1"), ("legacy", "a1"), ("other", "a2"), ("external", "b1")):
            db.add(Dataset(asset_id=key, table_name=key, biz_name=key, owner_tenant_id=dept[0],
                           workspace_code="w", layer_code="ODS", catalog_code="c"))
            db.flush()
            db.add(AssetScope(dataset_id=key, tenant_id=dept[0], department_id=dept))
            db.add(Column(asset_id=key + "-col", dataset_id=key, column_name="id", ordinal_no=1, data_type="int"))
        policy.seed_demo(db, ["table", "other"])
    app = FastAPI()
    app.include_router(router)
    actor = [8]

    def db_override():
        with factory() as db:
            yield db

    # Keep the identity attached to the request's database for org.lock_tenant.
    from fastapi import Depends

    def attached(db=Depends(get_db)):
        return db.get(User, actor[0])

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[get_current_user] = attached
    with TestClient(app) as client:
        yield factory, client, actor
    engine.dispose()


def _data(response):
    assert response.is_success, response.text
    return response.json()["data"]


def test_preview_uses_same_department_and_deny_by_default(pilot, monkeypatch):
    factory, client, actor = pilot
    preview = _data(client.get(MEMBER))
    assert preview["effective"]["tools"] == list(policy.TOOLS)
    assert preview["effective"]["datasets"] == {"table": "technical"}
    assert preview["effective"]["fields"] == {"table": ["table-col"]}
    assert {s["role"] for s in preview["sources"]} == {"BASIC", "AGENT"}
    assert client.get(ROOT.replace("tenants/a", "tenants/b")).status_code == 404
    assert client.get(MEMBER.replace("a1", "b1")).status_code == 404
    assert client.get(MEMBER.replace("members/1", "members/7")).status_code == 404
    assert client.get(DEPT + "/classifications?datasetId=external").status_code == 404
    for path in (MEMBER.replace("a1", "a2"), MEMBER.replace("members/1", "members/5")):
        assert not _data(client.get(path))["effective"]["tools"]
    actor[0] = 1
    assert client.get(ROOT).status_code == 404
    actor[0] = 8
    monkeypatch.setenv("DATACONTROL_GUIDANCE_COHORT", '[["a","a2"]]')
    assert set(_data(client.get(MEMBER))["effective"]["tools"]) == {
        "task", "technical", "sql_validate", "sql_generate", "draft"}
    monkeypatch.setenv("DATACONTROL_SCOPED_WORK", "0")
    assert _data(client.get(MEMBER))["effective"]["datasets"] == {}
    monkeypatch.setenv("DATACONTROL_AGENT_V2", "0")
    with factory() as db:
        assert not policy.access(db, 1, "a", "a1")["tools"]
    assert client.get(MEMBER).status_code == 404
    assert _data(client.get(ROOT)) == {"enabled": False}


def test_tool_change_expiry_and_reseed_preserve_revocation(pilot):
    factory, client, _ = pilot
    initial = _data(client.get(MEMBER))
    def save(tools, revision, **extra):
        return client.put(MEMBER, json={"tools": tools, "revision": revision, **extra})
    assert save(["sql_generate"], initial["revision"]).status_code == 422
    assert save(["export"], initial["revision"]).status_code == 422
    assert save(["guidance"], initial["revision"], expiresAt="2000-01-01T00:00:00Z").status_code == 422
    _data(save(["guidance"], initial["revision"]))
    assert save(["guidance"], initial["revision"]).status_code == 409
    business = _data(client.get(MEMBER))
    assert business["effective"]["datasets"] == {"table": "business"}
    assert business["effective"]["fields"] == {"table": []}
    _data(save([], business["revision"]))
    with factory.begin() as db:
        db.add(Column(asset_id="new", dataset_id="table", column_name="new", ordinal_no=2, data_type="int"))
        policy.seed_demo(db, ["table"])
        assert not db.get(AgentClassification, ("a", "a1", "table", "new"))
    revoked = _data(client.get(MEMBER))
    assert not revoked["configured"] and not revoked["effective"]["tools"]
    _data(save(list(policy.TOOLS), revoked["revision"]))
    assert _data(client.get(MEMBER))["effective"]["revision"] != initial["effective"]["revision"]
    with factory.begin() as db:
        db.get(AgentToolGrant, ("a", "a1", 1)).expires_at = datetime(2001, 1, 1)
    assert not _data(client.get(MEMBER))["effective"]["tools"]


def test_restricted_field_needs_separate_time_limited_review(pilot):
    factory, client, actor = pilot
    url = DEPT + "/classifications"
    field = _data(client.get(url + "?datasetId=table"))[0]
    _data(client.put(url, json={**field, "level": "restricted"}))
    assert _data(client.get(MEMBER))["effective"]["fields"] == {"table": []}
    restricted = _data(client.get(url + "?datasetId=table"))[0]
    assert client.put(url, json={**restricted, "level": "technical"}).status_code == 409
    body = {k: restricted[k] for k in ("datasetId", "fieldId", "revision")}
    body["expiresAt"] = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    path = MEMBER + "/exceptions"
    key = _data(client.post(path, json=body))["id"]
    decision = path + "/" + key
    assert client.post(decision, json={"action": "approve"}).status_code == 403
    actor[0] = 90
    _data(client.post(decision, json={"action": "approve"}))
    assert _data(client.get(MEMBER))["effective"]["fields"] == {"table": ["table-col"]}
    _data(client.post(decision, json={"action": "revoke"}))
    assert _data(client.get(MEMBER))["effective"]["fields"] == {"table": []}
    with factory() as db:
        assert db.get(AssetScope, "table").department_id == "a1"
        assert not db.get(AgentClassification, ("a", "a1", "legacy", ""))


def test_profile_is_reviewed_reversible_and_does_not_grant_tools(pilot):
    factory, client, actor = pilot
    path = ROOT + "/profiles"
    baseline = _data(client.get(ROOT))["profiles"]
    assert len(baseline) == 6
    initial = _data(client.get(MEMBER))["effective"]
    proposal = {"key": "business", "baseVersion": 1, "focus": "auditor", "layout": "checks",
                "exampleKey": "evidence"}
    assert client.post(path, json={**proposal, "instruction": "raw text"}).status_code == 422
    key = _data(client.post(path, json=proposal))["id"]
    assert client.post(path, json=proposal).status_code == 409
    assert _data(client.get(ROOT))["profiles"] == baseline
    assert client.post(path + "/" + key, json={"action": "approve"}).status_code == 403
    actor[0] = 90
    _data(client.post(path + "/" + key, json={"action": "approve"}))
    current = _data(client.get(ROOT))["profiles"][0]
    assert current["version"] == 2 and current["instruction"] != baseline[0]["instruction"]
    updated = _data(client.get(MEMBER))["effective"]
    assert updated["tools"] == initial["tools"] and updated["revision"] != initial["revision"]
    restore = _data(client.post(path, json={"key": "business", "baseVersion": 2, "restoreVersion": 1}))["id"]
    assert _data(client.get(ROOT))["profiles"][0] == current
    actor[0] = 8
    _data(client.post(path + "/" + restore, json={"action": "approve"}))
    assert _data(client.get(ROOT))["profiles"][0] == {**baseline[0], "version": 3}
    with factory() as db:
        assert {r.object_id for r in db.scalars(select(OrganizationAudit))} == {key, restore}


def test_role_regrant_does_not_resurrect_prior_revision(pilot):
    factory, client, _ = pilot
    orig = _data(client.get(MEMBER))["effective"]
    with factory.begin() as db:
        row = db.get(RoleBinding, "reader-AGENT")
        db.delete(row)
    assert _data(client.get(MEMBER))["effective"]["tools"] == []
    with factory.begin() as db:
        db.add(RoleBinding(id="reader-AGENT", role_code="AGENT", tenant_id="a", department_id="a1", user_id=1))
        db.add(OrganizationAudit(tenant_id="a", actor_id=8, action="ROLE_BIND",
                                 object_id="reader-AGENT", created_at=datetime(2026, 1, 1)))
    restored = _data(client.get(MEMBER))["effective"]
    assert restored["tools"] == orig["tools"] and restored["revision"] != orig["revision"]


def test_synthetic_checker_is_independent_and_legacy_accounts_are_preserved(pilot):
    from backend.app.demo_directory import ensure_policy_checker
    factory, client, actor = pilot
    with factory.begin() as db:
        assert ensure_policy_checker(db, "synthetic")
        assert not ensure_policy_checker(db, "never-replace")
        checker = db.scalar(select(User).where(User.username == "policy_checker"))
        assert checker.password_hash == "synthetic"
        assert db.get(User, 8).username == "manager"
        actor[0] = checker.id
        assert not policy.access(db, checker.id, "a", "a1")["tools"]
    assert _data(client.get(ROOT))["actorId"] == checker.id
    assert client.get(ROOT.replace("tenants/a", "tenants/b")).status_code == 404


def test_additive_upgrade_preserves_unclassified_catalog(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys
    from pathlib import Path
    from contextlib import closing

    path = tmp_path / "legacy.db"
    env = dict(os.environ, DATACONTROL_ENV="test", DATACONTROL_DATABASE_URL="sqlite:///" + path.as_posix())
    root = Path(__file__).resolve().parents[2]

    def migrate(target):
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", target], cwd=root, env=env, check=True)

    migrate("20261225_0030")
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            INSERT INTO sys_tenant VALUES ('a','A','ENABLED');
            INSERT INTO sys_department VALUES ('a1','a','A1');
            INSERT INTO ast_catalog(catalog_code,catalog_name) VALUES ('c','test');
            INSERT INTO ast_dataset(asset_id,table_name,biz_name,workspace_code,layer_code,catalog_code,
                                    status,is_common,updated_at,owner_tenant_id)
              VALUES ('legacy','name','title','w','ODS','c','ONLINE',0,CURRENT_TIMESTAMP,'a');
            INSERT INTO sys_asset_scope VALUES ('legacy','a','a1');
        """)
    migrate("20261227_0031")
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT * FROM sys_asset_scope").fetchall() == [("legacy", "a", "a1")]
        for name in ("classification", "restricted_approval", "tool_grant", "profile_version"):
            assert db.execute("SELECT count(*) FROM sys_agent_" + name).fetchone() == (0,)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
