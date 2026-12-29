"""Scoped report discovery and three-person publishing. Never accepts caller identities."""
from datetime import date, datetime
import json
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.api.organization import audit, commit
from backend.app.api.scoped_knowledge import allowed_departments, check_action, check_asset, envelope, membership
from backend.app.core import auth_sessions, report_governance as gov, report_service as service
from backend.app.db.models import Column, Dataset, User
from backend.app.db.organization_models import AssetScope
from backend.app.db.report_models import (
    ReportDecision as Decision, ReportIssue as Issue, ReportIssueEvent as Notice, ReportItem as Item,
    ReportTransfer as Transfer, ReportVersion as Version,
)

router = APIRouter(prefix="/api/v1/scoped/reports", tags=["scoped-reports"])
admin_router = APIRouter(prefix="/api/v1/admin/organization/reports", tags=["report-governance"])
Actor = Annotated[User, Depends(get_current_user)]
DB = Annotated[Session, Depends(get_db)]
ID = Annotated[str, Field(min_length=1, max_length=36)]
Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
Revision = Annotated[int, Field(ge=1, strict=True)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=2_000_000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Compare(Input):
    leftId: ID
    rightId: ID
    period: date
    rightPeriod: date | None = None
    asOf: datetime | None = None
    rightAsOf: datetime | None = None


class Draft(Input):
    departmentId: ID
    topic: str = Field(min_length=1, max_length=128)
    reportCode: Code
    reportName: str = Field(min_length=1, max_length=160)
    formVersion: str = Field(min_length=1, max_length=64)
    itemCode: Code
    position: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    approvedAlias: str = Field(default="", max_length=128)
    definition: str = Field(min_length=1, max_length=4000)
    geography: str = Field(min_length=1, max_length=160)
    unit: str = Field(min_length=1, max_length=64)
    grain: str = Field(min_length=1, max_length=160)
    aggregation: str = Field(min_length=1, max_length=512)
    filters: str = Field(default="", max_length=2000)
    nullPolicy: str = Field(default="", max_length=512)
    joinContract: str = Field(default="", max_length=2000)
    reconciliation: str = Field(default="", max_length=2000)
    sourceTitle: str = Field(min_length=1, max_length=300)
    sourceClause: str = Field(min_length=1, max_length=4000)
    datasetId: str = Field(min_length=1, max_length=32)
    columnName: str = Field(min_length=1, max_length=128)
    validFrom: date
    validTo: date | None = None
    baseVersionId: ID | None = None
    predecessorIds: list[ID] | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.validTo is not None and self.validTo <= self.validFrom:
            raise ValueError("有效期结束日须晚于起日")
        return self


class Edit(Draft):
    revision: Revision


class Transition(Input):
    revision: Revision
    action: Literal["submit", "approve", "reject", "publish", "withdraw"]
    note: str = Field(default="", max_length=2000)


class Feedback(Input):
    versionId: ID
    period: date | None = None
    reason: str = Field(min_length=5, max_length=2000)


class Resolve(Input):
    versionId: ID
    revision: Revision
    resolution: str = Field(min_length=5, max_length=2000)


class Objection(Input):
    revision: Revision
    reason: str = Field(min_length=5, max_length=2000)


class Assignment(Objection):
    recipientId: Revision


class Escalation(Assignment):
    dueDate: date


class Explanation(Objection):
    clause: str = Field(min_length=2, max_length=2000)
    review: str = Field(min_length=5, max_length=2000)


@router.get("/items")
def items(period: date, actor: Actor, db: DB, q: str = Query("", max_length=160),
          columnId: str | None = Query(None, max_length=40),
          datasetId: str | None = Query(None, max_length=32), topic: str | None = Query(None, max_length=128),
          offset: Offset = 0, limit: Limit = 50, asOf: datetime | None = None, includeTopics: bool = False):
    result = service.search(db, actor, period, q, datasetId, topic, offset, limit, asOf, column_id=columnId)
    if includeTopics:
        result["topics"] = service.topics(db, actor, period, asOf, datasetId, columnId)
    return result


@router.get("/forms")
def fixed_form(period: date, departmentId: Annotated[str, Query(min_length=1, max_length=36)],
               reportCode: Annotated[str, Query(min_length=1, max_length=64)],
               formVersion: Annotated[str, Query(min_length=1, max_length=64)], actor: Actor, db: DB,
               offset: Offset = 0, limit: Limit = 50, asOf: datetime | None = None):
    return service.fixed_form(db, actor, period, departmentId, reportCode, formVersion, offset, limit, asOf)


@router.get("/items/{item_id}")
def detail(item_id: str, period: date, actor: Actor, db: DB, asOf: datetime | None = None):
    return envelope(service.resolve(db, actor, item_id, period, asOf))


@router.get("/citations/{version_id}")
def recheck(version_id: str, period: date, actor: Actor, db: DB):
    """The old text is never accepted or returned. Apply current grants before resolving again."""
    item_id = db.scalar(select(Item.id).join(Version, Version.item_id == Item.id)
                        .join(AssetScope, AssetScope.dataset_id == Version.dataset_id)
                        .join(Dataset, Dataset.asset_id == Version.dataset_id)
                        .where(service.readable(db, actor), service.owner(), Dataset.status == "ONLINE",
                               Version.id == version_id, Version.published_at.is_not(None),
                               Version.status.in_(("PUBLISHED", "SUPERSEDED")), Version.withdrawn_at.is_(None)))
    if not item_id:
        raise HTTPException(404, "请重新检索当期适用的授权表项")
    current = service.resolve(db, actor, item_id, period)
    return envelope({"current": current, "sameVersion": current["versionId"] == version_id})


@router.post("/comparisons")
def comparisons(body: Compare, actor: Actor, db: DB):
    return envelope(service.compare(db, actor, body.leftId, body.rightId, body.period, body.rightPeriod,
                                    as_of=body.asOf, right_as_of=body.rightAsOf))


def _department(db, actor, department):
    member = membership(db, actor)
    if department not in allowed_departments(db, actor):
        raise HTTPException(404, "当前授权内未找到该部门")
    return member


@admin_router.get("/items/{item_id}")
def current(item_id: str, period: date, actor: Actor, db: DB):
    """Resolve a case from an admin session without crossing the Portal audience boundary."""
    departments = allowed_departments(db, actor)
    return envelope(service.resolve(db, actor, item_id, period, department_ids=departments))


def _versions(db, actor):
    return (select(Item, Version).select_from(Version)
            .join(Item, Item.id == Version.item_id)
            .join(AssetScope, AssetScope.dataset_id == Version.dataset_id)
            .join(Dataset, Dataset.asset_id == Version.dataset_id)
            .where(service.readable(db, actor), service.owner())
            .execution_options(populate_existing=True))


def _authorized(db, actor, version_id):
    match = db.execute(_versions(db, actor).where(Version.id == version_id)).first()
    if not match:
        raise HTTPException(404, "当前授权内未找到该版本")
    return match


def _page(db, stmt, offset, limit, convert):
    rows = db.execute(stmt.add_columns(func.count().over().label("total")).offset(offset).limit(limit)).all()
    if not rows:
        total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) if offset else 0
    else:
        total = rows[0].total
    end = offset + len(rows)
    return {"code": "OK", "data": convert(rows), "total": total, "nextOffset": end if end < total else None}


