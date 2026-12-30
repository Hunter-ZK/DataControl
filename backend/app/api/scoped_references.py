"""Authorized reverse lookups. Never join a tenant to the legacy, global dictionaries."""
from datetime import date, datetime
import json
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, case, func, literal, or_, select, true, tuple_, union_all
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.api.scoped_assets import query as authorized_assets, scope
from backend.app.api.scoped_registry import directory as official_directory
from backend.app.core import auth_sessions, reference_registry as library
from backend.app.db.registry_models import ReferenceVersion
from backend.app.core import access_policy, report_governance, report_service
from backend.app.db.models import Catalog, Column, Dataset, User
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
Domain = Annotated[str, Query(min_length=1, max_length=64)]
Feature = Literal["coded", "measured", "temporal"]
Attribute = Literal["label", "type", "unit", "codeTable", "standard"]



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


def _fixture_codes(db):
    # Synthetic fallback only. Never query a legacy global dictionary by number.
    if (access_policy.ENV in {"test", "development"} and os.getenv("DATACONTROL_DESKTOP_FIXTURE") == "1"
            and db.get_bind().dialect.name == "sqlite"):
        from backend.app.demo_detail import CODES
        return CODES
    return {}


def _demo_binding():
    return case((Dataset.biz_definition.startswith("【合成元数据】"), 1), else_=0)


def _catalog_label():
    return case((and_(Catalog.catalog_code == "test", Catalog.catalog_name == "地区贷款兼容样例"),
                 "地区贷款"), else_=Catalog.catalog_name)


def _features():
    return {"coded": func.trim(Column.code_table_no) != "",
            "measured": func.trim(Column.unit) != "",
            "temporal": or_(func.upper(Column.data_type).in_(("DATE", "DATETIME", "TIME")),
                            func.upper(Column.data_type).startswith("TIMESTAMP"))}


def _attributes(kind):
    fields = {"label": func.coalesce(func.nullif(Column.cn_name, ""), Column.column_name),
              "type": Column.data_type, "unit": func.coalesce(Column.unit, "")}
    if kind == "standards":
        fields["codeTable"] = func.coalesce(Column.code_table_no, "")
    else:
        fields["standard"] = func.coalesce(Column.standard_no, "")
    return fields


