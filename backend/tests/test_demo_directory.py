"""Desktop metadata is exercised through the same scoped readers and governance as pilot users."""
from collections import Counter

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, delete, event, func, select, text, update
from sqlalchemy.orm import sessionmaker

import backend.app.main  # noqa: F401  # Register the complete application schema.
from backend.app.api import organization, scoped_assets as assets, scoped_knowledge as knowledge
from backend.app.core import access_policy, auth_sessions, scoped_permissions as policy
from backend.app.db.application_models import AuthSession
from backend.app.db.lineage_models import ColumnLineage
from backend.app.db.models import Base, Column, Dataset, TableLineage, User
from backend.app.db.organization_models import ScopedKnowledgeRule
from backend.app.demo_detail import seed_lineage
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
        (Dataset, "datasets", 205), (Column, "fields", 2106), (TableLineage, "lineage", 86),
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

    assert search("")["total"] == info["readerDatasets"] == search("", 5)["total"] == 185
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
    assert overview["datasets"] == info["readerDatasets"] == 185
    assert 0 < overview["fields"] < info["fields"]
    assert sum(row["total"] for row in overview["layers"]) == 185
    assert len(overview["data"]) == 14
    assert sum(row["total"] for row in overview["data"]) == 185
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


def test_scoped_graph_has_all_columns_and_only_links_between_page_endpoints(demo):
    db, _, _ = demo
    actor = db.get(User, 1)
    key = "demo-green"
    calls = []

    def record(conn, cursor, statement, parameters, context, many):
        calls.append(statement)

    event.listen(db.get_bind(), "before_cursor_execute", record)
    try:
        graph = assets.direct_lineage(key, 100, 0, actor, db, True)
        count = len(calls)
        calls.clear()
        part = assets.direct_lineage(key, 1, 0, actor, db, True)
        assert len(calls) == count  # fixed cost, not one query per neighbor
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", record)
    assert graph["data"] == assets.direct_lineage(key, 100, 0, actor, db)["data"]
    assert part["nextOffset"] == 1
    assert len(part["nodes"]) == 2
    assert part["fieldLinks"] and all(
        (f["source"]["datasetId"], f["target"]["datasetId"]) ==
        (part["data"][0]["source"], part["data"][0]["target"]) for f in part["fieldLinks"])
    nodes = {n["assetId"]: n for n in graph["nodes"]}
    assert set(nodes) == {key, *[key + "-" + v for v in ("daily", "report", "quarterly", "check")]}
    for dataset_id, node in nodes.items():
        fields = node["columns"]
        assert {f["assetId"] for f in fields} == {f.asset_id for f in db.get(Dataset, dataset_id).columns}
        assert fields == sorted(fields, key=lambda f: (not f["isPrimaryKey"], f["ordinalNo"], f["assetId"]))
    assert [f["columnName"] for f in nodes[key]["columns"] if f["isPrimaryKey"]] == [
        "stat_date", "org_id", "client_region", "currency", "green_class", "taxonomy_version"]
    assert not graph["fieldLinksTruncated"]
    assert any(f["relationType"] == "DERIVED" and f["target"]["column"] == "delta_cny"
               for f in graph["fieldLinks"])
    flow = {(f["source"]["column"], f["target"]["datasetId"], f["target"]["column"])
            for f in graph["fieldLinks"]}
    assert ("green_balance", "demo-green-check", "delta_cny") in flow
    assert not any(t == "demo-green-quarterly" for _, t, _ in flow)
    assert "hidden-" not in str(graph)
    leaf = assets.direct_lineage("visible-011", 100, 0, actor, db, True)
    assert not leaf["data"] and not leaf["fieldLinks"]
    assert [n["assetId"] for n in leaf["nodes"]] == ["visible-011"]
    assert len(leaf["nodes"][0]["columns"]) == len(db.get(Dataset, "visible-011").columns)