def _admin_records(db, actor, pairs):
    if not pairs:
        return []
    needed = {(item.id, row.version - 1) for item, row in pairs if row.version > 1}
    previous = {}
    if needed:
        from sqlalchemy import tuple_
        for item, old in db.execute(_versions(db, actor).where(tuple_(Item.id, Version.version).in_(needed))):
            previous[(item.id, old.version)] = service.snapshot(item, old)
    chains = gov.handler_chains(db, [row for _, row in pairs])
    records = []
    for item, row in pairs:
        current = service.snapshot(item, row)
        old = previous.get((item.id, row.version - 1))
        changes = {key: [old[key], current[key]] for key in service.FIELDS
                   if old and old[key] != current[key]}
        records.append({**current, "changes": changes, "predecessorIds": json.loads(row.predecessor_ids),
                        "authorId": row.author_id, "handlerId": chains[row.id][-1],
                        "contributorIds": list(dict.fromkeys(chains[row.id])), "reviewerId": row.reviewer_id,
                        "publisherId": row.publisher_id, "reviewNote": row.review_note,
                        "withdrawalNote": row.withdrawal_note, "updatedAt": service.stamp(row.updated_at),
                        "withdrawnAt": service.stamp(row.withdrawn_at),
                        "supersededAt": service.stamp(row.superseded_at)})
    return records


