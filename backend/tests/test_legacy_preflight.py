"""Offline governance checks use synthetic metadata and a private app snapshot."""
from datetime import date, datetime
import json
import sqlite3
from contextlib import closing

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.db.application_models import KnowledgeEpoch
from backend.app.db.metric_models import MetricIdentity, MetricVersion, ResultBinding
from backend.app.db.models import Base, BusinessRule, BusinessRuleAsset, Catalog, Column, Dataset, Metric, User
from backend.app.db.organization_models import AssetScope, Department, ScopedKnowledgeRule, Tenant
from scripts import legacy_preflight as audit

SECRET = "private-knowledge-credential-placeholder"


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    path = tmp_path / "application.db"
    url = "sqlite:///" + path.as_posix()
    monkeypatch.setenv("DATACONTROL_DATABASE_URL", url)
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    stamp = datetime(2026, 1, 1)
    with Session(engine) as db:
        db.add_all(User(id=i, username=f"operator{i}", display_name=SECRET) for i in (1, 2, 3))
        db.add_all([Tenant(id="unit", name=SECRET), Department(id="dept", tenant_id="unit", name=SECRET),
                    KnowledgeEpoch(id=1, revision=7), Catalog(catalog_code="c", catalog_name=SECRET),
                    AssetScope(dataset_id="ads", tenant_id="unit", department_id="dept"),
                    Dataset(asset_id="ads", owner_tenant_id="unit", table_name="t", biz_name=SECRET,
                            workspace_code="w", layer_code="ADS", catalog_code="c"),
                    Column(asset_id="f1", dataset_id="ads", column_name="amount", ordinal_no=1, data_type="INT"),
                    Column(asset_id="f2", dataset_id="ads", column_name="dt", ordinal_no=2, data_type="DATE"),
                    Metric(asset_id="source", metric_code="AMOUNT", metric_name=SECRET, aggregation="sum",
                           source_dataset_id="ads", measure_column="amount", time_field="dt"),
                    MetricIdentity(id="m", tenant_id="unit", department_id="dept", code="AMOUNT"),
                    MetricVersion(id="mv", metric_id="m", name=SECRET, version=1, revision=4, status="PUBLISHED",
                                  valid_from=date(2026, 1, 1), topic=SECRET, kind="BASE", spec=SECRET,
                                  review_note=SECRET, published_at=stamp, author_id=1, reviewer_id=2, publisher_id=3),
                    ResultBinding(version_id="mv", ordinal=0, dataset_id="ads", table_name="t", column_id="f1",
                                  column_name="amount", field_type="INT", form_code="f", form_version="1",
                                  item_code="item", position="A1"),
                    BusinessRule(id=42, rule_code="RULE", version=1, rule_name=SECRET, content=SECRET,
                                 rule_type="GENERAL", created_by=1, reviewed_by=2, published_by=3,
                                 reviewed_at=stamp, published_at=stamp, status="PUBLISHED"),
                    BusinessRuleAsset(rule_id=42, asset_type="TABLE", asset_id="ads"),
                    ScopedKnowledgeRule(id="rv", tenant_id="unit", department_id="dept", dataset_id="ads",
                                        code="RULE", name=SECRET, version=1, status="PUBLISHED", content=SECRET,
                                        author_id=1, reviewer_id=2, publisher_id=3, review_note=SECRET, updated_at=stamp)])
        db.commit()
    engine.dispose()
    common = {"tenantId": "unit", "departmentId": "dept"}
    plan = dict(knowledgeRevision=7, period="2026-01-31",
                metrics=[dict(common, legacyId="source", versionId="mv")],
                rules=[dict(common, legacyId=42, versionId="rv")])
    return path, plan


def inspect(plan):
    return audit.check(audit.Plan.model_validate_json(json.dumps(plan)))


def test_read_only_inventory_and_structural_match(catalog, tmp_path, capsys):
    path, plan = catalog
    before = path.read_bytes()
    assert audit.main([]) == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["totals"]["metrics"]["notMatched"] == summary["totals"]["rules"]["notMatched"] == 1
    manifest = tmp_path / "pairs.json"
    manifest.write_text(json.dumps(plan))
    assert audit.main(["--plan", str(manifest)]) == 0
    output = capsys.readouterr().out
    assert SECRET not in output and "AMOUNT" not in output and "dept" not in output
    result = json.loads(output)
    assert result["status"] == "review_required" and result["findings"] == []
    assert not result["migrationAllowed"] and not result["writesPerformed"]
    assert not any(result["sourceGaps"].values())
    assert before == path.read_bytes()
    engine = audit._engine()
    try:
        with engine.begin() as conn, pytest.raises(OperationalError, match="readonly"):
            conn.exec_driver_sql("CREATE TABLE forbidden (id INTEGER)")
    finally:
        engine.dispose()


@pytest.mark.parametrize(("statement", "reason"), [
    ("UPDATE ast_dataset SET owner_tenant_id='other'", "source_unavailable"),
    ("UPDATE sys_asset_scope SET department_id='other'", "source_unavailable"),
    ("UPDATE biz_scoped_metric SET tenant_id='other'", "target_unavailable"),
    ("UPDATE biz_scoped_metric_version SET status='WITHDRAWN'", "target_unavailable"),
    ("UPDATE biz_metric SET metric_kind='DERIVED'", "dependency_review"),
    ("UPDATE biz_metric SET measure_column='removed'", "missing_field"),
    ("UPDATE ast_column SET data_type='DECIMAL' WHERE asset_id='f1'", "invalid_ads_binding"),
    ("UPDATE biz_scoped_knowledge_rule SET department_id='other'", "target_unavailable"),
    ("UPDATE biz_scoped_knowledge_rule SET content='changed'", "rule_content_review"),
    ("UPDATE biz_business_rule SET published_by=1", "legacy_approval_review"),
    ("UPDATE biz_business_rule_asset SET asset_type='COLUMN'", "rule_scope_review"),
])
def test_fail_closed_on_scope_binding_or_approval_drift(catalog, statement, reason):
    path, plan = catalog
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(statement)
    report = inspect(plan)
    assert report["status"] == "blocked" and reason in {item["reason"] for item in report["findings"]}
    assert SECRET not in json.dumps(report)


def test_temporal_duplicate_and_stale_plans(catalog):
    _, plan = catalog
    assert inspect(plan | {"period":"2025-01-01"})["status"] == "blocked"
    assert inspect(plan | {"knowledgeRevision":6})["findings"][0]["reason"] == "stale_plan"
    plan["metrics"] *= 2
    assert inspect(plan)["findings"][0]["reason"] == "duplicate_pair"


def test_cli_errors_are_redacted_and_never_create_missing_db(catalog, tmp_path, monkeypatch, capsys):
    path = tmp_path / SECRET
    monkeypatch.setenv("DATACONTROL_DATABASE_URL", "sqlite:///" + path.as_posix())
    assert audit.main([]) == 2 and not path.exists()
    assert audit.main(["--apply", SECRET]) == 2
    monkeypatch.setattr(audit.access_policy, "ENV", "production")
    assert audit.main([]) == 2
    logs = capsys.readouterr()
    assert SECRET not in logs.out + logs.err


def test_inventory_identifies_unscoped_sources_before_mapping(catalog):
    path, _ = catalog
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE sys_tenant SET status='DISABLED'")
        db.execute("UPDATE biz_metric SET metric_kind='RATIO'")
    assert audit.check()["sourceGaps"] == {"metricsWithoutLiveScope": 1, "metricsRequiringDependencyReview": 1,
                                           "rulesWithoutSingleScopedTable": 1}
