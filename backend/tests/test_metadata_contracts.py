"""Approval, discovery and one-hop checks against isolated, synthetic SQLite metadata."""
import json

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from backend.app.api.assets import get_db
from backend.app.api.association_plans import router as association_router
from backend.app.api.auth import get_current_user
from backend.app.api.metadata_contracts import router
from backend.app.core import agent_policy, auth_sessions, metadata_contracts as contracts
from backend.app.db.agent_policy_models import AgentClassification
from backend.app.db.application_models import KnowledgeEpoch
from backend.app.db.lineage_models import ColumnLineage  # noqa: F401
from backend.app.db.metadata_contract_models import MetadataContract as Record
from backend.app.db.models import Base, Column, User
from backend.app.db.organization_models import OrganizationAudit
from backend.app.demo_directory import ensure_policy_checker, seed_directory

ADMIN = "/api/v1/admin/organization/tenants/a/metadata-contracts/a1"
READ = "/api/v1/scoped/agent/contracts"
DAY = "2026-11-30"


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    path = tmp_path_factory.mktemp("contracts") / "fixture.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    with sessionmaker(engine).begin() as db:
        db.add(KnowledgeEpoch(id=1, revision=1))
        seed_directory(db, "synthetic")
        assert ensure_policy_checker(db, "synthetic")
    engine.dispose()
    return path.read_bytes()


@pytest.fixture
def pilot(tmp_path, seeded, monkeypatch):
    for key in ("SCOPED_PILOT", "SCOPED_GUIDANCE", "SCOPED_WORK", "AGENT_V2", "METADATA_CONTRACTS",
                "DESKTOP_FIXTURE"):
        monkeypatch.setenv("DATACONTROL_" + key, "1")
    path = tmp_path / "case.db"
    path.write_bytes(seeded)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as db:
        agent_policy.seed_demo(db, ["demo-green", "demo-green-daily", "demo-green-quarterly", "demo-green-report",
                                    "hidden-101", "hidden-110"])
        contracts.seed_demo(db)
        contracts.seed_demo(db)
        assert db.scalar(select(func.count()).select_from(Record)) == 5
        assert db.get(KnowledgeEpoch, 1).revision == 1
    with factory() as db:
        people = {u.username: u for u in db.scalars(select(User))}
        sessions = {k: auth_sessions.token_digest(auth_sessions.issue(
            db, people[k], audience="portal" if k == "reader" else "admin"))
                    for k in ("reader", "manager", "policy_checker")}
    actor = ["reader"]
    app = FastAPI()
    app.include_router(router)
    app.include_router(association_router)

    def session():
        with factory() as db:
            yield db

    def identity(db=Depends(get_db)):
        digest = sessions[actor[0]]
        person = auth_sessions.live_user(db, digest)
        person._auth_session_digest = digest
        return person

    app.dependency_overrides[get_db] = session
    app.dependency_overrides[get_current_user] = identity
    with TestClient(app) as client:
        yield client, factory, actor
    engine.dispose()


def get(response):
    assert response.is_success, response.text
    return response.json()["data"]


def proposed(candidate):
    return {k: v for k, v in candidate.items() if k in contracts.JoinSpec.model_fields} | {"cardinality": "one_to_one"}


def test_ordered_keys_approved_lineage_separation_and_scope(pilot, monkeypatch):
    client, factory, actor = pilot
    rows = get(client.get(READ, params={"period": DAY}))
    assert rows[0]["datasetId"] == "demo-green" and rows[0]["hasRelations"]
    assert len(rows) == 4 and not any(r["datasetId"].startswith("hidden") for r in rows)
    for period in (DAY, "2026-09-30"):
        data = get(client.get(READ + "/demo-green", params={"period": period}))
        approved = data["contract"]
        assert approved["partitionState"] == "ordered" and approved["requiredPartition"]
        assert approved["partitionKeys"] == [approved["businessDate"]]
        assert approved["roles"][approved["distinctKeys"][0]] == "报送机构"
        assert approved["roles"][approved["snapshotMeasures"][0]] == "绿色贷款余额"
        join, = data["relations"]
        assert join["targetId"] == "demo-green-daily" and len(join["pairs"]) == 6
        assert {r["datasetId"] for r in data["lineage"]} == {"demo-green-daily", "demo-green-report"}
        assert "demo-green-quarterly" not in str(data) and "hidden-101" not in str(data)
        assert "authorId" not in str(data)
    outside = get(client.get(READ + "/demo-green?period=2027-01-01"))
    assert not outside["relations"] and outside["contract"] is None
    assert client.get(READ + "/hidden-101?period=" + DAY).status_code == 404
    with factory.begin() as db:
        db.get(AgentClassification, ("a", "a1", "demo-green-daily", "")).level = "unclassified"
    data = get(client.get(READ + "/demo-green?period=" + DAY))
    assert not data["relations"] and "demo-green-daily" not in str(data)
    assert not get(client.get(READ + "?period=" + DAY))[0]["hasRelations"]
    monkeypatch.setenv("DATACONTROL_METADATA_CONTRACTS", "0")
    assert client.get(READ, params={"period": DAY}).status_code == 404


