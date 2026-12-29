"""Private metadata inquiries with a department-scoped, audited reply loop."""
from datetime import date
import json
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import and_, or_, select

from backend.app.api import scoped_assets, scoped_metrics
from backend.app.api.organization import audit, commit, lock_tenant
from backend.app.api.scoped_reports import Actor, DB, ID, Input, Limit, Offset, Revision
from backend.app.core import access_policy, agent_evidence, scoped_permissions as policy
from backend.app.core.clock import utc_now
from backend.app.db.correction_models import Correction
from backend.app.db.metric_models import MetricIdentity, MetricVersion
from backend.app.db.models import Column, Dataset
from backend.app.db.organization_models import AssetScope, Department


def enabled():
    if not access_policy.corrections_enabled():
        raise HTTPException(404, "纠错功能未开放")


router = APIRouter(tags=["metadata-corrections"], dependencies=[Depends(enabled)])
PORTAL = "/api/v1/scoped/corrections"
ADMIN = "/api/v1/admin/organization/corrections"
Status = Literal["OPEN", "ANSWERED", "CLOSED"]


class Submission(Input):
    kind: Literal["table", "field", "lineage", "standard", "code", "metric"]
    targetId: str = Field(min_length=1, max_length=64)
    departmentId: ID | None = None
    versionId: ID | None = None
    period: date | None = None
    attribute: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=1000)
    proposal: str = Field(min_length=1, max_length=1000)


class Reply(Input):
    revision: Revision
    note: str = Field(min_length=1, max_length=1000)


class Decision(Input):
    revision: Revision
    action: Literal["close", "reopen"]
    note: str = Field(default="", max_length=1000)


def _member(db, actor, write=False):
    enabled()
    member = scoped_assets.scope(db, actor)
    if write:
        tenant = member.tenant_id
        lock_tenant(db, actor, tenant)
        member = scoped_assets.scope(db, actor)
        if member.tenant_id != tenant:
            raise HTTPException(409, "组织已变更，请刷新")
    return member


def _target(db, actor, member, body):
    key = body.targetId
    if body.kind == "metric":
        scoped_metrics.enabled()
        if not body.period or not body.versionId:
            raise HTTPException(422, "请选择统计日和生效版本")
        item = scoped_metrics.detail(key, body.period, actor, db)["data"]
        if item["versionId"] != body.versionId:
            raise HTTPException(409, "指标版本已变更")
        return (db.get(MetricIdentity, key).department_id, None,
                f'{item["code"]} · {item["name"]} · v{item["version"]} · {body.period}')
    stmt = scoped_assets.query(db, actor)
    if body.kind in ("standard", "code"):
        ref = Column.standard_no if body.kind == "standard" else Column.code_table_no
        stmt = stmt.join(Column, Column.dataset_id == Dataset.asset_id).where(
            ref == key, AssetScope.department_id == body.departmentId)
        if db.scalar(stmt.with_only_columns(Dataset.asset_id).limit(1)):
            return body.departmentId, None, key
    elif body.kind == "field":
        pair = db.execute(stmt.join(Column, Column.dataset_id == Dataset.asset_id)
                          .where(Column.asset_id == key)
                          .with_only_columns(AssetScope.department_id, Dataset.asset_id,
                                             Dataset.table_name, Column.column_name)).one_or_none()
        if pair:
            return pair[0], pair[1], pair[2] + "." + pair[3]
    else:
        pair = db.execute(stmt.where(Dataset.asset_id == key)
                          .with_only_columns(AssetScope.department_id, Dataset.table_name)).one_or_none()
        if pair:
            return pair[0], key, pair[1]
    raise HTTPException(404, "当前对象不可用")


