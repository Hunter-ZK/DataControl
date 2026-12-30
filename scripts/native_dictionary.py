"""Preflight or create one externally approved, scoped metadata dictionary.

Only the application database is used. The input is read once as bounded bytes.
Apply requires an independently supplied digest and the actor's interactive login.
"""
from __future__ import annotations

import argparse
from datetime import UTC, datetime
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Annotated, Literal
from uuid import uuid4
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text, tuple_
from sqlalchemy.engine import make_url
from sqlalchemy.orm import selectinload

from backend.app.core import access_policy, scoped_permissions as policy, shared_login_limit
from backend.app.core.inventory_history import origin_catalog, record
from backend.app.db.application_models import AuditLog, KnowledgeEpoch
from backend.app.db.lineage_models import ColumnLineage
from backend.app.db.models import Catalog, Column, Dataset, User
from backend.app.db.organization_models import AssetScope, Department, OrganizationAudit, Tenant

MAX_BYTES = 1_048_576
MAX_COLUMNS = 2000
MAX_FIELD_LINKS = 2000
IMPORT = "DICTIONARY_IMPORT"
CREATE = "DICTIONARY_DATASET_CREATE"
CATALOG = "组织核准字典"
FORBIDDEN = frozenset((
    "select insert update delete truncate drop alter create execute exec grant revoke union from where "
    "into join sql ddl dml copy call merge password passwd pwd secret key credentials credential token "
    "apikey auth authorization login bearer dsn jdbc url uri host connection sample samples value values "
    "data_rows row rows records record example examples payload raw phone email"
).split())
RESTRICTED = re.compile(r"口令|密码|秘钥|密钥|令牌|凭据|凭证|样例|示例|实际值|真实值|明细值|账号|证件|身份证|姓名|电话|手机号")


class Refused(Exception):
    """Use only fixed public messages. Never include payloads, paths or database exceptions."""


# Only allow metadata uses of otherwise restricted tokens, never standalone
# credentials, contact details, free text or unbounded numeric strings.
def _identifier_tokens(value):
    permitted_pairs = {("source", "key"), ("foreign", "key"), ("primary", "key"),
                       ("row", "cnt"), ("row", "count"), ("record", "dt"),
                       ("record", "date"), ("phone", "flag"), ("raw", "status")}
    tokens = value.split("_")
    for index, token in enumerate(tokens):
        if token not in FORBIDDEN:
            continue
        if token == "key":
            if index and (tokens[index - 1], token) in permitted_pairs:
                continue
        elif index + 1 < len(tokens) and (token, tokens[index + 1]) in permitted_pairs:
            continue
        return False
    return True


def _physical(value):
    if (not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z][a-z0-9]*)*", value)
            or re.search(r"[0-9]{5}", value) or not _identifier_tokens(value)
            or re.search(r"password|passwd|apikey|secret|credential|token|(?:^|_)sk_", value)):
        raise ValueError("Invalid physical identifier")
    return value


def _label(value):
    # Bounded business abbreviations and a percent suffix, not a free-form value field.
    abbreviation = re.match(r"^[A-Z]+", value)
    if abbreviation and abbreviation[0].lower() in FORBIDDEN:
        raise ValueError("Invalid label")
    label = re.sub(r"^(?:T[+-][0-9]{1,2}|[A-Z]{1,6})", "", value)
    label = re.sub(r"(?:[(]%[)]|（[%％]）|[%％‰])$", "", label)
    check = label.removesuffix("证件类型") if label in {"客户证件类型", "证件类型"} else label
    if not re.fullmatch(r"[一-鿿]{2,64}", label) or RESTRICTED.search(check):
        raise ValueError("Invalid label")
    return value


def _type(value):
    if value in {"BIGINT", "INTEGER", "SMALLINT", "BOOLEAN", "DATE", "TIMESTAMP", "DOUBLE", "STRING"}:
        return value
    if re.fullmatch(r"(?:VAR)?CHAR\([1-9][0-9]{0,3}\)", value):
        return value
    match = re.fullmatch(r"DECIMAL\(([1-9][0-9]?),(0|[1-9][0-9]?)\)", value)
    if match and int(match[2]) <= int(match[1]) <= 38:
        return value
    raise ValueError("Unsupported field type")


