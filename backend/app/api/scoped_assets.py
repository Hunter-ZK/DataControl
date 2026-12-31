"""Authorized dataset and field lookup. No global index or service credential."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, case, func, literal, or_, select, true
from sqlalchemy.orm import Session, joinedload, load_only

from backend.app.api.assets import get_db
from backend.app.repositories.assets import LAYER_ORDER
from backend.app.api.auth import get_current_user
from backend.app.core import access_policy, scoped_permissions as policy
from backend.app.db.models import Catalog, Column, Dataset, Favorite, User
from backend.app.core import scoped_detail, scoped_lineage
from sqlalchemy.exc import IntegrityError
from backend.app.db.organization_models import AssetScope, Department, ScopedKnowledgeRule

router = APIRouter(prefix="/api/v1/scoped", tags=["scoped-assets"])


def scope(db, user):
    if not access_policy.scoped_pilot() or user.role != "SCOPED":
        raise HTTPException(403, "Scoped pilot membership required")
    member = policy.active_membership(db, user.id)
    if not member or member.must_change_password:
        raise HTTPException(403, "Active membership and password change required")
    return member


def query(db, user):
    member = scope(db, user)
    departments = policy.readable_departments(user.id, member.tenant_id)
    owner = Dataset.owner_tenant_id == AssetScope.tenant_id
    return (select(Dataset).join(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
            .where(owner, Dataset.status == "ONLINE", AssetScope.tenant_id == member.tenant_id,
                   AssetScope.department_id.in_(departments))
            .execution_options(populate_existing=True))


def payload(row):
    return {"assetId": row.asset_id, "tableName": row.table_name, "bizName": row.biz_name,
            "workspaceCode": row.workspace_code, "catalogCode": row.catalog_code,
            "description": row.biz_definition, "layerCode": row.layer_code, "status": row.status}


def _matches(stmt, terms):
    """Require every term within one authorized dataset, allowing different fields."""
    if not terms:
        return stmt.with_only_columns(Dataset.asset_id, case(LAYER_ORDER, value=func.upper(Dataset.layer_code), else_=6).label("rank"),
                                      literal(False).label("by_table")).cte("hits")
    tables = [or_(Dataset.table_name.icontains(term, autoescape=True),
                  Dataset.biz_name.icontains(term, autoescape=True)) for term in terms]
    fields = [_field_match(term) for term in terms]
    by_table = or_(*tables)
    exact_table = _exact_name(terms, Dataset.table_name, Dataset.biz_name)
    exact_field = _exact_name(terms, Column.column_name, Column.cn_name)
    rank = func.min(case((exact_table, 0), (exact_field, 1), (by_table, 2), else_=3))
    hits = (stmt.outerjoin(Column, and_(Column.dataset_id == Dataset.asset_id, or_(*fields)))
            .where(or_(by_table, Column.asset_id.is_not(None)))
            .with_only_columns(Dataset.asset_id, rank.label("rank"), by_table.label("by_table"))
            .group_by(Dataset.asset_id, Dataset.table_name, Dataset.biz_name))
    if len(terms) > 1:
        # One join avoids multiplying matching rows for each additional keyword.
        for table_hit, field_hit in zip(tables, fields, strict=True):
            hits = hits.having(or_(table_hit, func.max(case((field_hit, 1), else_=0)) == 1))
    return hits.cte("hits")


def _field_match(term):
    return or_(Column.column_name.icontains(term, autoescape=True),
               Column.cn_name.icontains(term, autoescape=True))


def _exact_name(terms, *names):
    return or_(*(func.lower(name) == func.lower(term) for name in names for term in terms))


def _page_query(authorized, terms, offset, limit, layer=None):
    """Count, page and preview share one SQL snapshot, including beyond the last page."""
    matches = _matches(authorized, terms)
    # Count the entire authorized search result before layer filtering and pagination.
    hits = (select(matches, Dataset.layer_code.label("layer"))
            .join(Dataset, Dataset.asset_id == matches.c.asset_id).cte("layer_hits"))
    selected = hits.c.layer == layer if layer else true()
    layer_counts = [func.count(case((hits.c.layer == code, 1))).label("count_" + code)
                    for code in LAYER_ORDER]
    page = (select(hits).where(selected).order_by(hits.c.rank, hits.c.asset_id)
            .offset(offset).limit(limit).cte("hit_page"))
    totals = select(func.count(case((selected, 1))).label("total"),
                    func.count().label("all_hits"), *layer_counts).select_from(hits).subquery()
    count = (select(func.count()).select_from(Column).where(Column.dataset_id == Dataset.asset_id)
             .correlate(Dataset).scalar_subquery())
    stmt = (select(totals, Dataset, page.c.by_table, count.label("field_count"))
            .select_from(totals).outerjoin(page, true())
            .outerjoin(Dataset, Dataset.asset_id == page.c.asset_id)
            .options(load_only(Dataset.asset_id, Dataset.table_name, Dataset.biz_name,
                               Dataset.biz_definition, Dataset.layer_code, Dataset.status,
                               Dataset.catalog_code, Dataset.workspace_code, Dataset.update_freq, Dataset.grain,
                               Dataset.data_updated_at))
            .execution_options(populate_existing=True)
            .order_by(page.c.rank, page.c.asset_id))
    # Rank within the authorized page only. A name-only hit still gets a field
    # sample, but never manufacture field matches or fetch full dictionaries.
    matched = or_(*(_field_match(term) for term in terms)) if terms else literal(False)
    rank = []
    if terms:
        exact = _exact_name(terms, Column.column_name, Column.cn_name)
        rank.append(case((exact, 0), (matched, 1), else_=2))
    position = func.row_number().over(
        partition_by=Column.dataset_id, order_by=(*rank, Column.ordinal_no, Column.asset_id))
    preview = (select(Column.dataset_id, Column.asset_id.label("field_id"), Column.data_type,
                      Column.column_name, Column.cn_name, matched.label("matched"), position.label("pos"))
               .join(page, page.c.asset_id == Column.dataset_id).subquery())
    return (stmt.outerjoin(preview, and_(preview.c.dataset_id == page.c.asset_id, preview.c.pos <= 5))
            .add_columns(preview.c.field_id, preview.c.column_name, preview.c.cn_name,
                         preview.c.data_type, preview.c.matched)
            .order_by(preview.c.pos))


@router.get("/catalogs")
def catalogs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Count only the caller's visible tables and fields in one read snapshot."""
    allowed = query(db, user).with_only_columns(
        Dataset.asset_id, Dataset.catalog_code, Dataset.layer_code).cte("allowed")
    # Count columns before rolling up by directory, including datasets without fields.
    counts = (select(allowed.c.asset_id, allowed.c.catalog_code, allowed.c.layer_code,
                     func.count(Column.asset_id).label("fields"))
              .select_from(allowed).outerjoin(Column, Column.dataset_id == allowed.c.asset_id)
              .group_by(allowed.c.asset_id, allowed.c.catalog_code, allowed.c.layer_code)
              .subquery())
    grouped = (select(counts.c.catalog_code, Catalog.catalog_name, counts.c.layer_code,
                      func.count().label("tables"), func.sum(counts.c.fields).label("fields"))
               .select_from(counts).join(Catalog, Catalog.catalog_code == counts.c.catalog_code)
               .group_by(counts.c.catalog_code, Catalog.catalog_name, counts.c.layer_code)
               .order_by(counts.c.catalog_code, counts.c.layer_code))
    folders, layers = {}, {}
    tables = fields = 0
    for code, name, layer, n, size in db.execute(grouped):
        # Older desktop profiles use this internal fixture label. Keep their IDs intact.
        if code == "test" and name == "地区贷款兼容样例":
            name = "地区贷款"
        folder = folders.setdefault(code, {"code": code, "name": name, "description": "", "total": 0})
        folder["total"] += n
        layers[layer] = layers.get(layer, 0) + n
        tables += n
        fields += int(size)
    return {"code": "OK", "data": list(folders.values()), "datasets": tables, "fields": fields,
            "layers": [{"code": key, "total": layers[key]} for key in sorted(layers, key=lambda name: (LAYER_ORDER.get(name.upper(), 6), name))]}


