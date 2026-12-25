"""Scoped synthetic business-rule governance, not connected to Agent or global rules."""
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.api.organization import audit, commit, lock_tenant
from backend.app.core import access_policy, auth_sessions, scoped_permissions as policy
from backend.app.db.models import Dataset, User
from backend.app.db.organization_models import AssetScope, Department, ScopedKnowledgeRule as Rule

router = APIRouter(prefix="/api/v1/admin/organization/knowledge", tags=["scoped-knowledge"])


def membership(db, actor, *, write=False):
    if not access_policy.scoped_pilot() or actor.role != "SCOPED":
        raise HTTPException(403, "Scoped knowledge account required")
    member = policy.active_membership(db, actor.id)
    if not member or member.must_change_password:
        raise HTTPException(403, "Active membership required")
    if write:
        lock_tenant(db, actor, member.tenant_id)
        # Revocation and authorization are rechecked under the writer lock.
        if not auth_sessions.live_user(db, getattr(actor, "_auth_session_digest", None)):
            raise HTTPException(401, "Session revoked")
        db.refresh(member)
        member = policy.active_membership(db, actor.id)
        if not member or member.must_change_password:
            raise HTTPException(403, "Active membership required")
    return member


def allowed_departments(db, actor):
    return policy.knowledge_departments(db, actor.id)


def check_action(db, actor, member, dept, action):
    if dept not in allowed_departments(db, actor):
        raise HTTPException(404, "Department not found")
    if not policy.allowed_in(db, actor.id, member.tenant_id, "knowledge:" + action, dept):
        raise HTTPException(403, "Knowledge action not authorized")


def scoped_assets(tenant, departments):
    return (select(AssetScope.dataset_id)
            .join(Dataset, Dataset.asset_id == AssetScope.dataset_id)
            .where(AssetScope.tenant_id == tenant, Dataset.owner_tenant_id == tenant, Dataset.status == "ONLINE",
                   AssetScope.department_id.in_(departments)))


def serialize(row):
    return {"id": row.id, "departmentId": row.department_id, "datasetId": row.dataset_id,
            "code": row.code, "version": row.version, "revision": row.revision,
            "name": row.name, "content": row.content, "status": row.status,
            "authorId": row.author_id, "reviewerId": row.reviewer_id, "publisherId": row.publisher_id,
            "reviewNote": row.review_note, "updatedAt": row.updated_at.isoformat() + "Z"}


def envelope(data):
    return {"code": "OK", "data": data}


def check_asset(db, tenant, dept, dataset_id):
    if db.scalar(scoped_assets(tenant, {dept}).where(AssetScope.dataset_id == dataset_id)) is None:
        raise HTTPException(404, "Asset not found")


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    departmentId: str = Field(min_length=1, max_length=36)
    datasetId: str = Field(min_length=1, max_length=32)
    code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")
    name: str = Field(min_length=2, max_length=200)
    content: str = Field(min_length=8, max_length=20000)


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: int = Field(ge=1)
    name: str = Field(min_length=2, max_length=200)
    content: str = Field(min_length=8, max_length=20000)


