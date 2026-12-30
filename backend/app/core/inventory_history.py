"""Inventory records share the writer's transaction; no warehouse rows or secrets."""
from copy import deepcopy
from datetime import datetime
import json
from uuid import uuid4

from sqlalchemy import and_, exists, func, select
from sqlalchemy.orm import aliased, selectinload

from backend.app.core.clock import utc_now
from backend.app.db.inventory_models import InventoryPoint as Point
from backend.app.db.metadata_contract_models import MetadataContract
from backend.app.db.models import Catalog, ChangeLog, Dataset
from backend.app.db.organization_models import AssetScope as Scope

TABLE = {
    "table_name": "表名", "biz_name": "业务名称", "workspace_code": "工作空间", "layer_code": "数仓分层",
    "catalog": "业务目录", "status": "状态", "biz_definition": "定义", "stat_caliber": "统计口径",
    "grain": "数据粒度", "update_freq": "更新频率", "contract": "规则登记版本",
    "partitionState": "分区状态", "requiredPartition": "分区必填", "partitionDayOffset": "分区偏移天数",
}
FIELD = {
    "column_name": "字段名", "cn_name": "中文名", "data_type": "类型", "ordinal_no": "序号",
    "is_primary_key": "主键", "unit": "单位", "standard_no": "标准", "code_table_no": "码表",
    "biz_definition": "字段含义", "role": "业务角色", "businessDate": "统计日期", "format": "日期格式",
    "partition": "分区顺序", "businessKey": "业务键", "snapshotMeasure": "时点度量",
}


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _label(code, name):
    return "地区贷款" if code == "test" and name == "地区贷款兼容样例" else name


def _snapshot(row, catalog, declaration):
    data = {k: getattr(row, k) for k in TABLE if hasattr(row, k)}
    data["catalog"] = _label(row.catalog_code, catalog)
    spec = json.loads(declaration.payload) if declaration else {}
    if declaration:
        state = {"ordered": "已登记", "none": "无分区", "unknown": "待核实"}
        data.update(contract="v" + str(declaration.version), partitionState=state.get(spec.get("partitionState")),
                    requiredPartition=spec.get("requiredPartition"), partitionDayOffset=spec.get("partitionDayOffset", 0))
    partitions = spec.get("partitionKeys", [])
    names, formats = spec.get("fieldKinds", {}), spec.get("dateFormats", {})
    roles = {"dimension": "维度字段", "measure": "指标字段", "time": "时间字段", "attribute": "属性字段",
             "identifier": "标识字段", "technical": "技术字段", "code": "码值字段", "business": "业务字段"}
    fields = {}
    for col in row.columns:
        key = col.asset_id
        entry = fields[key] = {k: getattr(col, k) for k in FIELD if hasattr(col, k)}
        if spec:
            business = spec.get("businessDate") == key
            measure = key in spec.get("snapshotMeasures", [])
            kind = names.get(key) or ("time" if business else "measure" if measure else None)
            fmt = formats.get(key)
            if not fmt and (business or key in partitions) and col.data_type.strip().upper() == "DATE":
                fmt = "DATE"
            entry.update(role=roles.get(kind), businessDate=business, format="手动输入" if fmt == "manual" else fmt,
                         businessKey=key in spec.get("keys", []), snapshotMeasure=measure,
                         partition=partitions.index(key) + 1 if key in partitions else None)
    return {"table": data, "fields": fields}


def origin_catalog(tenant_id, department_id):
    """A move out of the intake folder must not sever or broaden the approved import scope."""
    code = "dict_" + department_id
    belongs = (Point.tenant_id == tenant_id, Point.department_id == department_id,
               Point.dataset_id == Dataset.asset_id)
    newest = aliased(Point)
    last_move = select(func.max(newest.revision)).where(
        newest.tenant_id == tenant_id, newest.department_id == department_id, newest.kind == "move",
        newest.dataset_id == Dataset.asset_id).correlate(Dataset).scalar_subquery()
    imported = exists(select(Point.id).where(*belongs, Point.revision == 1, Point.catalog_code == code))
    moved = exists(select(Point.id).where(*belongs, Point.revision == last_move, Point.kind == "move",
                                         Point.catalog_code == Dataset.catalog_code))
    return (Dataset.catalog_code == code) | (imported & moved)


def _entry(dataset_id, tenant, department, revision, at, kind, code, image):
    data = image["table"]
    return Point(id=str(uuid4()), tenant_id=tenant, department_id=department, dataset_id=dataset_id,
                 revision=revision, stamp=at, kind=kind, catalog_code=code, catalog_name=data["catalog"],
                 status=data["status"], table_name=data["table_name"], biz_name=data["biz_name"],
                 field_count=len(image["fields"]), image=_dump(image))


def _source():
    return (select(Dataset, Scope.department_id, Catalog.catalog_name)
            .join(Scope, and_(Scope.dataset_id == Dataset.asset_id, Scope.tenant_id == Dataset.owner_tenant_id))
            .join(Catalog, Catalog.catalog_code == Dataset.catalog_code)
            .options(selectinload(Dataset.columns)).execution_options(populate_existing=True))


