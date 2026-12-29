"""Offline, read-only crosswalk for legacy metrics and knowledge. No migration mode."""
import argparse
from collections import Counter
from datetime import date
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import BaseModel, ConfigDict, Field, PositiveInt
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from backend.app.core import access_policy, metric_registry
from backend.app.db.application_models import KnowledgeEpoch
from backend.app.db.metric_models import MetricDependency, MetricIdentity, MetricVersion, ResultBinding
from backend.app.db.models import BusinessRule, BusinessRuleAsset, Column, Dataset, Metric
from backend.app.db.organization_models import AssetScope, Department, ScopedKnowledgeRule, Tenant


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    tenantId: str = Field(min_length=1, max_length=36)
    departmentId: str = Field(min_length=1, max_length=36)
    versionId: str = Field(min_length=1, max_length=36)


class MetricPair(Pair):
    legacyId: str = Field(min_length=1, max_length=32)


class RulePair(Pair):
    legacyId: PositiveInt


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    knowledgeRevision: PositiveInt
    period: date
    metrics: list[MetricPair] = Field(max_length=2000)
    rules: list[RulePair] = Field(max_length=2000)


def _engine():
    # Never bootstrap the normal application engine or enable WAL on the source.
    if access_policy.ENV not in {"development", "test"}:
        raise ValueError("Offline verification only")
    url = make_url(os.environ["DATACONTROL_DATABASE_URL"])
    if url.query or not url.database:
        raise ValueError("Explicit, unmodified database URL required")
    if url.drivername == "sqlite":
        path = Path(url.database)
        if not path.is_absolute() or not path.is_file():
            raise ValueError("Existing application snapshot required")
        uri = path.resolve().as_uri() + "?mode=ro"
        return create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True),
                             poolclass=NullPool, hide_parameters=True)
    if (url.drivername == "postgresql+psycopg" and access_policy.ENV == "test"
            and url.host in {"localhost", "127.0.0.1", "::1"} and url.database.startswith("dc_test_")):
        return create_engine(url, poolclass=NullPool, hide_parameters=True,
                             connect_args={"connect_timeout": 5, "options":
                                           "-c default_transaction_read_only=on -c statement_timeout=10000"})
    raise ValueError("Unsupported application profile")


