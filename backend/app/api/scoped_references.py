"""Authorized reverse lookups. Never join a tenant to the legacy, global dictionaries."""
from datetime import date, datetime
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, case, func, or_, select, true
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.api.scoped_assets import query as authorized_assets
from backend.app.core import access_policy, report_governance, report_service
from backend.app.db.models import Column, Dataset, User
from backend.app.db.organization_models import AssetScope, Department
from backend.app.db.report_models import ReportItem as Item, ReportVersion as Version

router = APIRouter(prefix="/api/v1/scoped/references", tags=["scoped-references"])
Actor = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]
Keyword = Annotated[str, Query(max_length=128)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=2_000_000)]
DepartmentKey = Annotated[str, Query(min_length=1, max_length=36)]
Kind = Literal["standards", "codes"]
Sort = Literal["default", "bindings", "coverage"]


def _page(db, stmt, order, offset, limit, *, descending=()):
    def ordering(source):
        return [source.c[key].desc() for key in descending] + [source.c[key] for key in order]

    # Compute totals and rows from the same authorized snapshot, including out-of-range pages.
    hits = stmt.cte("reference_hits")
    page = select(hits).order_by(*ordering(hits)).offset(offset).limit(limit).cte("reference_page")
    totals = select(func.count().label("total")).select_from(hits).subquery()
    rows = db.execute(select(totals.c.total, page).select_from(totals).outerjoin(page, true())
                      .order_by(*ordering(page))).mappings().all()
    count = rows[0]["total"]
    data = [{k: v for k, v in row.items() if k not in {"total", "rank"}} for row in rows
            if row["departmentId"] is not None]
    end = offset + len(data)
    return {"code": "OK", "total": count, "data": data, "nextOffset": end if end < count else None}


def _directory(db, stmt, offset, limit, sort, coverage, reused, differences=False):
    # Compare whole authorized groups, never the matching subset or just this page.
    groups = stmt.subquery()
    query = select(groups)
    if reused:
        query = query.where(groups.c[coverage] > 1)
    if differences:
        query = query.where(or_(*(groups.c[k] > 1 for k in ("names", "types", "units", "codeTables"))))
    descending = {"default": (), "bindings": ("bindings",), "coverage": (coverage, "bindings")}[sort]
    return _page(db, query, ("rank", "key", "departmentId"), offset, limit, descending=descending)


def _match(q, fields):
    return or_(*(field.icontains(q, autoescape=True) for field in fields))


def _reference(kind):
    return Column.standard_no if kind == "standards" else Column.code_table_no


def _bindings(db, actor):
    return authorized_assets(db, actor).join(Column, Column.dataset_id == Dataset.asset_id)


def _dictionary(kind, db, actor, q, offset, limit, department_id, sort, reused, differences=False):
    code = _reference(kind)
    term = q.strip()
    fields = (code, Column.cn_name, Column.column_name, Dataset.biz_name, Dataset.table_name)
    # A code has no independent authorized name in this schema. Only show a field label
    # when it has a single observed meaning. Never infer a definition from the first row.
    label = func.coalesce(func.nullif(Column.cn_name, ""), Column.column_name)
    rank = case((func.lower(code) == func.lower(term), 0), else_=1)
    stmt = (_bindings(db, actor).join(Department, and_(
        Department.id == AssetScope.department_id, Department.tenant_id == AssetScope.tenant_id))
        .where(func.trim(code) != "")
        .with_only_columns(AssetScope.department_id.label("departmentId"),
                           Department.name.label("department"), code.label("key"), rank.label("rank"),
                           func.count().label("bindings"), func.count(Dataset.asset_id.distinct()).label("tables"),
                           func.count(label.distinct()).label("names"),
                           case((func.count(label.distinct()) == 1, func.min(label))).label("name"),
                           func.count(Column.data_type.distinct()).label("types"),
                           func.count(Column.unit.distinct()).label("units"),
                           func.count(Column.code_table_no.distinct()).label("codeTables"))
        .group_by(AssetScope.department_id, Department.name, code))
    if department_id:
        stmt = stmt.where(AssetScope.department_id == department_id)
    if term:
        # Count all bindings in an approved group even if only one field matched.
        stmt = stmt.having(func.max(case((_match(term, fields), 1), else_=0)) == 1)
    return _directory(db, stmt, offset, limit, sort, "tables", reused, differences)


@router.get("/standards")
def standards(actor: Actor, db: DB, q: Keyword = "", offset: Offset = 0, limit: Limit = 30,
              departmentId: DepartmentKey | None = None, sort: Sort = "default",
              reusedOnly: bool = False, differencesOnly: bool = False):
    return _dictionary("standards", db, actor, q, offset, limit, departmentId, sort, reusedOnly, differencesOnly)


@router.get("/codes")
def codes(actor: Actor, db: DB, q: Keyword = "", offset: Offset = 0, limit: Limit = 30,
          departmentId: DepartmentKey | None = None, sort: Sort = "default", reusedOnly: bool = False):
    return _dictionary("codes", db, actor, q, offset, limit, departmentId, sort, reusedOnly)