def _visible(db, actor, member, admin):
    t = Correction
    stmt = select(t).where(t.tenant_id == member.tenant_id,
                           t.department_id.in_(policy.readable_departments(actor.id, member.tenant_id)))
    if admin:
        departments = policy.correction_departments(db, actor.id)
        if not departments:
            raise HTTPException(403, "需要同部门的资产维护权限")
        stmt = stmt.where(t.department_id.in_(departments))
    else:
        stmt = stmt.where(t.author_id == actor.id)

    # Recheck the current owner and live reference even for old or closed tickets.
    live = (select(Dataset.asset_id).join(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
            .where(AssetScope.tenant_id == t.tenant_id, AssetScope.department_id == t.department_id,
                   Dataset.owner_tenant_id == t.tenant_id, Dataset.status == "ONLINE").correlate(t))
    bound = live.join(Column, Column.dataset_id == Dataset.asset_id)
    visible = [
        and_(t.kind.in_(("table", "lineage")), live.where(Dataset.asset_id == t.target_id).exists()),
        and_(t.kind == "field", bound.where(Dataset.asset_id == t.dataset_id, Column.asset_id == t.target_id).exists()),
        and_(t.kind == "standard", bound.where(Column.standard_no == t.target_id).exists()),
        and_(t.kind == "code", bound.where(Column.code_table_no == t.target_id).exists()),
    ]
    if access_policy.metrics_enabled():
        metric = (select(MetricIdentity.id).join(MetricVersion, MetricVersion.metric_id == MetricIdentity.id)
                  .where(MetricIdentity.tenant_id == t.tenant_id, MetricIdentity.department_id == t.department_id,
                         MetricIdentity.id == t.target_id, MetricVersion.status == "PUBLISHED"))
        visible.append(and_(t.kind == "metric", metric.exists()))
    return stmt.where(or_(*visible)).execution_options(populate_existing=True)


def _view(row, uid, admin):
    return dict(id=row.id, kind=row.kind, targetId=row.target_id, departmentId=row.department_id,
                attribute=row.attribute, description=row.description, proposal=row.proposal,
                label=row.label, revision=row.revision, status=row.status, updatedAt=row.updated_at.isoformat()+"Z",
                events=json.loads(row.events), canReply=admin and row.author_id != uid and row.status == "OPEN")


def _page(db, actor, status, limit, offset, admin):
    stmt = _visible(db, actor, _member(db, actor), admin)
    if status:
        stmt = stmt.where(Correction.status == status)
    rows = db.scalars(stmt.order_by(Correction.updated_at.desc(), Correction.id)
                      .offset(offset).limit(limit+1)).all()
    names = dict(db.execute(select(Department.id, Department.name).where(
        Department.tenant_id == rows[0].tenant_id,
        Department.id.in_({row.department_id for row in rows[:limit]}))).all()) if rows else {}
    return {"code": "OK", "data": [_view(row, actor.id, admin) | {"departmentName": names.get(row.department_id)}
                                    for row in rows[:limit]],
            "nextOffset": offset+limit if len(rows) > limit else None}


@router.get(PORTAL)
def mine(actor: Actor, db: DB, status: Status | None = None, limit: Limit = 20, offset: Offset = 0):
    return _page(db, actor, status, limit, offset, False)


@router.get(ADMIN)
def inbox(actor: Actor, db: DB, status: Status | None = None, limit: Limit = 20, offset: Offset = 0):
    return _page(db, actor, status, limit, offset, True)


def _record(db, actor, row, action, note):
    now = utc_now()
    event = dict(action=action, note=agent_evidence.clean(note), at=now.isoformat()+"Z")
    row.events = json.dumps(json.loads(row.events) + [event], ensure_ascii=False)
    row.updated_at, row.revision = now, row.revision + 1
    row.status = {"reply": "ANSWERED", "close": "CLOSED", "reopen": "OPEN", "submit": "OPEN"}[action]
    db.add(row)
    audit(db, actor, "CORRECTION_" + action.upper(), row.id, row.tenant_id)
    result = _view(row, actor.id, action == "reply")
    commit(db)
    return {"code": "OK", "data": result}


@router.post(PORTAL, status_code=201)
def submit(body: Submission, actor: Actor, db: DB):
    agent_evidence.clean([body.attribute, body.description, body.proposal])
    member = _member(db, actor, True)
    department, dataset, label = _target(db, actor, member, body)
    row = Correction(id=str(uuid4()), tenant_id=member.tenant_id, department_id=department,
                     author_id=actor.id, kind=body.kind, target_id=body.targetId, dataset_id=dataset,
                     label=label, attribute=body.attribute, description=body.description,
                     proposal=body.proposal, revision=0, events="[]")
    return _record(db, actor, row, "submit", "")


def _transition(db, actor, key, revision, admin):
    # The tenant writer lock covers the authorization read, revision check and audit write.
    stmt = _visible(db, actor, _member(db, actor, True), admin)
    row = db.scalar(stmt.where(Correction.id == key))
    if not row:
        raise HTTPException(404, "工单不可用")
    if admin and row.author_id == actor.id:
        raise HTTPException(403, "不能答复自己提交的工单")
    if row.revision != revision or row.status != ("OPEN" if admin else "ANSWERED"):
        raise HTTPException(409, "工单已更新，请刷新")
    return row


@router.post(ADMIN+"/{key}/reply")
def reply(key: ID, body: Reply, actor: Actor, db: DB):
    row = _transition(db, actor, key, body.revision, True)
    return _record(db, actor, row, "reply", body.note)


@router.post(PORTAL+"/{key}/decision")
def decide(key: ID, body: Decision, actor: Actor, db: DB):
    if body.action == "reopen" and not body.note:
        raise HTTPException(422, "请说明异议")
    row = _transition(db, actor, key, body.revision, False)
    return _record(db, actor, row, body.action, body.note)
