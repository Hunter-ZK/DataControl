"""Desktop metadata is exercised through the same scoped readers and governance as pilot users."""
from collections import Counter

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker

import backend.app.main  # noqa: F401  # Register the complete application schema.
from backend.app.api import organization, scoped_assets as assets, scoped_knowledge as knowledge
from backend.app.core import access_policy, auth_sessions, scoped_permissions as policy
from backend.app.db.application_models import AuthSession
from backend.app.db.models import Base, Column, Dataset, TableLineage, User
from backend.app.db.organization_models import ScopedKnowledgeRule
from backend.app.demo_directory import seed_directory
from scripts.native_operations import run


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "1")
    engine = create_engine("sqlite://")
    factory = sessionmaker(engine, expire_on_commit=False)
    try:
        Base.metadata.create_all(engine)
        with factory.begin() as db:
            db.execute(text("PRAGMA foreign_keys=ON"))
            info = seed_directory(db, "fixture-hash")
        with factory() as db:
            yield db, factory, info
    finally:
        engine.dispose()


def test_seed_counts_match_database_and_refuses_existing_data(demo):
    db, factory, info = demo
    assert run(factory)["status"] == "ok"
    for model, key, expected in (
        (Dataset, "datasets", 204), (Column, "fields", 2098), (TableLineage, "lineage", 86),
        (User, "users", 10), (ScopedKnowledgeRule, "rules", 16),
    ):
        assert db.scalar(select(func.count()).select_from(model)) == info[key] == expected
    assert db.scalar(select(AuthSession)) is None
    assert not db.execute(text("PRAGMA foreign_key_check")).all()
    with pytest.raises(RuntimeError):
        seed_directory(db, "other-hash")
    assert db.get(User, 1).password_hash == "fixture-hash"


def test_seed_never_populates_staging(monkeypatch):
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        with sessionmaker(engine)() as db:
            monkeypatch.setattr(access_policy, "ENV", "staging")
            with pytest.raises(RuntimeError):
                seed_directory(db, "fixture-hash")
            assert db.scalar(select(User)) is None
    finally:
        engine.dispose()


def test_field_search_lineage_and_tenant_visibility(demo):
    db, _, info = demo

    def search(term, uid=1, offset=0):
        return assets.datasets(term, 50, offset, db.get(User, uid), db)

    assert search("")["total"] == info["readerDatasets"] == search("", 5)["total"] == 184
    assert [search(term)["total"] for term in info["queries"]] == [7, 1, 7, 100, 0]
    assert search("地区代码", offset=50)["data"][0]["bizName"] == "地区贷款 051"
    assert search("%")["data"][0]["matchedFields"][0]["columnName"] == "rate%growth"
    assert search("region")["data"][0]["assetId"] == "visible-099"
    assert search("region", 7)["data"][0]["assetId"] == "hidden-111"
    for uid, allowed, denied in ((6, "技术部专属", "乙单位专属"), (7, "乙单位专属", "技术部专属")):
        assert search(allowed, uid)["total"] == search("hidden-only", uid)["total"] == 10
        assert search(denied, uid)["total"] == search(allowed)["total"] == 0

    reader = db.get(User, 1)
    assert policy.knowledge_departments(db, 1) == set()
    assert ("a1", "agent:use") not in policy.grants(db, 5)
    rows = assets.direct_lineage("demo-green", 50, 0, reader, db)["data"]
    assert len(rows) == 4 and all("hidden" not in str(row) for row in rows)
    part = assets.direct_lineage("demo-green", 2, 0, reader, db)
    assert part["nextOffset"] == 2
    rest = assets.direct_lineage("demo-green", 2, part["nextOffset"], reader, db)
    assert rest["nextOffset"] is None
    assert part["data"] + rest["data"] == rows
    assert {row["evidence"] for row in rows} == {"CONFIRMED", "INFERRED"}
    assert search("", 8)["total"] == 0
    manager = db.get(User, 8)
    assert [org["id"] for org in organization.context(manager, db)["data"]["tenants"]] == ["a"]
    with pytest.raises(HTTPException) as denied:
        organization.detail("b", manager, db)
    assert denied.value.status_code == 404