@admin_router.get("/versions")
def versions(departmentId: str, actor: Actor, db: DB, offset: Offset = 0, limit: Limit = 50):
    _department(db, actor, departmentId)
    stmt = _versions(db, actor).where(Item.department_id == departmentId).order_by(
        Version.updated_at.desc(), Version.version.desc(), Version.id)
    return _page(db, stmt, offset, limit,
                 lambda rows: _admin_records(db, actor, [(r[0], r[1]) for r in rows]))


@admin_router.get("/versions/{key}/decisions")
def decisions(key: str, actor: Actor, db: DB):
    item, row = _authorized(db, actor, key)
    _department(db, actor, item.department_id)
    transfers = {t.revision: t for t in db.scalars(select(Transfer).where(Transfer.version_id == row.id))}
    rows = db.scalars(select(Decision).where(Decision.version_id == row.id).order_by(Decision.revision))
    return envelope([{"revision": d.revision, "actorId": d.actor_id, "action": d.action, "note": d.note,
                      "recordedAt": service.stamp(d.recorded_at),
                      **({"fromId": transfers[d.revision].from_id, "toId": transfers[d.revision].to_id}
                         if d.revision in transfers else {})} for d in rows])


@admin_router.get("/columns")
def columns(departmentId: str, datasetId: str, actor: Actor, db: DB):
    member = _department(db, actor, departmentId)
    check_asset(db, member.tenant_id, departmentId, datasetId)
    rows = db.scalars(select(Column).join(Dataset).join(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
                      .where(Column.dataset_id == datasetId, Dataset.status == "ONLINE",
                             Dataset.owner_tenant_id == member.tenant_id, AssetScope.tenant_id == member.tenant_id,
                             AssetScope.department_id == departmentId)
                      .order_by(Column.ordinal_no, Column.asset_id))
    return envelope([{"columnName": col.column_name, "cnName": col.cn_name} for col in rows])


def _binding(db, item, dataset_id, column_name):
    check_asset(db, item.tenant_id, item.department_id, dataset_id)
    result = db.execute(select(Dataset, Column).join(Column, Column.dataset_id == Dataset.asset_id)
                        .where(Dataset.asset_id == dataset_id, Dataset.status == "ONLINE",
                               Dataset.owner_tenant_id == item.tenant_id,
                               Column.column_name == column_name).with_for_update()).first()
    if not result:
        raise HTTPException(409, "字段不存在或来源表已下架")
    return result


def _apply(db, actor, body, item, row):
    dataset, col = _binding(db, item, body.datasetId, body.columnName)
    row.table_name, row.column_id = dataset.table_name, col.asset_id
    for key, attr in service.FIELDS.items():
        setattr(row, attr, getattr(body, key))
    if body.predecessorIds is not None:
        ids = set(body.predecessorIds)
        if item.id in ids or len(ids) != len(body.predecessorIds):
            raise HTTPException(409, "拆并来源不能重复或引用自身")
        for predecessor in ids:
            service.resolve(db, actor, predecessor, body.validFrom, department_ids={item.department_id})
        row.predecessor_ids = json.dumps(sorted(ids))


def _decision(db, actor, row, action, note, stamp):
    row.updated_at = stamp
    db.add(Decision(version_id=row.id, revision=row.revision, actor_id=actor.id,
                    action=action, note=note, recorded_at=stamp))


def _flush(db):
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "报表定义或当前版本冲突，请刷新后重试") from None