def test_template_is_only_a_candidate_until_independently_approved(pilot):
    c, factory, actor = pilot
    actor[0] = "manager"
    overview = get(c.get(ADMIN))
    candidate = next(item for item in overview["candidates"] if item.get("templateId"))
    assert candidate["cardinality"] == "unknown"
    assert c.get(ADMIN.replace("/tenants/a/", "/tenants/b/")).status_code == 404
    payload = proposed(candidate)
    for change in ({"cardinality": "unknown"}, {"pairs": payload["pairs"][:-1]},
                   {"direction": "right_to_left"}, {"timeAlignment": "unknown"}, {"sql": "not accepted"}):
        assert c.post(ADMIN + "/joins", json=payload | change).status_code == 422
    row = get(c.post(ADMIN + "/joins", json=payload))
    assert row["status"] == "pending"
    decision = {"ids": [row["id"]], "action": "approve"}
    assert c.post(ADMIN + "/decisions", json=decision).status_code == 403
    actor[0] = "policy_checker"
    assert c.post(ADMIN + "/decisions", json=decision | {"ids": [row["id"], "missing"]}).status_code == 404
    get(c.post(ADMIN + "/decisions", json=decision))
    assert c.post(ADMIN + "/decisions", json=decision).status_code == 409
    actor[0] = "reader"
    assert len(get(c.get(READ + "/demo-green?period=" + DAY))["relations"]) == 2
    actor[0] = "manager"
    get(c.post(ADMIN + "/decisions", json={"ids": [candidate["templateId"]], "action": "revoke"}))
    actor[0] = "reader"
    assert len(get(c.get(READ + "/demo-green?period=" + DAY))["relations"]) == 1
    with factory() as db:
        assert db.get(KnowledgeEpoch, 1).revision == 3
        assert "METADATA_CONTRACT_APPROVE" in set(db.scalars(select(OrganizationAudit.action)))


def test_field_loss_drift_and_header_only_are_not_approved(pilot):
    c, factory, actor = pilot
    with factory.begin() as db:
        db.get(Column, "demo-green-daily-1").standard_no = "CHANGED"
    assert not get(c.get(READ + "/demo-green?period=" + DAY))["relations"]
    with factory.begin() as db:
        db.get(AgentClassification, ("a", "a1", "demo-green", "demo-green-1")).level = "restricted"
    output = get(c.get(READ + "/demo-green?period=" + DAY))
    assert output["contract"] is None and not output["relations"] and "org_id" not in str(output)
    actor[0] = "manager"
    detail = get(c.get(ADMIN + "?datasetId=demo-green-daily"))
    assert detail["contract"]["status"] == "stale"
    assert c.get(ADMIN + "?targetId=hidden-101").status_code == 404


def test_partition_unknown_not_silently_non_partitioned(pilot):
    c, factory, actor = pilot
    actor[0] = "manager"
    with factory() as db:
        original = db.scalar(select(Record).where(Record.kind == "dataset", Record.dataset_id == "demo-green"))
        body = json.loads(original.payload) | dict(baseVersion=1, partitionState="unknown", partitionKeys=[],
                                                   requiredPartition=False)
    for invalid in ({"partitionState": "ordered"}, {"requiredPartition": True},
                    {"tableType": "history"}, {"roles": {}}, {"source": "select * from x"}):
        assert c.post(ADMIN + "/datasets", json=body | invalid).status_code == 422
    row = get(c.post(ADMIN + "/datasets", json=body))
    assert c.post(ADMIN + "/datasets", json=body).status_code == 409
    actor[0] = "policy_checker"
    get(c.post(ADMIN + "/decisions", json={"ids": [row["id"]], "action": "approve"}))
    actor[0] = "reader"
    result = get(c.get(READ + "/demo-green?period=" + DAY))
    assert result["contract"]["version"] == 2 and result["contract"]["partitionState"] == "unknown"
    assert not result["relations"]
    assert result["contract"]["snapshotCycle"] == "month"


