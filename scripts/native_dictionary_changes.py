"""Scoped metadata changes after initial import. Only the DataControl application DB.

An approval binds the file bytes, before images, computed identifiers, intended
changes and observed dependencies. Application recomputes the complete plan
inside the tenant writer lock. Reversal is a separately approved new event.
"""
from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import AfterValidator, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import selectinload

from backend.app.core import access_policy, scoped_permissions as policy
from backend.app.core.inventory_history import origin_catalog, record
from backend.app.db.application_models import AuditLog, KnowledgeEpoch
from backend.app.db.lineage_models import ColumnLineage
from backend.app.db.models import Catalog, ChangeLog, Column, CommonSqlDataset, Dataset, Metric, TableLineage, User
from backend.app.db.organization_models import AssetScope, OrganizationAudit, ScopedKnowledgeRule, Tenant
from backend.app.db.metric_models import ResultBinding
from backend.app.db.report_models import ReportItem, ReportVersion
from backend.app.db.work_models import WorkItem
from scripts import native_dictionary as first

Refused = first.Refused
APPROVE = "DICT_PLAN_APPROVE"
APPLY = "DICT_PLAN_APPLY"
LOG_TYPES = ("DICT_CHANGE", "DICT_REVERSE")
AssetId = Annotated[str, Field(pattern="^[0-9a-f]{32}$")]


FIELD_DETAILS = {"bizDefinition": "biz_definition", "unit": "unit",
                 "standardNo": "standard_no", "codeTableNo": "code_table_no",
                 "isPrimaryKey": "is_primary_key"}


def _metadata(value: str) -> str:
    lower = value.lower()
    if (value != value.strip() or first.RESTRICTED.search(value) or re.search(r"[0-9]{5}", value)
            or set(re.findall(r"[a-z]+", lower)) & first.FORBIDDEN
            or re.search(r"password|passwd|apikey|secret|credential|token|(?:^|_)sk_", lower)):
        raise ValueError("Restricted metadata")
    return value


def _definition(value: str) -> str:
    if not re.search(r"[一-鿿]", value) or not re.fullmatch(r"[一-鿿A-Za-z0-9 ，。；、（）《》％%‰·,.()/-]+", value):
        raise ValueError("Invalid business definition")
    return _metadata(value)


Definition = Annotated[str, Field(min_length=2, max_length=500), AfterValidator(_definition)]
Unit = Annotated[str, Field(max_length=32, pattern=r"^[一-鿿A-Za-z％%‰]+(/[一-鿿A-Za-z％%‰]+)?$"),
                 AfterValidator(_metadata)]
ReferenceNo = Annotated[str, Field(max_length=64, pattern=r"^[A-Za-z][A-Za-z0-9]*([._-][A-Za-z0-9]+)*$"),
                        AfterValidator(_metadata)]


class ChangeField(first.FieldSpec):
    fieldId: AssetId | None = None
    bizDefinition: Definition | None = None
    unit: Unit | None = None
    standardNo: ReferenceNo | None = None
    codeTableNo: ReferenceNo | None = None


class ChangeTable(first.TableSpec):
    datasetId: AssetId | None = None
    status: Literal["ONLINE", "OFFLINE"] = "ONLINE"
    replaces: AssetId | None = None
    definitionReview: bool = False
    columns: list[ChangeField] = Field(min_length=1, max_length=500)


class Change(first.Strict):
    schemaVersion: int = Field(ge=2, le=2)
    changeId: first.Identity
    tenantId: first.Identity
    departmentId: first.Identity
    actorId: int = Field(ge=1, le=2_147_483_647)
    approverId: int = Field(ge=1, le=2_147_483_647)
    tables: list[ChangeTable] = Field(max_length=100)