def _save(db, actor, item, row, action, note="", recorded=None):
    _flush(db)
    _decision(db, actor, row, action, note, recorded or auth_sessions.now())
    audit(db, actor, "REPORT_" + action.upper(), row.id, item.tenant_id)
    commit(db)
    return envelope(_admin_records(db, actor, [(item, row)])[0])


def _cancelled_after(row):
    # Dates are compared with the immutable UTC withdrawal day, not today's date.
    # An absent or inconsistent timestamp is not proof of a pre-effective cancellation.
    return and_(Version.item_id == row.item_id, Version.status == "WITHDRAWN",
                Version.superseded_at.is_(None), Version.published_at.is_not(None),
                Version.withdrawn_at.is_not(None), Version.withdrawn_at >= Version.published_at,
                func.date(Version.withdrawn_at) < Version.valid_from, Version.valid_from > row.valid_from)


def _validate_period(db, row):
    prior = db.scalar(select(Version).where(Version.item_id == row.item_id,
                      Version.published_at.is_not(None), Version.superseded_at.is_(None),
                      ~_cancelled_after(row))
                      .order_by(Version.valid_from.desc()).limit(1))
    if prior:
        if row.valid_from < prior.valid_from:
            raise HTTPException(409, "起日早于已发布的最后一个生效版本")
        if row.valid_from != prior.valid_from and prior.valid_to and row.valid_from < prior.valid_to:
            raise HTTPException(409, "与已明确结束日的版本重叠")
    return prior


@admin_router.post("/versions", status_code=201)
def create(body: Draft, actor: Actor, db: DB):
    member = membership(db, actor, write=True)
    check_action(db, actor, member, body.departmentId, "author")
    item = db.scalar(select(Item).where(Item.tenant_id == member.tenant_id, Item.department_id == body.departmentId,
                                        Item.report_code == body.reportCode, Item.item_code == body.itemCode))
    previous = None
    if item:
        previous = db.scalar(select(Version).where(Version.item_id == item.id).order_by(Version.version.desc()).limit(1))
        if not previous or previous.id != body.baseVersionId or previous.status not in {"PUBLISHED", "WITHDRAWN"}:
            raise HTTPException(409, "已有草稿或基准版本已变化，请基于最新发布或撤回的版本修订")
        _authorized(db, actor, previous.id)
    else:
        if body.baseVersionId is not None:
            raise HTTPException(409, "修订时不得修改部门、报表编码和表项编码")
        item = Item(id=str(uuid4()), tenant_id=member.tenant_id, department_id=body.departmentId,
                    report_code=body.reportCode, item_code=body.itemCode)
        db.add(item)
        _flush(db)
    row = Version(id=str(uuid4()), item_id=item.id, version=previous.version + 1 if previous else 1,
                  revision=1, status="DRAFT", author_id=actor.id, updated_at=auth_sessions.now(),
                  predecessor_ids=previous.predecessor_ids if previous else "[]")
    _apply(db, actor, body, item, row)
    _validate_period(db, row)
    db.add(row)
    return _save(db, actor, item, row, "create")


def _check_revision(row, revision):
    if row.revision != revision:
        raise HTTPException(409, "记录已变更，请刷新后再提交")


def _require_dispatcher(db, actor, member, department):
    if department not in allowed_departments(db, actor):
        raise HTTPException(404, "当前授权内未找到该部门")
    from backend.app.core.scoped_permissions import allowed_in
    if not any(allowed_in(db, actor.id, member.tenant_id, "knowledge:" + p, department)
               for p in ("publish", "review")):
        raise HTTPException(403, "须由本部门的审核或发布人员转办")