class Transition(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: int = Field(ge=1)
    action: Literal["submit", "approve", "reject", "publish"]
    note: str = Field(default="", max_length=2000)


@router.get("/context")
def context(actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    member = membership(db, actor)
    departments = allowed_departments(db, actor)
    if not departments:
        raise HTTPException(403, "Knowledge management not authorized")
    entries = set(policy.grants(db, actor.id))
    rows = db.scalars(select(Department).where(Department.tenant_id == member.tenant_id,
                                               Department.id.in_(departments)).order_by(Department.name))
    return envelope({"userId": actor.id, "metricsEnabled": access_policy.metrics_enabled(), "departments": [
        {"id": d.id, "name": d.name, "actions": sorted(p.removeprefix("knowledge:") for p in policy.KNOWLEDGE_PERMISSIONS
                                                       if (d.id, p) in entries)} for d in rows]})


@router.get("/assets")
def assets(departmentId: str, q: str = Query("", max_length=128),
           offset: int = Query(0, ge=0), actor: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    member = membership(db, actor)
    if departmentId not in allowed_departments(db, actor):
        raise HTTPException(404, "Department not found")
    stmt = select(Dataset).where(Dataset.asset_id.in_(scoped_assets(member.tenant_id, {departmentId})))
    if q:
        stmt = stmt.where(Dataset.table_name.contains(q, autoescape=True) | Dataset.biz_name.contains(q, autoescape=True))
    rows = db.scalars(stmt.order_by(Dataset.asset_id).offset(offset).limit(50))
    return envelope([{"id": r.asset_id, "name": r.biz_name, "tableName": r.table_name} for r in rows])


@router.get("/rules")
def rules(departmentId: str, offset: int = Query(0, ge=0), actor: User = Depends(get_current_user),
          db: Session = Depends(get_db)):
    member = membership(db, actor)
    if departmentId not in allowed_departments(db, actor):
        raise HTTPException(404, "Department not found")
    rows = db.scalars(select(Rule).where(Rule.tenant_id == member.tenant_id, Rule.department_id == departmentId,
                                         Rule.dataset_id.in_(scoped_assets(member.tenant_id, {departmentId})))
                      .order_by(Rule.code, Rule.version.desc()).offset(offset).limit(50))
    return envelope([serialize(r) for r in rows])


@router.post("/rules", status_code=201)
def create(body: Draft, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    member = membership(db, actor, write=True)
    check_action(db, actor, member, body.departmentId, "author")
    check_asset(db, member.tenant_id, body.departmentId, body.datasetId)
    previous = db.scalar(select(Rule).where(Rule.tenant_id == member.tenant_id, Rule.department_id == body.departmentId,
                                             Rule.code == body.code).order_by(Rule.version.desc()).limit(1))
    if previous and (previous.status not in {"PUBLISHED", "REJECTED"} or previous.dataset_id != body.datasetId):
        raise HTTPException(409, "Rule code has an active draft or different asset")
    row = Rule(id=str(uuid4()), tenant_id=member.tenant_id, department_id=body.departmentId,
               dataset_id=body.datasetId, code=body.code, version=previous.version + 1 if previous else 1,
               revision=1, name=body.name, content=body.content, status="DRAFT",
               author_id=actor.id, updated_at=auth_sessions.now())
    db.add(row)
    audit(db, actor, "SCOPED_RULE_CREATE", row.id, member.tenant_id)
    commit(db)
    return envelope(serialize(row))


def writable_rule(db, actor, key, revision, action):
    member = membership(db, actor, write=True)
    row = db.get(Rule, key, populate_existing=True)
    if not row or row.tenant_id != member.tenant_id:
        raise HTTPException(404, "Rule not found")
    check_action(db, actor, member, row.department_id, action)
    check_asset(db, member.tenant_id, row.department_id, row.dataset_id)
    if row.revision != revision:
        raise HTTPException(409, "Rule revision changed; refresh")
    return member, row


@router.put("/rules/{key}")
def edit(key: str, body: Edit, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    member, row = writable_rule(db, actor, key, body.revision, "author")
    if row.author_id != actor.id or row.status != "DRAFT":
        raise HTTPException(409, "Only the original author may edit an unsubmitted draft")
    row.name, row.content = body.name, body.content
    row.revision += 1
    row.updated_at = auth_sessions.now()
    audit(db, actor, "SCOPED_RULE_EDIT", key, member.tenant_id)
    commit(db)
    return envelope(serialize(row))


@router.post("/rules/{key}/transition")
def transition(key: str, body: Transition, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    action = {"submit": "author", "approve": "review", "reject": "review", "publish": "publish"}[body.action]
    member, row = writable_rule(db, actor, key, body.revision, action)
    if body.action == "submit":
        if row.status != "DRAFT" or actor.id != row.author_id:
            raise HTTPException(409, "Only the original author may submit the draft")
        row.status = "PENDING_REVIEW"
    elif body.action in {"approve", "reject"}:
        if row.status != "PENDING_REVIEW" or actor.id == row.author_id or len(body.note) < 10:
            raise HTTPException(409, "Independent reviewer and substantive review note required")
        row.status = "APPROVED" if body.action == "approve" else "REJECTED"
        row.reviewer_id, row.review_note = actor.id, body.note
    else:
        if row.status != "APPROVED" or row.reviewer_id is None or actor.id in {row.author_id, row.reviewer_id}:
            raise HTTPException(409, "Independent publisher required")
        previous = db.scalars(select(Rule).where(Rule.tenant_id == member.tenant_id,
                                                Rule.department_id == row.department_id, Rule.code == row.code,
                                                Rule.status == "PUBLISHED")).all()
        for old in previous:
            old.status = "SUPERSEDED"
            old.revision += 1
            old.updated_at = auth_sessions.now()
        row.status, row.publisher_id = "PUBLISHED", actor.id
    row.revision += 1
    row.updated_at = auth_sessions.now()
    audit(db, actor, "SCOPED_RULE_" + body.action.upper(), key, member.tenant_id)
    commit(db)
    return envelope(serialize(row))
