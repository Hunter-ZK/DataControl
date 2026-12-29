"""Governed SQL reference examples. Static analysis only; no execution path."""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from backend.app.core.clock import utc_now
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from backend.app.core import access_policy
from sqlglot import exp, parse
from sqlglot.optimizer.scope import traverse_scope

from backend.app.api.admin import require_admin
from backend.app.api.assets import get_db
from backend.app.db.models import Column, CommonSql, CommonSqlDataset, Dataset, Metric, User
from backend.app.search.smart import tokens

admin_router = APIRouter(prefix="/api/v1/admin/sql-examples", tags=["sql-examples-admin"])
router = APIRouter(prefix="/api/v1/agent-assets", tags=["sql-examples"])
DIALECTS = {"maxcompute": "hive", "hive": "hive", "spark": "spark", "postgres": "postgres",
            "mysql": "mysql", "duckdb": "duckdb"}


class ExampleInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=2, max_length=200)
    question: str = Field(min_length=4, max_length=1000)
    sql_text: str = Field(min_length=8, max_length=20000)
    dialect: Literal["maxcompute", "hive", "spark", "postgres", "mysql", "duckdb"] = "maxcompute"
    description: str = Field(default="", max_length=4000)
    metric_codes: list[str] = Field(default_factory=list, max_length=20)


class ExampleCreate(ExampleInput):
    sql_code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")


class ExampleUpdate(ExampleInput):
    expected_version: int = Field(ge=1)
    expected_row_revision: int | None = Field(default=None, ge=1)


class ReviewInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    expected_version: int = Field(ge=1)
    expected_row_revision: int | None = Field(default=None, ge=1)
    decision: Literal["APPROVE", "REJECT", "INVALIDATE"]
    review_note: str = Field(min_length=10, max_length=2000)


def _metrics(row):
    return json.loads(row.metric_codes_json or "[]")


def _linked(db, row):
    return db.scalars(select(Dataset).join(CommonSqlDataset,
        CommonSqlDataset.dataset_id == Dataset.asset_id).where(
        CommonSqlDataset.sql_code == row.sql_code).order_by(Dataset.asset_id)).all()


def _serialize(db, row):
    linked = _linked(db, row)
    return {
        "sqlCode": row.sql_code, "title": row.title, "question": row.question or "",
        "sqlText": row.sql_text, "dialect": row.dialect, "description": row.description or "",
        "status": row.status, "reviewStatus": row.review_status, "version": row.version, "rowRevision": row.row_revision,
        "reviewedBy": row.reviewed_by, "reviewedAt": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "reviewNote": row.review_note, "tables": [x.table_name for x in linked],
        "datasetIds": [x.asset_id for x in linked], "metricCodes": _metrics(row),
    }


