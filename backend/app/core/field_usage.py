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
    if c.column_name in {"org_id", "currency", "green_class", "loan_term_band", "loan_type", "client_region",
                         "org_region", "old_region", "region", "taxonomy_version", "deposit_type", "size_class",
                         "risk_level", "country", "direction", "bill_type", "bond_type", "horizon_days"}:
        return "dimension"
    if c.column_name in {"pt_month", "revision", "close_time", "valid_flag", "check_state"}:
        return "technical"
    if c.column_name in {"batch_no", "line_no", "item_code", "form_code", "check_code"}:
        return "identifier"
    if c.data_type in ("DATE", "TIMESTAMP"):
        return "time"
    if c.unit or c.data_type.startswith("DECIMAL"):
        return "measure"
    return "dimension" if c.is_primary_key or c.code_table_no else "attribute"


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


def field_usage(db, row, cols, demo):
    scope = db.get(AssetScope, row.asset_id)
    if not scope or row.owner_tenant_id != scope.tenant_id:
        return {"state": "missing"}, {}
    spec = _profile(db, row, cols, scope)
    if not spec and demo:
        by_name = {c.column_name: c.asset_id for c in cols}
        stat = by_name.get("stat_date")
        part = by_name.get("pt_month")
        spec = dict(state="demo", businessDate=stat, partitionKeys=[part] if part else [],
                    partitionState="ordered" if part else "none", requiredPartition=bool(part),
                    dateFormats={**({stat: "DATE"} if stat else {}), **({part: "YYYYMM"} if part else {})})
    spec = spec or {"state": "missing"}
    dates = spec.get("dateFormats", {})
    partition = spec.get("partitionKeys", [])
    result = {}
    for c in cols:
        key = c.asset_id
        business = spec.get("businessDate") == key
        position = partition.index(key) + 1 if key in partition else None
        role = spec.get("fieldKinds", {}).get(key)
        if not role and business:
            role = "time"
        if not role and key in spec.get("snapshotMeasures", []):
            role = "measure"
        if not role and demo and spec["state"] in {"approved", "demo"}:
            role = _fixture_type(c)
        fmt = dates.get(key)
        if (business or position) and not fmt and c.data_type.strip().upper() == "DATE":
            fmt = "DATE"
        result[key] = dict(fieldKind=role or "unknown", businessRole=spec.get("roles", {}).get(key),
                           businessKey=key in spec.get("keys", []), isBusinessDate=business,
                           partitionOrder=position, dateFormat=fmt, snapshotMeasure=key in spec.get("snapshotMeasures", []))
    policy = {k: spec.get(k) for k in ("state", "version", "validFrom", "validTo", "partitionState",
                                        "requiredPartition", "partitionDayOffset", "snapshotCycle")}
    return policy, result
