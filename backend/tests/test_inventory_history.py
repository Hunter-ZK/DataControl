"""Period roll-forward, lineage evidence and hard authorization boundaries."""
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from backend.app.api import inventory_admin as admin
from backend.app.api.scoped_overview import historical_overview, history_detail
from backend.app.core import inventory_history as history
from backend.app.db.inventory_models import InventoryPoint as Point
from backend.app.db.models import Dataset, User
from backend.app.demo_metrics import seed_metrics
from backend.app.demo_scenarios import seed_scenarios
from backend.tests.test_demo_directory import demo  # noqa: F401
from backend.tests.test_metadata_contracts import pilot, seeded  # noqa: F401
from backend.tests.test_native_dictionary import case, factory  # noqa: F401
from backend.tests.test_native_dictionary_changes import batch, run  # noqa: F401

START, END = date(2026, 12, 1), date(2026, 12, 31)


def test_history_rollforward_and_impact(demo, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DATACONTROL_SCOPED_WORK", "1")
    monkeypatch.setenv("DATACONTROL_SCOPED_GUIDANCE", "1")
    db, _, _ = demo
    seed_scenarios(db)
    db.commit()
    seed_metrics(db)
    db.commit()
    history.seed_demo(db)
    reader = db.get(User, 1)
    summary = historical_overview(START, END, reader, db)["data"]
    assert not summary["missing"] and not summary["drift"]
    assert summary["totals"] == dict(opening=154, closing=184, openingFields=1590, closingFields=1900,
                                     registered=30, retired=1, restored=1, inbound=1, outbound=1, assigned=0,
                                     changed=48, revisions=53, baseline=0, balance=0)
    assert all(group["balance"] == 0 for group in summary["groups"])
    moved = historical_overview(START, END, reader, db, "test", "outbound")["data"]
    assert moved["total"] == 1 and moved["rows"][0]["previous"] == "地区贷款"
    day = date(2026, 12, 17)
    day_totals = historical_overview(day, day, reader, db)["data"]["totals"]
    assert day_totals["retired"] == 1 and day_totals["restored"] == 0
    assert day_totals["closing"] == day_totals["opening"] + day_totals["registered"] - 1
    pid = db.scalar(select(Point.id).where(Point.dataset_id == "demo-green", Point.kind == "change")
                    .order_by(Point.revision))
    detail = history_detail(pid, date(2026, 12, 30), reader, db)["data"]
    assert next(f for f in detail["fields"] if f["name"] == "green_balance")["changes"] == [
        dict(label="单位", before="万元", after="元")]
    impact = detail["impact"]
    assert impact["tables"] and "hidden" not in str(impact)
    assert {"GREEN_BALANCE", "GREEN_SHARE"} <= {r["code"] for r in impact["metrics"]}
    assert "G01" in {r["reportCode"] for r in impact["reports"]}
    for uid in (6, 7, 8):
        user = db.get(User, uid)
        assert historical_overview(START, END, user, db)["data"]["totals"]["closing"] < 184
        with pytest.raises(HTTPException) as exc:
            history_detail(pid, END, user, db)
        assert exc.value.status_code == 404
    # A missing intermediate definition must not be mistaken for a restoration.
    db.delete(db.get(Point, moved["rows"][0]["pointId"]))
    db.flush()
    assert historical_overview(START, END, reader, db)["data"]["drift"] == 1
    with pytest.raises(HTTPException) as interrupted:
        history_detail(pid, END, reader, db)
    assert interrupted.value.status_code == 409


def test_unobserved_history_and_unexplained_changes_are_not_new_tables(demo):  # noqa: F811
    db, _, _ = demo
    reader = db.get(User, 1)
    old = date(2025, 11, 1)
    assert historical_overview(old, old, reader, db)["data"]["missing"] == 184
    assert history.baseline(db) == 204
    assert history.baseline(db) == 0
    before = historical_overview(old, old, reader, db)["data"]
    assert before["incompleteOpening"] == before["incompleteClosing"] == 184
    assert before["total"] == before["totals"]["registered"] == 0
    db.get(Dataset, "demo-green").status = "OFFLINE"
    assert historical_overview(old, old, reader, db)["data"]["drift"] == 1
    assert history.record(db, ["demo-green"], "baseline") == 1
    assert historical_overview(old, old, reader, db)["data"]["drift"] == 1
    with pytest.raises(HTTPException):
        admin.directory(reader, db)


def test_import_move_reversal_and_stale_submission(batch):  # noqa: F811
    c = batch
    dept = c.spec["departmentId"]
    did = c.original[0]["datasetId"]
    with c.factory() as db:
        actor = db.get(User, c.args["actor_id"])
        page = admin.directory(actor, db, dept)["data"]
        row = next(r for r in page["items"] if r["id"] == did)
        assert row["revision"] == 1
        move = admin.Move(departmentId=dept, datasetId=did, previous=row["catalog"], revision=1, newName="小微贷款")
        code = admin.classify(move, actor, db)["data"]["catalog"]
        assert admin.directory(actor, db, dept)["data"]["catalogs"][code] == "小微贷款"
        assert admin.reconcile(admin.Target(departmentId=dept), actor, db)["data"]["recorded"] == 0
        with pytest.raises(HTTPException) as stale:
            admin.classify(move, actor, db)
        assert stale.value.status_code == 409
        with pytest.raises(HTTPException) as other:
            admin.directory(actor, db, "foreign")
        assert other.value.status_code == 403
    for reverse in (False, True):
        digest = run(c, "preview", reverse=reverse)["planSha256"]
        run(c, "approve", digest, reverse=reverse)
        run(c, "apply", digest, reverse=reverse)
    with c.factory() as db:
        points = db.scalars(select(Point).where(Point.dataset_id == did).order_by(Point.revision)).all()
        assert [r.kind for r in points] == ["register", "move", "change", "reverse"]
        assert points[-1].catalog_code == code
        actor = db.get(User, c.args["actor_id"])
        diff = history_detail(points[2].id, END, actor, db)["data"]
        assert {f["state"] for f in diff["fields"]} == {"未变", "修改", "新增"}


def test_maintenance_access_without_corrections_and_offline_visibility(demo, monkeypatch):  # noqa: F811
    from backend.app.api import auth
    from backend.app.db.organization_models import RoleBinding
    from backend.app.demo_directory import add_demo_maintainer
    monkeypatch.setenv("DATACONTROL_SCOPED_CORRECTIONS", "0")
    db, _, _ = demo
    staff = add_demo_maintainer(db, "fixture-hash")
    reader = db.get(User, 1)
    db.commit()
    history.seed_demo(db)
    db.commit()
    flags = auth._identity(db, staff)
    assert flags["inventoryManage"] and auth._admin_allowed(db, staff)
    assert not flags["orgManage"] and not flags["correctionManage"] and not flags["knowledgeManage"]
    assert not auth._identity(db, reader)["inventoryManage"] and not auth._admin_allowed(db, reader)
    rows = admin.directory(staff, db)["data"]
    assert [d["id"] for d in rows["departments"]] == ["a1"]
    row = rows["items"][0]
    invalid = admin.Move(departmentId="a1", datasetId=row["id"], previous=row["catalog"],
                         revision=row["revision"], newName="真实明细")
    with pytest.raises(HTTPException) as blocked:
        admin.classify(invalid, staff, db)
    assert blocked.value.status_code == 422
    db.get(Dataset, "demo-green").status = "OFFLINE"
    history.record(db, ["demo-green"], "change")
    db.commit()
    redacted = historical_overview(START, END, reader, db, kind="moved")["data"]["rows"][0]
    assert redacted["tableName"] is None and redacted["pointId"] is None
    pid = historical_overview(START, END, staff, db, kind="moved")["data"]["rows"][0]["pointId"]
    assert history_detail(pid, END, staff, db)["data"]["impact"] is None
    with pytest.raises(HTTPException) as hidden:
        history_detail(pid, END, reader, db)
    assert hidden.value.status_code == 404
    db.delete(db.get(RoleBinding, "demo-maintainer"))
    db.commit()
    assert not auth._admin_allowed(db, staff)
    with pytest.raises(HTTPException):
        admin.directory(staff, db)


def test_only_published_rules_enter_the_field_history(pilot):  # noqa: F811
    import json
    from backend.app.db.metadata_contract_models import MetadataContract
    from backend.tests.test_metadata_contracts import ADMIN, get
    client, sessions, actors = pilot
    actors[0] = "manager"
    with sessions() as db:
        original = db.scalar(select(MetadataContract).where(
            MetadataContract.kind == "dataset", MetadataContract.dataset_id == "demo-green"))
        spec = json.loads(original.payload)
        key = spec["keys"][1]
    new = spec | {"baseVersion": 1, "fieldKinds": {**spec["fieldKinds"], key: "identifier"}}
    version = get(client.post(ADMIN + "/datasets", json=new))
    with sessions() as db:
        assert not db.scalar(select(Point.id))
    actors[0] = "policy_checker"
    for action in ("approve", "revoke"):
        get(client.post(ADMIN + "/decisions", json={"ids": [version["id"]], "action": action}))
    with sessions() as db:
        points = db.scalars(select(Point).order_by(Point.revision)).all()
        assert [p.kind for p in points] == ["baseline", "approve", "revoke"]
        body = json.loads(points[1].image)
        fields = body["fields"]
        assert fields[key]["role"] == "标识字段"
        assert fields[spec["businessDate"]]["format"] == "DATE"
        assert fields[spec["businessDate"]]["partition"] == 1
        assert fields[spec["businessDate"]]["businessDate"]
        assert body["table"]["partitionDayOffset"] == 0
        assert "role" not in json.loads(points[2].image)["fields"][key]
        approved = history_detail(points[1].id, END, db.get(User, 1), db)["data"]
        changes = [f["changes"] for f in approved["fields"] if f["state"] == "修改"]
        assert changes == [[dict(label="业务角色", before="维度字段", after="标识字段")]]
