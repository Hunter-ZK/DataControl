"""Reconstruct the scope at two cut-offs without inferring old facts from today's rows."""
from collections import defaultdict
from datetime import date
from itertools import groupby
import json
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import and_, select

from backend.app.core import scoped_permissions
from backend.app.core.clock import utc_now
from backend.app.core.inventory_history import TABLE, FIELD
from backend.app.core.scoped_events import local_time
from backend.app.db.inventory_models import InventoryPoint as Point
from backend.app.db.models import Dataset
from backend.app.db.organization_models import AssetScope

Selection = Literal["events", "opening", "closing", "registered", "retired", "restored",
                    "moved", "inbound", "outbound", "changed", "assigned", "baseline"]
LABELS = {"register": "新增登记", "baseline": "基线登记", "assign": "纳入授权",
          "change": "字典修订", "reverse": "反向修订", "approve": "字段规则发布",
          "revoke": "字段规则撤销", "move": "目录调类", "gap": "重新观测"}


def _current(actor, tenant):
    return (select(Dataset.asset_id, Dataset.status.label("current_status"),
                   Dataset.catalog_code.label("current_catalog"), AssetScope.department_id.label("dept"))
            .join(AssetScope, and_(AssetScope.dataset_id == Dataset.asset_id,
                                   AssetScope.tenant_id == Dataset.owner_tenant_id))
            .where(Dataset.owner_tenant_id == tenant, Dataset.status.in_(("ONLINE", "OFFLINE")),
                   AssetScope.department_id.in_(scoped_permissions.readable_departments(actor.id, tenant))))


def _owner(allowed):
    return and_(Point.dataset_id == allowed.c.asset_id, Point.department_id == allowed.c.dept)


def _statement(actor, tenant):
    scope = _current(actor, tenant).subquery()
    p = Point
    # The overview never fetches the potentially wide per-column documents.
    return (select(scope, p.id, p.revision, p.kind, p.stamp, p.table_name, p.biz_name,
                   p.status, p.catalog_code, p.catalog_name, p.field_count).select_from(scope)
            .outerjoin(p, and_(_owner(scope), p.tenant_id == tenant))
            .order_by(scope.c.asset_id, p.revision).execution_options(yield_per=200))


def _online(point):
    return point is not None and point.status == "ONLINE"


def _event(old, row):
    if row.kind == "baseline":
        return "baseline", "基线登记"
    if row.kind == "gap":
        return "baseline", "重新观测"
    if row.kind == "assign":
        return "assigned", "纳入授权"
    if row.kind == "register":
        return "registered", "新增登记"
    reverse = "（反向修订）" if row.kind == "reverse" else ""
    if _online(old) and not _online(row):
        return "retired", "下线" + reverse
    if not _online(old) and _online(row):
        return "restored", "恢复上线" + reverse
    if row.catalog_code != old.catalog_code:
        return "moved", "目录调类"
    return "changed", LABELS[row.kind]


def _blank():
    return dict(opening=0, closing=0, openingFields=0, closingFields=0, registered=0,
                retired=0, restored=0, inbound=0, outbound=0, assigned=0, changed=0, revisions=0, baseline=0)