def _active_assets():
    return (select(Dataset.asset_id).join(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
            .join(Department, Department.id == AssetScope.department_id)
            .join(Tenant, Tenant.id == Department.tenant_id)
            .where(Dataset.owner_tenant_id == Tenant.id, AssetScope.tenant_id == Tenant.id,
                   Dataset.status == "ONLINE", Tenant.status == "ENABLED"))


def _scope(pair):
    return _active_assets().where(Tenant.id == pair.tenantId, Department.id == pair.departmentId)


def _gaps(db):
    """Classify source-side risks even before an operator supplies a crosswalk."""
    links = BusinessRuleAsset
    count = select(func.count()).select_from(links).where(links.rule_id == BusinessRule.id).scalar_subquery()
    bound = select(links.rule_id).where(links.rule_id == BusinessRule.id, links.asset_type == "TABLE",
                                       links.asset_id.in_(_active_assets())).exists()
    metrics = select(func.count()).select_from(Metric).where(Metric.status == "ONLINE")
    rules = select(func.count()).select_from(BusinessRule).where(BusinessRule.status == "PUBLISHED")
    return {
        "metricsWithoutLiveScope": db.scalar(metrics.where(Metric.source_dataset_id.not_in(_active_assets()))),
        "metricsRequiringDependencyReview": db.scalar(metrics.where(Metric.metric_kind != "BASE")),
        "rulesWithoutSingleScopedTable": db.scalar(rules.where((count != 1) | ~bound)),
    }


def _metric(db, pair, period):
    source = db.execute(select(Metric.source_dataset_id, Metric.measure_column, Metric.time_field,
                               Metric.metric_code, Metric.metric_kind)
                        .where(Metric.asset_id == pair.legacyId, Metric.status == "ONLINE",
                               Metric.source_dataset_id.in_(_scope(pair)))).one_or_none()
    if source is None:
        return "source_unavailable"
    names = {source.measure_column, source.time_field}
    fields = dict(db.execute(select(Column.column_name, Column.asset_id)
                             .where(Column.dataset_id == source.source_dataset_id,
                                    Column.column_name.in_(names))).all())
    if set(fields) != names:
        return "missing_field"
    # Same reporting-day interval and three-person approval as the scoped registry.
    area = [pair.departmentId]
    current = metric_registry._rows(pair.tenantId, area, period).with_only_columns(
        MetricIdentity.code, MetricVersion.kind).where(MetricVersion.id == pair.versionId)
    target = db.execute(current).one_or_none()
    if target is None:
        return "target_unavailable"
    if target.code != source.metric_code:
        return "code_mismatch"
    if (source.metric_kind != "BASE" or target.kind != "BASE"
            or db.scalar(select(MetricDependency.input_id).where(
                MetricDependency.version_id == pair.versionId).limit(1))):
        return "dependency_review"
    frozen = db.scalar(select(func.count()).select_from(ResultBinding)
                       .where(ResultBinding.version_id == pair.versionId))
    valid = metric_registry.visible_bindings(pair.tenantId, area).with_only_columns(
        ResultBinding.dataset_id, ResultBinding.column_id).where(ResultBinding.version_id == pair.versionId)
    coordinates = db.execute(valid).all()
    if not frozen or len(coordinates) != frozen:
        return "invalid_ads_binding"
    if (source.source_dataset_id, fields[source.measure_column]) not in coordinates:
        return "lineage_review"
    return None


def _rule(db, pair, _period):
    old, new = BusinessRule, ScopedKnowledgeRule
    # A narrower field, metric, reference or multi-table rule must not turn
    # into a broad, single-table rule just because a reviewer chose one link.
    links = db.execute(select(BusinessRuleAsset.asset_type, BusinessRuleAsset.asset_id)
                       .where(BusinessRuleAsset.rule_id == pair.legacyId).limit(2)).all()
    if len(links) != 1 or links[0].asset_type != "TABLE":
        return "rule_scope_review"
    dataset = links[0].asset_id
    source = db.execute(select(old.rule_code, old.created_by, old.reviewed_by, old.published_by)
                        .where(old.id == pair.legacyId, old.status == "PUBLISHED",
                               old.reviewed_at.is_not(None), old.published_at.is_not(None),
                               old.reviewed_at <= old.published_at,
                               _scope(pair).where(Dataset.asset_id == dataset).exists())).one_or_none()
    if source is None:
        return "source_unavailable"
    actors = {source.created_by, source.reviewed_by, source.published_by}
    if None in actors or len(actors) != 3:
        return "legacy_approval_review"
    # Compare in the DB. No rule bodies, notes or names enter the report.
    target = db.execute(select(new.code, (old.content == new.content).label("same_body"))
                        .select_from(new).join(old, old.id == pair.legacyId)
                        .where(new.id == pair.versionId, new.tenant_id == pair.tenantId,
                               new.department_id == pair.departmentId, new.dataset_id == dataset,
                               new.status == "PUBLISHED", new.author_id != new.reviewer_id,
                               new.author_id != new.publisher_id, new.reviewer_id != new.publisher_id,
                               func.length(func.trim(new.review_note)) >= 10)).one_or_none()
    if target is None:
        return "target_unavailable"
    if source.rule_code != target.code:
        return "code_mismatch"
    if not target.same_body:
        return "rule_content_review"
    return None


def _inventory(db, plan):
    epoch = db.scalar(select(KnowledgeEpoch.revision).where(KnowledgeEpoch.id == 1))
    if not epoch:
        raise ValueError("Missing knowledge epoch")
    findings = []
    totals = {}
    if plan and plan.knowledgeRevision != epoch:
        findings.append({"reason": "stale_plan"})
        plan = None
    for key, model, active, inspect in (
        ("metrics", Metric, "ONLINE", _metric),
        ("rules", BusinessRule, "PUBLISHED", _rule),
    ):
        # Never reflect arbitrary database values (including status text) in output.
        counts = dict(db.execute(select(model.status, func.count()).group_by(model.status)).all())
        live = counts.get(active, 0)
        pairs = getattr(plan, key) if plan else []
        sources = Counter(p.legacyId for p in pairs)
        targets = Counter(p.versionId for p in pairs)
        matched = 0
        for number, pair in enumerate(pairs, 1):
            reason = ("duplicate_pair" if sources[pair.legacyId] > 1 or targets[pair.versionId] > 1
                      else inspect(db, pair, plan.period))
            if reason:
                findings.append({"group": key, "row": number, "reason": reason})
            else:
                matched += 1
        totals[key] = {"total": sum(counts.values()), "active": live, "matched": matched,
                       "notMatched": live - matched, "excluded": sum(counts.values()) - live}
        if live > matched:
            findings.append({"group": key, "reason": "coverage_gap"})
    return {"status": "blocked" if findings else "review_required", "knowledgeRevision": epoch,
            "totals": totals, "sourceGaps": _gaps(db), "findings": findings,
            "migrationAllowed": False, "writesPerformed": False}


def check(plan=None):
    engine = _engine()
    try:
        with Session(engine, autoflush=False) as db:
            if engine.dialect.name == "sqlite":
                db.execute(text("PRAGMA query_only = ON"))
                db.execute(text("BEGIN"))
            else:
                db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            return _inventory(db, plan)
    finally:
        engine.dispose()


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Invalid parameters")


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--plan", type=Path, help="Explicit JSON crosswalk using immutable version IDs")
    try:
        args = parser.parse_args(argv)
        plan = None
        if args.plan:
            if not args.plan.is_file() or args.plan.stat().st_size > 2_000_000:
                raise ValueError("Invalid plan")
            plan = Plan.model_validate_json(args.plan.read_bytes())
        result = check(plan)
    except Exception:
        # DSNs, SQL text and metadata may be present even in validation errors.
        result = {"status": "error", "reason": "check_profile_schema_or_plan", "migrationAllowed": False}
    print(json.dumps(result, sort_keys=True))
    return {"review_required": 0, "blocked": 1, "error": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