def _dictionary(kind, db, actor, q, offset, limit, department_id, sort, reused, differences=False,
                domain=None, feature=None, facets=False):
    code = _reference(kind)
    term = q.strip()
    fields = (code, Column.cn_name, Column.column_name, Dataset.biz_name, Dataset.table_name)
    # Usage facets come from visible bindings only. A single dictionary number
    # can span domains. A filter selects entire groups, never samples their fields.
    base = (_bindings(db, actor).join(Catalog, Dataset.catalog_code == Catalog.catalog_code)
            .where(func.trim(code) != ""))
    if department_id:
        base = base.where(AssetScope.department_id == department_id)
    attributes = _attributes(kind)
    label = attributes["label"]
    fixture = _fixture_codes(db) if kind == "codes" else {}
    # Short values (e.g. Y) often also occur within table names and longer
    # codes. Prefer a complete dictionary value without excluding those hits.
    exact, partial = [], []
    if term:
        needle = term.casefold()
        for value_key, pairs in fixture.items():
            forms = [part.casefold() for pair in pairs for part in pair]
            if needle in forms:
                exact.append(value_key)
            elif any(needle in text for text in forms):
                partial.append(value_key)
    approved = {}
    official = {1: [], 2: []}
    group_key = tuple_(AssetScope.department_id, code)
    overridden = []
    if kind == "codes":
        today = library.now_day()
        tenant = scope(db, actor).tenant_id
        projection = library.effective(actor, tenant, "codes", today, auth_sessions.now(), department_id,
                                       include_inactive=True)
        # Match the full department+code identity. Keep the SQL expression size bounded for broad queries.
        if term:
            candidates = projection.where(or_(ReferenceVersion.search_text.icontains(term, autoescape=True),
                                               ReferenceVersion.code.in_(fixture))).execution_options(yield_per=100)
            for v, _ in db.execute(candidates):
                pair = (v.department_id, v.code)
                if v.code in fixture:
                    overridden.append(pair)
                active = not v.retirement and (not v.valid_to or v.valid_to > today)
                entries = json.loads(v.spec)["values"] if active else []
                forms = [label.casefold() for item in entries for label in (item["value"], item["name"])]
                if any(needle in label for label in forms):
                    official[1 if needle in forms else 2].append(pair)

    def fixture_match(keys):
        fixture_only = group_key.not_in(overridden) if overridden else true()
        return and_(code.in_(keys), func.min(_demo_binding()) == 1, fixture_only)

    priority = []
    for order, keys in enumerate((exact, partial), 1):
        if keys:
            priority.append((fixture_match(keys), order))
        if official[order]:
            priority.append((group_key.in_(official[order]), order))
    rank = case((func.lower(code) == func.lower(term), 0), *priority, else_=3)
    stmt = (base.join(Department, and_(
        Department.id == AssetScope.department_id, Department.tenant_id == AssetScope.tenant_id))
        .with_only_columns(AssetScope.department_id.label("departmentId"),
                           Department.name.label("department"), code.label("key"), rank.label("rank"),
                           func.count().label("bindings"), func.count(Dataset.asset_id.distinct()).label("tables"),
                           func.count(label.distinct()).label("names"),
                           case((func.count(label.distinct()) == 1, func.min(label))).label("name"),
                           func.count(Column.data_type.distinct()).label("types"),
                           func.count(attributes["unit"].distinct()).label("units"),
                           func.count(func.coalesce(Column.code_table_no, "").distinct()).label("codeTables"),
                           func.count(Dataset.catalog_code.distinct()).label("domains"),
                           case((func.count(Dataset.catalog_code.distinct()) == 1,
                                 func.min(_catalog_label()))).label("domainName"),
                           func.min(_demo_binding()).label("demo"))
        .group_by(AssetScope.department_id, Department.name, code))
    if domain or feature:
        predicate = and_(Dataset.catalog_code == domain if domain else true(),
                         _features()[feature] if feature else true())
        stmt = stmt.having(func.max(case((predicate, 1), else_=0)) == 1)
    if term:
        hit = func.max(case((_match(term, fields), 1), else_=0)) == 1
        if exact or partial:
            hit = or_(hit, fixture_match(exact + partial))
        if official[1] or official[2]:
            hit = or_(hit, group_key.in_(official[1] + official[2]))
        stmt = stmt.having(hit)
    page = _directory(db, stmt, offset, limit, sort, "tables", reused, differences)
    if kind == "codes" and page["data"]:
        keys = {(row["departmentId"], row["key"]) for row in page["data"]}
        page_keys = tuple_(ReferenceVersion.department_id, ReferenceVersion.code).in_(keys)
        for v, _ in db.execute(projection.where(page_keys)):
            active = not v.retirement and (not v.valid_to or v.valid_to > today)
            approved[v.department_id, v.code] = json.loads(v.spec)["values"] if active else []
    for row in page["data"]:
        values = fixture.get(row["key"], ()) if row.pop("demo") else ()
        if kind == "codes":
            current = approved.get((row["departmentId"], row["key"]))
            if current is not None:
                values = [(pair["value"], pair["name"]) for pair in current]
            row["valueCount"] = len(values) or None
            row["valueMatches"] = sum(1 for v, n in values if term and
                                      (term.casefold() in v.casefold() or term.casefold() in n.casefold()))
    if facets:
        # Independent of search so a zero-result query can be relaxed in the UI.
        groups = (base.with_only_columns(Catalog.catalog_code, _catalog_label())
                  .distinct().order_by(Catalog.catalog_code))
        page["domains"] = [dict(code=key, name=name) for key, name in db.execute(groups)]
    return page