def test_field_only_links_validate_owners_grants_and_evidence_before_paging(demo, monkeypatch):
    from backend.app.core import scoped_lineage
    db, _, _ = demo
    actor = db.get(User, 1)
    key, neighbor = "visible-001", "visible-002"

    def link(source, field, target, column):
        return ColumnLineage(src_dataset_id=source, src_column_id=field, dst_dataset_id=target,
                             dst_column_id=column, task_name="private-job", evidence="untrusted-value",
                             transformation="private-expression")

    db.add_all([
        link(key, key + "-0", neighbor, neighbor + "-1"),
        link(key, key + "-2", neighbor, neighbor + "-3"),
        link("hidden-101", "hidden-101-0", key, key + "-0"),  # another department
        link(key, key + "-0", "hidden-111", "hidden-111-0"),  # another tenant
        link(key, "hidden-111-0", "visible-003", "visible-003-0"),  # spoofed source
        link("visible-004", "visible-004-0", key, neighbor + "-0"),  # inconsistent destination
    ])
    db.flush()
    assert not assets.direct_lineage(key, 1, 0, actor, db)["data"]
    graph = assets.direct_lineage(key, 1, 0, actor, db, True)
    assert graph["nextOffset"] is None
    assert graph["data"][0]["fieldOnly"] and graph["data"][0]["evidence"] == "UNKNOWN"
    assert {n["assetId"] for n in graph["nodes"]} == {key, neighbor}
    assert len(graph["fieldLinks"]) == 2
    assert all(f["evidence"] == "UNKNOWN" for f in graph["fieldLinks"])
    assert graph["fieldLinks"] == assets.dataset(key, actor, db)["data"]["fieldLinks"]
    assert all(secret not in str(graph) for secret in ("hidden-", "private-", "untrusted-value"))
    monkeypatch.setattr(scoped_lineage, "GRAPH_LINK_LIMIT", 1)
    part = assets.direct_lineage(key, 1, 0, actor, db, True)
    assert part["fieldLinksTruncated"] and part["fieldLinks"] == graph["fieldLinks"][:1]
    db.get(Dataset, neighbor).status = "OFFLINE"
    db.flush()
    empty = assets.direct_lineage(key, 1, 0, actor, db, True)
    assert empty["data"] == empty["fieldLinks"] == []
    assert neighbor not in str(empty)


def test_lineage_upgrade_keeps_history_and_existing_mappings(demo, monkeypatch):
    db, _, _ = demo
    original = {tuple(r) for r in db.execute(select(ColumnLineage.src_column_id, ColumnLineage.dst_column_id))}
    db.execute(delete(ColumnLineage).where(ColumnLineage.relation_type == "DERIVED"))
    db.execute(update(Column).values(is_primary_key=None))
    old = db.scalar(select(ColumnLineage).limit(1))
    old.evidence = "INFERRED"
    db.flush()
    for _ in range(2):
        seed_lineage(db)
        links = db.execute(select(ColumnLineage.src_column_id, ColumnLineage.dst_column_id)).all()
        assert len(links) == len(original) and set(links) == original
        assert old.evidence == "INFERRED"
        assert db.get(Column, "demo-green-0").is_primary_key is True
        assert db.get(Column, "demo-green-2").is_primary_key is False
        assert db.get(Column, "demo-green-clean-0").is_primary_key is None
    monkeypatch.setattr(access_policy, "ENV", "staging")
    with pytest.raises(RuntimeError):
        seed_lineage(db)
    monkeypatch.setattr(access_policy, "ENV", "test")
    db.get(Column, "demo-green-0").column_name = "other_field"
    with pytest.raises(RuntimeError, match="样本结构"):
        seed_lineage(db)


def test_authorized_paths_require_contiguous_edges_and_visible_middle(demo):
    db, _, _ = demo
    actor = db.get(User, 1)
    a, b, c, d, hidden = "visible-001", "visible-002", "visible-003", "visible-004", "hidden-111"
    for src, dst, start in [(a, b, 0), (b, c, 0), (b, d, 1), (a, hidden, 0), (hidden, d, 0), (b, a, 0)]:
        db.add(TableLineage(src_asset_id=src, dst_asset_id=dst, task_name="secret"))
        db.add(ColumnLineage(src_dataset_id=src, dst_dataset_id=dst, src_column_id=f"{src}-{start}",
                             dst_column_id=dst+"-0", transformation="secret", evidence="INFERRED",
                             relation_type="DERIVED"))
    db.flush()
    page = assets.lineage_paths(a, actor, db, direction="downstream", limit=1)
    assert page["nextOffset"] == 1 and "secret" not in str(page)
    tail = assets.lineage_paths(a, actor, db, direction="downstream", offset=1)
    assert len(tail["data"]) == 1 and "hidden" not in str(tail)
    paths = assets.lineage_paths(a, actor, db, a+"-0", "downstream")["data"]
    assert paths == assets.lineage_paths(c, actor, db, c+"-0")["data"]
    assert len(paths) == 1 and [n["datasetId"] for n in paths[0]["nodes"]] == [a, b, c]
    assert paths[0]["evidence"] == ["INFERRED"] * 2 and "secret" not in str(paths)
    with pytest.raises(HTTPException) as denied:
        assets.lineage_paths(a, actor, db, b+"-0")
    assert denied.value.status_code == 404
    db.get(Dataset, b).status = "OFFLINE"
    db.flush()
    assert assets.lineage_paths(a, actor, db, direction="downstream")["data"] == []


