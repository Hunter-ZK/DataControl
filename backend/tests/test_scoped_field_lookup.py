"""Real scoped reads with a synthetic directory, duplicate fields and withheld rows."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

import backend.app.main as main
from backend.app.api.assets import get_db
from backend.app.api.scoped_assets import query
from backend.app.core import auth_sessions, scoped_permissions as policy
from backend.app.db.models import Base, Catalog, Column, Dataset, User
from backend.app.db.organization_models import AssetScope, Department, Membership, RoleBinding, Tenant


URL = "/api/v1/scoped/datasets"
PG_URL = os.getenv("DATACONTROL_TEST_POSTGRES_URL")


@pytest.fixture(params=["sqlite", "postgresql"] if PG_URL else ["sqlite"])
def session_factory(request, tmp_path):
    if request.param == "postgresql":
        # The test runner provisions a migrated throwaway schema. Even commits
        # from application code only release a savepoint in the test transaction.
        target = make_url(PG_URL)
        assert target.drivername == "postgresql+psycopg"
        assert target.host in {"127.0.0.1", "localhost", "::1"} and target.database.startswith("dc_test_")
        engine = create_engine(PG_URL)
        try:
            with engine.connect() as conn:
                tx = conn.begin()
                try:
                    schema = conn.scalar(text("SELECT current_schema()"))
                    assert schema and schema.startswith("dc_case_")
                    yield sessionmaker(conn, expire_on_commit=False,
                                       join_transaction_mode="create_savepoint")
                finally:
                    tx.rollback()
        finally:
            engine.dispose()
        return
    engine = create_engine(f"sqlite:///{tmp_path / 'directory.db'}",
                           connect_args={"check_same_thread": False})
    try:
        Base.metadata.create_all(engine)
        yield sessionmaker(engine, expire_on_commit=False)
    finally:
        engine.dispose()


def seed_synthetic_directory(db):
    """Shared data for API tests and the private browser review database."""
    user = User(id=1, username="reader", role="SCOPED", display_name="Reader", status="ENABLED")
    db.add_all([Tenant(id="a", name="Unit A"), Tenant(id="b", name="Unit B"),
                Catalog(catalog_code="test", catalog_name="Synthetic"), user])
    db.flush()
    db.add_all([Membership(user_id=1, tenant_id="a"),
                Department(id="a1", tenant_id="a", name="Statistics"),
                Department(id="a2", tenant_id="a", name="Technology"),
                Department(id="b1", tenant_id="b", name="Statistics")])
    for tenant in ("a", "b"):
        policy.initialize_roles(db, tenant)
    for code, dept in (("BASIC", "a1"), ("AUTHOR", "a2"), ("AGENT", "a2")):
        db.add(RoleBinding(id=code, user_id=1, tenant_id="a", role_code=code, department_id=dept))
    scopes = []
    for i in range(120):
        dept = "a1" if i < 100 else "a2" if i < 110 else "b1"
        key = f"visible-{i:03}" if i < 100 else f"hidden-{i:03}"
        table = "REGION" if i in (99, 111) else f"source{i}"
        row = Dataset(asset_id=key, table_name=table, biz_name=f"地区贷款 {i+1:03}",
                      workspace_code="s", layer_code="ODS", catalog_code="test",
                      owner_tenant_id=dept[0])
        db.add(row)
        scopes.append(AssetScope(dataset_id=key, tenant_id=dept[0], department_id=dept))
        names = ["org_region", "client_region", "old_region", "region"]
        if i == 0:
            names += ["rate%growth", "orgXregion"]
        if i >= 100:
            names.append("hidden-only")
        for ordinal, name in enumerate(names):
            db.add(Column(asset_id=f"{key}-{ordinal}", dataset_id=key, column_name=name,
                          cn_name="地区代码" if ordinal < 4 else None,
                          ordinal_no=ordinal, data_type="STRING"))
    db.flush()
    db.add_all(scopes)
    return user


@pytest.fixture
def directory(session_factory, monkeypatch):
    factory = session_factory
    with factory() as db:
        user = seed_synthetic_directory(db)
        token = auth_sessions.issue(db, user)

    def override():
        with factory() as db:
            yield db

    monkeypatch.setattr(main, "SessionLocal", factory)
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "1")
    monkeypatch.setitem(main.app.dependency_overrides, get_db, override)
    client = TestClient(main.app, headers={"Authorization": f"Bearer {token}"})
    try:
        yield client, factory
    finally:
        client.close()


def test_authorize_before_count_page_and_field_preview(directory):
    client, _ = directory
    for term in ("  地区代码 ", "ORG_REGION"):
        ids = []
        for offset, expected_next in ((0, 37), (37, 74), (74, None), (100, None)):
            response = client.get(URL, params={"q": term, "limit": 37, "offset": offset})
            assert response.status_code == 200, response.text
            assert "hidden" not in response.text
            page = response.json()
            assert page["total"] == 100 and page["nextOffset"] == expected_next
            assert len(page["data"]) == min(37, 100 - offset)
            for row in page["data"]:
                ids.append(row["assetId"])
                assert row["matchReason"] == "column"
                assert row["matchedFields"][0] == {
                    "assetId": row["assetId"] + "-0", "columnName": "org_region", "cnName": "地区代码"}
        assert ids == [f"visible-{i:03}" for i in range(100)]
    assert client.get(URL, params={"q": "hidden-only"}).json() == {
        "code": "OK", "data": [], "total": 0, "nextOffset": None,
        "layerCounts": dict.fromkeys(("", "ODS", "DIM", "DWD", "DWS", "ADS", "OLVER"), 0)}
    assert client.get(URL + "/hidden-101/preview").status_code == 404
    assert client.get(URL + "/hidden-111/preview").status_code == 404
    assert client.get(URL + "/hidden-101").status_code == 404
    assert client.get(URL + "/hidden-111").status_code == 404


def test_exact_identifier_priority_and_literal_metacharacters(directory):
    client, _ = directory
    first = client.get(URL, params={"q": "region", "limit": 1}).json()["data"][0]
    assert first["assetId"] == "visible-099" and first["matchReason"] == "both"
    assert [x["columnName"] for x in first["matchedFields"]] == [
        "region", "org_region", "client_region"]
    first = client.get(URL, params={"q": "source9"}).json()["data"][0]
    assert first["assetId"] == "visible-009" and first["matchReason"] == "table"
    assert first["matchedFields"] == []
    percent = client.get(URL, params={"q": "%"}).json()
    assert percent["total"] == 1
    assert percent["data"][0]["matchedFields"][0]["columnName"] == "rate%growth"
    underscore = client.get(URL, params={"q": "org_region"}).json()
    assert len(underscore["data"][0]["matchedFields"]) == 1
    blank = client.get(URL, params={"q": " ", "limit": 100}).json()
    assert blank["total"] == 100 and blank["nextOffset"] is None
    assert all(x["matchReason"] is None and x["matchedFields"] == [] for x in blank["data"])


def test_multi_word_lookup_requires_all_words_in_one_visible_table(directory):
    client, factory = directory
    with factory.begin() as db:
        for key in ("visible-001", "visible-002", "visible-003", "hidden-100", "hidden-110"):
            db.get(Dataset, key).biz_name = "绿色贷款"
            if key != "visible-002":
                db.get(Column, key + "-0").cn_name = "期末余额"
        db.get(Dataset, "visible-003").status = "OFFLINE"
        db.get(Column, "visible-004-0").cn_name = "余额"
    filters = {"q": " 绿色贷款　余额  余额 ", "catalog": "test", "layer": "ODS"}
    page = client.get(URL, params=filters).json()
    assert page["total"] == 1 and page["nextOffset"] is None
    assert page["data"][0]["assetId"] == "visible-001"
    assert page["data"][0]["matchReason"] == "both"
    assert page["data"][0]["matchedFields"] == [
        {"assetId": "visible-001-0", "columnName": "org_region", "cnName": "期末余额"}]
    for override in ({"catalog": "other"}, {"layer": "DWS"}, {"q": "绿色贷款 hidden-only"}):
        assert client.get(URL, params={**filters, **override}).json()["total"] == 0
    with factory.begin() as db:
        db.delete(db.get(RoleBinding, "BASIC"))
    assert client.get(URL, params=filters).json()["total"] == 0


def test_multi_word_hits_precede_pagination_and_keep_exact_field_priority(directory):
    client, _ = directory
    ids = []
    for offset, expected_next in ((0, 50), (50, None), (125, None)):
        result = client.get(URL, params={"q": "地区贷款 REGION 代码", "limit": 50, "offset": offset}).json()
        assert result["total"] == 100 and result["nextOffset"] == expected_next
        assert len(result["data"]) == (50 if offset < 100 else 0)
        for row in result["data"]:
            ids.append(row["assetId"])
            assert row["matchReason"] == "both"
            assert [x["columnName"] for x in row["matchedFields"]] == [
                "region", "org_region", "client_region"]
    assert ids == ["visible-099", *[f"visible-{i:03}" for i in range(99)]]


def test_multi_word_table_only_and_separate_fields_use_literal_terms(directory):
    client, _ = directory
    table = client.get(URL, params={"q": "source9 地区贷款"}).json()["data"][0]
    assert table["assetId"] == "visible-009" and table["matchReason"] == "table"
    assert table["matchedFields"] == []
    page = client.get(URL, params={"q": "% ORG_REGION org_region"}).json()
    assert page["total"] == 1 and page["data"][0]["matchReason"] == "column"
    assert [x["columnName"] for x in page["data"][0]["matchedFields"]] == ["org_region", "rate%growth"]
    assert client.get(URL, params={"q": "a b c d e f g h i"}).status_code == 422
    assert client.get(URL, params={"q": "a b c d e f g h A"}).status_code == 200


def test_recheck_binding_at_read_and_deny_split_permissions(directory):
    client, factory = directory
    with factory() as reader:
        assert policy.knowledge_departments(reader, 1) == set()
        stmt = query(reader, reader.get(User, 1))
        assert reader.scalar(stmt.limit(1)) is not None
        reader.commit()
        with factory() as writer:
            writer.execute(delete(RoleBinding).where(RoleBinding.id == "BASIC"))
            writer.commit()
        # Even a previously composed query cannot keep the old department list.
        assert reader.scalar(stmt.limit(1)) is None
    assert client.get(URL, params={"q": "地区代码"}).json()["total"] == 0
    assert client.get(URL + "/visible-000").status_code == 404
    assert client.get("/api/v1/search?q=region").status_code == 403


def test_mismatched_owner_never_authorizes_an_asset(directory):
    client, factory = directory
    with factory() as db:
        db.get(Dataset, "visible-000").owner_tenant_id = "b"
        if db.get_bind().dialect.name == "postgresql":
            with pytest.raises(IntegrityError) as caught:
                db.flush()
            assert caught.value.orig.diag.constraint_name == "fk_scope_dataset_owner"
            db.rollback()
            return
        db.commit()  # SQLite fixtures lack the composite FK.
    assert client.get(URL, params={"q": "region"}).json()["total"] == 99
    for path in ("", "/rules", "/lineage"):
        assert client.get(URL + "/visible-000" + path).status_code == 404


def test_permission_labels_require_active_read_grant(directory):
    client, factory = directory

    def names():
        response = client.get("/api/v1/scoped/permissions")
        assert response.status_code == 200
        return response.json()["data"]["departmentNames"]

    # Neither AUTHOR nor AGENT alone grants visibility to Technology.
    assert names() == {"a1": "Statistics"}
    with factory() as db:
        db.delete(db.get(RoleBinding, "BASIC"))
        db.commit()
    assert names() == {}
