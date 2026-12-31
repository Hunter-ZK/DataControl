"""Effective business catalog and usage, scoped on every read and write."""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from backend.app.core import auth_sessions, metric_activity, metric_registry as registry, scoped_permissions as permissions
from backend.app.core.metric_contract import MetricSpec
from backend.app.db.metric_models import (
    MetricIdentity as Metric, MetricVersion as Version, MetricVisit as Visit, ResultBinding as Binding,
)


def _current(actor, member, day):
    allowed = permissions.readable_departments(actor.id, member.tenant_id)
    return allowed, registry._rows(member.tenant_id, allowed, day)


def _selected(db, actor, member, day, metric_id):
    allowed, rows = _current(actor, member, day)
    vid = db.scalar(rows.where(Metric.id == metric_id).with_only_columns(Version.id))
    if not vid:
        raise HTTPException(404, "没有可见的生效指标")
    return allowed, vid


def visit(db, actor, member, day, metric_id, version_id):
    _, vid = _selected(db, actor, member, day, metric_id)
    if vid != version_id:
        registry.conflict("该期口径已变更，请刷新。")
    now = auth_sessions.now()
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = insert(Visit).values(metric_id=metric_id, user_id=actor.id, visited_on=now.date(), last_viewed_at=now)
    db.execute(stmt.on_conflict_do_update(
        index_elements=[Visit.metric_id, Visit.user_id, Visit.visited_on],
        set_={"last_viewed_at": now}, where=Visit.last_viewed_at < now))


def history(db, actor, member, day, metric_id):
    allowed, _ = _selected(db, actor, member, day, metric_id)
    last = registry._intervals(Version.metric_id == metric_id)
    rows = db.execute(select(Version, last.c.until).join(last, last.c.id == Version.id)
                      .where(registry.approved(), Version.valid_from <= day,
                             or_(last.c.until.is_(None), last.c.until > Version.valid_from))
                      .order_by(Version.valid_from.desc(), Version.version.desc())).all()
    grains = {}
    visible = registry.searchable_bindings(db, actor, member.tenant_id, allowed, day)
    specs = {row.id: MetricSpec.model_validate_json(row.spec) for row, _ in rows}
    for v, ordinal, freq, grain in db.execute(
            visible.with_only_columns(Binding.version_id, Binding.ordinal, Binding.frequency, Binding.grain)
            .where(Binding.version_id.in_(list(specs))).order_by(Binding.ordinal)):
        results = specs[v].results
        if not 0 <= ordinal < len(results):
            continue
        signed = results[ordinal]
        if (signed.frequency, " × ".join(signed.dimensions)) != (freq, grain):
            continue
        label = {"DAY": "日", "MONTH": "月", "QUARTER": "季", "YEAR": "年"}[freq]
        grains.setdefault(v, []).append(label + " × " + (grain or "合计"))
    result = []
    for row, until in rows:
        spec = specs[row.id]
        result.append(dict(versionId=row.id, version=row.version, name=row.name, topic=row.topic,
                           systemCode=row.system_code, systemName=row.system_code, effectiveFrom=row.valid_from,
                           effectiveTo=until, definition=spec.definition, unit=spec.unit, filters=spec.filters,
                           grain="、".join(dict.fromkeys(grains.get(row.id, []))) or "无可见结果粒度"))
    return result


def _board(db, rows, first, today, user_id=None):
    count = func.count(Visit.user_id)
    visitors = func.count(func.distinct(Visit.user_id))
    latest = func.max(Visit.last_viewed_at)
    fields = [Metric.id, Metric.code, Version.name, Version.topic, Version.system_code, Version.kind]
    query = (rows.join(Visit, Visit.metric_id == Metric.id)
             .with_only_columns(*fields, count.label("views"), visitors.label("visitors"), latest.label("latest"))
             .where(Visit.visited_on.between(first, today)).group_by(*fields))
    if user_id is not None:
        query = query.where(Visit.user_id == user_id).order_by(latest.desc())
    else:
        query = query.order_by(count.desc(), visitors.desc(), latest.desc())
    return [dict(id=r.id, code=r.code, name=r.name, topic=r.topic, systemCode=r.system_code,
                 systemName=r.system_code, kind=r.kind, views=r.views, visitors=r.visitors,
                 lastViewedAt=r.latest.isoformat() + "Z" if user_id is not None else None)
            for r in db.execute(query.order_by(Metric.code, Metric.id).limit(10))]


def discover(db, actor, member, day, days, system, usage=""):
    allowed, rows = _current(actor, member, day)
    attached = registry.searchable_bindings(db, actor, member.tenant_id, allowed, day)
    linked = Version.id.in_(attached.with_only_columns(Binding.version_id))
    groups = (rows.with_only_columns(Version.system_code, Version.topic, func.count(Version.id),
                                     func.sum(case((linked, 1), else_=0)))
              .group_by(Version.system_code, Version.topic).order_by(Version.system_code, Version.topic))
    systems = {}
    total = connected = 0
    for code, topic, count, bound in db.execute(groups):
        tree = systems.setdefault(code, dict(code=code, name=code, count=0, topics=[]))
        tree["topics"].append(dict(name=topic, count=count))
        tree["count"] += count
        total += count
        connected += bound
    kinds = dict(db.execute(rows.with_only_columns(Version.kind, func.count(Version.id))
                            .group_by(Version.kind)).all())
    if system:
        rows = rows.where(Version.system_code == system)
    today = auth_sessions.now().date()
    first = today - timedelta(days=days - 1)
    return dict(kinds=kinds, systems=list(systems.values()), total=total, withResults=connected, days=days,
                activity=metric_activity.trend(db, rows, member.tenant_id, first, today, usage),
                rankings=_board(db, rows, first, today), recent=_board(db, rows, first, today, actor.id))