@router.get("/bindings")
def bindings(kind: Kind, key: Annotated[str, Query(min_length=1, max_length=64)],
             departmentId: DepartmentKey, actor: Actor, db: DB, offset: Offset = 0,
             limit: Limit = 25, q: Keyword = ""):
    stmt = (_bindings(db, actor).where(AssetScope.department_id == departmentId, _reference(kind) == key)
            .with_only_columns(AssetScope.department_id.label("departmentId"),
                               Dataset.asset_id.label("datasetId"), Dataset.table_name.label("tableName"),
                               Dataset.biz_name.label("bizName"), Dataset.layer_code.label("layerCode"),
                               Column.asset_id.label("columnId"), Column.column_name.label("columnName"),
                               Column.cn_name.label("cnName"), Column.data_type.label("dataType"),
                               Column.unit.label("unit"), Column.biz_definition.label("description"),
                               Column.standard_no.label("standardNo"), Column.code_table_no.label("codeTableNo"),
                               case((Dataset.biz_definition.startswith("【合成元数据】"), 1), else_=0).label("demo")))
    all_bindings = stmt
    if q.strip():
        stmt = stmt.where(_match(q.strip(), (Dataset.biz_name, Dataset.table_name, Column.cn_name, Column.column_name,
                                             Column.standard_no, Column.code_table_no)))
    page = _page(db, stmt, ("tableName", "datasetId", "columnName", "columnId"), offset, limit)
    # Even a filtered request must invalidate stale directory labels on revocation.
    if not page["total"] and (not q.strip() or db.scalar(all_bindings.limit(1)) is None):
        raise HTTPException(404, "没有可见的字段绑定")
    demo = [row.pop("demo") for row in page["data"]]
    page["values"] = []
    # Exactly the same isolated fixture boundary as the dataset panel.
    if (kind == "codes" and demo and all(demo) and access_policy.ENV in {"test", "development"}
            and os.getenv("DATACONTROL_DESKTOP_FIXTURE") == "1" and db.get_bind().dialect.name == "sqlite"):
        from backend.app.demo_detail import CODES
        page["values"] = [{"value": value, "name": name} for value, name in CODES.get(key, ())]
    return page


def _policies(db, actor, period, as_of, department_id=None):
    # Select applicable versions before any title/term filtering. This preserves
    # the report workspace's no-resurrection rule for withdrawn replacements.
    return report_service._authorized_versions(
        db, actor, period, report_service._cutoff(as_of),
        (department_id,) if department_id else None,
    )


@router.get("/definitions")
def definitions(period: date, actor: Actor, db: DB, asOf: datetime | None = None, q: Keyword = "",
                offset: Offset = 0, limit: Limit = 30, sort: Sort = "default", reusedOnly: bool = False):
    term = q.strip()
    source = Version.source_title
    rank = case((func.lower(source) == func.lower(term), 0), else_=1)
    stmt = (_policies(db, actor, period, asOf)
            .join(Department, and_(Department.id == Item.department_id, Department.tenant_id == Item.tenant_id))
            .with_only_columns(Item.department_id.label("departmentId"), Department.name.label("department"),
                               source.label("key"), rank.label("rank"),
                               func.count().label("bindings"),
                               func.count(Item.report_code.distinct()).label("reports"),
                               func.count(Version.source_clause.distinct()).label("clauses"))
            .group_by(Item.department_id, Department.name, source))
    if term:
        matched = _match(term, (source, Version.source_clause, Item.report_code, Version.report_name,
                                Item.item_code, Version.position, Version.name))
        stmt = stmt.having(func.max(case((matched, 1), else_=0)) == 1)
    return _directory(db, stmt, offset, limit, sort, "reports", reusedOnly)


@router.get("/clauses")
def clauses(period: date, key: Annotated[str, Query(min_length=1, max_length=300)], departmentId: DepartmentKey,
            actor: Actor, db: DB, asOf: datetime | None = None, offset: Offset = 0, limit: Limit = 25):
    visible = _policies(db, actor, period, asOf, departmentId).where(Version.source_title == key).subquery()
    stmt = (select(Item.department_id.label("departmentId"), Item.id.label("itemId"), Version.id.label("versionId"),
                   Version.version, Version.name, Version.source_clause.label("clause"), Version.position,
                   Item.item_code.label("itemCode"), Item.report_code.label("reportCode"),
                   Version.report_name.label("reportName"), Version.form_version.label("formVersion"),
                   Version.valid_from.label("validFrom"), visible.c.end_day.label("validTo"),
                   Version.dataset_id.label("datasetId"))
            .select_from(visible).join(Version, Version.id == visible.c.id).join(Item, Item.id == Version.item_id))
    page = _page(db, stmt, ("clause", "reportCode", "position", "itemId"), offset, limit)
    if not page["total"]:
        raise HTTPException(404, "没有可见的生效条款")
    report_governance.mark_disputes(db, page["data"], period)
    return page
