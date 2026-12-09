from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from backend.app.core import access_policy

from backend.app.api.admin import require_admin
from backend.app.core.permissions import allowed

from backend.app.api.assets import get_db
from backend.app.api.agent_assets import ASSET_MODELS
from backend.app.db.models import BusinessRule, BusinessRuleAsset, User

router = APIRouter(prefix="/api/v1/admin/business-rules", tags=["business-rules"])

def rule_permission(permission: str):
    def authorize(user: User = Depends(require_admin)) -> User:
        if not allowed(user.role, permission):
            raise HTTPException(403, "Permission denied")
        return user
    return authorize


RULE_STATUSES = {"DRAFT", "PENDING_REVIEW", "APPROVED", "REJECTED", "PUBLISHED", "SUPERSEDED"}
NEW_DRAFT_ALLOWED_FROM = {"PUBLISHED", "REJECTED", "SUPERSEDED"}


class RuleAssetInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    asset_type: Literal["TABLE", "COLUMN", "METRIC", "CODE_TABLE", "STANDARD", "WORD_ROOT", "STAT_SYSTEM"]
    asset_id: str = Field(min_length=1, max_length=40)


class RuleFields(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    rule_name: str = Field(min_length=2, max_length=200)
    rule_type: str = Field(min_length=2, max_length=32, pattern=r"^[A-Z][A-Z0-9_]*$")
    content: str = Field(min_length=8, max_length=20000)
    keywords: str = Field(default="", max_length=1000)
    scope_desc: str = Field(default="", max_length=2000)
    source_ref: str | None = Field(default=None, max_length=500)
    owner_dept: str | None = Field(default=None, max_length=128)
    links: list[RuleAssetInput] = Field(default_factory=list, max_length=20)


class RuleCreate(RuleFields):
    rule_code: str = Field(min_length=2, max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")


class RuleDraftUpdate(RuleFields):
    expected_version: int = Field(ge=1)
    expected_row_revision: int | None = Field(default=None, ge=1)


class VersionTransition(BaseModel):
    expected_version: int = Field(ge=1)
    expected_row_revision: int | None = Field(default=None, ge=1)


class RuleReview(VersionTransition):
    decision: Literal["APPROVE", "REJECT"]
    review_note: str = Field(min_length=10, max_length=2000)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


def _serialize(row: BusinessRule) -> dict:
    return {
        "id": row.id,
        "ruleCode": row.rule_code,
        "version": row.version,
        "rowRevision": row.row_revision,
        "ruleName": row.rule_name,
        "ruleType": row.rule_type,
        "content": row.content,
        "keywords": row.keywords,
        "scope": row.scope_desc,
        "sourceRef": row.source_ref,
        "ownerDept": row.owner_dept,
        "status": row.status,
        "createdBy": row.created_by,
        "submittedBy": row.submitted_by,
        "submittedAt": _iso(row.submitted_at),
        "reviewedBy": row.reviewed_by,
        "reviewedAt": _iso(row.reviewed_at),
        "reviewNote": row.review_note,
        "publishedBy": row.published_by,
        "publishedAt": _iso(row.published_at),
        "createdAt": _iso(row.created_at),
        "updatedAt": _iso(row.updated_at),
        "links": [{"assetType": x.asset_type, "assetId": x.asset_id} for x in row.asset_links],
    }


def _validated_links(db: Session, links: list[RuleAssetInput]) -> list[BusinessRuleAsset]:
    keys = sorted({(item.asset_type, item.asset_id) for item in links})
    for kind, asset_id in keys:
        if db.get(ASSET_MODELS[kind], asset_id) is None:
            raise HTTPException(422, f"Unknown metadata asset: {kind}/{asset_id}")
    return [BusinessRuleAsset(asset_type=kind, asset_id=asset_id) for kind, asset_id in keys]


def _latest(db: Session, rule_code: str) -> BusinessRule:
    row = db.execute(
        select(BusinessRule)
        .where(BusinessRule.rule_code == rule_code)
        .order_by(BusinessRule.version.desc())
        .limit(1)
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Business rule not found")
    return row


def _check_version(row: BusinessRule, expected_version: int, expected_row_revision: int | None) -> None:
    if (row.version != expected_version
            or (expected_row_revision is None and access_policy.ENV != "test")
            or (expected_row_revision is not None and row.row_revision != expected_row_revision)):
        raise HTTPException(409, "Business rule version/revision changed or missing; reload before retrying")


def _commit(db: Session) -> None:
    try:
        db.commit()
    except (IntegrityError, StaleDataError) as exc:
        db.rollback()
        raise HTTPException(409, "Business rule changed concurrently; reload before retrying") from exc


@router.post("", status_code=201)
def create_business_rule(
    body: RuleCreate,
    admin: User = Depends(rule_permission("rule:create")),
    db: Session = Depends(get_db),
):
    existing = db.scalar(
        select(BusinessRule.id).where(BusinessRule.rule_code == body.rule_code)
    )
    if existing is not None:
        raise HTTPException(409, "Business rule code already exists")
    now = datetime.utcnow()
    row = BusinessRule(
        **body.model_dump(exclude={"rule_code", "links"}),
        asset_links=_validated_links(db, body.links),
        rule_code=body.rule_code,
        version=1,
        status="DRAFT",
        created_by=admin.id,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return {"code": "OK", "data": _serialize(row)}


@router.get("")
def list_business_rules(
    status: str | None = None,
    keyword: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    _admin: User = Depends(rule_permission("rule:read")),
    db: Session = Depends(get_db),
):
    if status and status not in RULE_STATUSES:
        raise HTTPException(422, "Unsupported business rule status")
    latest_versions = (
        select(
            BusinessRule.rule_code.label("rule_code"),
            func.max(BusinessRule.version).label("latest_version"),
        )
        .group_by(BusinessRule.rule_code)
        .subquery()
    )
    stmt = select(BusinessRule).join(
        latest_versions,
        and_(
            BusinessRule.rule_code == latest_versions.c.rule_code,
            BusinessRule.version == latest_versions.c.latest_version,
        ),
    )
    if status:
        stmt = stmt.where(BusinessRule.status == status)
    if keyword and keyword.strip():
        like = f"%{keyword.strip()[:200]}%"
        stmt = stmt.where(or_(
            BusinessRule.rule_code.like(like),
            BusinessRule.rule_name.like(like),
            BusinessRule.content.like(like),
            BusinessRule.keywords.like(like),
        ))
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.execute(
        stmt.order_by(BusinessRule.rule_code).offset(offset).limit(limit)
    ).scalars().all()
    return {
        "code": "OK",
        "data": {
            "items": [_serialize(row) for row in rows],
            "total": total,
            "offset": offset,
            "limit": limit,
        },
    }


@router.get("/{rule_code}")
def get_business_rule(
    rule_code: str,
    _admin: User = Depends(rule_permission("rule:read")),
    db: Session = Depends(get_db),
):
    rows = db.execute(
        select(BusinessRule)
        .where(BusinessRule.rule_code == rule_code)
        .order_by(BusinessRule.version.desc())
    ).scalars().all()
    if not rows:
        raise HTTPException(404, "Business rule not found")
    return {
        "code": "OK",
        "data": {
            "ruleCode": rule_code,
            "latestVersion": rows[0].version,
            "versions": [_serialize(row) for row in rows],
        },
    }


@router.post("/{rule_code}/draft", status_code=201)
def create_business_rule_draft(
    rule_code: str,
    admin: User = Depends(rule_permission("rule:create")),
    db: Session = Depends(get_db),
):
    latest = _latest(db, rule_code)
    if latest.status not in NEW_DRAFT_ALLOWED_FROM:
        raise HTTPException(409, "A draft or review decision is already pending for this rule")
    now = datetime.utcnow()
    row = BusinessRule(
        rule_code=latest.rule_code,
        version=latest.version + 1,
        rule_name=latest.rule_name,
        rule_type=latest.rule_type,
        content=latest.content,
        keywords=latest.keywords,
        scope_desc=latest.scope_desc,
        source_ref=latest.source_ref,
        owner_dept=latest.owner_dept,
        asset_links=[BusinessRuleAsset(asset_type=x.asset_type, asset_id=x.asset_id) for x in latest.asset_links],
        status="DRAFT",
        created_by=admin.id,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    _commit(db)
    db.refresh(row)
    return {"code": "OK", "data": _serialize(row)}


@router.put("/{rule_code}/draft")
def update_business_rule_draft(
    rule_code: str,
    body: RuleDraftUpdate,
    _admin: User = Depends(rule_permission("rule:update")),
    db: Session = Depends(get_db),
):
    row = _latest(db, rule_code)
    _check_version(row, body.expected_version, body.expected_row_revision)
    if row.status != "DRAFT":
        raise HTTPException(409, "Only the latest draft can be edited")
    if "links" in body.model_fields_set:
        validated = _validated_links(db, body.links)
        existing = {(x.asset_type, x.asset_id): x for x in row.asset_links}
        row.asset_links = [existing.get((x.asset_type, x.asset_id), x) for x in validated]
    for key, value in body.model_dump(exclude={"expected_version", "expected_row_revision", "links"}).items():
        setattr(row, key, value)
    row.updated_at = datetime.utcnow()
    _commit(db)
    db.refresh(row)
    return {"code": "OK", "data": _serialize(row)}


@router.post("/{rule_code}/submit-review")
def submit_business_rule_for_review(
    rule_code: str,
    body: VersionTransition,
    admin: User = Depends(rule_permission("rule:submit")),
    db: Session = Depends(get_db),
):
    row = _latest(db, rule_code)
    _check_version(row, body.expected_version, body.expected_row_revision)
    if row.status != "DRAFT":
        raise HTTPException(409, "Only a draft can be submitted for review")
    _validated_links(db, [RuleAssetInput(asset_type=x.asset_type, asset_id=x.asset_id) for x in row.asset_links])
    row.status = "PENDING_REVIEW"
    row.submitted_by = admin.id
    row.submitted_at = datetime.utcnow()
    row.updated_at = datetime.utcnow()
    _commit(db)
    db.refresh(row)
    return {"code": "OK", "data": _serialize(row)}


@router.post("/{rule_code}/review")
def review_business_rule(
    rule_code: str,
    body: RuleReview,
    admin: User = Depends(rule_permission("rule:review")),
    db: Session = Depends(get_db),
):
    row = _latest(db, rule_code)
    _check_version(row, body.expected_version, body.expected_row_revision)
    if row.status != "PENDING_REVIEW":
        raise HTTPException(409, "Only a submitted rule can be reviewed")
    row.status = "APPROVED" if body.decision == "APPROVE" else "REJECTED"
    row.reviewed_by = admin.id
    row.reviewed_at = datetime.utcnow()
    row.review_note = body.review_note
    row.updated_at = datetime.utcnow()
    _commit(db)
    db.refresh(row)
    return {"code": "OK", "data": _serialize(row)}


@router.post("/{rule_code}/publish")
def publish_business_rule(
    rule_code: str,
    body: VersionTransition,
    admin: User = Depends(rule_permission("rule:publish")),
    db: Session = Depends(get_db),
):
    row = _latest(db, rule_code)
    _check_version(row, body.expected_version, body.expected_row_revision)
    if row.status != "APPROVED":
        raise HTTPException(409, "Only an approved rule version can be published")
    _validated_links(db, [RuleAssetInput(asset_type=x.asset_type, asset_id=x.asset_id) for x in row.asset_links])
    now = datetime.utcnow()
    previous = db.execute(
        select(BusinessRule).where(
            BusinessRule.rule_code == rule_code,
            BusinessRule.status == "PUBLISHED",
        )
    ).scalars().all()
    for old in previous:
        old.status = "SUPERSEDED"
        old.updated_at = now
    row.status = "PUBLISHED"
    row.published_by = admin.id
    row.published_at = now
    row.updated_at = now
    _commit(db)
    db.refresh(row)
    return {"code": "OK", "data": _serialize(row)}