def _batch(db, ids):
    # Recheck the department for every contract and previous snapshot, including reassigned tables.
    c = MetadataContract
    rows = db.execute(_source().where(Dataset.asset_id.in_(ids))).all()
    specs = {(r.dataset_id, r.tenant_id, r.department_id): r for r in db.scalars(
        select(c).where(c.kind == "dataset", c.status == "approved", c.dataset_id.in_(ids))
        .order_by(c.version))}
    latest = (select(Point.tenant_id, Point.department_id, Point.dataset_id,
                     func.max(Point.revision).label("n")).where(Point.dataset_id.in_(ids))
              .group_by(Point.tenant_id, Point.department_id, Point.dataset_id).subquery().c)
    last = {(p.dataset_id, p.tenant_id, p.department_id): p for p in db.scalars(
        select(Point).where(Point.tenant_id == latest.tenant_id, Point.department_id == latest.department_id,
                            Point.dataset_id == latest.dataset_id, Point.revision == latest.n))}
    for row, department, name in rows:
        key = row.asset_id, row.owner_tenant_id, department
        yield key, row.catalog_code, _snapshot(row, name, specs.get(key)), last.get(key)


def record(db, ids, kind, *, at=None):
    """Flush first and insert immutable snapshots, even on approval followed by reversal."""
    db.flush()
    at = at or utc_now()
    ids = list(set(ids))
    count = 0
    for i in range(0, len(ids), 100):
        for key, code, image, last in _batch(db, ids[i:i + 100]):
            if last and last.image == _dump(image) and last.catalog_code == code:
                continue
            # A reconciliation is evidence of the *observed* state, not a historical edit date.
            action = "gap" if last and kind == "baseline" else kind
            if not last and kind not in ("register", "assign"):
                action = "baseline"
            db.add(_entry(*key, 1 if not last else last.revision + 1, max(at, last.stamp) if last else at,
                          action, code, image))
            count += 1
        db.flush()
    return count


def baseline(db):
    """Existing assets get a starting point only. No fictional date from updated_at."""
    ids = db.scalars(select(Scope.dataset_id).join(Dataset, Dataset.asset_id == Scope.dataset_id)
                     .where(Scope.tenant_id == Dataset.owner_tenant_id,
                            ~exists(select(Point.id).where(Point.dataset_id == Scope.dataset_id,
                                                           Point.tenant_id == Scope.tenant_id,
                                                           Point.department_id == Scope.department_id)))).all()
    return record(db, ids, "baseline")


def seed_demo(db):
    """Only the fresh, synthetic desktop seed can add the dated training history."""
    from backend.app.core import access_policy
    if (access_policy.ENV not in {"test", "development"} or db.get_bind().dialect.name != "sqlite"
            or db.scalar(select(Point.id).limit(1))):
        raise RuntimeError("An empty, isolated synthetic inventory is required")
    db.flush()
    events = {}
    for event in db.scalars(select(ChangeLog).order_by(ChangeLog.change_date, ChangeLog.id)):
        if event.changed_by == "合成目录维护岗":
            events.setdefault(event.dataset_id, []).append(event)
    for key, code, final, _ in _batch(db, list(events)):
        did = key[0]
        if not (final["table"]["biz_definition"] or "").startswith("【合成元数据】"):
            raise RuntimeError("Synthetic dataset required")
        image = deepcopy(final)
        points = []
        logs = events[did]
        if any(e.change_type == "CALIBER" for e in logs):
            image["table"]["stat_caliber"] = "合成旧版 · 按期末归属统计，待核准新分类。"
        if any(e.change_type == "DESCRIPTION" for e in logs):
            image["table"]["biz_definition"] = "【合成元数据】变更前的演练名称与说明。"
        if did == "demo-green":
            balance = next(k for k, f in image["fields"].items() if f["column_name"] == "green_balance")
            image["fields"][balance]["unit"] = "万元"
            image["table"]["catalog"] = "地区贷款"
        old_code = "test" if did == "demo-green" else code
        points.append((logs[0].change_date, "register", old_code, deepcopy(image)))
        if did == "demo-green":
            image["table"]["catalog"] = final["table"]["catalog"]
            points.append((datetime(2026, 12, 17, 3), "move", code, deepcopy(image)))
        if did == "visible-001":
            image["table"]["status"] = "OFFLINE"
            points.append((datetime(2026, 12, 17, 5), "change", code, deepcopy(image)))
            image["table"]["status"] = "ONLINE"
            points.append((datetime(2026, 12, 18, 1), "reverse", code, deepcopy(image)))
        for event in logs[1:]:
            if event.change_type == "CALIBER":
                image["table"]["stat_caliber"] = final["table"]["stat_caliber"]
                if did == "demo-green":
                    image["fields"][balance]["unit"] = final["fields"][balance]["unit"]
            if event.change_type == "DESCRIPTION":
                image["table"]["biz_definition"] = final["table"]["biz_definition"]
            points.append((event.change_date, "change", code, deepcopy(image)))
        for i, (stamp, action, folder, content) in enumerate(points, 1):
            db.add(_entry(*key, i, stamp, action, folder, content))
    db.flush()
