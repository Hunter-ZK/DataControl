"""Bounded read-only asset facts for the deterministic Agent3 MCP tools.

Identifiers are looked up by primary key, not interpolated into SQL or URLs.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.db.models import (
    BusinessRule, BusinessRuleAsset, CodeTable, Column, DataStandard, Dataset, Metric, StatisticalSystem,
    TableLineage, WordRoot,
)

router = APIRouter(prefix="/api/v1/agent-assets", tags=["agent-assets"])

ASSET_MODELS = {
    "TABLE": Dataset, "COLUMN": Column, "METRIC": Metric,
    "CODE_TABLE": CodeTable, "STANDARD": DataStandard,
    "WORD_ROOT": WordRoot, "STAT_SYSTEM": StatisticalSystem,
}
LABEL_FIELDS = {
    "TABLE": ("biz_name", "table_name", "biz_definition"),
    "COLUMN": ("cn_name", "column_name", "biz_definition"),
    "METRIC": ("metric_name", "metric_code", "biz_definition"),
    "CODE_TABLE": ("code_table_name", "code_table_no", "description"),
    "STANDARD": ("standard_name", "standard_no", "business_definition"),
    "WORD_ROOT": ("cn_name", "root_en", "description"),
    "STAT_SYSTEM": ("stat_system_name", "stat_system_code", "document_no"),
}
DETAIL_FIELDS = {
    "TABLE": ("layer_code", "grain", "update_freq", "status", "stat_caliber"),
    "COLUMN": ("dataset_id", "data_type", "code_table_no", "standard_no"),
    "METRIC": ("source_dataset_id", "aggregation", "measure_column", "time_field",
               "time_additivity", "valid_dimensions", "stat_system_code", "caliber_desc"),
    "CODE_TABLE": ("version", "status"),
    "STANDARD": ("code_table_no", "status"),
    "WORD_ROOT": ("en_full", "synonyms", "status"),
    "STAT_SYSTEM": ("version", "issuer", "status"),
}


def _asset(db: Session, asset_type: str, asset_id: str):
    model = ASSET_MODELS.get(asset_type.upper())
    if model is None:
        raise HTTPException(422, "Unsupported asset type")
    item = db.get(model, asset_id)
    if item is None:
        raise HTTPException(404, "Asset not found")
    return item


@router.get("/references")
def references(
    asset_type: str, asset_id: str, limit: int = Query(30, ge=1, le=5000),
    db: Session = Depends(get_db),
):
    item = _asset(db, asset_type, asset_id)
    category = asset_type.upper()
    stmt = None
    if category == "CODE_TABLE":
        stmt = select(Column).where(Column.code_table_no == item.code_table_no)
    elif category == "STANDARD":
        stmt = select(Column).where(Column.standard_no == item.standard_no)
    elif category == "STAT_SYSTEM":
        stmt = select(Metric).where(Metric.stat_system_code == item.stat_system_code)
    else:
        return {"code": "OK", "data": {"assetId": asset_id, "references": [],
                                       "status": "unsupported_relationship"}}
    stmt = stmt.order_by(Metric.asset_id if category == "STAT_SYSTEM" else Column.asset_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.limit(limit)).scalars().all()
    result_type = "METRIC" if category == "STAT_SYSTEM" else "COLUMN"
    return {"code": "OK", "data": {
        "assetId": asset_id, "total": total, "status": "truncated" if total > len(rows) else "complete",
        "references": [{
            "assetId": row.asset_id, "assetType": result_type,
            "title": row.metric_name if result_type == "METRIC" else row.cn_name or row.column_name,
            "technicalName": row.metric_code if result_type == "METRIC" else row.column_name,
        } for row in rows],
    }}


@router.get("/lineage/{asset_type}/{asset_id}")
def lineage(asset_type: str, asset_id: str, depth: int = Query(1, ge=1, le=3),
            db: Session = Depends(get_db)):
    if asset_type.upper() not in ("TABLE", "COLUMN"):
        raise HTTPException(422, "Only datasets or columns support lineage")
    item = _asset(db, asset_type, asset_id)
    if asset_type.upper() == "COLUMN":
        from backend.app.services.relations import RelationService
        result = RelationService(db).column_graph(asset_id, depth=depth, max_nodes=80)
        return {"code": "OK", "data": {"assetId": asset_id, "assetType": "COLUMN",
                                       "graph": result}}
    frontier = {item.asset_id}
    visited = {item.asset_id}
    edges = []
    for _ in range(depth):
        if not frontier:
            break
        rows = db.execute(select(TableLineage).where(or_(
            TableLineage.src_asset_id.in_(frontier),
            TableLineage.dst_asset_id.in_(frontier),
        )).limit(160)).scalars().all()
        nxt = set()
        for edge in rows:
            record = {"srcAssetId": edge.src_asset_id, "dstAssetId": edge.dst_asset_id,
                      "taskName": edge.task_name, "evidence": edge.evidence}
            if record not in edges:
                edges.append(record)
            nxt.update([edge.src_asset_id, edge.dst_asset_id])
        frontier = nxt - visited
        visited |= nxt
    return {"code": "OK", "data": {"assetId": asset_id, "assetType": "TABLE",
                                   "edges": edges[:160], "nodes": sorted(visited)}}


@router.get("/business-rules")
def published_business_rules(
    q: str = Query(default="", max_length=500),
    asset_ref: list[str] = Query(default=[]),
    metric_code: list[str] = Query(default=[]),
    code_table_no: list[str] = Query(default=[]),
    standard_no: list[str] = Query(default=[]),
    limit: int = Query(6, ge=1, le=12),
    db: Session = Depends(get_db),
):
    """Published rule evidence; scope matches precede lexical candidates.

    This is a metadata read API. A matched link is not proof of applicability.
    The draft/admin history is deliberately excluded.
    """
    from backend.app.search.smart import tokens

    if len(asset_ref) > 80 or any(len(x) > 100 for x in asset_ref):
        raise HTTPException(422, "Too many or invalid asset references")
    if any(len(values) > 30 or any(len(x) > 100 for x in values)
           for values in (metric_code, code_table_no, standard_no)):
        raise HTTPException(422, "Too many or invalid semantic references")
    refs: set[tuple[str, str]] = set()
    for value in asset_ref:
        kind, _, asset_id = value.partition(":")
        if kind not in ASSET_MODELS or not asset_id:
            raise HTTPException(422, "Invalid asset reference")
        if db.get(ASSET_MODELS[kind], asset_id) is not None:
            refs.add((kind, asset_id))
    for kind, model, field, values in (
        ("METRIC", Metric, Metric.metric_code, metric_code),
        ("CODE_TABLE", CodeTable, CodeTable.code_table_no, code_table_no),
        ("STANDARD", DataStandard, DataStandard.standard_no, standard_no),
    ):
        if values:
            refs.update((kind, item) for item in db.scalars(
                select(model.asset_id).where(field.in_(values))).all())

    if metric_code:
        # Metric -> statistical system is a declared metadata relationship.
        systems = select(Metric.stat_system_code).where(Metric.metric_code.in_(metric_code))
        refs.update(("STAT_SYSTEM", item) for item in db.scalars(
            select(StatisticalSystem.asset_id).where(StatisticalSystem.stat_system_code.in_(systems))
        ).all())

    published = select(BusinessRule).where(
        BusinessRule.status == "PUBLISHED", BusinessRule.reviewed_at.is_not(None),
        BusinessRule.published_at.is_not(None))
    terms = sorted((term for term in tokens(q) if len(term) >= 2), key=lambda x: (-len(x), x))[:20]
    # Score before LIMIT, not the first 250 arbitrary rule codes. Escaped LIKE
    # avoids interpreting rule-code underscores or percent signs as wildcards.
    head_fields = (BusinessRule.rule_code, BusinessRule.rule_name, BusinessRule.keywords)
    body_fields = (BusinessRule.scope_desc, BusinessRule.content)
    term_scores = [
        case((or_(*(field.contains(term, autoescape=True) for field in head_fields)), 3),
             (or_(*(field.contains(term, autoescape=True) for field in body_fields)), 1),
             else_=0)
        for term in terms
    ]
    exact_code = case((func.lower(BusinessRule.rule_code) == q.strip().casefold(), 1000), else_=0)
    relevance = exact_code + sum(term_scores)
    scoped = []
    scoped_count = 0
    if refs:
        matched = or_(*(and_(BusinessRuleAsset.asset_type == kind,
                            BusinessRuleAsset.asset_id == aid) for kind, aid in sorted(refs)))
        scope_stmt = published.where(BusinessRule.asset_links.any(matched))
        scoped_count = int(db.scalar(select(func.count()).select_from(scope_stmt.subquery())) or 0)
        scoped = db.scalars(scope_stmt.order_by(relevance.desc(), BusinessRule.rule_code).limit(limit)).all()

    remaining = limit - len(scoped)
    lexical = []
    if terms and remaining:
        lexical = db.scalars(published.where(relevance > 0).where(
            BusinessRule.id.not_in([row.id for row in scoped])
        ).order_by(relevance.desc(), BusinessRule.rule_code).limit(remaining)).all()

    def payload(row, basis):
        links = [{"assetType": x.asset_type, "assetId": x.asset_id} for x in row.asset_links]
        missing = [x for x in links if db.get(ASSET_MODELS[x["assetType"]], x["assetId"]) is None]
        return {
            "ruleCode": row.rule_code, "version": row.version, "name": row.rule_name,
            "ruleType": row.rule_type, "content": row.content, "scope": row.scope_desc,
            "sourceRef": row.source_ref or "", "ownerDept": row.owner_dept or "",
            "publishedAt": row.published_at.isoformat(), "status": row.status,
            "links": links, "missingLinkedAssets": missing, "matchBasis": basis,
            "matchedAssets": [x for x in links if (x["assetType"], x["assetId"]) in refs],
            "authority": "published_rule_evidence",
        }

    return {"code": "OK", "data": {
        "rules": [payload(row, "asset_link") for row in scoped] +
                 [payload(row, "lexical_candidate") for row in lexical],
        "scopedCount": scoped_count, "scopeTruncated": scoped_count > len(scoped),
    }}


@router.get("/{asset_type}/{asset_id}")
def get_agent_asset(asset_type: str, asset_id: str, db: Session = Depends(get_db)):
    category = asset_type.upper()
    item = _asset(db, category, asset_id)
    title_field, technical_field, definition_field = LABEL_FIELDS[category]
    detail = {field: getattr(item, field, None) for field in DETAIL_FIELDS[category]}
    return {"code": "OK", "data": {
        "assetId": item.asset_id, "assetType": category,
        "title": getattr(item, title_field) or getattr(item, technical_field),
        "technicalName": getattr(item, technical_field),
        "definition": getattr(item, definition_field) or "",
        "details": detail,
    }}
