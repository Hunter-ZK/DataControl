"""Business roles are independent of keys, partition order and storage type.

This module works only with the already-authorized table's metadata. It never
uses values, foreign dictionaries, or a column name to invent a date filter.
"""
import json
import re

from fastapi import HTTPException
from sqlalchemy import select

from backend.app.db.metadata_contract_models import MetadataContract
from backend.app.db.organization_models import AssetScope


def validate_formats(body, fields):
    for key, fmt in body.get("dateFormats", {}).items():
        dtype = fields[key].data_type.strip().upper()
        if fmt == "manual" or (fmt == "DATE" and dtype == "DATE"):
            continue
        if fmt != "DATE":
            if dtype in {"INT", "INTEGER", "BIGINT", "INT4", "INT8"} and "-" not in fmt:
                continue
            match = re.fullmatch(r"(?:STRING|TEXT|CHAR|VARCHAR|VARCHAR2|CHARACTER VARYING)(?:\((\d+)\))?", dtype)
            if match and (match[1] is None or int(match[1]) >= len(fmt)):
                continue
        raise HTTPException(422, "统计日期或分区格式与字段类型、长度不匹配。")


def _fixture_type(c):
    # Exact, explicitly scoped demo dictionary. Numeric codes are not measures.
    if c.column_name == "loan_term_band":
        return "code"
    if c.column_name in {"org_id", "currency", "green_class", "loan_type", "client_region",
                         "org_region", "old_region", "region", "taxonomy_version", "deposit_type", "size_class",
                         "risk_level", "country", "direction", "bill_type", "bond_type", "horizon_days"}:
        return "dimension"
    if c.column_name in {"pt_month", "revision", "close_time", "valid_flag", "check_state"}:
        return "technical"
    if c.column_name in {"batch_no", "line_no", "item_code", "form_code", "check_code"}:
        return "business"
    if c.data_type in ("DATE", "TIMESTAMP"):
        return "business"
    if c.unit or c.data_type.startswith("DECIMAL"):
        return "measure"
    return "code" if c.code_table_no else "business"


def _profile(db, row, cols, scope):
    # Reuse the exact approved fingerprint without loading any other table's metadata.
    from backend.app.core.metadata_contracts import dataset_digest
    stmt = select(MetadataContract).where(
        MetadataContract.dataset_id == row.asset_id, MetadataContract.kind == "dataset",
        MetadataContract.tenant_id == scope.tenant_id, MetadataContract.department_id == scope.department_id,
        MetadataContract.status.in_(["approved", "revoked", "superseded"])
    ).order_by(MetadataContract.version.desc())
    active = db.scalar(stmt.limit(1))
    if not active:
        return None
    if active.status != "approved":
        return {"state": "withdrawn"}
    try:
        body = json.loads(active.payload)
        table = (row.asset_id, row.table_name, row.biz_name, scope.department_id, row.workspace_code,
                 row.catalog_code, row.layer_code, row.grain, row.stat_caliber, row.biz_definition)
        if dataset_digest(body, table, {f.asset_id: f for f in cols}) != active.fingerprint:
            return {"state": "stale"}
        return {**body, "state": "approved", "version": active.version}
    except (HTTPException, KeyError, TypeError, ValueError):
        return {"state": "stale"}


def _dimension_bindings(db, scope, key):
    # Only approved, current and revalidated joins within this same department.
    from backend.app.core.metadata_contracts import Catalog, enabled
    from backend.app.core.scoped_events import local_time
    from datetime import datetime, timezone
    if not enabled() or not db.scalar(select(MetadataContract.id).where(
        MetadataContract.dataset_id == key, MetadataContract.kind == "join",
        MetadataContract.tenant_id == scope.tenant_id, MetadataContract.department_id == scope.department_id,
        MetadataContract.status == "approved").limit(1)):
        return {}
    day = local_time(datetime.now(timezone.utc)).date()
    catalog = Catalog(db, scope.tenant_id, [scope.department_id], period=day, focus=key)
    result = {}
    for link in catalog.joins(key):
        target = link["targetId"]
        if catalog.assets[target].layer_code != "DIM":
            continue
        for pair in link["pairs"]:
            result.setdefault(pair["left"], []).append(dict(
                datasetId=target, table=catalog.assets[target].table_name, label=catalog.assets[target].biz_name,
                column=catalog.fields[target][pair["right"]].column_name))
    return result