def test_pending_knowledge_can_be_reviewed_and_published_without_leaking_drafts(demo):
    db, factory, _ = demo
    reader, reviewer, publisher = [db.get(User, i) for i in (1, 3, 4)]
    for actor in (reviewer, publisher):
        token = auth_sessions.issue(db, actor, audience="admin")
        actor._auth_session_digest = auth_sessions.token_digest(token)
    versions = knowledge.rules("a1", 0, reviewer, db)["data"]
    assert Counter(v["status"] for v in versions) == {
        "PUBLISHED": 12, "REJECTED": 1, "DRAFT": 1, "APPROVED": 1, "PENDING_REVIEW": 1,
    }
    draft = next(v for v in versions if v["status"] == "PENDING_REVIEW")
    assert draft["datasetId"] == "demo-deposit"

    def published():
        return assets.published_rules("demo-deposit", 0, reader, db)["data"]

    assert [v["version"] for v in published()] == [1]
    approved = knowledge.transition(draft["id"], knowledge.Transition(
        action="approve", revision=draft["revision"], note="复核节假日沿用上一营业日终值规则。"), reviewer, db)["data"]
    assert [v["version"] for v in published()] == [1]
    knowledge.transition(draft["id"], knowledge.Transition(
        action="publish", revision=approved["revision"]), publisher, db)
    assert [v["version"] for v in published()] == [2]
    assert run(factory)["status"] == "ok"


def test_scoped_catalog_counts_filters_and_field_lookup_never_include_other_departments(demo):
    db, _, info = demo
    reader, analyst = db.get(User, 1), db.get(User, 6)
    overview = assets.catalogs(reader, db)
    assert overview["datasets"] == info["readerDatasets"] == 184
    assert 0 < overview["fields"] < info["fields"]
    assert sum(row["total"] for row in overview["layers"]) == 184
    assert len(overview["data"]) == 13
    assert sum(row["total"] for row in overview["data"]) == 184
    other = assets.catalogs(analyst, db)
    assert other["data"] == [{"code": "test", "name": "地区贷款", "description": "", "total": 10}]
    assert other["fields"] * 2 + overview["fields"] == info["fields"]
    assert assets.catalogs(db.get(User, 8), db)["data"] == []
    assert not assets.datasets("", 20, 0, analyst, db, catalog="green")["data"]
    result = assets.datasets("green_balance", 20, 0, reader, db, catalog="green", layer="DWS")
    assert result["total"] and all(row["catalogCode"] == "green" and row["layerCode"] == "DWS"
                                   and row["workspaceCode"] for row in result["data"])


def test_full_scoped_detail_bindings_and_saved_tables_recheck_access(demo, monkeypatch):
    db, _, _ = demo
    monkeypatch.setenv("DATACONTROL_DESKTOP_FIXTURE", "1")
    actor = db.get(User, 1)
    key = "demo-green"
    row = assets.dataset(key, actor, db)["data"]
    assert row["grain"] and row["scheduleDesc"] and row["changes"]
    assert row["fieldLinks"] and "hidden" not in str(row)
    assert all(c["ordinalNo"] and c["standardNo"] for c in row["columns"])
    assert any(c["codeValues"] for c in row["columns"])
    for _ in range(2):
        assert assets.set_favorite(key, True, actor, db)["data"]["favorited"]
    assert [r["assetId"] for r in assets.favorites(actor, db)["data"]] == [key]
    assert assets.favorites(db.get(User, 5), db)["data"] == []
    db.get(Dataset, key).status = "OFFLINE"
    db.commit()
    assert assets.favorites(actor, db)["data"] == []
    for asset_id in (key, "hidden-101", "hidden-111"):
        with pytest.raises(HTTPException) as err:
            assets.set_favorite(asset_id, True, actor, db)
        assert err.value.status_code == 404
        with pytest.raises(HTTPException) as err:
            assets.dataset(asset_id, actor, db)
        assert err.value.status_code == 404