def test_catalog_order_counts_and_sample_rules(demo, monkeypatch):
    db, _, _ = demo
    monkeypatch.setenv("DATACONTROL_DESKTOP_FIXTURE", "1")
    user = db.get(User, 1)
    assert [x["code"] for x in assets.catalogs(user, db)["layers"]] == list(assets.LAYER_ORDER)
    assert assets.datasets("", 10, 0, user, db, layer="DIM")["data"][0]["tableName"] == "DIM_ORG"
    for i, layer in enumerate(reversed(assets.LAYER_ORDER)):
        db.get(Dataset, f"visible-{i:03}").layer_code = layer
    db.flush()
    rows = [item for start in range(0, 185, 46)
            for item in assets.datasets("", 46, start, user, db)["data"]]
    order = [assets.LAYER_ORDER.get(item["layerCode"], 6) for item in rows]
    assert order == sorted(order) and len({r["assetId"] for r in rows}) == 185
    assert all(len(r["previewFields"]) == min(5, r["fieldCount"]) for r in rows)
    assert all(r["fieldCount"] and r["grain"] and r["updateFreq"] for r in rows)
    loan = assets.dataset("demo-loan", user, db)["data"]
    fields = {f["columnName"]: f for f in loan["columns"]}
    assert fields["stat_date"]["fieldKind"] == fields["pt_month"]["fieldKind"] == "technical"
    assert fields["org_id"]["dimensions"][0]["table"] == "DIM_ORG"
    assert fields["org_id"]["dimensions"][0]["datasetId"] == "ref-org"
    db.get(Dataset, "ref-org").status = "OFFLINE"
    db.flush()
    hidden = assets.dataset("demo-loan", user, db)["data"]
    assert not next(c for c in hidden["columns"] if c["columnName"] == "org_id")["dimensions"]
    assert len(fields["pt_month"]["fieldInfo"]["partitionValues"]) == 12
    assert fields["loan_term_band"]["fieldKind"] == "code"
    assert [v["value"] for v in fields["loan_term_band"]["codeValues"]] == ["S", "M", "L"]
    clean = {f["columnName"]: f for f in assets.dataset("demo-loan-clean", user, db)["data"]["columns"]}
    assert clean["loan_rate"]["fieldInfo"]["weight"] == clean["balance_cny"]["assetId"]
    assert clean["customer_id"]["fieldInfo"]["aggregation"] == "distinct"
    monkeypatch.delenv("DATACONTROL_DESKTOP_FIXTURE")
    assert not assets.dataset("demo-loan", user, db)["data"]["queryProfile"]["inventory"]


def test_catalog_layer_facets_and_authorized_preview(demo, monkeypatch):
    db, _, _ = demo
    monkeypatch.setenv("DATACONTROL_DESKTOP_FIXTURE", "1")
    user = db.get(User, 1)
    first = assets.datasets("", 1, 0, user, db, catalog="loan")
    filtered = assets.datasets("", 1, 999, user, db, catalog="loan", layer="DWS")
    assert first["layerCounts"] == filtered["layerCounts"]
    assert first["total"] == first["layerCounts"][""] > 1
    assert filtered["total"] == filtered["layerCounts"]["DWS"] > 0 and not filtered["data"]
    searched = assets.datasets("green_balance", 1, 0, user, db)
    assert searched["layerCounts"][""] == searched["total"] < 185
    assert assets.datasets("", 20, 0, db.get(User, 8), db)["layerCounts"][""] == 0
    fields = assets.dataset_preview("demo-loan", "", user, db)["data"]
    assert len(fields) == 6 and len({f["assetId"] for f in fields}) == 6
    assert [f["columnName"] for f in fields if f["reason"] == "diff"] == [
        "as_of", "loan_term_band", "pt_month"]
    hit = assets.dataset_preview("demo-loan", "loan_balance", user, db)["data"][0]
    assert (hit["columnName"], hit["reason"], hit["fieldKind"]) == ("loan_balance", "matched", "measure")
    with pytest.raises(HTTPException) as denied:
        assets.dataset_preview("hidden-111", "", user, db)
    assert denied.value.status_code == 404
    with pytest.raises(HTTPException):
        assets.dataset_preview("demo-loan", "", db.get(User, 8), db)