def _analyze(db, row):
    """Resolve physical query sources via SQLGlot scopes, not regex or CTE aliases.

    The digest tracks the reviewed SQL and relevant metadata structure. It is
    not a proof of business correctness, nor a general SQL security sandbox.
    """
    try:
        statements = parse(row.sql_text, read=DIALECTS[row.dialect])
        if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
            raise ValueError("Expected one SELECT or set query")
        tree = statements[0]
        if any(node.key in {"insert", "update", "delete", "merge", "create", "drop", "alter", "into", "command"}
               for node in tree.walk()):
            raise ValueError("Only query reference examples are supported")
        physical = set()
        for scope in traverse_scope(tree):
            for _, source in scope.selected_sources.values():
                if isinstance(source, exp.Table):
                    physical.add(".".join(x for x in (source.catalog, source.db, source.name) if x).casefold())
        if not physical:
            raise ValueError("At least one registered physical source is required")
    except Exception as exc:
        raise HTTPException(422, "SQL static source analysis failed: " + str(exc)[:300]) from exc
    datasets = db.scalars(select(Dataset).where(
        func.lower(Dataset.table_name).in_(sorted(physical)), Dataset.status != "OFFLINE"
    ).order_by(Dataset.asset_id)).all()
    if {x.table_name.casefold() for x in datasets} != physical or len(datasets) != len(physical):
        missing = sorted(physical - {x.table_name.casefold() for x in datasets})
        raise HTTPException(422, {"message": "SQL must reference existing, uniquely resolved full table names",
                                  "tables": missing or sorted(physical)})
    metrics = _metrics(row)
    metric_rows = db.scalars(select(Metric).where(Metric.metric_code.in_(metrics))).all() if metrics else []
    if {x.metric_code for x in metric_rows} != set(metrics) or any(
        x.source_dataset_id not in {d.asset_id for d in datasets} for x in metric_rows
    ):
        raise HTTPException(422, {"message": "Metric references must exist and belong to an analyzed source",
                                  "metrics": sorted(set(metrics) - {m.metric_code for m in metric_rows
                                                    if m.source_dataset_id in {d.asset_id for d in datasets}})})
    columns = db.scalars(select(Column).where(
        Column.dataset_id.in_([d.asset_id for d in datasets])).order_by(Column.asset_id)).all()
    payload = {
        "sql": row.sql_text, "dialect": row.dialect, "title": row.title, "question": row.question,
        "description": row.description, "version": row.version,
        "tables": [(d.asset_id, d.table_name, d.grain, d.stat_caliber, d.biz_definition, d.status) for d in datasets],
        "columns": [(c.asset_id, c.column_name, c.data_type, c.biz_definition, c.code_table_no, c.standard_no) for c in columns],
        "metrics": sorted((m.metric_code, m.aggregation, m.measure_column, m.mandatory_filters,
                           m.time_field, m.valid_dimensions, m.caliber_desc, m.formula,
                           m.numerator_metric_code, m.denominator_metric_code, m.status) for m in metric_rows),
    }
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return datasets, digest


def _get(db, code):
    row = db.get(CommonSql, code)
    if row is None:
        raise HTTPException(404, "SQL example not found")
    return row


def _apply(row, body):
    for key in ("title", "question", "sql_text", "dialect", "description"):
        setattr(row, key, getattr(body, key))
    row.metric_codes_json = json.dumps(sorted(set(body.metric_codes)), ensure_ascii=False)
    row.review_status = "PENDING"
    row.review_digest = row.reviewed_at = row.reviewed_by = row.review_note = None
    row.status = "DRAFT"


def _sync(db, row, datasets):
    # Flush all changes together so optimistic conflicts roll back the links.
    with db.no_autoflush:
        db.execute(delete(CommonSqlDataset).where(CommonSqlDataset.sql_code == row.sql_code))
        db.add_all(CommonSqlDataset(sql_code=row.sql_code, dataset_id=d.asset_id) for d in datasets)


def _check_version(row, body):
    if (row.version != body.expected_version
            or (body.expected_row_revision is None and access_policy.ENV != "test")
            or (body.expected_row_revision is not None and row.row_revision != body.expected_row_revision)):
        raise HTTPException(409, "SQL version/revision changed or missing; reload before retrying")


def _commit(db):
    try:
        db.commit()
    except (IntegrityError, StaleDataError) as exc:
        db.rollback()
        raise HTTPException(409, "SQL example changed concurrently; reload before retrying") from exc


