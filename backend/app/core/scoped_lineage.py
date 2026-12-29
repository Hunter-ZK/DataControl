"""Scoped direct lineage and explicit two-hop paths. Never emit task/SQL payloads."""
from sqlalchemy import and_, case, func, literal, or_, select, tuple_
from sqlalchemy.orm import aliased

from backend.app.db.lineage_models import ColumnLineage
from backend.app.db.models import Column, Dataset, TableLineage

GRAPH_LINK_LIMIT = 2000


def _evidence(value):
    return value if value in {"CONFIRMED", "INFERRED"} else "UNKNOWN"


def _mappings(key):
    # Never trust a duplicated dataset ID independently of its actual column owner.
    src, dst = aliased(Column), aliased(Column)
    edge = ColumnLineage
    return (select(edge.id, edge.evidence, edge.relation_type, edge.src_dataset_id.label("source"),
                   edge.dst_dataset_id.label("target"),
                   edge.src_column_id, edge.dst_column_id, src.column_name.label("src_name"),
                   dst.column_name.label("dst_name"))
            .join(src, and_(edge.src_column_id == src.asset_id, edge.src_dataset_id == src.dataset_id))
            .join(dst, and_(edge.dst_column_id == dst.asset_id, edge.dst_dataset_id == dst.dataset_id))
            .where(or_(edge.src_dataset_id == key, edge.dst_dataset_id == key)).subquery())


def field_links(db, allowed, key, *, pairs=None, limit=201):
    edge = _mappings(key)
    a, b = aliased(Dataset), aliased(Dataset)
    stmt = (select(edge, a.table_name.label("src_table"), b.table_name.label("dst_table"))
            .join(a, a.asset_id == edge.c.source).join(b, b.asset_id == edge.c.target)
            .where(edge.c.source.in_(allowed), edge.c.target.in_(allowed)))
    if pairs is not None:
        stmt = stmt.where(tuple_(edge.c.source, edge.c.target).in_(pairs))
    rows = db.execute(stmt.order_by(edge.c.id).limit(limit))
    return [{"source": {"id": r.src_column_id, "datasetId": r.source, "table": r.src_table, "column": r.src_name},
             "target": {"id": r.dst_column_id, "datasetId": r.target, "table": r.dst_table, "column": r.dst_name},
             "relationType": r.relation_type if r.relation_type in ("DIRECT", "DERIVED") else "UNKNOWN",
             "evidence": _evidence(r.evidence)} for r in rows]


def _edges(key, include_fields):
    t = TableLineage
    tables = (select(t.src_asset_id.label("source"), t.dst_asset_id.label("target"), t.id, t.evidence,
                     literal(False).label("field_only"))
              .where(or_(t.src_asset_id == key, t.dst_asset_id == key)))
    if not include_fields:
        return tables.subquery()
    # A validated field fact can exist without a table record. Include one directed
    # pair for pagination and mark it explicitly instead of asserting table evidence.
    f = _mappings(key).c
    recorded = select(t.id).where(t.src_asset_id == f.source, t.dst_asset_id == f.target).exists()
    extra = (select(f.source, f.target, func.min(f.id), literal("UNKNOWN"), literal(True))
             .where(~recorded).group_by(f.source, f.target))
    return tables.union_all(extra).subquery()


def _nodes(db, allowed, key, pairs):
    ids = {key} | {endpoint for pair in pairs for endpoint in pair}
    c = Column
    stmt = (select(Dataset.asset_id.label("dataset_id"), Dataset.table_name, Dataset.biz_name, Dataset.layer_code,
                   c.asset_id.label("field_id"), c.column_name, c.cn_name, c.data_type, c.ordinal_no, c.is_primary_key)
            .outerjoin(c, c.dataset_id == Dataset.asset_id)
            .where(Dataset.asset_id.in_(allowed), Dataset.asset_id.in_(ids))
            .order_by(Dataset.asset_id, case((c.is_primary_key.is_(True), 0), else_=1), c.ordinal_no, c.asset_id))
    nodes = {}
    for r in db.execute(stmt):
        if r.dataset_id not in nodes:
            nodes[r.dataset_id] = {"assetId": r.dataset_id, "tableName": r.table_name, "bizName": r.biz_name,
                                   "layerCode": r.layer_code, "columns": []}
        if r.field_id is not None:
            nodes[r.dataset_id]["columns"].append({
                "assetId": r.field_id, "columnName": r.column_name, "cnName": r.cn_name,
                "dataType": r.data_type, "ordinalNo": r.ordinal_no, "isPrimaryKey": r.is_primary_key,
            })
    return list(nodes.values())


