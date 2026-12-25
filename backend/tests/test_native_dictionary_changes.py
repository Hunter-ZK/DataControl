"""Two synthetic releases, an independent signed-in approver and a scoped operator."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

from backend.app.api.scoped_assets import dataset
from backend.app.api.scoped_knowledge import scoped_assets
from backend.app.db.application_models import AuditLog
from backend.app.db.models import ChangeLog, CodeTable, CodeValue, Column, DataStandard, Dataset, User
from backend.app.db.organization_models import Membership, OrganizationAudit, RoleBinding
from backend.app.db.report_models import ReportVersion
from backend.app.db.work_models import WorkItem
from backend.tests.test_native_dictionary import _apply, _counts, _file, case, factory  # noqa: F401
from backend.tests.test_scoped_reports import seed_report_demo
from scripts import native_dictionary_changes as tool


def run(c, action, digest=None, *, reverse=False):
    opts = dict(c.args)
    if action == "approve":
        opts["actor_id"] = c.change["approverId"]
    return tool.execute(c.factory, c.path, action=action, plan_sha256=digest, reverse=reverse, **opts)


@pytest.fixture
def batch(case):  # noqa: F811
    c = case
    assert _apply(c)["status"] == "created"
    tid, dept = c.spec["tenantId"], c.spec["departmentId"]
    with c.factory() as db:
        if db.get_bind().dialect.name == "sqlite":
            db.execute(text("CREATE TRIGGER test_log_epoch AFTER INSERT ON ast_change_log BEGIN "
                            "UPDATE sys_knowledge_epoch SET revision=revision+1 WHERE id=1; END"))
        password_hash = db.get(User, c.args["actor_id"]).password_hash
        reviewer = User(username="independent", role="SCOPED", status="ENABLED", display_name="审批",
                        password_hash=password_hash)
        db.add(reviewer)
        db.flush()
        db.add(Membership(user_id=reviewer.id, tenant_id=tid))
        db.flush()
        db.add_all([RoleBinding(id="approval", user_id=reviewer.id, tenant_id=tid,
                                role_code="UNIT_ADMIN", department_id=None),
                    RoleBinding(id="reader", user_id=reviewer.id, tenant_id=tid,
                                role_code="BASIC", department_id=dept)])
        db.commit()
        c.change = {**c.spec, "schemaVersion": 2, "tables": [],
                    "approverId": reviewer.id, "changeId": str(uuid4())}
    _file(c.path, c.change)
    c.change = run(c, "snapshot")
    c.original = deepcopy(c.change["tables"])
    a, b = c.change["tables"]
    a["columns"][0]["columnName"] = "district"
    a["columns"].append({"columnName": "stat_date", "cnName": "统计日期", "dataType": "DATE"})
    b["status"] = "OFFLINE"
    c.change["tables"].append({**c.spec["tables"][0], "schemaName": "renewed", "replaces": b["datasetId"]})
    _file(c.path, c.change)
    return c


def test_checked_apply_replay_reconciliation_and_separate_reversal(batch):
    c = batch
    plan = run(c, "preview")
    assert plan["counts"] == {"create": 1, "change": 1, "retire": 1, "conflict": 0, "unchanged": 0}
    # Pre-extension snapshots and receipts must not acquire extra null keys.
    assert all(set(f) == {"fieldId", "columnName", "cnName", "dataType"}
               for item in plan["items"] for f in item["after"]["columns"])
    digest = plan["planSha256"]
    with pytest.raises(tool.Refused, match="independent_approval_required"):
        run(c, "apply", digest)
    assert run(c, "approve", digest)["status"] == "approved"
    receipt = run(c, "apply", digest)
    assert receipt["countsBefore"] == {"datasets": 2, "online": 2, "fields": 4}
    assert receipt["countsAfter"] == {"datasets": 3, "online": 2, "fields": 7}
    after = _counts(c)
    assert run(c, "apply", digest)["status"] == "unchanged"
    assert run(c, "reconcile")["status"] == "reconciled"
    assert _counts(c) == after
    with c.factory() as db:
        old, retired = c.original
        row = db.get(Dataset, old["datasetId"])
        cols = {col.column_name: col.asset_id for col in row.columns}
        assert cols["district"] == old["columns"][0]["fieldId"]
        assert db.get(Dataset, retired["datasetId"]).status == "OFFLINE"
        assert retired["datasetId"] not in db.scalars(scoped_assets(c.spec["tenantId"], {c.spec["departmentId"]})).all()
        assert db.scalar(select(func.count()).select_from(ChangeLog)) == 3
        assert db.scalar(select(func.count()).select_from(ReportVersion)) == 0
    other = run(c, "preview", reverse=True)["planSha256"]
    assert other != digest
    run(c, "approve", other, reverse=True)
    rollback = run(c, "apply", other, reverse=True)
    assert rollback["countsAfter"] == {"datasets": 3, "online": 2, "fields": 6}
    with c.factory() as db:
        for row in c.original:
            assert tool._image(db.get(Dataset, row["datasetId"])) == row
        assert db.get(Dataset, plan["items"][2]["datasetId"]).status == "OFFLINE"
        assert db.scalar(select(func.count()).select_from(ChangeLog)) == 6


def test_conflicts_duplicate_tables_changed_definition_and_hidden_scope(batch):
    c = batch
    before = _counts(c)
    c.change["tables"][0]["definitionReview"] = True
    c.change["tables"].append(deepcopy(c.change["tables"][1]))
    _file(c.path, c.change)
    result = run(c, "preview")
    assert result["status"] == "blocked"
    assert "definition_requires_publication" in result["items"][0]["blockers"]
    assert "duplicate_table" in result["items"][1]["blockers"]
    with pytest.raises(tool.Refused, match="unresolved_conflicts"):
        run(c, "approve", result["planSha256"])
    c.change["tables"][0]["datasetId"] = uuid4().hex
    _file(c.path, c.change)
    with pytest.raises(tool.Refused, match="unknown_or_out_of_scope"):
        run(c, "preview")
    c.change["departmentId"] = c.adjacent
    _file(c.path, c.change)
    with pytest.raises(tool.Refused, match="target_mismatch"):
        run(c, "preview")
    assert _counts(c) == before


def test_no_silent_merge_no_field_loss_and_unchanged_rows(batch):
    c = batch
    old = deepcopy(c.original)
    old[0]["columns"].pop()
    c.change["tables"] = [*old, c.spec["tables"][1]]
    _file(c.path, c.change)
    result = run(c, "preview")
    assert "field_identity_mismatch" in result["items"][0]["blockers"]
    assert "name_occupied" in result["items"][2]["blockers"]
    c.change["tables"] = c.original
    _file(c.path, c.change)
    assert run(c, "preview")["counts"]["unchanged"] == 2


def test_impact_blocks_changed_dependencies_and_revoked_approval(batch):
    c = batch
    digest = run(c, "preview")["planSha256"]
    run(c, "approve", digest)
    actor, boss = c.spec["actorId"], c.change["approverId"]
    tenant, dept = c.spec["tenantId"], c.spec["departmentId"]
    a, b = c.original
    with c.factory() as db:
        extra = User(username="publisher", role="SCOPED", status="ENABLED", display_name="发布",
                     password_hash=db.get(User, actor).password_hash)
        db.add(extra)
        db.flush()
        seed_report_demo(db, tenant, dept, a["datasetId"], "org_region", "balance", actor, boss, extra.id)
        stamp = datetime(2026, 12, 5)
        db.add(WorkItem(id=str(uuid4()), tenant_id=tenant, department_id=dept, dataset_id=b["datasetId"],
                        request_key=str(uuid4()), request_hash="r", user_id=actor, question="不返回此问题",
                        kind="fields", plan="{}", source_hash="x", status="awaiting_review",
                        version=1, revision=1, attempt=0, available_at=stamp, created_at=stamp, updated_at=stamp))
        db.commit()
    result = run(c, "preview")
    assert len(result["items"][0]["impact"]["reports"]) == 3
    assert result["items"][1]["impact"]["work"][0]["status"] == "awaiting_review"
    assert "不返回此问题" not in str(result)
    with pytest.raises(tool.Refused, match="unresolved_conflicts"):
        run(c, "apply", digest)
    with c.factory() as db:
        assert db.get(Dataset, b["datasetId"]).status == "ONLINE"
        db.get(User, boss).status = "DISABLED"
        db.commit()
    with pytest.raises(tool.Refused, match="operator_not_authorized"):
        run(c, "apply", digest)


def test_atomic_failure_and_repair_with_drift_check(batch, monkeypatch):
    c = batch
    digest = run(c, "preview")["planSha256"]
    run(c, "approve", digest)
    before = _counts(c)
    save = tool._write

    def fail(db, spec, item, reverse):
        result = save(db, spec, item, reverse)
        if item["action"] == "retire":
            raise RuntimeError("interrupted")
        return result

    monkeypatch.setattr(tool, "_write", fail)
    with pytest.raises(RuntimeError, match="interrupted"):
        run(c, "apply", digest)
    assert before == _counts(c)
    monkeypatch.setattr(tool, "_write", save)
    with c.factory() as db:
        for row in c.original:
            assert tool._image(db.get(Dataset, row["datasetId"])) == row
        db.get(Dataset, c.original[0]["datasetId"]).biz_name = "并发改名"
        db.commit()
    with pytest.raises(tool.Refused, match="plan_changed"):
        run(c, "apply", digest)
    with c.factory() as db:
        db.get(Dataset, c.original[0]["datasetId"]).biz_name = c.original[0]["bizName"]
        db.commit()
    assert run(c, "apply", digest)["status"] == "applied"
    with c.factory() as db:
        db.delete(db.scalar(select(AuditLog).where(AuditLog.action == tool.APPROVE)))
        db.commit()
    with pytest.raises(tool.Refused, match="audit_conflict"):
        run(c, "reconcile")


def test_serialized_replay_is_recorded_once(batch):
    c = batch
    digest = run(c, "preview")["planSha256"]
    run(c, "approve", digest)
    # PostgreSQL fixture wraps all calls in one connection / outer transaction.
    with c.factory() as db:
        shared_connection = db.get_bind().dialect.name == "postgresql"
    if shared_connection:
        result = [run(c, "apply", digest), run(c, "apply", digest)]
    else:
        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(lambda _: run(c, "apply", digest), range(2)))
    assert sorted(row["status"] for row in result) == ["applied", "unchanged"]
    with c.factory() as db:
        assert len(db.scalars(select(OrganizationAudit).where(OrganizationAudit.action == tool.APPLY)).all()) == 1


def test_approved_metadata_is_scoped_to_columns_and_reversible(batch):
    c = batch
    table = deepcopy(c.original[0])
    c.change["tables"] = [table]
    region, balance = table["columns"]
    region.update(isPrimaryKey=True, bizDefinition="按机构所在地登记的地区编号。", standardNo="STD-REGION", codeTableNo="REF-AREA")
    balance.update(isPrimaryKey=False, unit="万元", bizDefinition="统计期末在账余额，单位为万元。")
    _file(c.path, c.change)
    # Even matching global identifiers must never make global definitions or values visible.
    with c.factory() as db:
        db.add(DataStandard(asset_id="std", standard_no="STD-REGION", standard_name="全局不可读标准"))
        db.add(CodeTable(asset_id="ref", code_table_no="REF-AREA", code_table_name="全局不可读码表"))
        db.flush()
        db.add(CodeValue(code_table_no="REF-AREA", code_value="XX", code_name="全局不可读码值"))
        db.commit()
    old = _counts(c)
    preview = run(c, "preview")
    assert preview["items"][0]["action"] == "change"
    assert preview["items"][0]["before"] == c.original[0]
    assert preview["items"][0]["after"] == table
    assert old == _counts(c)
    digest = preview["planSha256"]
    run(c, "approve", digest)
    assert run(c, "apply", digest)["status"] == "applied"
    assert run(c, "apply", digest)["status"] == "unchanged"
    assert run(c, "snapshot")["tables"] == [table]
    with c.factory() as db:
        result = dataset(table["datasetId"], db.get(User, c.spec["actorId"]), db)["data"]
        first, second = result["columns"]
        assert (first["assetId"], first["standardNo"], first["codeTableNo"], first["codeValues"]) == (
            region["fieldId"], "STD-REGION", "REF-AREA", [])
        assert first["isPrimaryKey"] is True and second["isPrimaryKey"] is False
        assert second["unit"] == "万元" and second["bizDefinition"] == balance["bizDefinition"]
        assert "全局不可读" not in str(result)
    undo = run(c, "preview", reverse=True)["planSha256"]
    run(c, "approve", undo, reverse=True)
    run(c, "apply", undo, reverse=True)
    assert run(c, "snapshot")["tables"] == c.original[:1]


def test_omitted_attributes_follow_field_id_and_explicit_null_is_reversible(batch):
    c = batch
    first = deepcopy(c.original[0])
    a, b = first["columns"]
    with c.factory() as db:
        region = db.get(Column, a["fieldId"])
        region.is_primary_key = True
        region.biz_definition, region.standard_no = "按机构划分", "STD-REGION"
        db.get(Column, b["fieldId"]).unit = "元"
        db.commit()
    # A legacy revision without optional keys is a no-op.
    c.change["tables"] = [first]
    _file(c.path, c.change)
    assert run(c, "preview")["counts"]["unchanged"] == 1
    a.update(columnName="district", standardNo=None)
    first["columns"].reverse()
    first["columns"].append({"columnName": "ratio", "cnName": "金额比率", "dataType": "DOUBLE", "unit": "%"})
    _file(c.path, c.change)
    plan = run(c, "preview")
    change = plan["items"][0]
    changed = change["after"]["columns"]
    assert changed[0]["unit"] == "元" and "unit" not in changed[1]
    assert changed[1]["isPrimaryKey"] is True
    assert changed[1]["bizDefinition"] == "按机构划分" and "standardNo" not in changed[1]
    assert changed[2]["unit"] == "%"
    run(c, "approve", plan["planSha256"])
    run(c, "apply", plan["planSha256"])
    assert run(c, "snapshot")["tables"] == [change["after"]]
    undo = run(c, "preview", reverse=True)["planSha256"]
    run(c, "approve", undo, reverse=True)
    run(c, "apply", undo, reverse=True)
    assert run(c, "snapshot")["tables"] == [change["before"]]


def test_metadata_approval_detects_file_and_database_drift(batch):
    c = batch
    c.change["tables"] = [deepcopy(c.original[0])]
    col = c.change["tables"][0]["columns"][1]
    col["unit"] = "元"
    _file(c.path, c.change)
    digest = run(c, "preview")["planSha256"]
    run(c, "approve", digest)
    col["unit"] = "万元"
    _file(c.path, c.change)
    with pytest.raises(tool.Refused, match="change_id_already_used"):
        run(c, "apply", digest)
    col["unit"] = "元"
    _file(c.path, c.change)
    with c.factory() as db:
        db.get(Column, col["fieldId"]).biz_definition = "另一位经办人已核实的定义"
        db.commit()
    with pytest.raises(tool.Refused, match="plan_changed"):
        run(c, "apply", digest)
    with c.factory() as db:
        assert db.get(Column, col["fieldId"]).unit is None


def test_field_only_edits_do_not_bypass_existing_reference_checks(batch):
    c = batch
    c.change["tables"] = [deepcopy(c.original[0])]
    table = c.change["tables"][0]
    table["columns"][1]["unit"] = "万元"
    _file(c.path, c.change)
    with c.factory() as db:
        actor = c.spec["actorId"]
        extra = User(username="publisher", role="SCOPED", status="ENABLED", display_name="发布",
                     password_hash=db.get(User, actor).password_hash)
        db.add(extra)
        db.flush()
        seed_report_demo(db, c.spec["tenantId"], c.spec["departmentId"], table["datasetId"],
                         "org_region", "balance", actor, c.change["approverId"], extra.id)
        db.commit()
    plan = run(c, "preview")
    assert "dependencies_require_review" in plan["items"][0]["blockers"]
    with pytest.raises(tool.Refused, match="unresolved_conflicts"):
        run(c, "approve", plan["planSha256"])


def test_invalid_optional_metadata_is_rejected_before_authorization(batch):
    c = batch
    for key, value in (("unit", ""), ("unit", "元" * 33), ("bizDefinition", "统计内容\n新行"),
                       ("bizDefinition", "密钥内容"), ("bizDefinition", "本期 SELECT balance"),
                       ("standardNo", "A" * 65), ("codeTableNo", "https://other"),
                       ("codeTableNo", {}), ("codeValues", ["真实值"])):
        invalid = deepcopy(c.change)
        invalid["tables"][0]["columns"][1][key] = value
        _file(c.path, invalid)
        with pytest.raises(tool.Refused, match="invalid_change"):
            run(c, "preview")
