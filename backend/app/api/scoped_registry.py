"""Authorized reference library with segregated authorship, review and publication."""
from datetime import date, datetime
import json
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError

from backend.app.api.organization import audit, commit
from backend.app.api.scoped_assets import query as authorized_assets
from backend.app.api.scoped_knowledge import allowed_departments, check_action, envelope, membership
from backend.app.api.scoped_reports import Actor, DB, ID, Input, Limit, Offset, Revision
from backend.app.core import auth_sessions, report_governance, report_service, reference_registry as library
from backend.app.core.agent_evidence import clean
from backend.app.core.reference_registry import Kind, ReferenceSpec
from backend.app.db.models import Column, Dataset
from backend.app.db.organization_models import AssetScope
from backend.app.db.registry_models import ReferenceVersion as Version

router = APIRouter(prefix="/api/v1/scoped/registry", tags=["registry"])
admin_router = APIRouter(prefix="/api/v1/admin/organization/registry", tags=["reference-governance"])
Search = Annotated[str, Query(max_length=128)]


def _search(stmt, q):
    if q.strip():
        stmt = stmt.where(Version.search_text.icontains(q.strip(), autoescape=True))
    return stmt


@router.get("")
def directory(kind: Kind, period: date, actor: Actor, db: DB, q: Search = "", departmentId: ID | None = None,
              asOf: datetime | None = None, archive: bool = False, offset: Offset = 0, limit: Limit = 20,
              domain: Search = ""):
    member = membership(db, actor)
    cutoff = report_service._cutoff(asOf)
    active = library.effective(actor, member.tenant_id, kind, period, cutoff, departmentId)
    stmt = library.published(actor, member.tenant_id, kind, cutoff, departmentId) if archive else active
    domains = list(db.scalars(stmt.with_only_columns(Version.domain).distinct().order_by(Version.domain)))
    if domain:
        stmt = stmt.where(Version.domain == domain)
    stmt = _search(stmt, q)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rank = case((func.lower(Version.code) == q.strip().lower(), 0), else_=1)
    rows = list(db.execute(stmt.order_by(rank, Version.domain, Version.code, Version.department_id,
                                        Version.version.desc()).limit(limit).offset(offset)))
    valid = set(db.scalars(active.with_only_columns(Version.id).where(Version.id.in_([v.id for v, _ in rows]))))
    return dict(code="OK", domains=domains, total=total, data=[
        library.summary(row, dept) | {"active": row.id in valid} for row, dept in rows])


def _bindings(db, actor, row, spec, mismatch_only, offset, limit):
    """Only current, authorized metadata. No business values are accessed or inferred."""
    key = Column.standard_no if row.kind == "standards" else Column.code_table_no
    query = (authorized_assets(db, actor).join(Column, Column.dataset_id == Dataset.asset_id)
             .where(AssetScope.department_id == row.department_id, key == row.code)
             .with_only_columns(Dataset.asset_id, Dataset.table_name, Dataset.biz_name, Column)
             .order_by(Dataset.table_name, Dataset.asset_id, Column.ordinal_no, Column.asset_id)
             .execution_options(yield_per=250))
    total = different = 0
    data = []
    for dataset, table, name, col in db.execute(query):
        problems = library.mismatches(col, spec)
        total += 1
        different += int(bool(problems))
        index = different if mismatch_only else total
        if (not mismatch_only or problems) and offset < index <= offset + limit:
            data.append(dict(datasetId=dataset, tableName=table, bizName=name, columnName=col.column_name,
                             columnId=col.asset_id, cnName=col.cn_name, dataType=col.data_type, unit=col.unit,
                             codeTable=col.code_table_no, differences=problems))
    return dict(total=total, different=different, fields=data)