@admin_router.get("")
def list_examples(q: str = "", offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                  _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(CommonSql)
    if q.strip():
        stmt = stmt.where(or_(CommonSql.sql_code.contains(q[:200], autoescape=True),
                              CommonSql.title.contains(q[:200], autoescape=True)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(CommonSql.sql_code).offset(offset).limit(limit)).all()
    return {"code": "OK", "data": {"items": [_serialize(db, row) for row in rows], "total": total}}


@admin_router.get("/sources")
def list_sources(q: str = Query("", max_length=200), offset: int = Query(0, ge=0),
                 _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    stmt = select(Dataset).where(Dataset.status != "OFFLINE")
    if q.strip():
        stmt = stmt.where(or_(Dataset.table_name.contains(q.strip(), autoescape=True),
                              Dataset.biz_name.contains(q.strip(), autoescape=True)))
    rows = db.scalars(stmt.order_by(Dataset.table_name).offset(offset).limit(50)).all()
    return {"code": "OK", "data": [{"tableName": r.table_name, "bizName": r.biz_name} for r in rows]}


@admin_router.post("/check")
def check_example(body: ExampleInput, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    row = CommonSql(version=1)
    _apply(row, body)
    datasets, _ = _analyze(db, row)
    return {"code": "OK", "data": {"tables": [d.table_name for d in datasets],
                                  "executionPerformed": False}}


@admin_router.post("", status_code=201)
def create_example(body: ExampleCreate, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if db.get(CommonSql, body.sql_code):
        raise HTTPException(409, "SQL code already exists")
    row = CommonSql(sql_code=body.sql_code, version=1)
    _apply(row, body)
    db.add(row)
    _commit(db)
    return {"code": "OK", "data": _serialize(db, row)}


@admin_router.put("/{code}")
def update_example(code: str, body: ExampleUpdate, _admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    row = _get(db, code)
    _check_version(row, body)
    row.version += 1
    _apply(row, body)
    _sync(db, row, [])
    _commit(db)
    return {"code": "OK", "data": _serialize(db, row)}


@admin_router.post("/{code}/review")
def review_example(code: str, body: ReviewInput, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    row = _get(db, code)
    _check_version(row, body)
    if body.decision == "APPROVE":
        if row.review_status != "PENDING":
            raise HTTPException(409, "Only pending SQL examples can be approved")
        datasets, digest = _analyze(db, row)
        _sync(db, row, datasets)
        row.review_digest = digest
        row.review_status, row.status = "APPROVED", "VALID"
    elif body.decision == "REJECT":
        if row.review_status != "PENDING":
            raise HTTPException(409, "Only pending SQL examples can be rejected")
        row.review_status, row.status = "REJECTED", "DRAFT"
    else:
        if row.review_status != "APPROVED":
            raise HTTPException(409, "Only approved SQL examples can be invalidated")
        row.review_status, row.status = "INVALIDATED", "INVALID"
    row.reviewed_at, row.reviewed_by, row.review_note = utc_now(), admin.id, body.review_note
    _commit(db)
    return {"code": "OK", "data": _serialize(db, row)}


@router.get("/sql-examples")
def search_examples(q: str = Query("", max_length=500), table_name: list[str] = Query(default=[]),
                    metric_code: list[str] = Query(default=[]), limit: int = Query(5, ge=1, le=12),
                    db: Session = Depends(get_db)):
    if len(table_name) > 5 or len(metric_code) > 20 or any(len(x) > 200 for x in table_name + metric_code):
        raise HTTPException(422, "Reference scope exceeds limits")
    terms = sorted((x for x in tokens(q) if len(x) >= 2), key=lambda x: (-len(x), x))[:20]
    score = case((func.lower(CommonSql.sql_code) == q.strip().casefold(), 1000), else_=0) + sum(
        case((or_(CommonSql.title.contains(term, autoescape=True),
                  CommonSql.question.contains(term, autoescape=True)), 3),
             (CommonSql.description.contains(term, autoescape=True), 1), else_=0) for term in terms)
    stmt = select(CommonSql).where(CommonSql.status == "VALID", CommonSql.review_status == "APPROVED",
                                   CommonSql.reviewed_at.is_not(None), CommonSql.review_digest.is_not(None))
    if table_name:
        stmt = stmt.where(CommonSql.sql_code.in_(select(CommonSqlDataset.sql_code).join(
            Dataset, Dataset.asset_id == CommonSqlDataset.dataset_id).where(
                func.lower(Dataset.table_name).in_([x.casefold() for x in table_name]))))
    else:
        stmt = stmt.where(score > 0)
    rows = db.scalars(stmt.order_by(score.desc(), CommonSql.sql_code).limit(100)).all()
    items = []
    for row in rows:
        try:
            datasets, digest = _analyze(db, row)
        except HTTPException:
            continue
        if digest != row.review_digest:
            continue
        names = {d.table_name.casefold() for d in datasets}
        if table_name and not names.issubset({x.casefold() for x in table_name}):
            continue
        if metric_code and _metrics(row) and not set(metric_code).intersection(_metrics(row)):
            continue
        item = _serialize(db, row)
        item.update(authority="reference_only", staticAnalysis="source_metadata_checked",
                    businessCorrectness="human_review_only")
        items.append(item)
        if len(items) >= limit:
            break
    return {"code": "OK", "data": {"items": items, "candidateLimit": 100}}
