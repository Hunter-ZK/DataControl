"""Trace potential downstream exposure. All graph hops use live scoped identities."""
from sqlalchemy import and_, select
from sqlalchemy.orm import aliased

from backend.app.core import access_policy, auth_sessions, metric_registry, report_governance, report_service
from backend.app.core import scoped_permissions as rights
from backend.app.db.lineage_models import ColumnLineage
from backend.app.db.metric_models import MetricDependency, MetricVersion, ResultBinding
from backend.app.db.models import Column, Dataset, TableLineage
from backend.app.db.organization_models import AssetScope
from backend.app.db.report_models import ReportItem, ReportVersion

MAX_DEPTH = 8
MAX_TABLES = 200
MAX_COLUMNS = 500
MAX_ITEMS = 100


def _graph(db, root, allowed, changes):
    t, c = TableLineage, ColumnLineage
    src, dst = aliased(Column), aliased(Column)
    facts = (select(c.src_dataset_id.label("source"), c.dst_dataset_id.label("target"),
                    c.src_column_id.label("x"), c.dst_column_id.label("y"),
                    dst.column_name.label("name"), c.evidence)
             .select_from(c).join(src, and_(src.dataset_id == c.src_dataset_id, src.asset_id == c.src_column_id))
             .join(dst, and_(dst.dataset_id == c.dst_dataset_id, dst.asset_id == c.dst_column_id))
             .where(c.src_dataset_id.in_(allowed), c.dst_dataset_id.in_(allowed)))
    edges = (select(t.src_asset_id.label("source"), t.dst_asset_id.label("target"))
             .where(t.src_asset_id.in_(allowed), t.dst_asset_id.in_(allowed))
             .union(facts.with_only_columns(c.src_dataset_id, c.dst_dataset_id)).subquery())
    depth, frontier, capped = {root: 0}, {root}, False
    for hop in range(1, MAX_DEPTH + 1):
        if not frontier:
            break
        nxt = list(db.scalars(select(edges.c.target).where(edges.c.source.in_(frontier),
                              edges.c.target.not_in(list(depth))).distinct().order_by(edges.c.target)
                              .limit(MAX_TABLES + 1 - len(depth))))
        frontier = set(nxt[:MAX_TABLES - len(depth)])
        capped |= len(frontier) < len(nxt)
        depth.update(dict.fromkeys(frontier, hop))
    columns = set(sorted(changes)[:MAX_COLUMNS])
    capped |= bool(frontier) or len(columns) < len(changes)
    frontier = set(columns)
    traced = {}
    for _ in range(MAX_DEPTH):
        if not frontier:
            break
        links = db.execute(facts.where(c.src_column_id.in_(frontier), c.evidence == "CONFIRMED",
                                       c.dst_dataset_id.in_(list(depth)), c.dst_column_id.not_in(columns))
                           .order_by(c.dst_column_id, c.id).limit(MAX_COLUMNS + 1)).all()
        frontier = set()
        capped |= len(links) > MAX_COLUMNS
        for link in links[:MAX_COLUMNS]:
            if len(columns) >= MAX_COLUMNS:
                capped = True
                break
            if link.y in columns:
                continue
            traced.setdefault(link.target, []).append(link.name)
            frontier.add(link.y)
            columns.add(link.y)
    assets = db.execute(select(Dataset.asset_id, Dataset.table_name, Dataset.biz_name)
                        .where(Dataset.asset_id.in_(list(depth)), Dataset.asset_id.in_(allowed))).all()
    nodes = [dict(assetId=key, tableName=name, bizName=label, depth=depth[key], columns=traced.get(key, []))
             for key, name, label in assets if key != root]
    return sorted(nodes, key=lambda n: (n["depth"], n["tableName"])), columns, capped or bool(frontier)


def _metrics(db, actor, tenant, granted, day, tables, fields):
    active = metric_registry._rows(tenant, granted, day)
    bindings = metric_registry.searchable_bindings(db, actor, tenant, granted, day)
    query = bindings.where(ResultBinding.dataset_id.in_(tables)).with_only_columns(ResultBinding.version_id)
    found = db.execute(active.where(MetricVersion.id.in_(query)).order_by(MetricVersion.id).limit(MAX_ITEMS + 1)).all()
    result, seen, pending, refs = [], set(), set(), set()
    for m in metric_registry._hydrate(db, actor, tenant, found[:MAX_ITEMS], day):
        cells = [r for r in m["results"] if r["datasetId"] in tables]
        if not cells:
            continue
        result.append(dict(id=m["id"], name=m["name"], code=m["code"], underReview=m["underReview"],
                           evidence="字段链路" if any(r["columnId"] in fields for r in cells) else "结果表关联"))
        seen.add(m["versionId"])
        pending.add(m["versionId"])
        refs.update(ref["versionId"] for ref in m["references"]
                    if any(c["formCode"] == ref["reportCode"] and c["itemCode"] == ref["itemCode"] for c in cells))
    capped = len(found) > MAX_ITEMS
    for _ in range(MAX_DEPTH):
        if not pending:
            break
        linked = select(MetricDependency.version_id).where(MetricDependency.input_id.in_(pending))
        children = db.execute(active.where(MetricVersion.id.in_(linked), MetricVersion.id.not_in(seen))
                              .order_by(MetricVersion.id).limit(MAX_ITEMS + 1 - len(seen))).all()
        capped |= len(children) + len(seen) > MAX_ITEMS
        pending = set()
        for m in metric_registry._hydrate(db, actor, tenant, children[:MAX_ITEMS - len(seen)], day):
            seen.add(m["versionId"])
            pending.add(m["versionId"])
            result.append(dict(id=m["id"], name=m["name"], code=m["code"], underReview=m["underReview"],
                               evidence="派生依赖"))
    return result, refs, capped or bool(pending)


def analyze(db, actor, member, root, changes, day):
    tenant = member.tenant_id
    granted = rights.readable_departments(actor.id, tenant)
    allowed = (select(Dataset.asset_id).join(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
               .where(Dataset.status == "ONLINE", Dataset.owner_tenant_id == tenant,
                      AssetScope.tenant_id == tenant, AssetScope.department_id.in_(granted)))
    nodes, fields, capped = _graph(db, root, allowed, changes)
    tables = {root} | {row["assetId"] for row in nodes}
    metrics, refs = [], set()
    if access_policy.metrics_enabled():
        metrics, refs, limited = _metrics(db, actor, tenant, granted, day, tables, fields)
        capped |= limited
    r, i = ReportVersion, ReportItem
    versions = report_service._authorized_versions(db, actor, day, auth_sessions.now(), None)
    stmt = (select(r, i).join(i, i.id == r.item_id).where(r.id.in_(versions.with_only_columns(r.id)),
            r.dataset_id.in_(tables) | r.id.in_(sorted(refs)[:500])).order_by(i.report_code, i.item_code, r.id))
    first = db.execute(stmt.limit(MAX_ITEMS + 1)).all()
    reports = [dict(itemId=i.id, versionId=r.id, reportCode=i.report_code, position=r.position, name=r.name,
                    evidence="字段链路" if r.column_id in fields else "指标引用" if r.id in refs else "来源表关联")
               for r, i in first[:MAX_ITEMS]]
    report_governance.mark_disputes(db, reports, day)
    return dict(tables=nodes, reports=reports, metrics=metrics, metricsEnabled=access_policy.metrics_enabled(),
                truncated=capped or len(first) > MAX_ITEMS or len(refs) > 500)