@router.get("/{version_id}")
def detail(version_id: ID, kind: Kind, period: date, actor: Actor, db: DB, asOf: datetime | None = None,
           mismatchOnly: bool = False, offset: Offset = 0, limit: Limit = 20):
    tenant = membership(db, actor).tenant_id
    cutoff = report_service._cutoff(asOf)
    visible = library.published(actor, tenant, kind, cutoff)
    record = db.execute(visible.where(Version.id == version_id)).one_or_none()
    if not record:
        raise HTTPException(404, "正式版本不可见")
    row, dept = record
    valid = library.effective(actor, tenant, kind, period, cutoff, row.department_id)
    active_id = db.scalar(valid.with_only_columns(Version.id).where(Version.code == row.code))
    history = list(db.execute(visible.where(library.identity(row)).with_only_columns(
        Version.id, Version.version, Version.valid_from, Version.valid_to, Version.retirement,
        Version.published_at).order_by(Version.version.desc())))
    versions = [dict(id=h.id, version=h.version, validFrom=h.valid_from, validTo=h.valid_to,
                     retirement=h.retirement, active=h.id == active_id, publishedAt=h.published_at.isoformat()+"Z")
                for h in history]
    spec = json.loads(row.spec)
    result = dict(**library.summary(row, dept), active=row.id == active_id, versions=versions, spec=spec)
    if kind == "definitions":
        linked = library.reports(db, actor, row.department_id, spec, period, cutoff) if row.id == active_id else []
        report_governance.mark_disputes(db, linked, period)
        for c in spec["clauses"]:
            c.pop("items")  # Expose only currently authorized, date-specific links.
        result["reports"] = linked
    elif not row.retirement:
        result["bindings"] = _bindings(db, actor, row, spec, mismatchOnly, offset, limit)
        if kind == "standards" and spec["codeTable"]:
            stmt = library.effective(actor, tenant, "codes", period, cutoff, row.department_id)
            result["dictionaryId"] = db.scalar(stmt.with_only_columns(Version.id).where(
                Version.code == spec["codeTable"]))
        if kind == "codes":
            previous = db.scalar(visible.where(library.identity(row), Version.version < row.version)
                                 .order_by(Version.version.desc()).limit(1))
            if previous:
                result["previousVersion"] = previous.version
                result["previousValues"] = [] if previous.retirement else json.loads(previous.spec)["values"]
    return envelope(result)


class Draft(Input):
    departmentId: ID
    baseVersionId: ID | None = None
    spec: ReferenceSpec


class Change(Input):
    revision: Revision
    spec: ReferenceSpec


class Step(Input):
    revision: Revision
    action: Literal["submit", "reject", "approve", "publish"]
    note: str = Field(default="", max_length=1000)


def _serialize(v):
    return dict(id=v.id, departmentId=v.department_id, spec=json.loads(v.spec), status=v.status,
                version=v.version, revision=v.revision, authorId=v.author_id, reviewerId=v.reviewer_id,
                publisherId=v.publisher_id, reviewNote=v.review_note, events=json.loads(v.events))


@admin_router.get("")
def versions(departmentId: ID, kind: Kind, actor: Actor, db: DB, q: Search = "", status: Search = "",
             offset: Offset = 0, limit: Limit = 20):
    member = membership(db, actor)
    if departmentId not in allowed_departments(db, actor):
        raise HTTPException(404, "部门不可用")
    base = select(Version).where(Version.tenant_id == member.tenant_id, Version.kind == kind,
                                 Version.department_id == departmentId)
    stmt = _search(base, q)
    if status:
        stmt = stmt.where(Version.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = list(db.scalars(stmt.order_by(Version.code, Version.version.desc()).offset(offset).limit(limit)))
    latest = dict(db.execute(base.where(Version.code.in_([v.code for v in rows]))
                             .with_only_columns(Version.code, func.max(Version.version))
                             .group_by(Version.code)).all())
    return dict(code="OK", total=total, data=[_serialize(v) | dict(latest=v.version == latest[v.code]) for v in rows])


@admin_router.get("/sources")
def sources(departmentId: ID, kind: Literal["codes", "definitions"], period: date, actor: Actor, db: DB,
            q: Search = "", offset: Offset = 0, limit: Limit = 20):
    """Resolve the dependencies an editor can see under their current department and effective date."""
    check_action(db, actor, membership(db, actor), departmentId, "author")
    if kind == "codes":
        result = directory(kind, period, actor, db, q=q, departmentId=departmentId, offset=offset, limit=limit)
        fields = ("code", "name", "version")
    else:
        result = report_service.search(db, actor, period, q, department_ids=(departmentId,), limit=limit, offset=offset)
        fields = ("reportCode", "reportName", "itemCode", "name", "position", "version", "underReview")
    return dict(code="OK", total=result["total"], data=[{key: row[key] for key in fields} for row in result["data"]])


@admin_router.get("/{version_id}/previous")
def previous_version(version_id: ID, actor: Actor, db: DB):
    member = membership(db, actor)
    row = db.scalar(select(Version).where(Version.id == version_id, Version.tenant_id == member.tenant_id,
                                          Version.department_id.in_(allowed_departments(db, actor))))
    if not row:
        raise HTTPException(404, "版本不可用")
    previous = db.scalar(select(Version).where(library.identity(row), Version.version < row.version,
                                               Version.status == "PUBLISHED").order_by(Version.version.desc()))
    return envelope(_serialize(previous) if previous else None)


def _save(db, actor, row, action, note=""):
    row.revision += 1
    event = dict(action=action, actor=actor.id, revision=row.revision, note=note,
                 at=auth_sessions.now().isoformat()+"Z")
    row.events = json.dumps([*json.loads(row.events), event], ensure_ascii=False)
    audit(db, actor, "REFERENCE_" + action.upper(), row.id, row.tenant_id)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "版本已变化，请重新加载") from None
    result = _serialize(row) | {"latest": True}
    commit(db)
    return envelope(result)