def ledger(db, actor, member, start: date, end: date, catalog, kind, offset, limit):
    now = local_time(utc_now())
    if start > end or start > now.date():
        raise HTTPException(422, "请选择已发生的统计期间，开始日期不能晚于结束日或今天。")
    tenant = member.tenant_id
    maintain = scoped_permissions.departments_for(db, actor.id, "asset:maintain")
    totals, folders, changes = _blank(), {}, defaultdict(set)
    rows, missing, partial_open, partial_close, drift, earliest = [], 0, 0, 0, 0, None

    def folder(point):
        return folders.setdefault(point.catalog_code, dict(_blank(), code=point.catalog_code, name=point.catalog_name))

    def show(point, old, category, label):
        before = old if category in ("moved", "retired") else None
        included = not catalog or point.catalog_code == catalog or before and before.catalog_code == catalog
        if not included:
            return
        if kind == "events" and category in ("opening", "closing"):
            return
        if kind in ("inbound", "outbound"):
            if category != "moved" or catalog and (
                point.catalog_code if kind == "inbound" else old.catalog_code) != catalog:
                return
        elif kind != "events" and kind != category:
            return
        # Offline identities require maintenance authority. A reader receives
        # aggregate movement, not a backdoor to an offline dictionary or field list.
        disclosed = point.current_status == "ONLINE" or point.dept in maintain
        rows.append(dict(pointId=point.id if disclosed else None, action=label, category=category,
                         tableName=point.table_name if disclosed else None,
                         bizName=point.biz_name if disclosed else None,
                         catalog=point.catalog_name, previous=before.catalog_name if category == "moved" else None,
                         fieldCount=point.field_count if disclosed else None, at=local_time(point.stamp)))

    with db.execute(_statement(actor, tenant)) as stream:
        for key, related in groupby(stream, key=lambda x: x.asset_id):
            events = list(related)
            first, latest = events[0], events[-1]
            if not first.id:
                missing += 1
                continue
            if (latest.status != latest.current_status or latest.catalog_code != latest.current_catalog
                    or any(event.revision != n for n, event in enumerate(events, 1))):
                drift += 1
                continue
            since = local_time(first.stamp).date()
            earliest = since if earliest is None else min(earliest, since)
            # Outside the coverage interval, never treat a baseline as a creation.
            if first.kind == "baseline" and since >= start:
                partial_open += 1
                if since > end:
                    partial_close += 1
            if any(e.kind == "gap" and local_time(e.stamp).date() >= start for e in events):
                drift += 1
                continue
            old = opening = closing = None
            changed = False
            for row in events:
                day = local_time(row.stamp).date()
                if day > end:
                    break
                closing = row
                if day < start:
                    opening = row
                    old = row
                    continue
                category, label = _event(old, row)
                group = folder(row)
                if category == "moved":
                    folder(old)["outbound"] += 1
                    group["inbound"] += 1
                    totals["inbound"] += 1
                    totals["outbound"] += 1
                elif category == "changed":
                    changes[row.catalog_code].add(key)
                    changed = True
                    group["revisions"] += 1
                    totals["revisions"] += 1
                elif _online(row) or category == "retired":
                    group[category] += 1
                    totals[category] += 1
                show(row, old, category, label)
                old = row
            totals["changed"] += int(changed)
            for state, point in (("opening", opening), ("closing", closing)):
                if _online(point):
                    for counts in (totals, folder(point)):
                        counts[state] += 1
                        counts[state + "Fields"] += point.field_count
                    show(point, None, state, "期初在册" if state == "opening" else "期末在册")

    if catalog and catalog not in folders:
        raise HTTPException(404, "所选目录无可查快照，请重新选择。")
    for code, item in folders.items():
        item["changed"] = len(changes[code])
    for item in [totals, *folders.values()]:
        item["balance"] = (item["opening"] + item["baseline"] + item["registered"] + item["assigned"]
                           + item["restored"] + item["inbound"] - item["retired"] - item["outbound"]
                           - item["closing"])
    rows.sort(key=lambda row: (row["at"], row["pointId"] or ""), reverse=True)
    return dict(totals=totals, groups=sorted(folders.values(), key=lambda item: (-item["closing"], item["code"])),
                rows=rows[offset:offset + limit], total=len(rows), at=now, earliest=earliest, missing=missing,
                incompleteOpening=partial_open, incompleteClosing=partial_close, drift=drift)


def _value(value):
    if value is None or value == "":
        return "未登记"
    if isinstance(value, bool):
        return "是" if value else "否"
    if value in ("ONLINE", "OFFLINE"):
        return "在线" if value == "ONLINE" else "下线"
    return str(value)


def _diff(old, new, labels):
    return [dict(label=label, before=_value(old.get(key)), after=_value(new.get(key)))
            for key, label in labels.items() if old.get(key) != new.get(key)]


def inspect_point(db, actor, member, key, period):
    from backend.app.core.inventory_impact import analyze
    tenant = member.tenant_id
    scope = _current(actor, tenant).subquery()
    stmt = select(Point, scope.c.current_status).join(scope, _owner(scope)).where(Point.tenant_id == tenant)
    found = db.execute(stmt.where(Point.id == key)).one_or_none()
    if not found or (found[1] != "ONLINE" and not scoped_permissions.allowed_in(
            db, actor.id, tenant, "asset:maintain", found[0].department_id)):
        raise HTTPException(404, "无法查看该时点的资产。")
    point, status = found
    prev = db.scalar(stmt.where(Point.dataset_id == point.dataset_id, Point.revision == point.revision - 1))
    if point.revision > 1 and not prev:
        raise HTTPException(409, "变更前版本缺失，不能还原差异。")
    category, label = _event(prev, point)
    before = json.loads(prev.image) if prev else {"table": {}, "fields": {}}
    after = json.loads(point.image)
    fields, changed = [], set()
    for field_id in sorted(set(before["fields"]) | set(after["fields"]),
                           key=lambda k: (after["fields"].get(k) or before["fields"][k])["ordinal_no"]):
        a, b = before["fields"].get(field_id, {}), after["fields"].get(field_id, {})
        diff = _diff(a, b, FIELD)
        if diff:
            changed.add(field_id)
        state = "在册" if not prev else "新增" if not a else "移除" if not b else "修改" if diff else "未变"
        fields.append(dict(name=(b or a)["column_name"], cnName=(b or a)["cn_name"], state=state, changes=diff,
                           facts=[dict(label=v, value=_value((b or a).get(k))) for k, v in FIELD.items()
                                  if (b or a).get(k) is not None]))
    affected = analyze(db, actor, member, point.dataset_id, changed if prev else set(), period) if status == "ONLINE" else None
    return dict(stamp=local_time(point.stamp), period=period, tableName=point.table_name, bizName=point.biz_name,
                revision=point.revision, action=label, category=category,
                assetId=point.dataset_id if status == "ONLINE" else None,
                before=local_time(prev.stamp) if prev else None, tableChanges=_diff(before["table"], after["table"], TABLE),
                fields=fields, impact=affected)
