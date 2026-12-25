"""Real API, real SQLite and separate sessions; only synthetic fixtures."""
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.api.assets import get_db
from backend.app.core.security import hash_password
from backend.app.db.models import Base, User, Dataset, Catalog, Column, TableLineage
from backend.app.main import app
import backend.app.main as main


def test_organization_provisioning_and_department_isolation(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'org.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as db:
        db.add(User(username="bootstrap", display_name="Bootstrap", role="ADMIN", status="ENABLED",
                    password_hash=hash_password("synthetic-bootstrap-secret-123")))
        db.add(Catalog(catalog_code="test", catalog_name="Synthetic"))
        for asset in ("synthetic-a", "synthetic-b", "synthetic-c", "synthetic-d"):
            db.add(Dataset(asset_id=asset, table_name=asset, biz_name=asset, workspace_code="test",
                           layer_code="ODS", catalog_code="test"))
            db.add(Column(asset_id=asset+"-col", dataset_id=asset, column_name="id",
                          ordinal_no=1, data_type="BIGINT"))
        db.add_all([
            TableLineage(src_asset_id="synthetic-a", dst_asset_id="synthetic-d", task_name="internal"),
            TableLineage(src_asset_id="synthetic-a", dst_asset_id="synthetic-b", task_name="hidden-department"),
            TableLineage(src_asset_id="synthetic-c", dst_asset_id="synthetic-a", task_name="hidden-tenant"),
            TableLineage(src_asset_id="synthetic-b", dst_asset_id="synthetic-d", task_name="hidden-hop"),
        ])
        db.commit()
    monkeypatch.setattr(main, "SessionLocal", factory)
    monkeypatch.setenv("DATACONTROL_SCOPED_PILOT", "1")
    monkeypatch.setattr(main.access_policy, "ENV", "test")
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    aheaders = {"Origin":"http://127.0.0.1:5174", "X-DataControl-Client":"browser"}
    pheaders = {"Origin":"http://127.0.0.1:5173", "X-DataControl-Client":"browser"}
    admin = TestClient(app, base_url="http://127.0.0.1:5174")
    prefix = "/api/v1/admin/organization"
    def post(client, path, payload, status=201, headers=aheaders):
        res = client.post(prefix+path, json=payload, headers=headers)
        assert res.status_code == status, res.text
        return res.json().get("data", {})
    def login(client, username, password, admin=False):
        path = "/api/v1/admin/auth/login" if admin else "/api/v1/auth/login"
        return client.post(path, json={"username":username,"password":password,"transport":"cookie"},
                           headers=aheaders if admin else pheaders)
    def identity(client, name, secret, is_admin=False):
        response = login(client, name, secret, is_admin)
        assert response.status_code == 200, response.text
        return response.json()["data"]["user"]
    try:
        identity(admin, "bootstrap", "synthetic-bootstrap-secret-123", True)
        assert admin.get("/api/v1/admin/metadata/overview").status_code == 403
        a = post(admin,"/tenants",{"name":"Unit A"})["id"]
        b = post(admin,"/tenants",{"name":"Unit B"})["id"]
        ta,tb = "/tenants/"+a,"/tenants/"+b
        d1 = post(admin,ta+"/departments",{"name":"A1"})["id"]
        d2 = post(admin,ta+"/departments",{"name":"A2"})["id"]
        d3 = post(admin,tb+"/departments",{"name":"B1"})["id"]
        def create(path, name):
            return post(admin,path+"/users",{"username":name,"displayName":name,
                       "password":"Initial-synthetic-secret-123"})["id"]
        u = create(ta, "member_a")
        manager = create(ta, "manager_a")
        v = create(tb, "member_b")
        post(admin,ta+"/roles",{"name":"Read custom","code":"CUSTOM_READ","permissions":["asset:read"]})
        post(admin,ta+"/roles",{"name":"Illegal","code":"ILLEGAL","permissions":["org:manage"]},422)
        post(admin,ta+"/bindings",{"userId":u,"roleCode":"CUSTOM_READ","departmentId":d1})
        post(admin,ta+"/bindings",{"userId":u,"roleCode":"AGENT","departmentId":d2})
        post(admin,ta+"/bindings",{"userId":u,"roleCode":"BASIC","departmentId":d3},404)
        post(admin,ta+"/bindings",{"userId":v,"roleCode":"BASIC","departmentId":d1},404)
        post(admin,ta+"/bindings",{"userId":manager,"roleCode":"UNIT_ADMIN"})
        for path, asset, dept in [(ta,"synthetic-a",d1),(ta,"synthetic-b",d2),(tb,"synthetic-c",d3),(ta,"synthetic-d",d1)]:
            post(admin,path+"/asset-scopes",{"datasetId":asset,"departmentId":dept})
        post(admin,tb+"/asset-scopes",{"datasetId":"synthetic-a","departmentId":d3},409)
        portal = TestClient(app, base_url="http://127.0.0.1:5173")
        assert identity(portal,"member_a","Initial-synthetic-secret-123")["mustChangePassword"]
        assert portal.get("/api/v1/scoped/datasets").status_code == 403
        assert portal.post("/api/v1/auth/password",headers=pheaders,json={
            "currentPassword":"Initial-synthetic-secret-123","newPassword":"Changed-synthetic-secret-456"}).status_code == 200
        assert not identity(portal,"member_a","Changed-synthetic-secret-456")["mustChangePassword"]
        assert portal.get("/api/v1/tables").status_code == 403
        assert portal.get("/api/v1/search?q=synthetic").status_code == 403
        assert portal.get("/api/v1/scoped/datasets/synthetic-b").status_code == 404
        assert portal.get("/api/v1/scoped/datasets/synthetic-c").status_code == 404
        assert portal.get("/api/v1/scoped/datasets/synthetic-a").json()["data"]["columns"][0]["columnName"] == "id"
        assert [x["assetId"] for x in portal.get("/api/v1/scoped/datasets").json()["data"]] == ["synthetic-a", "synthetic-d"]
        assert portal.get("/api/v1/scoped/datasets?q=synthetic-c").json()["data"] == []
        lineage = portal.get("/api/v1/scoped/datasets/synthetic-a/lineage")
        assert lineage.status_code == 200
        edges = lineage.json()["data"]
        assert [(e["source"], e["target"]) for e in edges] == [("synthetic-a", "synthetic-d")]
        assert "taskName" not in edges[0] and "hidden-" not in lineage.text
        assert "nodes" not in lineage.json()
        graph = portal.get("/api/v1/scoped/datasets/synthetic-a/lineage?includeFields=true")
        assert graph.json()["data"] == edges
        assert {n["assetId"] for n in graph.json()["nodes"]} == {"synthetic-a", "synthetic-d"}
        assert all(n["columns"][0]["isPrimaryKey"] is None for n in graph.json()["nodes"])
        # Both tables have an 'id' column. Neither the key flag nor a link may be guessed.
        assert not graph.json()["fieldLinks"] and "hidden-" not in graph.text
        assert portal.get("/api/v1/scoped/datasets/synthetic-b/lineage?includeFields=true").status_code == 404
        assert portal.get("/api/v1/scoped/datasets/synthetic-b/lineage").status_code == 404
        assert portal.get("/api/v1/scoped/datasets/synthetic-c/lineage").status_code == 404
        assert portal.get("/api/v1/relations/graph/synthetic-a").status_code == 403
        assert portal.post("/api/v1/agent/query",headers=pheaders,json={}).status_code == 403
        assert login(admin,"member_a","Changed-synthetic-secret-456",True).status_code == 403
        unit = TestClient(app,base_url="http://127.0.0.1:5174")
        identity(unit,"manager_a","Initial-synthetic-secret-123",True)
        assert unit.post("/api/v1/admin/auth/password",headers=aheaders,json={
            "currentPassword":"Initial-synthetic-secret-123","newPassword":"Changed-synthetic-secret-789"}).status_code == 200
        identity(unit,"manager_a","Changed-synthetic-secret-789",True)
        assert [x["id"] for x in unit.get(prefix+"/context").json()["data"]["tenants"]] == [a]
        assert unit.get(prefix+tb).status_code == 404
        assert unit.get(prefix+tb+"/audit").status_code == 404
        assert unit.get(prefix+ta+"/audit").status_code == 200
        assert unit.put(prefix+ta+"/roles/CUSTOM_READ", headers=aheaders, json={"name":"Changed","permissions":["agent:use"]}).status_code == 200
        assert portal.get("/api/v1/scoped/datasets").status_code == 401
        identity(portal,"member_a","Changed-synthetic-secret-456")
        assert portal.get("/api/v1/scoped/datasets").json()["data"] == []
        assert portal.get("/api/v1/scoped/datasets/synthetic-a/lineage").status_code == 404
        assert unit.delete(prefix+ta+"/roles/CUSTOM_READ",headers=aheaders).status_code == 409
        post(unit,ta+"/bindings",{"userId":u,"roleCode":"UNIT_ADMIN"},403)
        post(unit,ta+"/users/"+str(u)+"/status",{"status":"DISABLED"},200)
        assert portal.get("/api/v1/scoped/datasets").status_code == 401
        assert login(portal,"member_a","Changed-synthetic-secret-456").status_code == 401
        post(admin,ta+"/status",{"status":"DISABLED"},200)
        assert unit.get(prefix+"/context").status_code == 401
        post(admin,ta+"/status",{"status":"ENABLED"},200)
        identity(unit,"manager_a","Changed-synthetic-secret-789",True)
        assert unit.get(prefix+ta).status_code == 200
        monkeypatch.delenv("DATACONTROL_SCOPED_PILOT")
        assert admin.get("/api/v1/admin/metadata/overview").status_code == 403
    finally:
        app.dependency_overrides.pop(get_db,None)
        engine.dispose()
