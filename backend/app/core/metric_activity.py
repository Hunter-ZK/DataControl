"""Activity is keyed by metric identity. The caller supplies the authorized effective rows."""
from datetime import datetime, time, timedelta

from sqlalchemy import func, select

from backend.app.db.metric_models import MetricIdentity as Metric, MetricVisit as Visit
from backend.app.db.organization_models import OrganizationAudit as Event

ACTIONS = ("COPY", "COMPARE", "LOCATE")


def events(tenant, first, today, usage):
    return (
        Event.tenant_id == tenant,
        Event.action.in_(["metric_use_" + key for key in ACTIONS if not usage or usage == key]),
        Event.created_at >= datetime.combine(first, time.min),
        Event.created_at < datetime.combine(today + timedelta(days=1), time.min),
    )


def ordered(source, tenant, today, days, usage, sort):
    first = today - timedelta(days=days - 1)
    uses = (select(Event.object_id, func.count().label("n"))
            .where(*events(tenant, first, today, usage)).group_by(Event.object_id).subquery())
    views = (select(Visit.metric_id, func.count().label("n"))
             .where(Visit.visited_on.between(first, today)).group_by(Visit.metric_id).subquery())
    hits, visits = func.coalesce(uses.c.n, 0), func.coalesce(views.c.n, 0)
    source = (source.outerjoin(uses, uses.c.object_id == Metric.id)
              .outerjoin(views, views.c.metric_id == Metric.id).add_columns(hits, visits))
    if sort:
        field = hits if sort.startswith("uses") else visits
        source = source.order_by(field.asc() if sort.endswith("Asc") else field.desc())
    return source


def trend(db, rows, tenant, first, today, usage):
    ids = rows.with_only_columns(Metric.id)
    day = func.date(Event.created_at)
    points = {str(first + timedelta(days=i)): dict(uses=0, views=0) for i in range((today-first).days+1)}
    for stamp, count in db.execute(select(day, func.count()).where(
            Event.object_id.in_(ids), *events(tenant, first, today, usage)).group_by(day)):
        points[str(stamp)]["uses"] = count
    for stamp, count in db.execute(select(Visit.visited_on, func.count()).where(
            Visit.metric_id.in_(ids), Visit.visited_on.between(first, today)).group_by(Visit.visited_on)):
        points[str(stamp)]["views"] = count
    return [dict(day=stamp, **counts) for stamp, counts in points.items()]
