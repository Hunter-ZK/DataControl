"""Department-scoped metadata for reusable, versioned fixed-report results."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from backend.app.api.organization import audit, commit
from backend.app.api.scoped_knowledge import allowed_departments, check_action, envelope, membership, scoped_assets
from backend.app.api.scoped_reports import Actor, DB, ID, Input, Limit, Offset, Revision
from backend.app.core import access_policy, auth_sessions, metric_registry as registry
from backend.app.core.metric_contract import MetricSpec, ReuseNeed, assess
from backend.app.db.metric_models import MetricIdentity as Metric, MetricVersion as Version, ResultBinding
from backend.app.db.models import Dataset


def enabled():
    if not access_policy.metrics_enabled():
        raise HTTPException(404, "指标库未启用")


router = APIRouter(prefix="/api/v1/scoped/metrics", tags=["metrics"], dependencies=[Depends(enabled)])
admin_router = APIRouter(prefix="/api/v1/admin/organization/metrics", tags=["metric-governance"],
                         dependencies=[Depends(enabled)])
Search = Annotated[str, Query(max_length=128)]


class Assessment(ReuseNeed):
    versionId: ID


class Draft(Input):
    departmentId: ID
    spec: MetricSpec
    baseVersionId: ID | None = None


class Edit(Input):
    spec: MetricSpec
    revision: Revision


class Transition(Input):
    revision: Revision
    action: Literal["submit", "approve", "reject", "publish", "withdraw"]
    note: str = Field(default="", max_length=2000)


@router.get("")
def browse(period: date, actor: Actor, db: DB, q: Search = "", topic: Search = "",
           kind: Literal["BASE", "DERIVED", "COMPOSITE", ""] = "", offset: Offset = 0, limit: Limit = 30,
           datasetId: ID | None = None, reportVersionId: ID | None = None):
    return registry.project(db, actor, membership(db, actor), period, q=q, topic=topic, kind=kind,
                            offset=offset, limit=limit, dataset_id=datasetId, report_id=reportVersionId)


@router.get("/{metric_id}")
def detail(metric_id: ID, period: date, actor: Actor, db: DB):
    items = registry.project(db, actor, membership(db, actor), period, metric_id=metric_id)["data"]
    if not items:
        raise HTTPException(404, "没有可见的生效指标")
    return envelope(items[0])


@router.post("/{metric_id}/assess")
def assessment(metric_id: ID, body: Assessment, actor: Actor, db: DB):
    item = detail(metric_id, body.period, actor, db)["data"]
    if item["versionId"] != body.versionId or item["underReview"]:
        registry.conflict("当前口径已变化或有待核定事项，请刷新指标。")
    spec = MetricSpec.model_validate_json(db.get(Version, item["versionId"]).spec)
    return envelope([r.model_dump(mode="json") | assess(spec, r, body) for r in spec.results])


def _department(db, actor, dept):
    member = membership(db, actor)
    if dept not in allowed_departments(db, actor):
        raise HTTPException(404, "部门不可用")
    return member.tenant_id


def _display(db, rows):
    if not rows:
        return []
    keys = [v.id for _, v in rows]
    visible = registry.visible_bindings(rows[0][0].tenant_id, {m.department_id for m, _ in rows})
    bindings = {(b.version_id, b.ordinal): dict(tableName=table, columnName=column, bizName=biz or "")
                for b, _, biz, table, column, _ in db.execute(visible.where(ResultBinding.version_id.in_(keys)))}
    data = []
    for metric, row in rows:
        spec = MetricSpec.model_validate_json(row.spec).model_dump(mode="json")
        for i, r in enumerate(spec["results"]):
            if (row.id, i) in bindings:
                r.update(bindings[row.id, i])
            else:
                r.update(datasetId="", columnId="", tableName="结果字段已失效，请重新选择", columnName="", bizName="")
        data.append(dict(**spec, id=metric.id, versionId=row.id, departmentId=metric.department_id,
                         version=row.version, status=row.status, revision=row.revision, authorId=row.author_id,
                         reviewerId=row.reviewer_id, publisherId=row.publisher_id, reviewNote=row.review_note))
    return data


@admin_router.get("")
def versions(departmentId: ID, actor: Actor, db: DB, limit: Limit = 50, offset: Offset = 0):
    tenant = _department(db, actor, departmentId)
    stmt = (select(Metric, Version).join(Version, Metric.id == Version.metric_id)
            .where(Metric.tenant_id == tenant, Metric.department_id == departmentId))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = list(db.execute(stmt.order_by(Metric.code, Version.version.desc()).offset(offset).limit(limit)))
    return dict(code="OK", total=total, data=_display(db, rows))


@admin_router.get("/assets")
def assets(departmentId: ID, actor: Actor, db: DB, q: Search = "", limit: Limit = 50, offset: Offset = 0):
    tenant = _department(db, actor, departmentId)
    stmt = select(Dataset).where(Dataset.layer_code == "ADS",
                                 Dataset.asset_id.in_(scoped_assets(tenant, {departmentId})))
    if q.strip():
        stmt = stmt.where(or_(Dataset.table_name.icontains(q.strip(), autoescape=True),
                              Dataset.biz_name.icontains(q.strip(), autoescape=True)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.options(selectinload(Dataset.columns)).order_by(Dataset.table_name, Dataset.asset_id)
                      .offset(offset).limit(limit))
    return dict(code="OK", total=total, data=[
        dict(datasetId=d.asset_id, tableName=d.table_name, bizName=d.biz_name, columns=[
            dict(columnId=c.asset_id, columnName=c.column_name, cnName=c.cn_name or "") for c in d.columns])
        for d in rows])


def _save(db, actor, action, identity, row):
    audit(db, actor, "METRIC_" + action.upper(), row.id, identity.tenant_id)
    db.flush()
    result = _display(db, [(identity, row)])[0]
    commit(db)
    return envelope(result)


@admin_router.post("")
def create(body: Draft, actor: Actor, db: DB):
    member = membership(db, actor, write=True)
    check_action(db, actor, member, body.departmentId, "author")
    identity, row = registry.draft(db, actor, member, body.departmentId, body.spec, body.baseVersionId)
    return _save(db, actor, "create", identity, row)


def _locked(db, actor, version_id, action, revision):
    member = membership(db, actor, write=True)
    found = db.execute(select(Metric, Version).join(Version, Version.metric_id == Metric.id)
                       .where(Metric.tenant_id == member.tenant_id, Version.id == version_id)
                       .execution_options(populate_existing=True)).one_or_none()
    if not found:
        raise HTTPException(404, "指标版本不可用")
    identity, row = found
    check_action(db, actor, member, identity.department_id, action)
    if ((action == "author" and actor.id != row.author_id) or (action == "review" and actor.id == row.author_id)
            or (action == "publish" and actor.id in (row.author_id, row.reviewer_id))):
        raise HTTPException(403, "仅编制人可编辑送审，编制、审核、发布需要三人分离。")
    if row.revision != revision:
        registry.conflict("其他人已修改该版本，请刷新。")
    return identity, row


@admin_router.put("/{version_id}")
def edit(version_id: ID, body: Edit, actor: Actor, db: DB):
    identity, row = _locked(db, actor, version_id, "author", body.revision)
    if row.status not in ("DRAFT", "REJECTED"):
        registry.conflict("仅草稿和退回版本可编辑。")
    registry.bind(db, actor, identity, row, body.spec)
    row.status, row.review_note, row.reviewer_id = "DRAFT", "", None
    row.revision += 1
    return _save(db, actor, "edit", identity, row)


_STEPS = {
    "submit": ("author", "DRAFT", "PENDING_REVIEW"),
    "approve": ("review", "PENDING_REVIEW", "APPROVED"),
    "reject": ("review", "PENDING_REVIEW", "REJECTED"),
    "publish": ("publish", "APPROVED", "PUBLISHED"),
    "withdraw": ("publish", "PUBLISHED", "WITHDRAWN"),
}


@admin_router.post("/{version_id}/actions")
def transition(version_id: ID, body: Transition, actor: Actor, db: DB):
    role, current, target = _STEPS[body.action]
    identity, row = _locked(db, actor, version_id, role, body.revision)
    if row.status != current and not (row.status == "APPROVED" and body.action == "reject"):
        registry.conflict("当前状态不允许执行此操作。")
    if body.action in ("approve", "reject", "withdraw") and len(body.note) < 10:
        raise HTTPException(422, "请填写至少十个字符的审核意见或撤回原因。")
    if body.action in ("submit", "approve", "publish"):
        registry.bind(db, actor, identity, row, MetricSpec.model_validate_json(row.spec), verify=True)
    if role == "review":
        row.reviewer_id, row.review_note = actor.id, body.note
    if body.action == "publish":
        row.publisher_id, row.published_at = actor.id, auth_sessions.now()
    if body.action == "withdraw":
        row.review_note = body.note
    row.revision += 1
    row.status = target
    return _save(db, actor, body.action, identity, row)