def _apply(row, spec, prior):
    if (spec.kind, spec.code) != (row.kind, row.code):
        raise HTTPException(409, "版本类别和编号不可更改")
    if spec.retirement and (not prior or prior.retirement):
        raise HTTPException(409, "仅可废止已发布且未废止的版本")
    if prior and spec.validFrom < prior.valid_from:
        raise HTTPException(409, "新版本不能早于上一版生效日")
    if prior and not spec.reason:
        raise HTTPException(422, "修订或废止请填写变更原因")
    if spec.retirement:
        # A retirement notice cannot introduce unapproved fields or changed clause wording.
        spec = ReferenceSpec.model_validate(json.loads(prior.spec) | {
            "validFrom": spec.validFrom, "validTo": None, "reason": spec.reason,
            "retirement": True, "source": spec.source})
    library.assign(row, spec)


@admin_router.post("")
def create(body: Draft, actor: Actor, db: DB):
    member = membership(db, actor, write=True)
    check_action(db, actor, member, body.departmentId, "author")
    spec = body.spec
    row = Version(id=str(uuid4()), tenant_id=member.tenant_id, department_id=body.departmentId,
                  kind=spec.kind, code=spec.code, status="DRAFT", author_id=actor.id,
                  revision=0, review_note="", events="[]")
    prior = db.scalar(select(Version).where(library.identity(row)).order_by(Version.version.desc()))
    if (prior and (prior.status != "PUBLISHED" or prior.id != body.baseVersionId)
            or (not prior and body.baseVersionId)):
        raise HTTPException(409, "请基于同一编号的最新发布版本修订，或继续编辑未发布版本")
    row.version = prior.version + 1 if prior else 1
    _apply(row, spec, prior)
    db.add(row)
    return _save(db, actor, row, "create")


def _locked(db, actor, version_id, action, revision):
    member = membership(db, actor, write=True)
    row = db.scalar(select(Version).where(Version.tenant_id == member.tenant_id, Version.id == version_id)
                    .execution_options(populate_existing=True))
    if not row:
        raise HTTPException(404, "版本不可用")
    check_action(db, actor, member, row.department_id, action)
    if ((action == "author" and row.author_id != actor.id)
            or (action == "review" and row.author_id == actor.id)
            or (action == "publish" and actor.id in (row.author_id, row.reviewer_id))):
        raise HTTPException(403, "仅原编制人可修改草稿，编制、复核和发布须由不同人员完成")
    if row.revision != revision:
        raise HTTPException(409, "版本已被更新，请刷新")
    return row


@admin_router.put("/{version_id}")
def edit(version_id: ID, body: Change, actor: Actor, db: DB):
    row = _locked(db, actor, version_id, "author", body.revision)
    if row.status not in ("REJECTED", "DRAFT"):
        raise HTTPException(409, "只有草稿或退回状态可编辑")
    prior = db.scalar(select(Version).where(library.identity(row), Version.version == row.version - 1))
    _apply(row, body.spec, prior)
    row.status, row.reviewer_id, row.review_note = "DRAFT", None, ""
    return _save(db, actor, row, "edit")


STEPS = {"submit": ("author", "DRAFT", "PENDING_REVIEW"), "reject": ("review", "PENDING_REVIEW", "REJECTED"),
         "approve": ("review", "PENDING_REVIEW", "APPROVED"), "publish": ("publish", "APPROVED", "PUBLISHED")}


@admin_router.post("/{version_id}/actions")
def transition(version_id: ID, body: Step, actor: Actor, db: DB):
    action = body.action
    role, source, target = STEPS[action]
    row = _locked(db, actor, version_id, role, body.revision)
    if row.status != source and not (action == "reject" and row.status == "APPROVED"):
        raise HTTPException(409, "当前阶段不允许此操作")
    clean(body.note)
    if role == "review" and len(body.note) < 10:
        raise HTTPException(422, "复核或退回请填写不少于 10 个字的意见")
    if action != "reject":
        library.check_contract(db, actor, row)
    if role == "review":
        row.reviewer_id, row.review_note = actor.id, body.note
    if role == "publish":
        row.publisher_id, row.published_at = actor.id, auth_sessions.now()
    row.status = target
    return _save(db, actor, row, action, body.note)