def _json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _hash(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _load(path):
    raw = first._file_bytes(Path(path))
    try:
        spec = Change.model_validate(json.loads(raw.decode(), object_pairs_hook=first._unique))
    except (ValueError, RecursionError):
        raise Refused("invalid_change") from None
    if sum(len(t.columns) for t in spec.tables) > first.MAX_COLUMNS:
        raise Refused("too_many_columns")
    if spec.actorId == spec.approverId:
        raise Refused("independent_approval_required")
    return spec, hashlib.sha256(raw).hexdigest()


def _key(spec, reverse):
    return _hash([spec.tenantId, spec.departmentId, spec.changeId, reverse])


def _auth(db, spec, login_id, observed, write):
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        conn = db.connection()
        if not conn.connection.driver_connection.in_transaction:
            conn.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
    elif dialect != "postgresql":
        raise Refused("unsupported_database")
    db.scalar(select(Tenant.id).where(Tenant.id == spec.tenantId).with_for_update(read=not write))
    actor = db.get(User, login_id, with_for_update=True if write else None)
    if not actor or not observed or actor.password_hash != observed:
        raise Refused("operator_not_authorized")
    first._authorize(db, spec, False, None)
    for uid in [spec.actorId, spec.approverId]:
        member = policy.active_membership(db, uid)
        if (not member or member.must_change_password or member.tenant_id != spec.tenantId or
                not policy.allowed_in(db, uid, spec.tenantId, "asset:read", spec.departmentId)):
            raise Refused("operator_not_authorized")
    if not policy.allowed_in(db, spec.approverId, spec.tenantId, "org:manage"):
        raise Refused("approver_not_authorized")
    catalog = db.get(Catalog, "dict_" + spec.departmentId)
    if not catalog or catalog.catalog_name != first.CATALOG or catalog.parent_code is not None:
        raise Refused("initial_import_required")


def _scoped(spec):
    return (select(Dataset).join(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
            .where(Dataset.owner_tenant_id == spec.tenantId, AssetScope.tenant_id == spec.tenantId,
                   AssetScope.department_id == spec.departmentId, origin_catalog(spec.tenantId, spec.departmentId))
            .options(selectinload(Dataset.columns)).execution_options(populate_existing=True))


def _column_image(col):
    # Keep legacy receipts byte-compatible when optional values are absent.
    values = {key: getattr(col, name) for key, name in FIELD_DETAILS.items()}
    try:
        field = ChangeField(fieldId=col.asset_id, columnName=col.column_name, cnName=col.cn_name,
                            dataType=col.data_type, **values)
    except ValueError:
        raise Refused("invalid_stored_metadata") from None
    return field.model_dump(exclude_none=True)


def _image(row):
    schema, table = row.table_name.split(".", 1)
    return {"workspaceCode": row.workspace_code, "schemaName": schema, "tableName": table,
            "datasetId": row.asset_id, "bizName": row.biz_name, "layerCode": row.layer_code,
            "status": row.status, "columns": [
                _column_image(col) for col in sorted(row.columns, key=lambda c: (c.ordinal_no, c.asset_id))]}


def _impact(db, spec, did):
    # Only public identifiers, no private questions, draft text or downstream identities.
    reports = [{"reportCode": i.report_code, "itemCode": i.item_code, "version": v.version,
                "versionId": v.id, "status": v.status, "fieldId": v.column_id, "revision": v.revision,
                "clauseSha256": _hash([v.source_title, v.source_clause])}
               for i, v in db.execute(select(ReportItem, ReportVersion).join(ReportVersion)
                   .where(ReportItem.tenant_id == spec.tenantId, ReportItem.department_id == spec.departmentId,
                          ReportVersion.dataset_id == did).order_by(ReportVersion.id))]
    rules = [{"code": r.code, "version": r.version, "revision": r.revision, "status": r.status}
             for r in db.scalars(select(ScopedKnowledgeRule).where(
                 ScopedKnowledgeRule.dataset_id == did, ScopedKnowledgeRule.tenant_id == spec.tenantId,
                 ScopedKnowledgeRule.department_id == spec.departmentId).order_by(ScopedKnowledgeRule.id))]
    work = [{"reference": _hash(w.id), "status": w.status, "version": w.version}
            for w in db.scalars(select(WorkItem).where(
                WorkItem.tenant_id == spec.tenantId, WorkItem.department_id == spec.departmentId,
                WorkItem.dataset_id == did, WorkItem.status.in_(("queued", "running", "awaiting_input",
                                                               "awaiting_review", "completed"))).order_by(WorkItem.id))]
    linked = db.scalar(select(or_(
        select(TableLineage.id).where(or_(TableLineage.src_asset_id == did, TableLineage.dst_asset_id == did)).exists(),
        select(ColumnLineage.id).where(or_(ColumnLineage.src_dataset_id == did,
                                           ColumnLineage.dst_dataset_id == did)).exists(),
        select(ResultBinding.version_id).where(ResultBinding.dataset_id == did).exists(),
        select(Metric.asset_id).where(Metric.source_dataset_id == did).exists(),
        select(CommonSqlDataset.dataset_id).where(CommonSqlDataset.dataset_id == did).exists())))
    return {"reports": reports, "rules": rules, "work": work, "otherDependencies": linked}


def _plan(db, spec, digest, reverse, restore):
    ids = [t.datasetId for t in spec.tables if t.datasetId]
    current = {row.asset_id: _image(row) for row in db.scalars(_scoped(spec).where(Dataset.asset_id.in_(ids)))}
    if set(ids) != current.keys():
        raise Refused("unknown_or_out_of_scope")
    counts = Counter()
    items = []
    replacing = Counter(t.replaces for t in spec.tables if t.replaces)
    retiring = {t.datasetId for t in spec.tables if t.status == "OFFLINE"}
    for n, table in enumerate(spec.tables):
        item = table.model_dump(exclude={"definitionReview", "replaces"})
        problems = []
        old = current.get(table.datasetId)
        if reverse:
            item = restore[table.datasetId]
        elif table.definitionReview:
            problems.append("definition_requires_publication")
        if not old:
            item["datasetId"] = uuid5(NAMESPACE_URL, f"dict:{digest}:{n}").hex
            if table.status != "ONLINE" or any(c.fieldId for c in table.columns):
                problems.append("new_asset_requires_new_ids")
        elif old["workspaceCode"] != item["workspaceCode"]:
            problems.append("workspace_change_requires_new_identity")
        if table.replaces and (old or table.replaces not in retiring or replacing[table.replaces] > 1):
            problems.append("invalid_replacement")
        cols = item["columns"]
        prior = {c["fieldId"]: c for c in old["columns"]} if old else {}
        for pos, field in enumerate(cols):
            if not reverse:
                # Bind by stable ID, never by display order or the (mutable) name.
                previous = prior.get(field["fieldId"], {})
                for key in FIELD_DETAILS:
                    if key not in table.columns[pos].model_fields_set:
                        field[key] = previous.get(key)
                    if field[key] is None:
                        del field[key]
            if not field["fieldId"]:
                field["fieldId"] = uuid5(NAMESPACE_URL, f"dict:{digest}:{n}:{pos}").hex
        if len({c["columnName"] for c in cols}) != len(cols) or len({c["fieldId"] for c in cols}) != len(cols):
            problems.append("duplicate_field")
        if old and not reverse:
            if {c.fieldId for c in table.columns if c.fieldId} != prior.keys():
                problems.append("field_identity_mismatch")
            if old["status"] != "ONLINE" and old != item:
                problems.append("offline_asset")
            if item["status"] == "OFFLINE" and {**old, "status": "OFFLINE"} != item:
                problems.append("retire_separately")
        did = item["datasetId"]
        names = {c["columnName"]: c["fieldId"] for c in old["columns"]} if old else {}
        if any(c["columnName"] in names and names[c["columnName"]] != c["fieldId"] for c in cols):
            problems.append("field_name_reassigned")
        physical = item["schemaName"] + "." + item["tableName"]
        if db.scalar(select(Dataset.asset_id).where(
                Dataset.owner_tenant_id == spec.tenantId, Dataset.asset_id != did,
                func.lower(Dataset.workspace_code) == item["workspaceCode"],
                func.lower(Dataset.table_name) == physical).limit(1)):
            problems.append("name_occupied")
        if ids.count(did) > 1 or sum(t.key == table.key for t in spec.tables) > 1:
            problems.append("duplicate_table")
        action = "unchanged" if old == item else ("create" if not old else
                 "retire" if item["status"] == "OFFLINE" else "change")
        impact = _impact(db, spec, did) if old else {}
        if action != "unchanged" and any(impact.values()):
            problems.append("dependencies_require_review")
        if problems:
            action = "conflict"
        counts[action] += 1
        items.append({"action": action, "datasetId": did, "before": old, "after": item,
                      "replaces": table.replaces, "impact": impact, "blockers": problems})
    return {"changeId": spec.changeId, "tenantId": spec.tenantId, "departmentId": spec.departmentId,
            "actorId": spec.actorId, "approverId": spec.approverId,
            "fileSha256": digest, "reverse": reverse, "items": items,
            "counts": {action: counts[action] for action in ("create", "change", "retire", "unchanged", "conflict")}}


def _record(db, spec, action, key, uid):
    org = db.scalars(select(OrganizationAudit).where(
        OrganizationAudit.tenant_id == spec.tenantId, OrganizationAudit.action == action,
        OrganizationAudit.object_id == key)).all()
    general = db.scalars(select(AuditLog).where(AuditLog.action == action,
        AuditLog.target_type == "ORGANIZATION", AuditLog.target_id == key)).all()
    if not org and not general:
        return None
    if (len(org) != 1 or len(general) != 1 or org[0].actor_id != uid or general[0].user_id != uid
            or org[0].created_at != general[0].created_at):
        raise Refused("audit_conflict")
    return general[0]


def _write(db, spec, entry, reverse):
    old, after, did = entry["before"], entry["after"], entry["datasetId"]
    if old:
        row = db.get(Dataset, did)
    else:
        row = Dataset(asset_id=did, owner_tenant_id=spec.tenantId, catalog_code="dict_" + spec.departmentId)
        db.add(row)
    row.table_name = after["schemaName"] + "." + after["tableName"]
    row.biz_name, row.workspace_code = after["bizName"], after["workspaceCode"]
    row.layer_code, row.status = after["layerCode"], after["status"]
    row.updated_at = datetime.now(UTC).replace(tzinfo=None)
    existing = {col.asset_id: col for col in row.columns}
    for n, field in enumerate(after["columns"], 1):
        col = existing.pop(field["fieldId"], None)
        if col is None:
            col = Column(asset_id=field["fieldId"])
            row.columns.append(col)
        col.column_name, col.cn_name = field["columnName"], field["cnName"]
        col.ordinal_no, col.data_type = n, field["dataType"]
        for key, name in FIELD_DETAILS.items():
            setattr(col, name, field.get(key))
    if existing and not reverse:
        raise Refused("field_removal_not_permitted")
    # Only remove additions of this exact batch during a separately approved
    # reversal. The original post-image remains in the immutable change record.
    for added in existing.values():
        row.columns.remove(added)
    db.flush()
    if not old:
        db.add(AssetScope(dataset_id=did, department_id=spec.departmentId, tenant_id=spec.tenantId))
    label = {"create": "新增", "retire": "停用", "change": "修订"}[entry["action"]]
    summary = ("反向修订 · " if reverse else "") + label + " " + row.table_name
    if old:
        previous = {field["fieldId"]: field["columnName"] for field in old["columns"]}
        renamed = [previous[f["fieldId"]] + " → " + f["columnName"] for f in after["columns"]
                   if f["fieldId"] in previous and previous[f["fieldId"]] != f["columnName"]]
        if renamed:
            summary += " · " + "、".join(renamed[:3]) + (" 等" if len(renamed) > 3 else "")
    data = {"changeId": spec.changeId, "before": old, "after": after,
            "summary": summary, "replaces": entry["replaces"]}
    log = ChangeLog(dataset_id=did, change_type=LOG_TYPES[reverse], content=_json(data),
                    changed_by=str(spec.actorId), change_date=row.updated_at)
    db.add(log)
    db.flush()
    return {"id": log.id, "hash": _hash(data)}


def _counts(db, spec):
    scope = _scoped(spec).with_only_columns(Dataset.asset_id)
    return {"datasets": db.scalar(select(func.count()).select_from(scope.subquery())),
            "online": db.scalar(select(func.count()).select_from(
                scope.where(Dataset.status == "ONLINE").subquery())),
            "fields": db.scalar(select(func.count(Column.asset_id)).where(Column.dataset_id.in_(scope)))}


def _verify(db, spec, receipt, reverse):
    rows = {r.asset_id: _image(r) for r in db.scalars(_scoped(spec).where(
        Dataset.asset_id.in_(receipt["afterHashes"])))}
    if {key: _hash(row) for key, row in rows.items()} != receipt["afterHashes"]:
        raise Refused("reconciliation_failed")
    restore = {}
    for did, evidence in receipt["records"].items():
        log = db.get(ChangeLog, evidence["id"])
        if (not log or log.dataset_id != did or log.change_type != LOG_TYPES[reverse]
                or log.changed_by != str(spec.actorId) or _hash(json.loads(log.content)) != evidence["hash"]):
            raise Refused("change_history_mismatch")
        data = json.loads(log.content)
        if data["changeId"] != spec.changeId or data["after"] != rows[did]:
            raise Refused("change_history_mismatch")
        restore[did] = data["before"] or {**rows[did], "status": "OFFLINE"}
    return restore


def _history(db, spec, digest, reverse):
    key = _key(spec, reverse)
    approval = _record(db, spec, APPROVE, key, spec.approverId)
    applied = _record(db, spec, APPLY, key, spec.actorId)
    auth = json.loads(approval.detail) if approval else None
    if auth and auth["fileSha256"] != digest:
        raise Refused("change_id_already_used")
    receipt = json.loads(applied.detail) if applied else None
    if receipt and (not auth or auth["planSha256"] != receipt["planSha256"] or receipt["fileSha256"] != digest):
        raise Refused("audit_conflict")
    return approval, auth, receipt


def _reverse(db, spec, digest):
    _, _, original = _history(db, spec, digest, False)
    if original is None:
        raise Refused("original_application_required")
    restore = _verify(db, spec, original, False)
    if not restore:
        raise Refused("nothing_to_reverse")
    tables = []
    for did, evidence in original["records"].items():
        if db.scalar(select(func.max(ChangeLog.id)).where(ChangeLog.dataset_id == did)) != evidence["id"]:
            raise Refused("intervening_changes")
        tables.append(ChangeTable.model_validate(restore[did]))
    return spec.model_copy(update={"tables": tables}), restore


def _apply(db, spec, reverse, plan, epoch, before):
    receipt = {"fileSha256": plan["fileSha256"], "planSha256": _hash(plan),
               "countsBefore": _counts(db, spec), "counts": plan["counts"], "records": {}, "afterHashes": {}}
    edits = [e["datasetId"] for e in plan["items"] if e["action"] not in ("create", "unchanged")]
    record(db, edits, "baseline")
    for entry in plan["items"]:
        did = entry["datasetId"]
        if entry["action"] != "unchanged":
            receipt["records"][did] = _write(db, spec, entry, reverse)
        receipt["afterHashes"][did] = _hash(entry["after"])
    record(db, edits, "reverse" if reverse else "change")
    record(db, [e["datasetId"] for e in plan["items"] if e["action"] == "create"], "register")
    if receipt["records"] and db.scalar(epoch) <= before:
        raise Refused("knowledge_revision_not_advanced")
    _verify(db, spec, receipt, reverse)
    receipt["countsAfter"] = _counts(db, spec)
    expected = receipt["countsBefore"].copy()
    for entry in plan["items"]:
        old, new = entry["before"] or {}, entry["after"]
        expected["datasets"] += int(not old)
        expected["online"] += int(new["status"] == "ONLINE") - int(old.get("status") == "ONLINE")
        expected["fields"] += len(new["columns"]) - len(old.get("columns", []))
    if receipt["countsAfter"] != expected:
        raise Refused("reconciliation_failed")
    first._audit(db, spec, APPLY, _key(spec, reverse), _json(receipt))
    db.flush()
    return {"status": "applied", **receipt}


def execute(factory, path, *, action, tenant_id, department_id, actor_id, plan_sha256=None, reverse=False):
    first._profile()
    if action not in {"snapshot", "preview", "approve", "apply", "reconcile"}:
        raise Refused("invalid_action")
    spec, digest = _load(path)
    uid = spec.approverId if action == "approve" else spec.actorId
    if (spec.tenantId, spec.departmentId, uid) != (tenant_id, department_id, actor_id):
        raise Refused("target_mismatch")
    write = action in {"approve", "apply"}
    if write and not re.fullmatch(r"[a-f0-9]{64}", plan_sha256 or ""):
        raise Refused("plan_digest_required")
    if (not write and plan_sha256 is not None) or (action == "snapshot" and reverse):
        raise Refused("invalid_arguments")
    if action != "snapshot" and not spec.tables:
        raise Refused("empty_change")
    if access_policy.ENV == "staging":
        from backend.app.core import portal_runtime
        with factory() as db:
            portal_runtime.assert_ready(db)
    # Previews contain metadata, so even a read requires the actual account.
    observed = first._authenticate(factory, uid)
    with factory() as db, db.begin():
        _auth(db, spec, uid, observed, write)
        epoch = select(KnowledgeEpoch.revision).where(KnowledgeEpoch.id == 1)
        before = db.scalar(epoch.with_for_update() if write else epoch)
        if not before:
            raise Refused("missing_knowledge_revision")
        if action == "snapshot":
            ids = [t.datasetId for t in spec.tables]
            stmt = _scoped(spec).where(Dataset.asset_id.in_(ids)) if ids else _scoped(spec)
            tables = [_image(row) for row in db.scalars(stmt.order_by(Dataset.asset_id).limit(101))]
            if (len(tables) > 100 or sum(len(t["columns"]) for t in tables) > first.MAX_COLUMNS
                    or (ids and set(ids) != {t["datasetId"] for t in tables})):
                raise Refused("snapshot_scope_or_limit")
            return {**spec.model_dump(), "tables": tables}
        approval, auth, receipt = _history(db, spec, digest, reverse)
        if receipt:
            if write and receipt["planSha256"] != plan_sha256:
                raise Refused("plan_changed")
            _verify(db, spec, receipt, reverse)
            return {"status": "reconciled" if action == "reconcile" else "unchanged", **receipt}
        if action == "reconcile":
            raise Refused("application_required")
        restore = {}
        if reverse:
            spec, restore = _reverse(db, spec, digest)
        plan = _plan(db, spec, digest, reverse, restore)
        fingerprint = _hash(plan)
        if action == "preview":
            return {"status": "blocked" if plan["counts"]["conflict"] else "ready",
                    "planSha256": fingerprint, **plan}
        if plan["counts"]["conflict"]:
            raise Refused("unresolved_conflicts")
        if fingerprint != plan_sha256 or (auth and auth["planSha256"] != fingerprint):
            raise Refused("plan_changed")
        if approval and datetime.now(UTC).replace(tzinfo=None) - approval.created_at > timedelta(hours=24):
            raise Refused("approval_expired")
        if action == "approve":
            if not approval:
                signer = spec.model_copy(update={"actorId": spec.approverId})
                first._audit(db, signer, APPROVE, _key(spec, reverse),
                             _json({"fileSha256": digest, "planSha256": fingerprint}))
                db.flush()
            return {"status": "approved", "approverId": spec.approverId, "planSha256": fingerprint}
        if not approval:
            raise Refused("independent_approval_required")
        return _apply(db, spec, reverse, plan, epoch, before)


def main(argv=None):
    parser = first._Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=["snapshot", "preview", "approve", "apply", "reconcile"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--department-id", required=True)
    parser.add_argument("--actor-id", required=True, type=int, help="Login ID. For approve, supply the approver ID")
    parser.add_argument("--plan-sha256", help="Independently verified digest of preview, not the file digest")
    parser.add_argument("--reverse", action="store_true")
    try:
        args = vars(parser.parse_args(argv))
        first._profile()
        from backend.app.core import portal_runtime
        from backend.app.db.session import SessionLocal
        with SessionLocal() as db:
            if db.execute(text("SELECT version_num FROM alembic_version")).scalar_one() != portal_runtime.SCHEMA:
                raise Refused("schema_not_ready")
        result = execute(SessionLocal, **args)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, Refused) else "runtime_database_or_input_error"
        print(json.dumps({"status": "refused", "reason": reason}))
        return 2
    print(_json(result))
    return 2 if result.get("status") == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
