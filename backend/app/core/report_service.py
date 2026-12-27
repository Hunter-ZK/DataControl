"""One authorized, period-aware projection shared by the Portal and read-only tools."""
from datetime import UTC, date, datetime

from fastapi import HTTPException
from sqlalchemy import and_, case, func, literal, or_, select, true

from backend.app.core import access_policy, auth_sessions, knowledge_epoch, scoped_permissions as policy
from backend.app.db.models import Column, Dataset
from backend.app.db.organization_models import AssetScope
from backend.app.db.report_models import ReportItem as Item, ReportVersion as Version

FIELDS = {
    "approvedAlias": "approved_alias",
    "topic": "topic", "reportName": "report_name", "formVersion": "form_version",
    "position": "position", "name": "name", "definition": "definition", "geography": "geography",
    "unit": "unit", "grain": "grain", "aggregation": "aggregation", "filters": "filters",
    "nullPolicy": "null_policy", "joinContract": "join_contract", "reconciliation": "reconciliation",
    "sourceTitle": "source_title", "sourceClause": "source_clause", "datasetId": "dataset_id",
    "columnName": "column_name", "validFrom": "valid_from", "validTo": "valid_to",
}


def stamp(value):
    return value.isoformat() + "Z" if value is not None else None


def _day(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    try:
        result = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise HTTPException(422, "统计日应为 YYYY-MM-DD") from None
    if result.isoformat() != value:
        raise HTTPException(422, "统计日应为 YYYY-MM-DD")
    return result


def _cutoff(value):
    if value is None:
        return auth_sessions.now()
    try:
        result = value if isinstance(value, datetime) else datetime.fromisoformat(value)
        if result.tzinfo is None:
            raise ValueError
        result = result.astimezone(UTC).replace(tzinfo=None)
    except (ValueError, TypeError, OverflowError):
        raise HTTPException(422, "记录时点需包含时区") from None
    if result > auth_sessions.now():
        raise HTTPException(422, "不能预知未来的审批记录")
    return result


def readable(db, actor, department_ids=None):
    """Keep grants in the reading statement, even when the caller supplies additional limits."""
    if not access_policy.scoped_pilot() or actor.role != "SCOPED":
        raise HTTPException(403, "仅限已授权的组织账号")
    member = policy.active_membership(db, actor.id)
    if member is None or member.must_change_password:
        raise HTTPException(403, "账号状态或授权已变更")
    predicates = [Item.tenant_id == member.tenant_id,
                  Item.department_id.in_(policy.readable_departments(actor.id, member.tenant_id))]
    if department_ids is not None:
        predicates.append(Item.department_id.in_(tuple(department_ids)))
    return and_(*predicates)


def owner():
    return and_(AssetScope.tenant_id == Item.tenant_id,
                AssetScope.department_id == Item.department_id,
                AssetScope.dataset_id == Version.dataset_id,
                Dataset.owner_tenant_id == Item.tenant_id)


def snapshot(item, row):
    fields = {key: getattr(row, attr) for key, attr in FIELDS.items()}
    return {**fields, "itemId": item.id, "versionId": row.id, "version": row.version,
            "revision": row.revision, "departmentId": item.department_id,
            "reportCode": item.report_code, "itemCode": item.item_code,
            "tableName": row.table_name, "columnId": row.column_id,
            "validFrom": row.valid_from.isoformat(),
            "validTo": row.valid_to.isoformat() if row.valid_to else None,
            "publishedAt": stamp(row.published_at), "status": row.status, "citation": None}


def _authorized_versions(db, actor, day, recorded, departments, item_id=None):
    predicates = [readable(db, actor, departments), Version.published_at <= recorded,
                  or_(Version.superseded_at.is_(None), Version.superseded_at > recorded)]
    if item_id is not None:
        predicates.append(Item.id == item_id)
    # Calculate effective boundaries *before* applying q, asset filters or withdrawals.
    # A withdrawn, expired or stale replacement must never resurrect its predecessor.
    next_start = func.lead(Version.valid_from).over(
        partition_by=Version.item_id, order_by=(Version.valid_from, Version.version))
    timeline = (select(Version.id, Version.item_id, Version.valid_from,
                       func.coalesce(Version.valid_to, next_start).label("end_day"))
                .select_from(Version).join(Item, Item.id == Version.item_id)
                .where(*predicates).cte("report_timeline"))
    window = (select(timeline.c.id, timeline.c.end_day,
                     func.count().over(partition_by=timeline.c.item_id).label("matches"))
              .where(timeline.c.valid_from <= day,
                     or_(timeline.c.end_day.is_(None), timeline.c.end_day > day))
              .cte("applicable"))
    return (select(Version.id, window.c.end_day, Version.published_at)
            .select_from(Version).join(window, window.c.id == Version.id)
            .join(Item, Item.id == Version.item_id)
            .join(AssetScope, AssetScope.dataset_id == Version.dataset_id)
            .join(Dataset, Dataset.asset_id == Version.dataset_id)
            .join(Column, Column.asset_id == Version.column_id)
            .where(window.c.matches == 1, owner(), Dataset.status == "ONLINE",
                   Dataset.table_name == Version.table_name, Column.dataset_id == Version.dataset_id,
                   Column.column_name == Version.column_name,
                   Version.status.in_(("PUBLISHED", "SUPERSEDED")), Version.withdrawn_at.is_(None),
                   func.trim(Version.source_title) != "", func.trim(Version.source_clause) != ""))


def topics(db, actor, period, as_of=None, dataset_id=None, column_id=None):
    # Use the same effective window, active grants and field checks as the report directory.
    stmt = _authorized_versions(db, actor, _day(period), _cutoff(as_of), None)
    if dataset_id:
        stmt = stmt.where(Version.dataset_id == dataset_id)
    if column_id:
        stmt = stmt.where(Version.column_id == column_id)
    groups = (stmt.with_only_columns(Version.topic, func.count(Version.id).label("n"))
              .group_by(Version.topic).order_by(func.count(Version.id).desc(), Version.topic))
    return [dict(name=r.topic, count=r.n) for r in db.execute(groups) if r.topic]


def _page(db, actor, period, q, dataset_id, topic, offset, limit, as_of, department_ids, item_id,
          column_id=None, form=None):
    if not 1 <= limit <= 100 or not 0 <= offset <= 2_000_000 or len(q) > 160:
        raise HTTPException(422, "检索条件超出范围")
    day, at = _day(period), _cutoff(as_of)
    stmt = _authorized_versions(db, actor, day, at, department_ids, item_id)
    delegated = hasattr(department_ids, "fields")
    if delegated:
        approved = Version.column_id.in_(department_ids.fields)
        if dataset_id or column_id or department_ids.operation in {"lineage", "technical", "governance"}:
            stmt = stmt.where(approved)
        else:
            stmt = stmt.where(or_(approved, Version.dataset_id.in_(department_ids.business)))
    rank = literal(0)
    if q.strip():
        exact = func.lower(q.strip())
        canonical = or_(*(func.lower(field) == exact for field in (
            Item.item_code, Item.report_code, Version.name, Version.report_name,
            Item.report_code + "/" + Item.item_code)))
        rank = case((canonical, 0), (func.lower(Version.approved_alias) == exact, 1), else_=2)
        fields = (Item.report_code, Item.item_code, Version.topic, Version.name, Version.report_name,
                  Version.definition, Version.approved_alias, Version.geography, Version.table_name, Version.column_name,
                  Version.source_title, Version.source_clause, Column.cn_name, Column.standard_no,
                  Column.code_table_no)
        technical = {Version.table_name, Version.column_name, Column.cn_name, Column.standard_no, Column.code_table_no}
        matches = []
        for field in fields:
            test = field.icontains(q.strip(), autoescape=True)
            matches.append(and_(approved, test) if delegated and field in technical else test)
        stmt = stmt.where(or_(canonical, *matches))
    if dataset_id:
        stmt = stmt.where(Version.dataset_id == dataset_id)
    if column_id:
        stmt = stmt.where(Version.column_id == column_id)
    if topic:
        stmt = stmt.where(Version.topic == topic)
    if form:
        report_code, form_version = form
        stmt = stmt.where(Item.report_code == report_code, Version.form_version == form_version)
        rank = Version.position
    hits = stmt.add_columns(rank.label("match_rank")).cte("report_hits")
    page = select(hits).order_by(hits.c.match_rank, hits.c.published_at.desc(), hits.c.id).offset(offset).limit(limit).cte()
    count = select(func.count().label("total")).select_from(hits).subquery()
    rows = db.execute(
        select(count.c.total, Item, Version, Column, page.c.end_day).select_from(count)
        .outerjoin(page, true()).outerjoin(Version, Version.id == page.c.id)
        .outerjoin(Item, Item.id == Version.item_id).outerjoin(Column, Column.asset_id == Version.column_id)
        .order_by(page.c.match_rank, page.c.published_at.desc(), page.c.id)
        .execution_options(populate_existing=True)
    ).all()
    data = []
    for _, item, row, column, end_day in rows:
        if row is None:
            continue
        citation = (f"《{row.report_name}》{item.report_code}/{item.item_code} {row.position} "
                    f"· {row.name} v{row.version} · 统计日 {day.isoformat()} · "
                    f"{row.source_title} {row.source_clause} · {row.table_name}.{row.column_name} "
                    f"· 发布 {stamp(row.published_at)} · 版本 {row.id}")
        data.append({**snapshot(item, row), "validTo": end_day.isoformat() if end_day else None,
                     "period": day.isoformat(), "asOf": stamp(at), "columnLabel": column.cn_name,
                     "standardNo": column.standard_no, "codeTableNo": column.code_table_no,
                     "citation": citation, "historical": as_of is not None,
                     "matchReason": "、".join(label for label, values in (
                         ("报表", [row.report_name, item.report_code]), ("专题", [row.topic]),
                         ("批准别名", [row.approved_alias]), ("表项", [row.name, item.item_code]), ("口径", [row.geography, row.definition]),
                         ("字段", [row.column_name, row.table_name, column.cn_name, column.standard_no,
                                   column.code_table_no]), ("制度", [row.source_title, row.source_clause]))
                         if q.strip() and any(q.strip().casefold() in v.casefold() for v in values if v))})
    from backend.app.core.report_governance import mark_disputes
    mark_disputes(db, data, day)
    if delegated:
        for item in data:
            if item["columnId"] not in department_ids.fields:
                for key in ("datasetId", "columnId", "tableName", "columnName", "columnLabel", "standardNo",
                            "codeTableNo", "joinContract", "filters", "nullPolicy", "reconciliation"):
                    item[key] = None
                item["citation"] = (f"{item['reportCode']}/{item['itemCode']} v{item['version']} · "
                                    f"{item['sourceTitle']} {item['sourceClause']} · {item['period']}")
                if item["underReview"]:
                    item["citation"] = None
                item["matchReason"] = "业务说明"
    total = rows[0].total
    end = offset + len(data)
    return {"code": "OK", "data": data, "total": total, "nextOffset": end if end < total else None}


def search(db, actor, period, q="", dataset_id=None, topic=None, offset=0, limit=50, as_of=None,
           department_ids=None, column_id=None):
    return _page(db, actor, period, q, dataset_id, topic, offset, limit, as_of, department_ids, None, column_id)


def fixed_form(db, actor, period, department_id, report_code, form_version, offset=0, limit=50, as_of=None):
    result = _page(db, actor, period, "", None, None, offset, limit, as_of, (department_id,), None,
                   form=(report_code, form_version))
    if not result["total"]:
        raise HTTPException(404, "当前授权和统计期内未找到该表样")
    return result


def resolve(db, actor, item_id, period, as_of=None, department_ids=None):
    page = _page(db, actor, period, "", None, None, 0, 1, as_of, department_ids, item_id)
    if page["total"] != 1:
        raise HTTPException(404, "当前授权和统计期内没有唯一可引用的表项")
    return page["data"][0]


def require_reference(row):
    """Keep a disputed day readable, but never turn it into a recommendation or draft."""
    if row["underReview"]:
        raise HTTPException(409, "该统计日的依据正在核定，暂停引用。可在报送专题查看原条款。")


def compare(db, actor, left_id, right_id, period, right_period=None, department_ids=None,
            as_of=None, right_as_of=None):
    epoch = knowledge_epoch.current(db)
    left = resolve(db, actor, left_id, period, as_of, department_ids)
    right = resolve(db, actor, right_id, right_period or period, right_as_of or as_of, department_ids)
    if epoch != knowledge_epoch.current(db):
        raise HTTPException(409, "比对时资料发生变更，请重新查询")
    dimensions = []
    comparable = not (left["underReview"] or right["underReview"])
    for key, label in (("name", "指标"), ("definition", "指标定义"), ("geography", "地区归属"),
                       ("grain", "粒度"), ("unit", "单位"), ("aggregation", "汇总顺序"),
                       ("filters", "过滤条件"), ("nullPolicy", "空值处理"), ("joinContract", "关联约束"),
                       ("reconciliation", "勾稽关系"), ("datasetId", "数据资产"), ("tableName", "物理表"),
                       ("columnName", "实现字段"),
                       ("sourceTitle", "依据"), ("sourceClause", "条款"), ("period", "统计日")):
        lval, rval = left.get(key), right.get(key)
        if not lval or not rval:
            state = "unknown"
        elif lval == rval:
            state = "same"
        elif key in ("grain", "unit", "aggregation"):
            state = "incomparable"
        else:
            state = "different"
        if key not in ("sourceTitle", "sourceClause", "period") and state != "same":
            comparable = False
        dimensions.append({"key": key, "label": label, "left": lval, "right": rval, "status": state})
    return {"left": left, "right": right, "comparable": comparable, "dimensions": dimensions}