def _with_registry(page, period, kind, actor, db, q, department_id, as_of=None):
    if period:
        official = official_directory(kind, period, actor, db, q=q, departmentId=department_id, asOf=as_of, limit=3)
        page["official"] = {"data": official["data"], "total": official["total"]}
    return page


@router.get("/standards")
def standards(actor: Actor, db: DB, q: Keyword = "", offset: Offset = 0, limit: Limit = 30,
              departmentId: DepartmentKey | None = None, sort: Sort = "default",
              reusedOnly: bool = False, differencesOnly: bool = False,
              domain: Domain | None = None, feature: Feature | None = None, facets: bool = False,
              registryPeriod: date | None = None):
    result = _dictionary("standards", db, actor, q, offset, limit, departmentId, sort, reusedOnly, differencesOnly,
                       domain=domain, feature=feature, facets=facets)
    return _with_registry(result, registryPeriod, "standards", actor, db, q, departmentId)


@router.get("/codes")
def codes(actor: Actor, db: DB, q: Keyword = "", offset: Offset = 0, limit: Limit = 30,
          departmentId: DepartmentKey | None = None, sort: Sort = "default", reusedOnly: bool = False,
          domain: Domain | None = None, facets: bool = False, registryPeriod: date | None = None):
    result = _dictionary("codes", db, actor, q, offset, limit, departmentId, sort, reusedOnly,
                       domain=domain, facets=facets)
    return _with_registry(result, registryPeriod, "codes", actor, db, q, departmentId)


def _profile(db, base, attributes):
    """Bound each dimension separately across all visible uses, before field filtering or paging."""
    attributes = {**attributes, "definition": func.coalesce(Column.biz_definition, "")}
    bindings = base.with_only_columns(*(v.label(k) for k, v in attributes.items())).cte("visible_bindings")
    parts = [select(literal(k).label("attribute"), bindings.c[k].label("label"), func.count().label("uses"))
             .group_by(bindings.c[k]) for k in attributes]
    groups = union_all(*parts).subquery()
    ranked = select(groups, func.row_number().over(
        partition_by=groups.c.attribute, order_by=(groups.c.uses.desc(), groups.c.label)).label("position"),
        func.count().over(partition_by=groups.c.attribute).label("variants")).subquery()
    records = db.execute(select(ranked).where(ranked.c.position <= 8).order_by(ranked.c.attribute, ranked.c.position))
    profile = {}
    for entry in records:
        group = profile.setdefault(entry.attribute, {"count": entry.variants, "items": []})
        group["items"].append({"value": entry.label, "fields": entry.uses})
    return profile