@router.get("/datasets")
def datasets(q: str = Query("", max_length=128), limit: int = Query(50, ge=1, le=100),
             offset: int = Query(0, ge=0), user: User = Depends(get_current_user), db: Session = Depends(get_db),
             catalog: Annotated[str | None, Query(max_length=64)] = None,
             layer: Annotated[str | None, Query(max_length=8)] = None):
    authorized = query(db, user)
    terms = list({word.lower(): word for word in q.split()}.values())
    if len(terms) > 8:
        raise HTTPException(422, "一次最多组合 8 个关键词。")
    if catalog:
        authorized = authorized.where(Dataset.catalog_code == catalog)
    rows = db.execute(_page_query(authorized, terms, offset, limit, layer)).all()
    total = rows[0].total
    items = {}
    for row in rows:
        if row.Dataset is None:
            continue
        key = row.Dataset.asset_id
        if key not in items:
            items[key] = {**payload(row.Dataset), "matchedFields": [], "previewFields": [], "fieldCount": row.field_count,
                          "updateFreq": row.Dataset.update_freq, "grain": row.Dataset.grain,
                          "dataUpdatedAt": row.Dataset.data_updated_at,
                          "matchReason": "table" if row.by_table else None}
        if row.field_id is not None:
            items[key]["previewFields"].append({"assetId": row.field_id, "columnName": row.column_name, "cnName": row.cn_name,
                                                "dataType": row.data_type})
        if row.matched and len(items[key]["matchedFields"]) < 3:
            items[key]["matchReason"] = "both" if row.by_table else "column"
            items[key]["matchedFields"].append({"assetId": row.field_id,
                                                "columnName": row.column_name,
                                                "cnName": row.cn_name})
    end = offset + len(items)
    counts = {code: rows[0]._mapping["count_" + code] for code in LAYER_ORDER}
    counts[""] = rows[0].all_hits
    return {"code": "OK", "data": list(items.values()), "total": total, "layerCounts": counts,
            "nextOffset": end if end < total else None}