@admin_router.get("/assignees")
def assignees(departmentId: str, purpose: Literal["transfer", "escalate"], actor: Actor, db: DB):
    member = _department(db, actor, departmentId)
    if purpose == "transfer":
        check_action(db, actor, member, departmentId, "publish")
        permission = "knowledge:author"
    else:
        _require_dispatcher(db, actor, member, departmentId)
        permission = "knowledge:publish"
    eligible = gov.eligible(db, member.tenant_id, departmentId, permission).subquery()
    rows = db.execute(select(eligible).where(eligible.c.id != actor.id).order_by(eligible.c.id))
    return envelope([{"id": user_id, "name": name} for user_id, name in rows])


def _check_recipient(db, actor, item, recipient, permission):
    eligible = gov.eligible(db, item.tenant_id, item.department_id, permission).subquery()
    if recipient == actor.id or not db.scalar(select(eligible.c.id).where(eligible.c.id == recipient)):
        raise HTTPException(409, "接收人应为本部门另一名在岗且具备相应权限的人员")


@admin_router.post("/versions/{key}/transfer")
def transfer(key: str, body: Assignment, actor: Actor, db: DB):
    member = membership(db, actor, write=True)
    item, row = _authorized(db, actor, key)
    check_action(db, actor, member, item.department_id, "publish")
    _check_revision(row, body.revision)
    chain = gov.handlers(db, row)
    if row.status not in {"DRAFT", "REJECTED"} or actor.id in chain:
        raise HTTPException(409, "仅独立发布人可以转派草稿或退回稿")
    reviewed = db.scalar(select(Decision.actor_id).where(
        Decision.version_id == key, Decision.actor_id == body.recipientId,
        Decision.action.in_(("approve", "reject"))).limit(1))
    if body.recipientId in {chain[-1], row.reviewer_id} or reviewed is not None:
        raise HTTPException(409, "不能转给当前经办人或参与过该稿审核的人")
    _check_recipient(db, actor, item, body.recipientId, "knowledge:author")
    row.revision += 1
    db.add(Transfer(version_id=key, revision=row.revision, from_id=chain[-1], to_id=body.recipientId))
    return _save(db, actor, item, row, "transfer", body.reason)


@admin_router.put("/versions/{key}")
def edit(key: str, body: Edit, actor: Actor, db: DB):
    member = membership(db, actor, write=True)
    item, row = _authorized(db, actor, key)
    check_action(db, actor, member, item.department_id, "author")
    _check_revision(row, body.revision)
    if row.status not in {"DRAFT", "REJECTED"} or actor.id != gov.handlers(db, row)[-1]:
        raise HTTPException(409, "仅当前经办人可修改草稿或退回稿")
    if (body.departmentId, body.reportCode, body.itemCode) != (item.department_id, item.report_code, item.item_code):
        raise HTTPException(409, "不得修改部门、报表编码和表项编码")
    _apply(db, actor, body, item, row)
    _validate_period(db, row)
    row.status, row.reviewer_id, row.review_note = "DRAFT", None, ""
    row.revision += 1
    return _save(db, actor, item, row, "edit")


