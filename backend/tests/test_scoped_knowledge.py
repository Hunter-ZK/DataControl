"""Real session/API regression for three-person scoped knowledge governance."""
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.api.assets import get_db
from backend.app.core import scoped_permissions as policy
from backend.app.core.security import hash_password
from backend.app.db.models import Base, Catalog, Dataset, User
from backend.app.db.organization_models import Tenant, Department, Membership, RoleBinding, AssetScope
from backend.app.main import app
import backend.app.main as main


def test_three_actor_rule_lifecycle_and_scope(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'knowledge.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    password = "Synthetic-knowledge-secret-123"
    with factory() as db:
        db.add_all([Tenant(id="a", name="Unit A"), Tenant(id="b", name="Unit B")])
        db.flush()
        db.add_all([Department(id="a1", tenant_id="a", name="A1"),
                    Department(id="a2", tenant_id="a", name="A2"),
                    Department(id="b1", tenant_id="b", name="B1"),
                    Catalog(catalog_code="test", catalog_name="Synthetic")])
        db.flush()
        for tenant in ("a", "b"):
            policy.initialize_roles(db, tenant)
        for asset, tenant, dept in [("asset-a", "a", "a1"), ("asset-hidden", "a", "a2"), ("asset-b", "b", "b1")]:
            db.add(Dataset(asset_id=asset, table_name=asset, biz_name=asset, owner_tenant_id=tenant,
                           workspace_code="test", layer_code="ODS", catalog_code="test"))
            db.flush()
            db.add(AssetScope(dataset_id=asset, tenant_id=tenant, department_id=dept))
        for name, tenant, dept, roles in [
            ("author", "a", "a1", ["BASIC", "AUTHOR", "REVIEWER", "PUBLISHER"]),
            ("reviewer", "a", "a1", ["BASIC", "REVIEWER", "PUBLISHER"]),
            ("publisher", "a", "a1", ["BASIC", "PUBLISHER"]),
            ("other", "b", "b1", ["BASIC", "AUTHOR"]),
            ("reader", "a", "a1", ["BASIC"]),
            ("otherdept", "a", "a2", ["BASIC", "REVIEWER"]),
        ]:
            user = User(username=name, display_name=name, role="SCOPED", status="ENABLED",
                        password_hash=hash_password(password))
            db.add(user)
            db.flush()
            db.add(Membership(user_id=user.id, tenant_id=tenant))
            db.flush()
            db.add_all(RoleBinding(id=str(uuid4()), user_id=user.id, tenant_id=tenant,
                                   department_id=dept, role_code=role) for role in roles)
        db.commit()
    monkeypatch.setattr(main, "SessionLocal", factory)
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "1")
    monkeypatch.setattr(main.access_policy, "ENV", "test")

    def override():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override
    ah = {"Origin": "http://127.0.0.1:5174", "X-DataControl-Client": "browser"}
    ph = {"Origin": "http://127.0.0.1:5173", "X-DataControl-Client": "browser"}
    root = "/api/v1/admin/organization/knowledge"

    def login(name, admin=True, expected=200):
        client = TestClient(app, base_url=ah["Origin"] if admin else ph["Origin"])
        response = client.post("/api/v1/admin/auth/login" if admin else "/api/v1/auth/login",
                               headers=ah if admin else ph,
                               json={"username": name, "password": password, "transport": "cookie"})
        assert response.status_code == expected, response.text
        return client

    def transition(client, row, action, status=200, note=""):
        res = client.post(root + "/rules/" + row["id"] + "/transition", headers=ah,
                          json={"revision": row["revision"], "action": action, "note": note})
        assert res.status_code == status, res.text
        return res.json().get("data")

    try:
        author, reviewer, publisher = login("author"), login("reviewer"), login("publisher")
        other, otherdept, reader = login("other"), login("otherdept"), login("reader", admin=False)
        login("reader", expected=403)
        assert author.get("/api/v1/admin/organization/context").status_code == 404
        assert author.get(root + "/context").json()["data"]["departments"][0]["id"] == "a1"
        body = {"departmentId": "a1", "datasetId": "asset-a", "code": "RULE_A",
                "name": "Synthetic rule", "content": "Synthetic rule content only"}
        assert author.post(root + "/rules", headers=ah, json={**body, "datasetId": "asset-hidden"}).status_code == 404
        assert other.post(root + "/rules", headers=ah, json=body).status_code == 404
        assert reviewer.post(root + "/rules", headers=ah, json=body).status_code == 403
        res = author.post(root + "/rules", headers=ah, json=body)
        assert res.status_code == 201, res.text
        draft = res.json()["data"]
        public = "/api/v1/scoped/datasets/asset-a/rules"
        assert reader.get(public).json()["data"] == []
        assert reader.get("/api/v1/scoped/datasets/asset-b/rules").status_code == 404
        assert other.get(root + "/rules", params={"departmentId": "a1"}).status_code == 404
        assert author.post(root + "/rules", headers=ah, json=body).status_code == 409
        edited = author.put(root + "/rules/" + draft["id"], headers=ah,
                            json={"revision": draft["revision"], "name": body["name"],
                                  "content": "Revised synthetic rule content"})
        assert edited.status_code == 200, edited.text
        transition(author, draft, "submit", 409)
        pending = transition(author, edited.json()["data"], "submit")
        transition(author, pending, "approve", 409, "Independent review required")
        transition(otherdept, pending, "approve", 404, "Cross department review denied")
        transition(other, pending, "approve", 404, "Cross tenant review denied")
        approved = transition(reviewer, pending, "approve", note="Synthetic evidence reviewed")
        transition(reviewer, approved, "publish", 409)
        transition(author, approved, "publish", 409)
        assert reader.get(public).json()["data"] == []
        published = transition(publisher, approved, "publish")
        assert published["status"] == "PUBLISHED"
        assert reader.get(public).json()["data"] == [{"code": "RULE_A", "version": 1,
                    "name": body["name"], "content": "Revised synthetic rule content"}]
        new = author.post(root + "/rules", headers=ah, json={**body, "content": "Second synthetic rule version"})
        assert new.status_code == 201
        v2 = transition(author, new.json()["data"], "submit")
        v2 = transition(reviewer, v2, "approve", note="Second version reviewed")
        transition(publisher, v2, "publish")
        assert reader.get(public).json()["data"][0]["version"] == 2
        statuses = {r["version"]: r["status"] for r in author.get(root + "/rules",
                    params={"departmentId": "a1"}).json()["data"]}
        assert statuses == {1: "SUPERSEDED", 2: "PUBLISHED"}
        assert len(author.get(root + "/assets", params={"departmentId": "a1"}).json()["data"]) == 1
        # A stale SQLite scope must not reveal orphaned or reassigned assets.
        for invalid_owner in (None, "b"):
            with factory() as db:
                db.get(Dataset, "asset-a").owner_tenant_id = invalid_owner
                db.commit()
            assert reader.get(public).status_code == 404
            for url in ("/assets", "/rules"):
                assert author.get(root + url, params={"departmentId": "a1"}).json()["data"] == []
            assert author.post(root + "/rules", headers=ah, json=body).status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()