@router.get("/datasets/{asset_id}/preview")
def dataset_preview(asset_id: str, q: str = "", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Rank a bounded preview on hover. Only visible peers can affect the difference tags."""
    terms = q.lower().split()
    if len(q) > 128 or len(set(terms)) > 8:
        raise HTTPException(422, "请缩短检索条件。")
    allowed = query(db, user)
    row = db.scalar(allowed.where(Dataset.asset_id == asset_id).options(joinedload(Dataset.columns)))
    if not row:
        raise HTTPException(404, "Asset not found")
    peers = allowed.where(Dataset.catalog_code == row.catalog_code, Dataset.layer_code == row.layer_code,
                          Dataset.asset_id != asset_id).with_only_columns(Dataset.asset_id).cte("peers")
    # Include peers with no columns. Never send their IDs or names to the browser.
    sizes = db.execute(select(Column.column_name, func.count(func.distinct(peers.c.asset_id)))
                       .select_from(peers).outerjoin(Column, Column.dataset_id == peers.c.asset_id)
                       .group_by(Column.column_name)).all()
    peer_count = db.scalar(select(func.count()).select_from(peers)) or 0
    support = dict(sizes)
    cols = sorted(row.columns, key=lambda c: (c.ordinal_no, c.asset_id))
    _, roles = scoped_detail.usage_for(db, row, cols)
    ranked = []
    for c in cols:
        role = roles.get(c.asset_id, {})
        kind = role.get("fieldKind", "unknown")
        match = any(t in c.column_name.lower() or t in (c.cn_name or "").lower() for t in terms)
        different = support.get(c.column_name, 0) < peer_count
        score = (50 * bool(role.get("partitionOrder")) + 40 * bool(role.get("isBusinessDate"))
                 + 35 * (role.get("fieldInfo", {}).get("aggregation") == "weighted")
                 + 25 * bool(role.get("dimensions")) + 20 * bool(c.code_table_no) + 15 * (kind == "measure"))
        priority = 0 if match else 1 if different else 2
        ranked.append(((priority, -score if priority == 2 else 0),
                       {"assetId": c.asset_id, "columnName": c.column_name, "cnName": c.cn_name,
                        "dataType": c.data_type, "fieldKind": kind, "reason": ("matched", "diff", "key")[priority]}))
    ranked.sort(key=lambda pair: pair[0])
    return {"code": "OK", "data": [item for _, item in ranked[:6]]}


@router.get("/datasets/{asset_id}")
def dataset(asset_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = query(db, user).where(Dataset.asset_id == asset_id).options(joinedload(Dataset.columns))
    row = db.execute(stmt).unique().scalar_one_or_none()
    if not row:
        raise HTTPException(404, "Asset not found")
    allowed = query(db, user).with_only_columns(Dataset.asset_id)
    return {"code": "OK", "data": {**payload(row), **scoped_detail.project(db, user, row, allowed)}}


@router.get("/favorites")
def favorites(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = (query(db, user).join(Favorite, Favorite.asset_id == Dataset.asset_id)
            .where(Favorite.user_id == user.id, Favorite.asset_type == "TABLE")
            .order_by(Favorite.created_at.desc(), Dataset.asset_id).limit(100))
    return {"code": "OK", "data": [payload(row) for row in db.scalars(stmt)]}


@router.put("/datasets/{asset_id}/favorite")
def set_favorite(asset_id: str, enabled: bool, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not db.scalar(query(db, user).where(Dataset.asset_id == asset_id)):
        raise HTTPException(404, "Asset not found")
    key = (user.id, "TABLE", asset_id)
    saved = db.get(Favorite, key)
    if enabled and not saved:
        db.add(Favorite(user_id=user.id, asset_type="TABLE", asset_id=asset_id))
    if not enabled and saved:
        db.delete(saved)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if not enabled or not db.get(Favorite, key):
            raise
    return {"code": "OK", "data": {"favorited": enabled}}


@router.get("/datasets/{asset_id}/lineage")
def direct_lineage(asset_id: str, limit: int = Query(100, ge=1, le=100),
                   offset: int = Query(0, ge=0),
                   user: User = Depends(get_current_user), db: Session = Depends(get_db),
                   include_fields: Annotated[bool, Query(alias="includeFields")] = False):
    """Only direct edges whose two endpoints are in the same authorized projection.

    Never traverse an unauthorized node or expose global counts, task names or
    paths. This is a limited metadata read, not full lineage authorization.
    """
    authorized = query(db, user).with_only_columns(Dataset.asset_id)
    if db.scalar(authorized.where(Dataset.asset_id == asset_id)) is None:
        raise HTTPException(404, "Asset not found")
    return scoped_lineage.direct_page(db, authorized, asset_id, limit, offset, include_fields)


@router.get("/datasets/{asset_id}/rules")
def published_rules(asset_id: str, offset: int = Query(0, ge=0),
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    owner = (query(db, user).where(Dataset.asset_id == asset_id)
             .with_only_columns(AssetScope.dataset_id, AssetScope.tenant_id, AssetScope.department_id)
             .subquery())
    if db.scalar(select(owner.c.dataset_id)) is None:
        raise HTTPException(404, "Asset not found")
    rows = db.scalars(select(ScopedKnowledgeRule).join(owner, and_(
        ScopedKnowledgeRule.tenant_id == owner.c.tenant_id,
        ScopedKnowledgeRule.department_id == owner.c.department_id,
        ScopedKnowledgeRule.dataset_id == owner.c.dataset_id))
        .where(ScopedKnowledgeRule.status == "PUBLISHED")
        .order_by(ScopedKnowledgeRule.code, ScopedKnowledgeRule.id).offset(offset).limit(51)
        .execution_options(populate_existing=True)).all()
    return {"code": "OK", "nextOffset": offset + 50 if len(rows) > 50 else None,
            "data": [{"code": r.code, "version": r.version, "name": r.name,
                      "content": r.content} for r in rows[:50]]}


@router.get("/permissions")
def permissions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    member = scope(db, user)
    grants = set(policy.grants(db, user.id))
    readable = {d for d, p in grants if p == "asset:read"}
    knowledge = {d for d, p in grants if d in readable and p in policy.KNOWLEDGE_PERMISSIONS}
    agent = (policy.trial_departments(member.tenant_id, readable, "GUIDANCE")
             | policy.trial_departments(member.tenant_id, readable, "WORK"))
    # A role in a department does not imply read access to its directory.
    names = dict(db.execute(select(Department.id, Department.name).where(
        Department.tenant_id == member.tenant_id, Department.id.in_(readable)
    )).all()) if readable else {}
    return {"code": "OK", "data": {"tenantId": member.tenant_id, "departmentNames": names, "grants": [
        {"departmentId": d, "permission": p, "implemented": p == "asset:read" or
         (p == "agent:use" and d in agent) or (d in knowledge and p in policy.KNOWLEDGE_PERMISSIONS)}
        for d, p in sorted(grants, key=lambda x: (x[0] or "", x[1]))
    ]}}


@router.get("/datasets/{asset_id}/lineage/paths")
def lineage_paths(asset_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db),
                  field_id: Annotated[str | None, Query(alias="fieldId", min_length=1, max_length=64)] = None,
                  direction: Annotated[str, Query(pattern="^(upstream|downstream)$")] = "upstream",
                  offset: Annotated[int, Query(ge=0, le=100000)] = 0,
                  limit: Annotated[int, Query(ge=1, le=50)] = 20):
    allowed = query(db, user).with_only_columns(Dataset.asset_id)
    origin = allowed.where(Dataset.asset_id == asset_id)
    if field_id:
        origin = origin.where(select(Column.asset_id).where(
            Column.asset_id == field_id, Column.dataset_id == Dataset.asset_id).exists())
    if not db.scalar(origin):
        raise HTTPException(404, "Asset not found")
    return scoped_lineage.two_hop_paths(db, allowed, asset_id, field_id, direction, limit, offset)