def _publish(db, actor, item, row, at):
    if (row.status != "APPROVED" or row.reviewer_id is None or actor.id == row.reviewer_id
            or {actor.id, row.reviewer_id}.intersection(gov.handlers(db, row))):
        raise HTTPException(409, "发布人必须独立于编制人和审核人，且该版已通过审核")
    dataset, col = _binding(db, item, row.dataset_id, row.column_name)
    if dataset.table_name != row.table_name or col.asset_id != row.column_id:
        raise HTTPException(409, "字段或表名已变更，请重新编制")
    if not row.source_title.strip() or not row.source_clause.strip():
        raise HTTPException(409, "缺少核准来源")
    for predecessor in json.loads(row.predecessor_ids):
        service.resolve(db, actor, predecessor, row.valid_from, department_ids={item.department_id})
    prior = _validate_period(db, row)
    peers = db.scalars(select(Version).join(Item).where(
        Item.tenant_id == item.tenant_id, Item.department_id == item.department_id,
        Item.report_code == item.report_code, Item.id != item.id, Version.form_version == row.form_version,
        Version.status == "PUBLISHED"))
    for other in peers:
        if other.position == row.position or (other.topic, other.report_name) != (row.topic, row.report_name):
            raise HTTPException(409, "同版表样的位置重复或专题、报表名称不一致")
    # A withdrawal still stops the predecessor until a new independently approved
    # revision takes over. Keep the old boundary for historical as-of queries.
    replaced = list(db.scalars(select(Version).where(_cancelled_after(row))))
    if prior and prior.valid_from == row.valid_from:
        replaced.append(prior)
    for old in replaced:
        old.superseded_at = at
        if old.status == "PUBLISHED":
            old.status = "SUPERSEDED"
        old.revision += 1
        note = ("由同一生效日的核准修订替代" if old.valid_from == row.valid_from
                else "生效前已撤回，由较早起日的核准修订替代")
        _decision(db, actor, old, "supersede", note, at)
        audit(db, actor, "REPORT_SUPERSEDE", old.id, item.tenant_id)
    if replaced:
        _flush(db)
    row.status, row.publisher_id, row.published_at = "PUBLISHED", actor.id, at


@admin_router.post("/versions/{key}/transition")
def transition(key: str, body: Transition, actor: Actor, db: DB):
    member = membership(db, actor, write=True)
    item, row = _authorized(db, actor, key)
    permission = {"submit": "author", "approve": "review", "reject": "review",
                  "publish": "publish", "withdraw": "publish"}[body.action]
    check_action(db, actor, member, item.department_id, permission)
    _check_revision(row, body.revision)
    if body.action in {"approve", "reject", "withdraw"} and len(body.note) < 5:
        raise HTTPException(422, "审核、退回或撤回必须填写不少于五字的理由")
    at = auth_sessions.now()
    if body.action == "submit":
        if row.status != "DRAFT" or actor.id != gov.handlers(db, row)[-1]:
            raise HTTPException(409, "仅当前经办人可以提交草稿")
        row.status = "PENDING_REVIEW"
    elif body.action in {"approve", "reject"}:
        # A changed field or a cell conflict can make a previously approved draft
        # unpublishable. Return it for editing without allowing direct amendments.
        can_return = body.action == "reject" and row.status == "APPROVED"
        if (row.status != "PENDING_REVIEW" and not can_return) or actor.id in gov.handlers(db, row):
            raise HTTPException(409, "需由独立审核人处理待审或未发布的核准版本")
        row.reviewer_id, row.review_note = actor.id, body.note
        row.status = "APPROVED" if body.action == "approve" else "REJECTED"
    elif body.action == "publish":
        _publish(db, actor, item, row, at)
    else:
        if row.status not in {"PUBLISHED", "SUPERSEDED"}:
            raise HTTPException(409, "只能紧急撤回已发布版本")
        row.withdrawn_at, row.withdrawal_note, row.status = at, body.note, "WITHDRAWN"
    row.revision += 1
    return _save(db, actor, item, row, body.action, body.note, at)


def _issue(item, row, case, events=(), admin=False):
    stage = events[-1].action if events else ("CORRECTED" if case.status == "RESOLVED" else "OPEN")
    reference = next((entry.replacement_id for entry in reversed(events) if entry.action == "CORRECTED"), row.id)
    return {"id": case.id, "itemId": item.id, "name": row.name, "versionId": row.id,
            "period": case.period.isoformat(), "status": case.status, "reason": case.reason,
            "revision": case.revision, "resolution": case.resolution,
            "createdAt": service.stamp(case.created_at), "resolvedAt": service.stamp(case.resolved_at),
            "resolvedVersionId": case.resolved_version_id, "stage": stage,
            "events": [gov.event_data(event, admin) for event in events],
            **({"reporterId": case.reporter_id, "version": row.version, "reviewVersionId": reference} if admin else {})}


