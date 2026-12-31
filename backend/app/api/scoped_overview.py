"""Current authorized inventory and evidence-backed changes to that same population."""
from collections import Counter
from datetime import date
from itertools import chain, groupby
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import and_, case, func, literal, select, union_all
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.api.scoped_assets import query, scope
from backend.app.core import inventory_ledger
from backend.app.core.scoped_events import IMPORT_EVENT, classify, local_time
from backend.app.db.models import Catalog, ChangeLog, Column, Dataset, User
from backend.app.db.organization_models import OrganizationAudit

router = APIRouter(prefix="/api/v1/scoped", tags=["scoped-overview"])


def _statement(authorized):
    # Read counts, names and change evidence in the same authorization snapshot.
    visible = authorized.with_only_columns(
        Dataset.asset_id, Dataset.owner_tenant_id, Dataset.table_name, Dataset.biz_name,
        Dataset.catalog_code, Dataset.layer_code).cte("visible")
    counts = (select(Column.dataset_id, func.count().label("fields"))
              .join(visible, visible.c.asset_id == Column.dataset_id)
              .group_by(Column.dataset_id).subquery())
    # Initial imports store their creation event in the tenant audit only.
    a, c = OrganizationAudit, ChangeLog
    imports = (select(visible.c.asset_id.label("dataset_id"), func.min(a.created_at).label("stamp"),
                      literal("CREATE").label("kind"), literal(None).label("snapshot"))
               .select_from(visible).join(a, and_(a.object_id == visible.c.asset_id,
                                                  a.tenant_id == visible.c.owner_tenant_id))
               .where(a.action == IMPORT_EVENT).group_by(visible.c.asset_id))
    changes = (select(c.dataset_id, c.change_date, c.change_type,
                      case((c.change_type.in_(("DICT_CHANGE", "DICT_REVERSE")), c.content)))
               .join(visible, visible.c.asset_id == c.dataset_id))
    events = union_all(imports, changes).subquery()
    return (select(visible.c.asset_id, visible.c.table_name, visible.c.biz_name,
                   visible.c.catalog_code, Catalog.catalog_name, visible.c.layer_code, counts.c.fields,
                   events.c.stamp, events.c.kind, events.c.snapshot)
            .select_from(visible).join(Catalog, Catalog.catalog_code == visible.c.catalog_code)
            .outerjoin(counts, counts.c.dataset_id == visible.c.asset_id)
            .outerjoin(events, events.c.dataset_id == visible.c.asset_id)
            .order_by(visible.c.asset_id, events.c.stamp, events.c.kind)
            .execution_options(yield_per=64))


def _folder(code, name):
    if code == "test" and name == "地区贷款兼容样例":
        name = "地区贷款"
    pending = ((code.startswith("dict_") and name == "组织核准字典")
               or (code == "PILOT" and name == "合成验收数据"))
    return dict(code=code, name=name, pending=pending, tables=0, fields=0, added=0, changed=0, active=0,
                changes=0, missing=0, unknown=0)


def _activity(events, start, end):
    created = first = last = label = last_known = None
    revisions = unknown = 0
    for row in events:
        if row.stamp is None:
            continue
        kind = classify(row.kind, row.asset_id, row.snapshot)
        day = local_time(row.stamp).date()
        if kind is None:
            unknown += int(start <= day <= end)
            continue
        if kind == "新增登记":
            if created is not None:
                continue
            created = day
        elif start <= day <= end:
            first = first or day
            revisions += 1
        last_known = day
        if start <= day <= end:
            last, label = day, kind
    return created, first, last, label, last_known, revisions, unknown


@router.get("/overview")
def overview(start: Annotated[date, Query(alias="from")], end: Annotated[date, Query(alias="to")],
             user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
             catalog: Annotated[str | None, Query(max_length=64)] = None,
             kind: Literal["active", "added", "changed", "missing"] = "active",
             offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=50)] = 10):
    if start > end:
        raise HTTPException(422, "开始日期不能晚于结束日期。")
    folders, layers, trend, rows = {}, Counter(), {}, []
    matrix = {}
    latest = None
    # A single ordered stream avoids fetching full dictionary histories into memory.
    with db.execute(_statement(query(db, user))) as result:
        for key, events in groupby(result, key=lambda r: r.asset_id):
            record = next(events)
            code = record.catalog_code
            if code not in folders:
                folders[code] = _folder(code, record.catalog_name)
            group = folders[code]
            created, first, last, label, known, count, unknown = _activity(chain((record,), events), start, end)
            added = created if created and start <= created <= end else None
            group["tables"] += 1
            group["fields"] += record.fields or 0
            cell = matrix.setdefault((code, record.layer_code), dict(
                catalog=code, layer=record.layer_code, tables=0, fields=0))
            cell["tables"] += 1
            cell["fields"] += record.fields or 0
            group["added"] += int(added is not None)
            group["changed"] += int(first is not None)
            group["active"] += int(last is not None)
            group["changes"] += count
            group["missing"] += int(created is None)
            group["unknown"] += unknown
            if catalog and code != catalog:
                continue
            layers[record.layer_code] += 1
            if known and (not latest or known > latest):
                latest = known
            # Each series is additive across days, even if one table changed ten times.
            for day, key_type in ((added, "added"), (first, "changed")):
                if day:
                    trend.setdefault(day, {"day": day, "added": 0, "changed": 0})[key_type] += 1
            if {"added": added, "changed": first, "active": last, "missing": not created}[kind]:
                rows.append(dict(assetId=key, tableName=record.table_name, bizName=record.biz_name, catalog=code,
                                 layer=record.layer_code, registered=created, firstChange=first, changes=count,
                                 lastDate=last, lastType=label))
    if catalog and catalog not in folders:
        raise HTTPException(404, "该业务目录不可用。")
    rows.sort(key=lambda r: (-(r["lastDate"] or date.min).toordinal(), r["assetId"]))
    return {"code": "OK", "data": {
        "matrix": list(matrix.values()),
        "catalogs": sorted(folders.values(), key=lambda g: (-g["active"], -g["tables"], g["code"])),
        "layers": [{"code": k, "total": n} for k, n in sorted(layers.items())],
        "trend": [trend[d] for d in sorted(trend)], "lastKnown": latest,
        "items": rows[offset:offset + limit], "total": len(rows)}}


@router.get("/overview/history")
def historical_overview(start: Annotated[date, Query(alias="from")], end: Annotated[date, Query(alias="to")],
                        user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
                        catalog: Annotated[str | None, Query(min_length=1, max_length=64)] = None,
                        kind: inventory_ledger.Selection = "events",
                        offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=50)] = 10):
    member = scope(db, user)
    return {"code": "OK", "data": inventory_ledger.ledger(db, user, member, start, end, catalog, kind, offset, limit)}


@router.get("/overview/history/{point_id}")
def history_detail(point_id: Annotated[str, Path(min_length=1, max_length=36)], period: date,
                   user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    member = scope(db, user)
    return {"code": "OK", "data": inventory_ledger.inspect_point(db, user, member, point_id, period)}
