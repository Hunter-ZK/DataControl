from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.db.models import Base, Catalog, Column, CommonSql, Dataset, User
from backend.app.main import app


def test_sql_reference_lifecycle_static_sources_and_metadata_drift():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(Catalog(catalog_code="SYN", catalog_name="Synthetic"))
        db.add(Dataset(asset_id="DS_SYN", table_name="demo.loan", biz_name="合成贷款",
                       workspace_code="demo", layer_code="DWD", catalog_code="SYN"))
        db.add(Column(asset_id="COL_SYN", dataset_id="DS_SYN", column_name="balance",
                      ordinal_no=1, data_type="decimal(20,2)"))
        db.add(CommonSql(sql_code="SQL_LEGACY", title="合成旧例", question="合成贷款",
                         sql_text="SELECT balance FROM demo.loan", status="VALID"))
        db.commit()

    def db_override():
        with Session(engine) as db:
            yield db

    admin = User(id=11, username="synthetic", display_name="Synthetic", role="ADMIN", status="ENABLED")
    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[get_current_user] = lambda: admin
    client = TestClient(app)
    base = "/api/v1/admin/sql-examples"
    read = "/api/v1/agent-assets/sql-examples"
    body = {"sql_code": "SQL_SYN", "title": "合成贷款案例", "question": "合成贷款余额",
            "sql_text": "WITH x AS (SELECT balance FROM demo.loan) SELECT SUM(balance) FROM x"}
    review = {"expected_version": 1, "decision": "APPROVE", "review_note": "已人工核对合成来源、字段和统计口径。"}
    try:
        source = client.get(base + "/sources", params={"q": "loan"})
        assert source.status_code == 200
        assert source.json()["data"][0]["tableName"] == "demo.loan"
        # Reproduce separate 422 paths against a disposable metadata database.
        # Check the frontend's field/source diagnostics before retrying corrected metadata.
        invalid = client.post(base, json={**body, "sql_code": "bad-code", "question": "短"})
        assert invalid.status_code == 422
        assert {(e["loc"][-1], e["type"]) for e in invalid.json()["detail"]} == {
            ("sql_code", "string_pattern_mismatch"), ("question", "string_too_short"),
        }
        check = {k: v for k, v in body.items() if k != "sql_code"}
        invalid_dialect = client.post(base + "/check", json={**check, "dialect": "unknown"})
        assert invalid_dialect.status_code == 422
        assert invalid_dialect.json()["detail"][0]["loc"][-1] == "dialect"
        invalid_metric = client.post(base + "/check", json={**check, "metric_codes": ["UNKNOWN"]})
        assert invalid_metric.status_code == 422
        assert invalid_metric.json()["detail"]["metrics"] == ["UNKNOWN"]
        unqualified = client.post(base + "/check", json={**check, "sql_text": "SELECT balance FROM loan"})
        assert unqualified.status_code == 422
        assert unqualified.json()["detail"]["tables"] == ["loan"]
        preview = client.post(base + "/check", json=check)
        assert preview.status_code == 200 and preview.json()["data"]["tables"] == ["demo.loan"]
        assert preview.json()["data"]["executionPerformed"] is False
        missing = client.post(base + "/check", json={**{k: v for k, v in body.items() if k != "sql_code"},
                              "sql_text": "SELECT balance FROM missing.table"})
        assert missing.status_code == 422 and missing.json()["detail"]["tables"] == ["missing.table"]
        created = client.post(base, json=body)
        assert created.status_code == 201, created.text
        assert created.json()["data"]["reviewStatus"] == "PENDING"
        assert not client.get(read, params={"q": "合成贷款"}).json()["data"]["items"]
        accepted = client.post(base + "/SQL_SYN/review", json=review)
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["data"]["tables"] == ["demo.loan"]
        found = client.get(read, params={"table_name": "demo.loan"}).json()["data"]["items"]
        assert [x["sqlCode"] for x in found] == ["SQL_SYN"]
        assert found[0]["authority"] == "reference_only"
        with Session(engine) as db:
            db.scalar(select(Column).where(Column.asset_id == "COL_SYN")).data_type = "bigint"
            db.commit()
        assert not client.get(read, params={"q": "SQL_SYN"}).json()["data"]["items"]
        updated = client.put(base + "/SQL_SYN", json={**{k:v for k,v in body.items() if k != "sql_code"},
                                                      "expected_version": 1})
        assert updated.status_code == 200
        assert updated.json()["data"]["version"] == 2
        assert updated.json()["data"]["reviewStatus"] == "PENDING"
        assert client.post(base + "/SQL_SYN/review", json=review).status_code == 409
        assert client.post(base + "/SQL_SYN/review", json={**review,"expected_version":2}).status_code == 200
        assert client.post(base + "/SQL_SYN/review", json={**review,"expected_version":2,"decision":"INVALIDATE"}).status_code == 200
        assert not client.get(read, params={"q": "SQL_SYN"}).json()["data"]["items"]
        for idx, sql in enumerate(["SELECT balance FROM missing.table", "DELETE FROM demo.loan",
                                    "SELECT balance FROM demo.loan; SELECT balance FROM demo.loan"]):
            code = f"SQL_BAD_{idx}"
            assert client.post(base, json={**body, "sql_code": code, "sql_text": sql}).status_code == 201
            assert client.post(base + "/" + code + "/review", json=review).status_code == 422
        app.dependency_overrides[get_current_user] = lambda: User(id=12, username="normal", display_name="Normal",
                                                                 role="USER", status="ENABLED")
        assert client.get(base).status_code == 403
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)
        engine.dispose()