def _sample_info(row, names, c):
    name = c.column_name
    if name == "as_of":
        return dict(collection="取统计日适用的口径版本生效日。", validation="不得晚于统计日期。",
                    notes="历史报表按当期生效版本复核。该日期不作为数据分区或报表统计日。")
    if name == "pt_month":
        return dict(collection="按统计日提取年月。", validation="六位年月，必须与统计日同月。",
                    partitionValues=[f"2026{month:02}" for month in range(1, 13)])
    if name == "stat_date":
        return dict(collection="取报文所属统计日。", validation="不得为空，必须是有效日期。")
    if name == "org_id":
        return dict(collection="取报文中的报送机构代码，保留前导零。", validation="必填，按统计日核验机构有效性。")
    if name == "loan_term_band":
        return dict(collection="按原始合同期限分档。", validation="必须命中期限档次码表。", notes="可按档次分组，不使用剩余期限。")
    if row.asset_id == "demo-loan-clean":
        if name == "loan_rate":
            return dict(collection="取统计日有效合同利率。", validation="核对百分数单位及有效余额。", aggregation="weighted",
                        weight=names["balance_cny"], additive="不可加", formula="Σ(年利率 × 折人民币余额) ÷ Σ折人民币余额",
                        pseudocode="仅保留利率非空、余额为正的记录，按余额加权；无有效权重时返回空。")
        if name == "customer_id":
            return dict(aggregation="distinct", collection="取统一客户编号。", validation="缺失编号不参与去重计数。",
                        notes="按组内不同客户编号统计客户数，各组人数不能直接相加。")
    if (name in {"balance", "balance_cny"} or name.endswith("_balance")) and row.layer_code in {"DWS", "DWD"}:
        if not c.data_type.startswith("DECIMAL"):
            return {}
        return dict(collection="取统计日有效记录的期末余额。", validation="核对计量单位、统计日和币种，排除重复记录。",
                    aggregation="sum", groupBy=names["currency"] if name == "balance" else None,
                    additive="半可加", formula=f"同一统计日、同币种内汇总{c.cn_name}",
                    pseudocode=f"限定统计日，按所选维度对 {name} 求和，禁止跨期累加。")
    return {}


def field_usage(db, row, cols, demo):
    scope = db.get(AssetScope, row.asset_id)
    if not scope or row.owner_tenant_id != scope.tenant_id:
        return {"state": "missing"}, {}
    spec = _profile(db, row, cols, scope)
    by_name = {c.column_name: c.asset_id for c in cols}
    if not spec and demo:
        stat = by_name.get("stat_date")
        part = by_name.get("pt_month")
        spec = dict(state="demo", businessDate=stat, partitionKeys=[part] if part else [],
                    partitionState="ordered" if part else "none", requiredPartition=bool(part),
                    dateFormats={**({stat: "DATE"} if stat else {}), **({part: "YYYYMM"} if part else {})})
    spec = spec or {"state": "missing"}
    dimensions = _dimension_bindings(db, scope, row.asset_id) if spec["state"] == "approved" else {}
    dates = spec.get("dateFormats", {})
    partition = spec.get("partitionKeys", [])
    result = {}
    for c in cols:
        key = c.asset_id
        business = spec.get("businessDate") == key
        position = partition.index(key) + 1 if key in partition else None
        role = spec.get("fieldKinds", {}).get(key)
        if business or position or role == "time":
            role = "technical"
        if not role and key in spec.get("snapshotMeasures", []):
            role = "measure"
        if not role and demo and spec["state"] in {"approved", "demo"}:
            role = _fixture_type(c)
        fmt = dates.get(key)
        if (business or position) and not fmt and c.data_type.strip().upper() == "DATE":
            fmt = "DATE"
        info = spec.get("fieldInfo", {}).get(key, {})
        if demo and spec["state"] in {"demo", "approved"} and not info:
            info = _sample_info(row, by_name, c)
        result[key] = dict(fieldInfo=info, dimensions=dimensions.get(key, []), fieldKind=role or "unknown",
                           businessRole=spec.get("roles", {}).get(key),
                           businessKey=key in spec.get("keys", []), isBusinessDate=business,
                           partitionOrder=position, dateFormat=fmt, snapshotMeasure=key in spec.get("snapshotMeasures", []))
    policy = {k: spec.get(k) for k in ("state", "version", "validFrom", "validTo", "partitionState",
                                        "requiredPartition", "partitionDayOffset", "snapshotCycle")}
    policy["inventory"] = spec.get("inventory")
    if demo and spec["state"] in {"demo", "approved"} and not policy["inventory"]:
        policy["inventory"] = dict(office="金融统计指导处（演示）", objectType="TABLE", shared=False,
                                   updateMode="快照" if row.layer_code == "DWS" else None,
                                   batch="演示盘点 2026", asOf="2026-12-31", status="待确认")
    return policy, result
