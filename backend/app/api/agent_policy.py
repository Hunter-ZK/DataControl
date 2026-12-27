"""Organization administrators manage metadata projections. No prompts, SQL or raw metadata in audit."""
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.api import organization as org
from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.core import agent_policy as policy, auth_sessions, scoped_permissions as scoped
from backend.app.db.agent_policy_models import AgentClassification, AgentException, AgentProfileVersion, AgentToolGrant
from backend.app.db.models import Column, User
from backend.app.db.organization_models import Membership

router = APIRouter(prefix="/api/v1/admin/organization/tenants/{tenant_id}/agent-policy", tags=["organization"])
DEPT = "/departments/{department_id}"
MEMBER = DEPT + "/members/{uid}"


class Tools(org.Input):
    tools: list[str] = Field(max_length=len(policy.TOOLS))
    expiresAt: AwareDatetime | None = None
    revision: str | None = Field(max_length=36)


class Asset(org.Input):
    datasetId: str = Field(min_length=1, max_length=32)
    fieldId: str = Field(default="", max_length=40)
    revision: str | None = Field(max_length=36)


class Classification(Asset):
    level: Literal["unclassified", "business", "technical", "restricted"]


class ExceptionRequest(Asset):
    expiresAt: AwareDatetime


class Decision(org.Input):
    action: Literal["approve", "reject", "revoke"]


class Template(org.Input):
    key: str
    baseVersion: int = Field(ge=1)
    restoreVersion: int | None = Field(default=None, ge=1)
    focus: str | None = None
    layout: str | None = None
    exampleKey: str | None = None


def _check(db, actor, tenant_id, department_id=None, uid=None, *, write=False):
    if not policy.enabled():
        raise HTTPException(404, "Agent 策略尚未启用")
    org.tenant(db, actor, tenant_id, write=write)
    if department_id is not None:
        org.department(db, tenant_id, department_id)
    if uid is not None:
        member = db.get(Membership, uid, populate_existing=True)
        if not member or member.tenant_id != tenant_id:
            raise HTTPException(404, "账户不存在")
        if write and not org.platform(actor) and (uid == actor.id or scoped.allowed_in(db, uid, tenant_id, "org:manage")):
            raise HTTPException(403, "单位管理员的权限须由平台管理员维护")


def _save(db, actor, tenant_id, action, key):
    org.audit(db, actor, "AGENT_" + action, key, tenant_id)
    org.commit(db)
    return org.result({"id": key})


def _utc(stamp):
    return stamp.isoformat() + "Z" if stamp else None


def _expiry(stamp: datetime, days: int):
    value = stamp.astimezone(UTC).replace(tzinfo=None)
    now = auth_sessions.now()
    if not now < value <= now + timedelta(days=days):
        raise HTTPException(422, f"请选择未来 {days} 天内的到期时间")
    return value


def _version(row, expected):
    if (row.revision if row else None) != expected:
        raise HTTPException(409, "配置已变化，请刷新后重新核对")