def test_nominations_use_approved_roles_and_terminate_at_next_clause(pilot):
    from backend.app.db.report_models import ReportVersion
    from backend.tests.test_scoped_reports import seed_report_demo

    c, factory, actor = pilot
    actor[0] = "manager"

    def nomination():
        return next(item for item in get(c.get(ADMIN))["candidates"] if item["targetId"] == "demo-green-daily")

    initial = nomination()
    assert "标准编号" in initial["source"] and len(initial["pairs"]) == 6
    assert initial["cardinality"] == "unknown" and "clauseId" not in initial
    with factory.begin() as db:
        keys = seed_report_demo(db, "a", "a1", "demo-green", "org_id", "client_region", 2, 3, 4)
        versions = list(db.scalars(select(ReportVersion).where(ReportVersion.item_id == keys["monthly"])
                                   .order_by(ReportVersion.version)))
        versions[0].join_contract = "按批准的同日粒度关联 " + initial["target"]["tableName"]
        versions[1].join_contract = "禁止关联 " + initial["target"]["tableName"]
        previous_id = versions[0].id
    candidate = nomination()
    assert candidate["clauseId"] == previous_id and candidate["validTo"] == "2026-11-01"
    body = proposed(candidate)
    assert c.post(ADMIN + "/joins", json=body | {"validTo": DAY}).status_code == 409
    row = get(c.post(ADMIN + "/joins", json=body))
    actor[0] = "policy_checker"
    get(c.post(ADMIN + "/decisions", json={"ids": [row["id"]], "action": "approve"}))
    actor[0] = "reader"
    assert not get(c.get(READ + "/demo-green?period=" + DAY))["relations"]
    older = READ + "/demo-green?period=2026-09-30"
    assert len(get(c.get(older))["relations"]) == 1
    with factory.begin() as db:
        db.get(ReportVersion, previous_id).revision += 1
    assert not get(c.get(older))["relations"]


def test_batch_approval_is_atomic_and_checks_every_fingerprint(pilot):
    c, factory, actor = pilot
    actor[0] = "manager"
    with factory() as db:
        first, second = [json.loads(r.payload) | {"baseVersion": 1} for r in db.scalars(
            select(Record).where(Record.kind == "dataset").order_by(Record.dataset_id).limit(2))]
    ids = [get(c.post(ADMIN + "/datasets", json=spec))["id"] for spec in (first, second)]
    decision = {"ids": ids, "action": "approve"}
    actor[0] = "policy_checker"
    with factory.begin() as db:
        original = db.get(Column, second["keys"][0]).cn_name
        db.get(Column, second["keys"][0]).cn_name = "需复核的字段名"
    assert c.post(ADMIN + "/decisions", json=decision).status_code == 409
    with factory.begin() as db:
        assert [db.get(Record, key).status for key in ids] == ["pending", "pending"]
        db.get(Column, second["keys"][0]).cn_name = original
    get(c.post(ADMIN + "/decisions", json=decision))
    with factory() as db:
        assert [db.get(Record, key).status for key in ids] == ["approved", "approved"]
        assert db.get(KnowledgeEpoch, 1).revision == 2