@router.post("/issues", status_code=201)
def feedback(body: Feedback, actor: Actor, db: DB):
    member = membership(db, actor, write=True)
    item, row = _authorized(db, actor, body.versionId)
    if row.status != "PUBLISHED":
        raise HTTPException(404, "当前授权内未找到可反馈版本")
    period = body.period or row.valid_from
    if service.resolve(db, actor, item.id, period)["versionId"] != row.id:
        raise HTTPException(409, "原表项版本已变化，请重新核对")
    case = db.scalar(select(Issue).where(Issue.version_id == row.id, Issue.period == period,
                                          Issue.reporter_id == actor.id, Issue.status == "OPEN"))
    if case:
        if case.reason != body.reason:
            raise HTTPException(409, "同一版本、统计日下已有待处理反馈")
        return envelope(_issue(item, row, case, gov.notices(db, [case.id])[case.id]))
    case = Issue(id=str(uuid4()), version_id=row.id, period=period, reason=body.reason,
                 reporter_id=actor.id, created_at=auth_sessions.now())
    db.add(case)
    audit(db, actor, "REPORT_ISSUE_OPEN", case.id, member.tenant_id)
    commit(db)
    return envelope(_issue(item, row, case))


def _issue_list(db, actor, department, offset, limit, *, issue_id=None, reminders=None):
    stmt = _versions(db, actor).add_columns(Issue).join(Issue, Issue.version_id == Version.id)
    if department is None:
        stmt = stmt.where(Issue.reporter_id == actor.id)
        if issue_id:
            stmt = stmt.where(Issue.id == issue_id)
        if reminders:
            # Select the current event only. Activity pages never need the
            # reporter's reason, reviewer notes or other ticket content.
            stmt = stmt.outerjoin(Notice, and_(Notice.issue_id == Issue.id,
                                               Notice.revision == Issue.revision))
            updated = func.coalesce(Notice.recorded_at, Issue.resolved_at, Issue.created_at)
            stmt = (stmt.where(Issue.status == reminders)
                    .with_only_columns(Issue.id, Version.name, Issue.period, Issue.status, Notice.action, updated)
                    .order_by(updated.desc(), Issue.id))

            def summaries(rows):
                return [dict(id=key, name=name, period=period.isoformat(), status=state,
                             stage=action or ("CORRECTED" if state == "RESOLVED" else "OPEN"),
                             updatedAt=service.stamp(stamp))
                        for key, name, period, state, action, stamp, _ in rows]

            return _page(db, stmt, offset, limit, summaries)
    else:
        _department(db, actor, department)
        stmt = stmt.where(Item.department_id == department)
    stmt = stmt.order_by(Issue.created_at.desc(), Issue.id)
    def convert(rows):
        history = gov.notices(db, [r[2].id for r in rows])
        return [_issue(r[0], r[1], r[2], history[r[2].id], department is not None) for r in rows]

    return _page(db, stmt, offset, limit, convert)


@router.get("/issues")
def mine(actor: Actor, db: DB, offset: Offset = 0, limit: Limit = 50,
         issueId: ID | None = None, reminders: Literal["OPEN", "RESOLVED"] | None = None):
    return _issue_list(db, actor, None, offset, limit, issue_id=issueId, reminders=reminders)


@admin_router.get("/issues")
def cases(departmentId: str, actor: Actor, db: DB, offset: Offset = 0, limit: Limit = 50):
    return _issue_list(db, actor, departmentId, offset, limit)


