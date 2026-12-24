"""Maintenance must fail loudly on drift without ever printing user data."""
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import sessionmaker

from backend.app.db.application_models import AuditLog
from backend.app.db.guidance_models import GuidanceRun
from backend.app.db.models import Column, User
from backend.app.db.organization_models import AssetScope, OrganizationAudit, RolePermission
from backend.app.db.report_models import ReportDecision, ReportIssue, ReportVersion
from backend.app.db.work_models import WorkItem
from backend.tests.test_scoped_reports import directory, factory  # noqa: F401
from scripts import native_operations as ops

SENSITIVE = "never-log-sensitive-question"


def _now():
    return datetime.now(UTC).replace(tzinfo=None)


def _reader(db):
    return db.scalar(select(User.id).where(User.username == "reports_reader"))


def _counts(db):
    return [db.scalar(select(func.count()).select_from(model))
            for model in (ReportIssue, ReportDecision, ReportVersion, AuditLog, OrganizationAudit, WorkItem)]


@pytest.mark.usefixtures("directory")
def test_dry_run_retention_idempotence_and_no_business_deletes(factory):  # noqa: F811
    now = _now()
    with factory() as db:
        uid = _reader(db)
        for age, remaining in ((25, -1), (5, 19), (49, 10), (1, -1)):
            db.add(GuidanceRun(id=str(uuid4()), tenant_id="reports-a", user_id=uid, request_key=str(uuid4()),
                               fingerprint="a" * 64, intent="explain", period=now.date(), right_period=now.date(),
                               references_json=SENSITIVE, created_at=now - timedelta(hours=age),
                               expires_at=now + timedelta(hours=remaining)))
        db.commit()
        before = _counts(db)
    result = ops.run(factory)
    assert result["status"] == "ok", result
    assert result["eligibleGuidance"] == 1 and result["deletedGuidance"] == 0
    assert SENSITIVE not in json.dumps(result) and "reports-a" not in json.dumps(result)
    assert ops.run(factory, cleanup=True)["deletedGuidance"] == 1
    assert ops.run(factory, cleanup=True)["deletedGuidance"] == 0
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(GuidanceRun)) == 3
        assert _counts(db) == before


@pytest.mark.usefixtures("directory")
def test_authorization_approval_source_and_audit_drift(factory):  # noqa: F811
    with factory() as db:
        first = db.scalar(select(ReportVersion).where(ReportVersion.version == 2))
        first.review_note = SENSITIVE
        db.get(Column, "a1customer").column_name = "changed"
        db.execute(delete(ReportDecision).where(ReportDecision.version_id == first.id, ReportDecision.revision == 1))
        db.execute(delete(OrganizationAudit).where(OrganizationAudit.object_id == first.id,
                                                    OrganizationAudit.action == "REPORT_APPROVE"))
        db.add(RolePermission(tenant_id="reports-a", role_code="BASIC", permission="org:manage"))
        db.commit()
    result = ops.run(factory)
    checks = result["checks"]
    assert result["status"] == "alert"
    for key in ("invalidReportSources", "invalidApprovals", "invalidDecisions", "invalidPermissions"):
        assert checks[key] == 1, checks
    # Missing approval log plus the two logs orphaned by the deleted creation decision.
    assert checks["unreconciledAudits"] == 3
    assert SENSITIVE not in json.dumps(result)
    with factory() as db:
        db.get(AssetScope, "a1").department_id = "a2"
        db.commit()
    assert ops.run(factory)["checks"]["invalidReportSources"] == 3


@pytest.mark.usefixtures("directory")
def test_work_and_ticket_thresholds_are_read_only(factory):  # noqa: F811
    now = _now()
    with factory() as db:
        uid = _reader(db)
        row = db.scalar(select(ReportVersion).where(ReportVersion.version == 2))
        db.add(ReportIssue(id=str(uuid4()), version_id=row.id, period=now.date(), reporter_id=uid,
                           reason=SENSITIVE, created_at=now - timedelta(hours=49)))
        for status, age in (("queued", 11), ("queued", -12), ("running", 2), ("awaiting_input", 8 * 24 * 60)):
            then = now - timedelta(minutes=age)
            db.add(WorkItem(id=str(uuid4()), tenant_id="reports-a", user_id=uid, department_id="a1",
                            dataset_id="a1", status=status, version=1, revision=1, attempt=1, kind="test",
                            question=SENSITIVE, plan="{}", source_hash="a"*64, request_key=str(uuid4()),
                            request_hash="b"*64, available_at=then, lease_until=then if status == "running" else None,
                            created_at=then, updated_at=then))
        db.commit()
        before = _counts(db)
    report = ops.run(factory, cleanup=True)
    assert report["status"] == "alert" and report["queued"] == 2
    assert report["checks"]["unauthorizedActiveWork"] == 4
    for key in ("overdueIssues", "overdueQueue", "expiredLeases", "expiredWaits"):
        assert report["checks"][key] == 1
    assert SENSITIVE not in json.dumps(report)
    larger = ops.run(factory, issue_hours=72, queue_minutes=30)
    assert not larger["checks"]["overdueIssues"] and not larger["checks"]["overdueQueue"]
    with factory() as db:
        assert _counts(db) == before
        assert db.scalar(select(ReportIssue.status)) == "OPEN"
        assert db.scalar(select(WorkItem.id).where(WorkItem.status == "running")) is not None


def test_postgres_distributed_lock_and_read_only_snapshot(factory):  # noqa: F811
    with factory() as db:
        bind = db.get_bind()
        if bind.dialect.name == "sqlite":
            assert ops.run(factory)["status"] == "ok"
            return
        engine = bind.engine
        with engine.connect() as other:
            assert other.scalar(text("SELECT pg_try_advisory_xact_lock(721264, 6)"))
            assert ops.run(sessionmaker(engine), cleanup=True) == {"status": "busy"}
        assert ops.run(sessionmaker(engine))["status"] == "ok"


def test_cli_error_is_redacted_and_timer_is_read_only(capsys, monkeypatch):
    monkeypatch.delenv("DATACONTROL_DATABASE_URL", raising=False)
    assert ops.main([]) == 2
    assert ops.main(["--clean"]) == 2
    assert ops.main(["--queue-minutes", SENSITIVE]) == 2
    captured = capsys.readouterr()
    assert SENSITIVE not in captured.out + captured.err
    assert all(json.loads(line)["status"] == "error" for line in captured.out.splitlines())
    with pytest.raises(ValueError):
        ops.run(None, queue_minutes=0)
    unit = Path(__file__).resolve().parents[2] / "deploy/linux/datacontrol-maintenance.service"
    assert "scripts/native_operations.py" in unit.read_text()
    assert "--cleanup" not in unit.read_text()