Identity = Annotated[str, Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")]
Name = Annotated[str, Field(max_length=63), AfterValidator(_physical)]
Label = Annotated[str, Field(max_length=64), AfterValidator(_label)]
DataType = Annotated[str, Field(max_length=32), AfterValidator(_type)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FieldSpec(Strict):
    columnName: Name
    cnName: Label
    dataType: DataType
    isPrimaryKey: bool | None = None


class TableRef(Strict):
    workspaceCode: Name
    schemaName: Name
    tableName: Name

    @property
    def key(self):
        return self.workspaceCode, self.schemaName + "." + self.tableName


class TableSpec(TableRef):
    bizName: Label
    layerCode: str = Field(pattern=r"^(ODS|DWD|DIM|DWS|ADS|DM)$")
    columns: list[FieldSpec] = Field(min_length=1, max_length=500)


class FieldRef(TableRef):
    columnName: Name

    @property
    def field_key(self):
        return self.key, self.columnName


class FieldLink(Strict):
    source: FieldRef
    target: FieldRef
    relationType: Literal["DIRECT", "DERIVED"] = "DIRECT"


class Dictionary(Strict):
    schemaVersion: int = Field(ge=1, le=1)
    tenantId: Identity
    departmentId: Identity
    actorId: int = Field(ge=1, le=2_147_483_647)
    tables: list[TableSpec] = Field(min_length=1, max_length=100)
    fieldLinks: list[FieldLink] = Field(default_factory=list, max_length=MAX_FIELD_LINKS)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def _file_bytes(path):
    if path.is_symlink() or not path.is_file():
        raise Refused("regular_file_required")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(stream.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_size > MAX_BYTES:
            raise Refused("invalid_file")
        raw = stream.read(MAX_BYTES + 1)
    if not raw or len(raw) > MAX_BYTES:
        raise Refused("invalid_size")
    return raw


def _load(path, *, apply, approved):
    if apply and not re.fullmatch(r"[a-f0-9]{64}", approved or ""):
        raise Refused("approved_digest_required")
    if not apply and approved is not None:
        raise Refused("digest_for_apply_only")
    raw = _file_bytes(path)
    digest = hashlib.sha256(raw).hexdigest()
    if apply and digest != approved:
        raise Refused("digest_mismatch")
    try:
        spec = Dictionary.model_validate(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique))
    except (ValueError, RecursionError):
        raise Refused("invalid_dictionary") from None
    if (len({t.key for t in spec.tables}) != len(spec.tables)
            or sum(len(t.columns) for t in spec.tables) > MAX_COLUMNS
            or any(len({c.columnName for c in t.columns}) != len(t.columns) for t in spec.tables)):
        raise Refused("duplicate_or_excess_metadata")
    # Resolve only against the signed batch, never against existing tenant or global names.
    fields = {(t.key, c.columnName) for t in spec.tables for c in t.columns}
    seen = set()
    for edge in spec.fieldLinks:
        pair = edge.source.field_key, edge.target.field_key
        if (edge.source.key == edge.target.key or pair in seen
                or pair[0] not in fields or pair[1] not in fields):
            raise Refused("invalid_field_link")
        seen.add(pair)
    return spec, digest


def _password():
    if not sys.stdin.isatty():
        raise Refused("interactive_terminal_required")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass("Organization operator password: ")


def _authenticate(factory, actor_id):
    # Throttle in a separate transaction. Never wait at the terminal holding DB locks.
    from backend.app.core.security import verify_password

    password = _password()
    with factory() as db:
        actor = db.get(User, actor_id)
        if not actor or not shared_login_limit.admit(db, "native-dictionary", actor.username):
            raise Refused("operator_not_authorized")
        observed = actor.password_hash
    if not password or len(password) > 512 or not verify_password(password, observed):
        raise Refused("operator_not_authorized")
    return observed


def _authorize(db, spec, apply, observed):
    if apply:
        # Match the organization writer lock order, then re-read credentials and grants.
        db.scalar(select(Tenant.id).where(Tenant.id == spec.tenantId).with_for_update())
        actor = db.scalar(select(User).where(User.id == spec.actorId).with_for_update())
        if not actor or not observed or actor.password_hash != observed:
            raise Refused("operator_not_authorized")
    member = policy.active_membership(db, spec.actorId)
    if (not member or member.must_change_password or member.tenant_id != spec.tenantId
            or not db.scalar(select(Department.id).where(Department.id == spec.departmentId,
                                                         Department.tenant_id == spec.tenantId))
            or not (policy.allowed_in(db, spec.actorId, spec.tenantId, "org:manage")
                    or policy.allowed_in(db, spec.actorId, spec.tenantId, "asset:maintain", spec.departmentId))):
        raise Refused("operator_not_authorized")


def _audit(db, spec, action, target, digest):
    stamp = datetime.now(UTC).replace(tzinfo=None)
    db.add(OrganizationAudit(tenant_id=spec.tenantId, actor_id=spec.actorId,
                             action=action, object_id=target, created_at=stamp))
    db.add(AuditLog(user_id=spec.actorId, action=action, target_type="ORGANIZATION", target_id=target,
                    detail=digest, created_at=stamp))


def _edge_facts(spec, rows):
    fields = {((r.workspace_code, r.table_name), c.column_name): (r.asset_id, c.asset_id)
              for r in rows for c in r.columns}
    return {(*fields[edge.source.field_key], *fields[edge.target.field_key], edge.relationType)
            for edge in spec.fieldLinks}


def _link_task(digest):
    return "native.dictionary." + digest


def _existing(db, spec, digest, catalog):
    # Comparing only a table name could silently adopt an old, unrelated or differently scoped asset.
    keys = [t.key for t in spec.tables]
    rows = db.execute(select(Dataset, AssetScope).outerjoin(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
                      .where(Dataset.owner_tenant_id == spec.tenantId,
                             tuple_(func.lower(Dataset.workspace_code), func.lower(Dataset.table_name)).in_(keys))
                      .options(selectinload(Dataset.columns))).all()
    expected = sorted([(IMPORT, digest), *((CREATE, row.asset_id) for row, _ in rows)])
    org = db.execute(select(OrganizationAudit.action, OrganizationAudit.object_id).where(
        OrganizationAudit.tenant_id == spec.tenantId, OrganizationAudit.actor_id == spec.actorId,
        OrganizationAudit.action.in_((CREATE, IMPORT)),
        OrganizationAudit.object_id.in_([target for _, target in expected]))).all()
    central = db.execute(select(AuditLog.action, AuditLog.target_id).where(
        AuditLog.user_id == spec.actorId, AuditLog.target_type == "ORGANIZATION",
        AuditLog.detail == digest, AuditLog.action.in_((CREATE, IMPORT)))).all()
    links = select(ColumnLineage).where(ColumnLineage.task_name == _link_task(digest))
    if not org and not central and not rows:
        if spec.fieldLinks and db.scalar(links.limit(1)) is not None:
            raise Refused("existing_lineage_changed")
        return False
    if len(rows) != len(keys) or sorted(org) != expected or sorted(central) != expected:
        raise Refused("namespace_or_audit_conflict")
    by_key = {t.key: t for t in spec.tables}
    # A separately audited classification move keeps the immutable intake evidence.
    moved = set(db.scalars(select(Dataset.asset_id).where(Dataset.asset_id.in_([r.asset_id for r, _ in rows]),
                                                         origin_catalog(spec.tenantId, spec.departmentId))))
    for row, scope in rows:
        table = by_key.get((row.workspace_code, row.table_name))
        actual = sorted((c.ordinal_no, c.column_name, c.cn_name, c.data_type, c.is_primary_key) for c in row.columns)
        if (not table or not scope or scope.tenant_id != spec.tenantId or scope.department_id != spec.departmentId
                or (row.catalog_code != catalog and row.asset_id not in moved) or row.status != "ONLINE" or row.layer_code != table.layerCode
                or row.biz_name != table.bizName or actual != [
                    (n, c.columnName, c.cnName, c.dataType, c.isPrimaryKey) for n, c in enumerate(table.columns, 1)]):
            raise Refused("existing_metadata_changed")
    if spec.fieldLinks:
        expected_links = _edge_facts(spec, [row for row, _ in rows])
        actual_links = db.scalars(links).all()
        facts = {(e.src_dataset_id, e.src_column_id, e.dst_dataset_id, e.dst_column_id, e.relation_type)
                 for e in actual_links if e.evidence == "CONFIRMED" and e.transformation is None}
        if len(actual_links) != len(expected_links) or facts != expected_links:
            raise Refused("existing_lineage_changed")
    return True


def _create(db, spec, digest, code, catalog):
    if not catalog:
        db.add(Catalog(catalog_code=code, catalog_name=CATALOG))
        db.flush()
    rows = []
    for table in spec.tables:
        row = Dataset(asset_id=uuid4().hex, owner_tenant_id=spec.tenantId,
                      workspace_code=table.workspaceCode, table_name=table.key[1],
                      biz_name=table.bizName, layer_code=table.layerCode, catalog_code=code, status="ONLINE")
        row.columns = [Column(asset_id=uuid4().hex, column_name=c.columnName, cn_name=c.cnName,
                              data_type=c.dataType, ordinal_no=n, is_primary_key=c.isPrimaryKey)
                       for n, c in enumerate(table.columns, 1)]
        rows.append(row)
    db.add_all(rows)
    db.flush()
    for row in rows:
        db.add(AssetScope(tenant_id=spec.tenantId, department_id=spec.departmentId, dataset_id=row.asset_id))
        _audit(db, spec, CREATE, row.asset_id, digest)
    for src, source, dst, target, kind in sorted(_edge_facts(spec, rows)):
        db.add(ColumnLineage(src_dataset_id=src, src_column_id=source, dst_dataset_id=dst,
                             dst_column_id=target, task_name=_link_task(digest),
                             evidence="CONFIRMED", relation_type=kind))
    _audit(db, spec, IMPORT, digest, digest)
    record(db, [row.asset_id for row in rows], "register")


def _profile():
    if (os.getenv("DATACONTROL_ENV") != access_policy.ENV
            or access_policy.ENV not in {"test", "development", "staging"}
            or not access_policy.scoped_pilot() or not os.getenv("DATACONTROL_DATABASE_URL")):
        raise Refused("explicit_scoped_profile_required")
    url = make_url(os.environ["DATACONTROL_DATABASE_URL"])
    if url.drivername == "sqlite":
        if not url.database or not Path(url.database).is_file():
            raise Refused("existing_database_required")
    elif url.drivername != "postgresql+psycopg":
        raise Refused("unsupported_database")
    access_policy.check_startup()


def execute(factory, path, *, tenant_id, department_id, actor_id, apply=False, approved_sha256=None):
    _profile()
    spec, digest = _load(Path(path), apply=apply, approved=approved_sha256)
    if (spec.tenantId, spec.departmentId, spec.actorId) != (tenant_id, department_id, actor_id):
        raise Refused("target_mismatch")
    if access_policy.ENV == "staging":
        from backend.app.core import portal_runtime
        with factory() as db:
            portal_runtime.assert_ready(db)
    observed = _authenticate(factory, actor_id) if apply else None
    with factory() as db, db.begin():
        dialect = db.get_bind().dialect.name
        if dialect == "sqlite":
            conn = db.connection()
            if not conn.connection.driver_connection.in_transaction:
                conn.exec_driver_sql("BEGIN IMMEDIATE" if apply else "BEGIN")
        elif dialect != "postgresql":
            raise Refused("unsupported_database")
        _authorize(db, spec, apply, observed)
        epoch = select(KnowledgeEpoch.revision).where(KnowledgeEpoch.id == 1)
        before = db.scalar(epoch.with_for_update() if apply else epoch)
        if not before:
            raise Refused("missing_knowledge_revision")
        code = "dict_" + spec.departmentId
        catalog = db.get(Catalog, code)
        if catalog and (catalog.catalog_name != CATALOG or catalog.parent_code is not None):
            raise Refused("catalog_conflict")
        exists = _existing(db, spec, digest, code)
        if exists and not catalog:
            raise Refused("catalog_conflict")
        if apply and not exists:
            _create(db, spec, digest, code, catalog)
            # The application migrations install knowledge triggers. Never fake a revision
            # on an unprepared database or allow absent invalidation to pass silently.
            if db.scalar(epoch) <= before:
                raise Refused("knowledge_revision_not_advanced")
        return {"status": "unchanged" if exists else ("created" if apply else "ready"),
                "sha256": digest, "tables": len(spec.tables), "columns": sum(len(t.columns) for t in spec.tables),
                "created": len(spec.tables) if apply and not exists else 0,
                **({"fieldLinks": len(spec.fieldLinks)} if spec.fieldLinks else {})}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refused("invalid_arguments")


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("action", choices=["preflight", "apply"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--department-id", required=True)
    parser.add_argument("--actor-id", required=True, type=int)
    parser.add_argument("--approved-sha256", help="Independently approved SHA-256 of the complete file")
    try:
        args = vars(parser.parse_args(argv))
        args["apply"] = args.pop("action") == "apply"
        _profile()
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
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