def _case(db, actor, key, revision, *, own=False, dispatch=False):
    member = membership(db, actor, write=True)
    stmt = _versions(db, actor).add_columns(Issue).join(Issue, Issue.version_id == Version.id).where(Issue.id == key)
    if own:
        stmt = stmt.where(Issue.reporter_id == actor.id)
    result = db.execute(stmt).first()
    if not result:
        raise HTTPException(404, "找不到该反馈")
    item, old, case = result
    if not own:
        if dispatch:
            _require_dispatcher(db, actor, member, item.department_id)
        else:
            check_action(db, actor, member, item.department_id, "publish")
        if actor.id == case.reporter_id:
            raise HTTPException(409, "反馈人不能处理自己的工单")
    _check_revision(case, revision)
    if case.status != ("RESOLVED" if own else "OPEN"):
        raise HTTPException(409, "工单状态已变更，请刷新")
    current = db.get(Notice, (case.id, case.revision))
    if current and current.action == "ESCALATED" and not dispatch and actor.id != current.recipient_id:
        raise HTTPException(409, "请由指定接收人核定，或先办理转交")
    return item, old, case


def _record(db, actor, rows, action, note, *, recipient=None, deadline=None, clause=None, review=None, version=None):
    item, old, case = rows
    stamp = auth_sessions.now()
    case.revision += 1
    closed = action in {"EXPLAINED", "CORRECTED"}
    case.status = "RESOLVED" if closed else "OPEN"
    case.resolution = note if closed else ""
    case.resolved_version_id = version
    case.resolved_at = stamp if closed else None
    case.resolver_id = actor.id if closed else None
    db.add(Notice(issue_id=case.id, revision=case.revision, action=action, actor_id=actor.id,
                  recipient_id=recipient, due_date=deadline, note=note, clause=clause,
                  review=review, replacement_id=version, recorded_at=stamp))
    audit(db, actor, "REPORT_ISSUE_" + ("RESOLVED" if closed else action), case.id, item.tenant_id)
    commit(db)
    return envelope(_issue(item, old, case, gov.notices(db, [case.id])[case.id], action != "OBJECTED"))


@admin_router.post("/issues/{key}/resolve")
def close_case(key: str, body: Resolve, actor: Actor, db: DB):
    rows = _case(db, actor, key, body.revision)
    item, old, case = rows
    current = service.resolve(db, actor, item.id, case.period)
    reference = db.scalar(select(gov.review_version()).where(Issue.id == case.id))
    if current["versionId"] != body.versionId or current["version"] <= old.version or reference == body.versionId:
        raise HTTPException(409, "需以已覆盖反馈统计日的同一表项新发布版本结单")
    return _record(db, actor, rows, "CORRECTED", body.resolution, version=body.versionId)


@admin_router.post("/issues/{key}/explain")
def explain(key: str, body: Explanation, actor: Actor, db: DB):
    rows = _case(db, actor, key, body.revision)
    item, old, case = rows
    current = service.resolve(db, actor, item.id, case.period)
    reference = db.scalar(select(gov.review_version()).where(Issue.id == case.id))
    if current["versionId"] != reference:
        raise HTTPException(409, "统计日已有更新版本，请核对新版本后按更正结案")
    return _record(db, actor, rows, "EXPLAINED", body.reason, clause=body.clause, review=body.review)


@admin_router.post("/issues/{key}/escalate")
def escalate(key: str, body: Escalation, actor: Actor, db: DB):
    rows = _case(db, actor, key, body.revision, dispatch=True)
    item, _, case = rows
    if body.dueDate < auth_sessions.now().date():
        raise HTTPException(422, "转办期限不能早于今天")
    _check_recipient(db, actor, item, body.recipientId, "knowledge:publish")
    prior = db.get(Notice, (key, case.revision))
    if body.recipientId == case.reporter_id or (prior and body.recipientId == prior.recipient_id):
        raise HTTPException(409, "接收人不能是反馈人或当前接收人")
    return _record(db, actor, rows, "ESCALATED", body.reason, recipient=body.recipientId, deadline=body.dueDate)


@router.post("/issues/{key}/object")
def objection(key: str, body: Objection, actor: Actor, db: DB):
    rows = _case(db, actor, key, body.revision, own=True)
    return _record(db, actor, rows, "OBJECTED", body.reason)