@router.get("")
def configuration(tenant_id: str, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    org.tenant(db, actor, tenant_id)
    if not policy.enabled():
        return org.result({"enabled": False})
    p = AgentProfileVersion
    history = db.scalars(select(p).where(p.tenant_id == tenant_id).order_by(p.profile, p.version.desc()))
    return org.result({"enabled": True, "actorId": actor.id, "tools": policy.TOOLS, "levels": policy.LEVELS,
                       "focus": policy.FOCUS, "layouts": policy.LAYOUT, "examples": policy.EXAMPLES,
                       "profiles": policy.profiles(db, tenant_id),
                       "history": [dict(policy.profile_view(r.profile, r), id=r.id, status=r.status,
                                        authorId=r.author_id, reviewerId=r.reviewer_id, restoredFrom=r.restored_from)
                                   for r in history]})


@router.get(MEMBER)
def preview(tenant_id: str, department_id: str, uid: int, actor: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    _check(db, actor, tenant_id, department_id, uid)
    state = policy.access(db, uid, tenant_id, department_id)
    grant = db.get(AgentToolGrant, (tenant_id, department_id, uid))
    x = AgentException
    rows = db.scalars(select(x).where(x.tenant_id == tenant_id, x.department_id == department_id, x.user_id == uid)
                      .order_by(x.expires_at.desc()))
    now = auth_sessions.now()
    return org.result({"departmentId": department_id, "userId": uid, "effective": state,
                       "sources": scoped.agent_sources(db, uid, tenant_id, department_id),
                       "configured": [k for k in policy.TOOLS if grant and k in grant.tools.split(",")],
                       "expiresAt": _utc(grant.expires_at) if grant else None,
                       "revision": grant.revision if grant else None,
                       "exceptions": [{"id": r.id, "authorId": r.author_id, "reviewerId": r.reviewer_id,
                                       "datasetId": r.dataset_id, "fieldId": r.field_id, "expiresAt": _utc(r.expires_at),
                                       "status": "expired" if r.expires_at <= now and r.status in ("pending", "approved")
                                       else r.status} for r in rows]})


@router.put(MEMBER)
def configure(tenant_id: str, department_id: str, uid: int, body: Tools,
              actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _check(db, actor, tenant_id, department_id, uid, write=True)
    tools = set(body.tools)
    if not tools <= policy.TOOLS.keys() or len(tools) != len(body.tools):
        raise HTTPException(422, "仅可选择目录中的独立操作")
    if tools & {"lineage", "sql_generate", "sql_validate"} and "technical" not in tools:
        raise HTTPException(422, "血缘和 SQL 操作需要技术结构权限")
    row = db.get(AgentToolGrant, (tenant_id, department_id, uid), populate_existing=True)
    _version(row, body.revision)
    if not row:
        row = AgentToolGrant(tenant_id=tenant_id, department_id=department_id, user_id=uid)
        db.add(row)
    row.tools, row.revision = ",".join(k for k in policy.TOOLS if k in tools), str(uuid4())
    row.expires_at = _expiry(body.expiresAt, 366) if tools and body.expiresAt else None
    return _save(db, actor, tenant_id, "TOOLS_SET" if tools else "TOOLS_REVOKE", f"{uid}@{department_id}")


def _asset(db, tenant_id, dept, dataset, field=""):
    stmt = policy.scoped_datasets(tenant_id, dept).subquery()
    if (not db.scalar(select(stmt.c.asset_id).where(stmt.c.asset_id == dataset))
            or (field and not db.scalar(select(Column.asset_id).where(
                Column.dataset_id == dataset, Column.asset_id == field)))):
        raise HTTPException(404, "对象不可用")


@router.get(DEPT + "/classifications")
def classifications(tenant_id: str, department_id: str, datasetId: str = "", actor: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    _check(db, actor, tenant_id, department_id)
    c = AgentClassification
    rows = select(c).where(c.tenant_id == tenant_id, c.department_id == department_id)
    if datasetId:
        _asset(db, tenant_id, department_id, datasetId)
        rows = rows.where(c.dataset_id == datasetId, c.field_id != "")
        ids = db.scalars(select(Column.asset_id).where(Column.dataset_id == datasetId)
                         .order_by(Column.ordinal_no, Column.asset_id))
    else:
        rows = rows.where(c.field_id == "")
        ids = sorted(db.scalars(policy.scoped_datasets(tenant_id, department_id)))
    levels = {r.field_id or r.dataset_id: r for r in db.scalars(rows)}
    return org.result([{"datasetId": datasetId or key, "fieldId": key if datasetId else "",
                        "level": levels[key].level if key in levels else "unclassified",
                        "revision": levels[key].revision if key in levels else None} for key in ids])


@router.put(DEPT + "/classifications")
def classify(tenant_id: str, department_id: str, body: Classification,
             actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _check(db, actor, tenant_id, department_id, write=True)
    _asset(db, tenant_id, department_id, body.datasetId, body.fieldId)
    row = db.get(AgentClassification, (tenant_id, department_id, body.datasetId, body.fieldId), populate_existing=True)
    _version(row, body.revision)
    if row and row.level == "restricted":
        raise HTTPException(409, "受限项不可直接降级，请通过独立审批管理限时访问")
    if not row:
        row = AgentClassification(tenant_id=tenant_id, department_id=department_id,
                                  dataset_id=body.datasetId, field_id=body.fieldId)
        db.add(row)
    row.level, row.revision = body.level, str(uuid4())
    return _save(db, actor, tenant_id, "CLASSIFY_" + body.level.upper(), body.fieldId or body.datasetId)


@router.post(MEMBER + "/exceptions", status_code=201)
def request_exception(tenant_id: str, department_id: str, uid: int, body: ExceptionRequest,
                      actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _check(db, actor, tenant_id, department_id, uid, write=True)
    _asset(db, tenant_id, department_id, body.datasetId, body.fieldId)
    row = db.get(AgentClassification, (tenant_id, department_id, body.datasetId, body.fieldId))
    _version(row, body.revision)
    if not row or row.level != "restricted" or actor.id == uid:
        raise HTTPException(422, "只可为其他用户申请受限对象")
    key = str(uuid4())
    db.add(AgentException(id=key, tenant_id=tenant_id, department_id=department_id, user_id=uid,
                          dataset_id=row.dataset_id, field_id=row.field_id, classification_revision=row.revision,
                          author_id=actor.id, status="pending", expires_at=_expiry(body.expiresAt, 90)))
    return _save(db, actor, tenant_id, "RESTRICTED_REQUEST", key)


@router.post(MEMBER + "/exceptions/{key}")
def decide_exception(tenant_id: str, department_id: str, uid: int, key: str, body: Decision,
                     actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _check(db, actor, tenant_id, department_id, uid, write=True)
    row = db.get(AgentException, key, populate_existing=True)
    if not row or (row.tenant_id, row.department_id, row.user_id) != (tenant_id, department_id, uid):
        raise HTTPException(404, "申请不存在")
    if body.action == "revoke" and row.status in ("pending", "approved"):
        row.status = "revoked"
    elif body.action != "revoke" and row.status == "pending" and row.expires_at > auth_sessions.now():
        if actor.id in (uid, row.author_id):
            raise HTTPException(403, "请由独立的管理员复核")
        _asset(db, tenant_id, department_id, row.dataset_id, row.field_id)
        _version(db.get(AgentClassification, (tenant_id, department_id, row.dataset_id, row.field_id)),
                 row.classification_revision)
        row.status = "approved" if body.action == "approve" else "rejected"
        row.reviewer_id = actor.id
    else:
        raise HTTPException(409, "申请已处理或已过期")
    return _save(db, actor, tenant_id, "RESTRICTED_" + row.status.upper(), key)


@router.post("/profiles", status_code=201)
def propose(tenant_id: str, body: Template, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _check(db, actor, tenant_id, write=True)
    if body.key not in policy.DEFAULTS:
        raise HTTPException(422, "请选择已有岗位")
    p = AgentProfileVersion
    rows = db.scalars(select(p).where(p.tenant_id == tenant_id, p.profile == body.key)).all()
    published = {r.version: r for r in rows if r.status == "published"}
    current = max(published, default=1)
    if current != body.baseVersion or any(r.status == "pending" for r in rows):
        raise HTTPException(409, "岗位已更新或已有待审版本")
    focus, layout, example = body.focus, body.layout, body.exampleKey
    if body.restoreVersion is not None:
        previous = body.restoreVersion
        if previous >= current or (previous != 1 and previous not in published):
            raise HTTPException(422, "仅可回退至已发布的历史版本")
        item = policy.profile_view(body.key, published.get(previous))
        focus, layout, example = item["focus"], item["layout"], item["exampleKey"]
    if focus not in policy.FOCUS or layout not in policy.LAYOUT or example not in policy.EXAMPLES:
        raise HTTPException(422, "请使用已审核的指令和样例片段")
    key = str(uuid4())
    db.add(p(id=key, tenant_id=tenant_id, profile=body.key, version=max((r.version for r in rows), default=1) + 1,
             base_version=current, restored_from=body.restoreVersion, focus=focus, layout=layout,
             example=example, author_id=actor.id, status="pending"))
    return _save(db, actor, tenant_id, "PROFILE_RESTORE_REQUEST" if body.restoreVersion else "PROFILE_REQUEST", key)


@router.post("/profiles/{key}")
def review(tenant_id: str, key: str, body: Decision, actor: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    _check(db, actor, tenant_id, write=True)
    p = AgentProfileVersion
    row = db.get(p, key, populate_existing=True)
    if not row or row.tenant_id != tenant_id:
        raise HTTPException(404, "申请不存在")
    current = db.scalar(select(func.max(p.version)).where(p.tenant_id == tenant_id, p.profile == row.profile,
                                                         p.status == "published")) or 1
    if body.action == "revoke" or row.status != "pending" or current != row.base_version:
        raise HTTPException(409, "版本已变更，请重新核对")
    if actor.id == row.author_id:
        raise HTTPException(403, "提交人不可审批自己的指令")
    row.reviewer_id = actor.id
    publish = body.action == "approve"
    row.status = "published" if publish else "rejected"
    return _save(db, actor, tenant_id, "PROFILE_PUBLISH" if publish else "PROFILE_REJECT", key)
