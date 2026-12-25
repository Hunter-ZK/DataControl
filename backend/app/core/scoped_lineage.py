"""Scoped direct lineage. No name-based matching, traversal or task/SQL payloads."""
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