@router.get("/bindings")
def bindings(kind: Kind, key: Annotated[str, Query(min_length=1, max_length=64)],
             departmentId: DepartmentKey, actor: Actor, db: DB, offset: Offset = 0,
             limit: Limit = 25, q: Keyword = "", profile: bool = False, attribute: Attribute | None = None,
             variant: Keyword | None = None):
    attrs = _attributes(kind)
    if (attribute is None) != (variant is None) or (attribute and attribute not in attrs):
        raise HTTPException(422, "请核对字段筛选维度与取值")
    base = (_bindings(db, actor).join(Catalog, Dataset.catalog_code == Catalog.catalog_code)
            .where(AssetScope.department_id == departmentId, _reference(kind) == key))
    stmt = base.with_only_columns(AssetScope.department_id.label("departmentId"),
                                  Dataset.asset_id.label("datasetId"), Dataset.table_name.label("tableName"),
                                  Dataset.biz_name.label("bizName"), Dataset.layer_code.label("layerCode"),
                                  _catalog_label().label("domainName"),
                                  Column.asset_id.label("columnId"), Column.column_name.label("columnName"),
                                  Column.cn_name.label("cnName"), Column.data_type.label("dataType"),
                                  Column.unit.label("unit"), Column.biz_definition.label("description"),
                                  Column.standard_no.label("standardNo"), Column.code_table_no.label("codeTableNo"))
    if attribute:
        stmt = stmt.where(attrs[attribute] == variant)
    if q.strip():
        stmt = stmt.where(_match(q.strip(), (Dataset.biz_name, Dataset.table_name, Column.cn_name, Column.column_name,
                                             Column.standard_no, Column.code_table_no, Catalog.catalog_name)))
    page = _page(db, stmt, ("tableName", "datasetId", "columnName", "columnId"), offset, limit)
    # Recheck the complete department group, even if only a single result page is visible.
    demo = db.scalar(base.with_only_columns(func.min(_demo_binding())))
    if demo is None:
        raise HTTPException(404, "没有可见的字段绑定")
    page["values"] = []
    if kind == "codes" and (profile or page["data"]):
        official = library.values_now(db, actor, scope(db, actor).tenant_id, departmentId, [key])
        if key in official:
            page["values"], page["officialValues"] = official[key], True
        elif demo:
            page["values"] = [{"value": value, "name": name} for value, name in _fixture_codes(db).get(key, ())]
    if profile:
        page["profile"] = _profile(db, base, attrs)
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
                offset: Offset = 0, limit: Limit = 30, sort: Sort = "default", reusedOnly: bool = False,
                departmentId: DepartmentKey | None = None, registryPeriod: date | None = None):
    term = q.strip()
    source = Version.source_title
    rank = case((func.lower(source) == func.lower(term), 0), else_=1)
    stmt = (_policies(db, actor, period, asOf, departmentId)
            .join(Department, and_(Department.id == Item.department_id, Department.tenant_id == Item.tenant_id))
            .with_only_columns(Item.department_id.label("departmentId"), Department.name.label("department"),
                               source.label("key"), rank.label("rank"),
                               func.count().label("bindings"),
                               func.count(Item.report_code.distinct()).label("reports"),
                               func.count(Version.topic.distinct()).label("topics"),
                               case((func.count(Version.topic.distinct()) == 1,
                                     func.min(Version.topic))).label("topicName"),
                               func.count(Version.source_clause.distinct()).label("clauses"))
            .group_by(Item.department_id, Department.name, source))
    if term:
        matched = _match(term, (source, Version.source_clause, Version.topic, Item.report_code, Version.report_name,
                                Item.item_code, Version.position, Version.name))
        stmt = stmt.having(func.max(case((matched, 1), else_=0)) == 1)
    result = _directory(db, stmt, offset, limit, sort, "reports", reusedOnly)
    return _with_registry(result, period if registryPeriod else None, "definitions", actor, db, q, departmentId, asOf)


@router.get("/clauses")
def clauses(period: date, key: Annotated[str, Query(min_length=1, max_length=300)], departmentId: DepartmentKey,
            actor: Actor, db: DB, asOf: datetime | None = None, offset: Offset = 0, limit: Limit = 25,
            groupBy: Literal["clause", "topic"] = "clause"):
    visible = _policies(db, actor, period, asOf, departmentId).where(Version.source_title == key).subquery()
    stmt = (select(Item.department_id.label("departmentId"), Item.id.label("itemId"), Version.id.label("versionId"),
                   Version.version, Version.name, Version.source_clause.label("clause"), Version.position,
                   Item.item_code.label("itemCode"), Item.report_code.label("reportCode"),
                   Version.report_name.label("reportName"), Version.form_version.label("formVersion"),
                   Version.topic.label("topic"), Version.geography, Version.unit, Version.grain,
                   Version.valid_from.label("validFrom"), visible.c.end_day.label("validTo"),
                   Version.dataset_id.label("datasetId"))
            .select_from(visible).join(Version, Version.id == visible.c.id).join(Item, Item.id == Version.item_id))
    grouping = ("clause", "topic") if groupBy == "clause" else ("topic",)
    page = _page(db, stmt, (*grouping, "reportCode", "position", "itemId"), offset, limit)
    if not page["total"]:
        raise HTTPException(404, "没有可见的生效条款")
    report_governance.mark_disputes(db, page["data"], period)
    return page
