"""Manager-facing totals, time semantics, visibility and actual native import events."""
from datetime import date, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import delete
from sqlalchemy.dialects import postgresql

from backend.app.api.scoped_assets import dataset, query
from backend.app.api.scoped_overview import _statement, overview
from backend.app.db.models import ChangeLog, Dataset, User
from backend.app.db.organization_models import OrganizationAudit, RoleBinding
from backend.tests.test_demo_directory import demo  # noqa: F401
from backend.tests.test_native_dictionary import case, factory  # noqa: F401
from backend.tests.test_native_dictionary_changes import batch, run  # noqa: F401

START, END = date(2026, 12, 1), date(2026, 12, 31)


def test_dashboard_rollups_match_drilldown_and_business_scope(demo):  # noqa: F811
    db, _, info = demo
    reader = db.get(User, 1)
    result = overview(START, END, reader, db)["data"]
    groups = result["catalogs"]
    assert sum(x["tables"] for x in groups) == sum(x["total"] for x in result["layers"]) == info["readerDatasets"]
    for key in ("tables", "fields"):
        assert sum(cell[key] for cell in result["matrix"]) == sum(group[key] for group in groups)
    assert sum(x["active"] for x in groups) == result["total"] > 10
    assert all(not x["pending"] and x["missing"] == 0 for x in groups)
    assert any(x["name"] == "地区贷款" for x in groups)
    for kind in ("added", "changed"):
        assert sum(x[kind] for x in groups) == sum(x[kind] for x in result["trend"]) > 0
        assert sum(x[kind] for x in groups) == overview(START, END, reader, db, kind=kind)["data"]["total"]
    assert sum(x["changes"] for x in groups) > sum(x["changed"] for x in groups)
    second = overview(START, END, reader, db, offset=10)["data"]
    assert second["total"] == result["total"] and second["catalogs"] == groups
    assert not {x["assetId"] for x in result["items"]} & {x["assetId"] for x in second["items"]}
    green = overview(START, END, reader, db, catalog="green", kind="changed")["data"]
    assert sum(x["total"] for x in green["layers"]) == 7
    assert all(x["catalog"] == "green" and x["changes"] for x in green["items"])
    assert next(x for x in green["items"] if x["assetId"] == "demo-green")["changes"] == 2
    assert _statement(query(db, reader)).compile(dialect=postgresql.dialect())
    with pytest.raises(HTTPException) as exc:
        overview(END, START, reader, db)
    assert exc.value.status_code == 422


def test_registration_proof_timezone_and_no_untrusted_history(demo):  # noqa: F811
    db, _, _ = demo
    reader = db.get(User, 1)
    db.execute(delete(ChangeLog))
    db.get(Dataset, "demo-green-daily").updated_at = datetime(2026, 12, 1)
    for key, month, day, hour, kind in [
        ("demo-green", 11, 30, 16, "元数据登记"), ("demo-green", 12, 1, 8, "CREATE"),
        ("demo-green", 12, 1, 9, "DESCRIPTION"), ("demo-green", 12, 1, 15, "CALIBER"),
        ("demo-green", 12, 1, 16, "MODIFY_COLUMN"),
        ("demo-green-daily", 11, 30, 15, "元数据登记"), ("demo-green-report", 12, 1, 7, "DICT_CHANGE"),
        ("demo-green-quarterly", 12, 1, 7, "untrusted-name"),
        ("hidden-111", 12, 1, 10, "CREATE"), ("hidden-111", 12, 1, 11, "CALIBER")]:
        db.add(ChangeLog(dataset_id=key, change_date=datetime(2026, month, day, hour),
                         change_type=kind, content="private-content", changed_by="private-actor"))
    db.add(OrganizationAudit(tenant_id="b", actor_id=7, object_id="demo-green-report",
                             action="DICTIONARY_DATASET_CREATE", created_at=datetime(2026, 12, 1)))
    db.commit()
    data = overview(START, START, reader, db)["data"]
    assert data["total"] == 1 and data["items"][0]["changes"] == 2
    assert "private-" not in str(data) and "untrusted-name" not in str(data)
    assert data["trend"] == [{"day": START, "added": 1, "changed": 1}]
    missing = overview(START, START, reader, db, catalog="green", kind="missing")["data"]
    assert missing["total"] == 5 and sum(x["unknown"] for x in data["catalogs"]) == 2
    assert overview(END, END, reader, db)["data"]["trend"] == []
    db.get(Dataset, "demo-green").status = "OFFLINE"
    db.commit()
    assert overview(START, START, reader, db)["data"]["total"] == 0
    db.execute(delete(RoleBinding).where(RoleBinding.user_id == 1))
    db.commit()
    assert not overview(START, START, reader, db)["data"]["catalogs"]
    with pytest.raises(HTTPException) as exc:
        overview(START, START, reader, db, catalog="green")
    assert exc.value.status_code == 404


def test_approved_import_increment_and_reversal(batch):  # noqa: F811
    def load():
        with batch.factory() as db:
            reader = db.get(User, batch.change["approverId"])
            return overview(date(2000, 1, 1), date(2999, 1, 1), reader, db)["data"]

    def apply(reverse=False):
        digest = run(batch, "preview", reverse=reverse)["planSha256"]
        run(batch, "approve", digest, reverse=reverse)
        run(batch, "apply", digest, reverse=reverse)

    baseline = load()
    assert baseline["catalogs"][0]["pending"] and baseline["total"] == 2
    assert all(x["registered"] and not x["changes"] for x in baseline["items"])
    with batch.factory() as db:
        reader = db.get(User, batch.change["approverId"])
        entry = baseline["items"][0]
        event, = dataset(entry["assetId"], reader, db)["data"]["changes"]
        assert event["changeType"] == "新增登记" and event["changeDate"].date() == entry["registered"]
        assert "actor" not in str(event)
    apply()
    current = load()
    assert current["total"] == 2 and current["catalogs"][0]["added"] == 2
    assert current["catalogs"][0]["changed"] == 1 and "private" not in str(current)
    assert batch.original[1]["datasetId"] not in str(current)
    apply(reverse=True)
    restored = load()
    assert restored["catalogs"][0]["changed"] == 2
    assert {x["lastType"] for x in restored["items"]} == {"反向修订"}
    assert "after" not in str(restored) and "before" not in str(restored)