def test_field_roles_formats_and_projection_follow_approval_and_drift(pilot):
    from backend.app.core.field_usage import field_usage
    from backend.app.db.models import Dataset
    c, factory, actor = pilot
    actor[0] = "manager"
    with factory() as db:
        original = db.scalar(select(Record).where(Record.kind == "dataset", Record.dataset_id == "demo-green"))
        body = json.loads(original.payload) | {"baseVersion": 1}
        table = db.get(Dataset, "demo-green")
        date_id, measure = body["businessDate"], body["snapshotMeasures"][0]
        profile, fields = field_usage(db, table, table.columns, False)
        assert profile["state"] == "approved" and fields[date_id]["partitionOrder"] == 1
        assert fields[date_id]["isBusinessDate"] and fields[date_id]["dateFormat"] == "DATE"
        assert fields[body["keys"][1]]["fieldKind"] == "dimension"
        assert fields[measure]["snapshotMeasure"] and fields[measure]["fieldKind"] == "measure"
        unregistered = db.get(Dataset, "demo-loan")
        missing, unknown = field_usage(db, unregistered, unregistered.columns, False)
        assert missing["state"] == "missing"
        assert all(not f["isBusinessDate"] and f["fieldKind"] == "unknown" for f in unknown.values())
    for bad in ({"fieldKinds": {date_id: "dimension"}}, {"fieldKinds": {measure: "time"}},
                {"dateFormats": {measure: "YYYYMM"}}, {"dateFormats": {date_id: "YYYY"}},
                {"dateFormats": {date_id: "YYYYMMDD"}}, {"partitionDayOffset": 1},
                {"fieldKinds": {"unknown-column": "dimension"}}):
        assert c.post(ADMIN + "/datasets", json=body | bad).status_code in {404, 422}
    org = body["keys"][1]
    changed = body | {"fieldKinds": {**body["fieldKinds"], org: "identifier"}}
    version = get(c.post(ADMIN + "/datasets", json=changed))
    with factory() as db:
        table = db.get(Dataset, "demo-green")
        assert field_usage(db, table, table.columns, False)[1][org]["fieldKind"] == "dimension"
    actor[0] = "policy_checker"
    get(c.post(ADMIN + "/decisions", json={"ids": [version["id"]], "action": "approve"}))
    with factory() as db:
        table = db.get(Dataset, "demo-green")
        profile, fields = field_usage(db, table, table.columns, False)
        assert profile["version"] == 2 and fields[org]["fieldKind"] == "identifier"
        db.get(Column, org).cn_name = "机构已换版"
        db.flush()
        stale, unknown = field_usage(db, table, table.columns, True)
        assert stale["state"] == "stale"
        assert all(not f["isBusinessDate"] and f["fieldKind"] == "unknown" for f in unknown.values())


def test_inventory_rules_review_and_scope(pilot):
    from backend.app.core.field_usage import field_usage
    from backend.app.db.models import Dataset
    c, factory, actor = pilot
    actor[0] = "manager"
    with factory() as db:
        original = db.scalar(select(Record).where(Record.kind == "dataset", Record.dataset_id == "demo-green"))
        body = json.loads(original.payload) | {"baseVersion": 1}
    measure, day = body["snapshotMeasures"][0], body["businessDate"]
    body["inventory"] = {"office": "统计指导处", "batch": "首次盘点", "asOf": "2026-12-31", "shared": False}
    for invalid in [{measure: {"aggregation": "weighted", "weight": "not-mine"}},
                    {measure: {"aggregation": "weighted", "weight": day}},
                    {measure: {"aggregation": "sum", "additive": "不可加"}},
                    {measure: {"partitionValues": ["a", "b"]}}, {measure: {"formula": "select * from loan"}}]:
        assert c.post(ADMIN + "/datasets", json=body | {"fieldInfo": invalid}).status_code in {404, 422}
    body["fieldInfo"] = {measure: {"aggregation": "sum", "additive": "半可加", "validation": "限定统计日"},
                         day: {"partitionValues": ["2026-11-30", "2026-12-31"]}}
    version = get(c.post(ADMIN + "/datasets", json=body))
    with factory() as db:
        table = db.get(Dataset, "demo-green")
        assert not field_usage(db, table, table.columns, False)[0]["inventory"]
    actor[0] = "policy_checker"
    get(c.post(ADMIN + "/decisions", json={"ids": [version["id"]], "action": "approve"}))
    with factory() as db:
        table = db.get(Dataset, "demo-green")
        profile, fields = field_usage(db, table, table.columns, False)
        assert profile["inventory"]["office"] == "统计指导处"
        assert fields[measure]["fieldInfo"]["aggregation"] == "sum"
        assert fields[day]["fieldKind"] == "technical" and len(fields[day]["fieldInfo"]["partitionValues"]) == 2