def direct_page(db, allowed, key, limit, offset, include_fields):
    src, dst = aliased(Dataset), aliased(Dataset)
    edges = _edges(key, include_fields)
    e = edges.c
    stmt = (select(edges, src.biz_name.label("source_name"), src.table_name.label("source_table"),
                   dst.biz_name.label("target_name"), dst.table_name.label("target_table"))
            .join(src, src.asset_id == e.source).join(dst, dst.asset_id == e.target)
            .where(e.source.in_(allowed), e.target.in_(allowed))
            .order_by(e.source, e.target, e.id).offset(offset).limit(limit + 1))
    rows = db.execute(stmt).all()
    page = rows[:limit]
    result = {"code": "OK", "nextOffset": offset + limit if len(rows) > limit else None, "data": [
        {"source": r.source, "sourceName": r.source_name, "sourceTable": r.source_table,
         "target": r.target, "targetName": r.target_name, "targetTable": r.target_table,
         "evidence": _evidence(r.evidence), **({"fieldOnly": True} if r.field_only else {})}
        for r in page]}
    if include_fields:
        pairs = {(r.source, r.target) for r in page}
        result["nodes"] = _nodes(db, allowed, key, pairs)
        links = field_links(db, allowed, key, pairs=pairs, limit=GRAPH_LINK_LIMIT + 1) if pairs else []
        result["fieldLinks"] = links[:GRAPH_LINK_LIMIT]
        result["fieldLinksTruncated"] = len(links) > GRAPH_LINK_LIMIT
    return result


def two_hop_paths(db, allowed, key, field_id, direction, limit, offset):
    """Two directed hops in one statement, with no traversal through hidden data.

    A column path requires the exact same middle column, not a shared table or
    similar names. Do not project task names, expressions or unscoped counts.
    """
    visible = allowed.cte("visible_assets")
    table = TableLineage
    c = ColumnLineage
    if field_id:
        src, dst = aliased(Column), aliased(Column)
        edges = (select(c.src_dataset_id.label("a"), c.dst_dataset_id.label("b"),
                        c.src_column_id.label("start"), c.dst_column_id.label("end"),
                        src.column_name.label("x"), dst.column_name.label("y"),
                        c.evidence, c.relation_type)
                 .join(src, and_(src.asset_id == c.src_column_id, src.dataset_id == c.src_dataset_id))
                 .join(dst, and_(dst.asset_id == c.dst_column_id, dst.dataset_id == c.dst_dataset_id)))
    else:
        edges = select(table.src_asset_id.label("a"), table.dst_asset_id.label("b"),
                       table.src_asset_id.label("start"), table.dst_asset_id.label("end"),
                       literal(None).label("x"), literal(None).label("y"), table.evidence,
                       literal("TABLE").label("relation_type"))
    left, right = edges.subquery(), edges.subquery()
    first, second = left.c, right.c
    a, b, d = aliased(Dataset), aliased(Dataset), aliased(Dataset)
    downstream = direction == "downstream"
    stmt = (select(first.a, first.b, second.b, first.start, first.end, second.end,
                   a.table_name, b.table_name, d.table_name, first.x, first.y, second.y,
                   first.evidence, second.evidence, first.relation_type, second.relation_type)
            .select_from(left).join(right, and_(first.b == second.a, first.end == second.start))
            .join(a, a.asset_id == first.a).join(b, b.asset_id == first.b).join(d, d.asset_id == second.b)
            .where((first.a if downstream else second.b) == key,
                   (first.start if downstream else second.end) == (field_id or key),
                   first.a != first.b, first.a != second.b, first.b != second.b,
                   *(point.in_(select(visible.c.asset_id)) for point in (first.a, first.b, second.b)))
            .distinct().order_by(first.a, first.b, second.b, first.start, first.end, second.end,
                                 first.evidence, second.evidence, first.relation_type, second.relation_type)
            .offset(offset).limit(limit + 1))
    rows = db.execute(stmt).all()
    paths = []
    for row in rows[:limit]:
        nodes = [dict(datasetId=row[i], table=row[i+6],
                      fieldId=row[i+3] if field_id else None, column=row[i+9]) for i in range(3)]
        paths.append({"nodes": nodes, "evidence": [_evidence(x) for x in row[12:14]],
                      "types": [x if x in {"DIRECT", "DERIVED", "TABLE"} else "UNKNOWN" for x in row[14:]]})
    return {"code": "OK", "data": paths, "nextOffset": offset + limit if len(rows) > limit else None}
