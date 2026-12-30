"""Persistent scoped work queue, independent of the chat process and model slots.

Only metadata and drafts enter the queue. Workers receive a detached snapshot,
never an application session. Availability and permission are checked again
on each read, decision, claim and publication.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import and_, false, func, or_, select, update
from sqlalchemy.orm import aliased, load_only

from backend.app.core import agent_policy, agent_evidence, access_policy, auth_sessions, scoped_permissions as policy, work_analysis
from backend.app.db.application_models import AuditLog, KnowledgeEpoch
from backend.app.db.models import Column, Dataset, User
from backend.app.db.organization_models import AssetScope, RoleBinding, ScopedKnowledgeRule, Tenant
from backend.app.db.work_models import WorkArtifact, WorkEvent, WorkItem as Work

ACTIVE = ("queued", "running", "awaiting_input", "awaiting_review")
MAX_USER, MAX_TENANT, MAX_GLOBAL = 8, 48, 160
MAX_RUNNING, MAX_RUNNING_USER = 8, 2
LEASE_SECONDS, MAX_ATTEMPTS, MAX_REVISIONS = 45, 3, 20
CHANGED = "资产、权限或依据已变化。请核对后重新生成。"
NOT_FOUND = "任务或其依据不可用。"


@dataclass(frozen=True)
class Claim:
    task_id: str
    fence: int
    plan: dict
    source: dict


def require_enabled():
    if (access_policy.ENV not in {"test", "development", "staging"}
            or not access_policy.scoped_pilot() or os.getenv("DATACONTROL_SCOPED_WORK") != "1"):
        raise HTTPException(404, "组织任务尚未开放。")


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def _now(db):
    # Independent workers use the application DB clock for lease boundaries.
    if db.get_bind().dialect.name == "postgresql":
        return db.scalar(select(func.timezone("UTC", func.clock_timestamp())))
    return datetime.now(UTC).replace(tzinfo=None)


def _serialize_writers(db):
    """Serialize short queue transitions, never the actual analysis or user wait."""
    require_enabled()
    driver = db.get_bind().dialect.name
    if driver == "postgresql":
        db.execute(select(func.pg_advisory_xact_lock(721264, 27)))
    elif driver == "sqlite":
        db.execute(update(Work).where(false()).values(version=Work.version))
    else:
        raise HTTPException(503, "当前应用库未通过任务调度验证。")


def _identity(db, uid, *, tenant=None, lock=False, actor=None):
    member = policy.active_membership(db, uid)
    if not member or member.must_change_password or (tenant and member.tenant_id != tenant):
        raise HTTPException(403, "需有效组织身份。")
    tid = member.tenant_id
    if lock and db.get_bind().dialect.name == "postgresql":
        # Organization writers take FOR UPDATE on this tenant. The epoch row
        # fences concurrent metadata publication and direct catalog imports.
        db.scalar(select(Tenant.id).where(Tenant.id == tid).with_for_update(read=True))
        if db.scalar(select(KnowledgeEpoch.revision).where(KnowledgeEpoch.id == 1)
                     .with_for_update(read=True)) is None:
            raise HTTPException(503, "缺少应用库知识版本。")
        member = policy.active_membership(db, uid)
        if not member or member.must_change_password or member.tenant_id != tid:
            raise HTTPException(403, "组织身份已变化。")
    if actor is not None:
        session = getattr(actor, "_auth_session_digest", None)
        if not session or auth_sessions.live_user(db, session) is not actor:
            raise HTTPException(401, "请重新登录。")
    pairs = set(policy.grants(db, uid))
    departments = {dept for dept, grant in pairs if dept and grant == "asset:read" and (dept, "agent:use") in pairs}
    departments = policy.trial_departments(tid, departments, "WORK")
    if not departments:
        raise HTTPException(403, "同一部门内需要资产读取及智能指引权限。")
    if agent_policy.enabled():
        departments = {d for d in departments if {"technical", "task"} <= set(
            agent_policy.access(db, uid, tid, d)["tools"])}
        if not departments:
            raise HTTPException(403, "当前未获后台任务授权。")
    return tid, departments


def _permitted(db, uid, identity, kind):
    if not agent_policy.enabled():
        return True
    keys = set()
    for dept in identity[1]:
        grant = agent_policy.access(db, uid, identity[0], dept)
        if _needs(kind) <= set(grant["tools"]):
            keys.update(k for k, fields in grant["fields"].items() if fields)
    return Work.dataset_id.in_(keys)


def _needs(kind):
    return {"task", "technical", "sql_validate"} | ({"draft", "sql_generate"} if kind == "extraction" else set())


def _visible(db, uid, identity):
    if not agent_policy.enabled():
        return True
    return or_(*(and_(Work.kind == k, _permitted(db, uid, identity, k)) for k in ("extraction", "sql_diff")))


def _asset(db, uid, identity, dataset_id, dept=None):
    tid, departments = identity
    data = db.execute(select(Dataset, AssetScope.department_id)
                      .options(load_only(Dataset.asset_id, Dataset.biz_name, Dataset.table_name, Dataset.grain,
                                         Dataset.workspace_code, Dataset.biz_definition, Dataset.stat_caliber,
                                         Dataset.usage_notes, raiseload=True))
                      .join(AssetScope, AssetScope.dataset_id == Dataset.asset_id)
                      .where(Dataset.asset_id == dataset_id, Dataset.owner_tenant_id == tid,
                             AssetScope.tenant_id == tid, AssetScope.department_id.in_(departments),
                             Dataset.status == "ONLINE")
                      .execution_options(populate_existing=True)).one_or_none()
    if not data or (dept and data[1] != dept):
        raise HTTPException(404, NOT_FOUND)
    return data


def _source(db, uid, identity, dataset_id, dept, plan, cache=None):
    key = (uid, identity[0], dataset_id, dept, plan.get("itemId"), plan.get("period"),
           plan.get("kind"), plan.get("authorization"))
    if cache is not None and key in cache:
        return cache[key]
    tid = identity[0]
    dataset, department = _asset(db, uid, identity, dataset_id, dept)
    stmt = select(Column).where(Column.dataset_id == dataset_id)
    permit_rules = True
    if agent_policy.enabled():
        grant = agent_policy.access(db, uid, tid, department)
        fields = grant["fields"].get(dataset_id)
        if not fields or not _needs(plan["kind"]) <= set(grant["tools"]):
            raise HTTPException(404, NOT_FOUND)
        if plan.get("authorization", grant["revision"]) != grant["revision"]:
            raise HTTPException(409, CHANGED)
        stmt = stmt.where(Column.asset_id.in_(fields))
        # Table-level rule text is indivisible. Withhold it if the dictionary is partial.
        permit_rules = not db.scalar(select(Column.asset_id).where(
            Column.dataset_id == dataset_id, Column.asset_id.not_in(fields)).limit(1))
    columns = db.scalars(stmt
                         .order_by(Column.ordinal_no, Column.asset_id).limit(4097)
                         .execution_options(populate_existing=True)).all()
    rules = db.scalars(select(ScopedKnowledgeRule).where(
        ScopedKnowledgeRule.tenant_id == tid, ScopedKnowledgeRule.department_id == department,
        permit_rules, ScopedKnowledgeRule.dataset_id == dataset_id, ScopedKnowledgeRule.status == "PUBLISHED")
        .order_by(ScopedKnowledgeRule.code, ScopedKnowledgeRule.id).limit(101)
        .execution_options(populate_existing=True)).all()
    if len(columns) > 4096 or len(rules) > 100:
        raise HTTPException(422, "字典或规则数量超过单次静态核对预算。")
    source = {
        "id": dataset_id, "department": department, "name": dataset.biz_name,
        "table": dataset.table_name, "grain": dataset.grain, "workspace": dataset.workspace_code,
        "definition": _digest([dataset.biz_definition, dataset.stat_caliber, dataset.usage_notes]),
        "grants": list(db.scalars(select(RoleBinding.id).where(
            RoleBinding.user_id == uid, RoleBinding.tenant_id == tid,
            RoleBinding.department_id == department).order_by(RoleBinding.id))),
        "columns": [{"field": c.column_name, "name": c.cn_name or c.column_name,
                     "type": c.data_type, "unit": c.unit or "", "id": c.asset_id}
                    for c in columns],
        "columnDefinitions": _digest([(c.biz_definition, c.code_table_no, c.standard_no) for c in columns]),
        "rules": [{"code": r.code, "name": r.name, "version": r.version,
                   "revision": r.revision, "id": r.id, "hash": _digest(r.content)} for r in rules],
    }
    if plan.get("itemId"):
        from backend.app.core import report_service
        actor = db.get(User, uid, populate_existing=True)
        report = report_service.resolve(db, actor, plan["itemId"], plan["period"],
                                        department_ids={department})
        if (report["departmentId"] != department or report["datasetId"] != dataset_id
                or not any(c.asset_id == report["columnId"] and c.column_name == report["columnName"]
                           for c in columns)):
            raise HTTPException(404, NOT_FOUND)
        report_service.require_reference(report)
        # asOf is the lookup clock. Only material changes to the selected period,
        # version, citation or implementation contract invalidate this draft.
        source["report"] = {k: v for k, v in report.items() if k not in {"asOf", "matchReason"}}
    if agent_policy.enabled():
        agent_evidence.clean(source)
    if cache is not None:
        cache[key] = source
    return source


def _snapshot(db, row, identity, cache=None):
    try:
        plan = json.loads(row.plan)
        if agent_policy.enabled() and not plan.get("authorization"):
            return None
        source = _source(db, row.user_id, identity, row.dataset_id, row.department_id, plan, cache)
        return source if row.source_hash == _digest(source) else None
    except HTTPException as exc:
        if exc.status_code in (403, 404, 409, 410, 422):
            return None
        raise


def _emit(db, row, message, decision=None):
    db.add(WorkEvent(task_id=row.id, seq=row.version, status=row.status, message=message,
                     at=row.updated_at, request_key=decision["requestKey"] if decision else None,
                     request_hash=_digest(decision) if decision else None,
                     note=decision.get("note") if decision and not agent_policy.enabled() else None))
    db.add(AuditLog(user_id=row.user_id, action="WORK_" + row.status.upper(),
                    target_type="SCOPED_WORK", target_id=row.id, detail=_json({
                        "seq": row.version, "revision": row.revision, "attempt": row.attempt,
                        "action": decision["action"] if decision else "state",
                    })))
    db.flush()


def _move(db, row, status, message, *, decision=None, live=False, **changes):
    stamp = _now(db)
    predicates = [Work.id == row.id, Work.version == row.version, Work.status == row.status]
    if live:
        predicates.append(Work.lease_until > stamp)
    values = {"status": status, "version": row.version + 1, "updated_at": stamp,
              "lease_until": None, "available_at": stamp, "error": None, **changes}
    touched = db.scalar(update(Work).where(*predicates).values(**values).returning(Work.id)
                        .execution_options(synchronize_session=False))
    if not touched:
        raise HTTPException(409, "任务状态已变化，请刷新。")
    db.refresh(row)
    _emit(db, row, message, decision)


def _release_stale(db, candidates, *, cutoff=None):
    """Run only under the writer lock. Stale leases lose their fence atomically.

    Validate with the task owner's live scope, not the actor submitting a new
    task. Cache metadata only within one transition and one tenant/owner.
    """
    released = 0
    cache = {}
    for row in db.scalars(candidates.order_by(Work.id).limit(MAX_GLOBAL)
                          .execution_options(populate_existing=True)).all():
        expired = (cutoff is not None and row.status in ("awaiting_review", "awaiting_input")
                   and row.updated_at < cutoff)
        if expired or _worker_snapshot(db, row, cache=cache) is None:
            message = "已等待七天，继续时须复核当前依据。" if expired else CHANGED
            _move(db, row, "stale", message, error=CHANGED)
            released += 1
    return released


def _admit(db, uid, tid, except_id=None):
    active = select(Work).where(Work.status.in_(ACTIVE))
    if except_id:
        active = active.where(Work.id != except_id)
    # Keep the common path to three counts. Only a saturated bucket pays for
    # immediate revalidation, even when the periodic worker is offline.
    for bucket, cap in ((active.where(Work.user_id == uid), MAX_USER),
                        (active.where(Work.tenant_id == tid), MAX_TENANT), (active, MAX_GLOBAL)):
        count = bucket.with_only_columns(func.count(Work.id))
        if db.scalar(count) >= cap:
            _release_stale(db, bucket)
            if db.scalar(count) >= cap:
                raise HTTPException(429, "待处理任务已达上限，请先处理或取消已有任务。",
                                    headers={"Retry-After": "30"})


def _validated(plan, source):
    try:
        work_analysis.validate(plan, source)
    except work_analysis.PlanError as exc:
        raise HTTPException(422, str(exc)) from None


def _owned(db, user, identity, task_id):
    row = db.scalar(select(Work).where(Work.id == task_id, Work.user_id == user.id,
                                      Work.tenant_id == identity[0], Work.department_id.in_(identity[1]),
                                      _visible(db, user.id, identity))
                    .execution_options(populate_existing=True))
    if not row:
        raise HTTPException(404, NOT_FOUND)
    _asset(db, user.id, identity, row.dataset_id, row.department_id)
    return row


def _artifact(db, row, source):
    record = db.get(WorkArtifact, (row.id, row.revision), populate_existing=True)
    if record and record.source_hash == row.source_hash:
        value = json.loads(record.payload)
        if _digest(value) == record.content_hash and value.get("sqlExecuted") is False:
            if agent_policy.enabled():
                try:
                    work_analysis.verify_delivery(json.loads(row.plan), source, value)
                except work_analysis.PlanError:
                    raise HTTPException(409, "当前草案无法核验，请重新生成。") from None
            return value
    raise HTTPException(409, "当前草案无法核验，请重新生成。")


def _view(db, row, identity, *, detail=True, after=0, cache=None):
    hidden = row.status == "stale" or (row.status == "cancelled" and row.error == CHANGED)
    source = None if hidden else _snapshot(db, row, identity, cache)
    stale = source is None
    status = "stale" if stale and row.status != "cancelled" else row.status
    data = {"id": row.id, "kind": row.kind, "datasetId": row.dataset_id,
            "question": row.question if not stale else "原任务依据已变化", "status": status,
            "canCancel": row.status in ACTIVE or row.status == "stale",
            "version": row.version, "revision": row.revision, "attempt": row.attempt,
            "updatedAt": row.updated_at.isoformat() + "Z"}
    if agent_policy.enabled() and not stale:
        agent_evidence.clean(row.question)
    if source:
        data["sourceTable"] = source["table"]
        if report := source.get("report"):
            data["reportBinding"] = {k: report[k] for k in ("reportCode", "position", "name", "version")}
    if detail:
        events = db.scalars(select(WorkEvent).where(WorkEvent.task_id == row.id, WorkEvent.seq > after,
                                                   WorkEvent.seq <= row.version).order_by(WorkEvent.seq))
        plan = {} if stale else json.loads(row.plan)
        data.update(fields=plan.get("fields", []), itemId=plan.get("itemId"), period=plan.get("period"),
                    sqlBefore=plan.get("sqlBefore"), sqlAfter=plan.get("sqlAfter"),
                    error=None if status == "cancelled" else CHANGED if stale else row.error,
                    events=[{"seq": e.seq, "status": e.status, "message": e.message,
                             "at": e.at.isoformat() + "Z"} for e in events],
                    result=_artifact(db, row, source) if status in {"awaiting_review", "completed"} else None)
        if data["result"] and row.kind == "extraction":
            data["result"].update(reviewScope="fields_only", reviewChecklist=work_analysis.review_scope(source))
    return data


def _history(db, user):
    require_enabled()
    identity = _identity(db, user.id, lock=True, actor=user)
    stmt = (select(Work).join(AssetScope, AssetScope.dataset_id == Work.dataset_id)
                      .join(Dataset, Dataset.asset_id == Work.dataset_id)
                      .where(_visible(db, user.id, identity), Work.user_id == user.id, Work.tenant_id == identity[0],
                             Work.department_id.in_(identity[1]), AssetScope.tenant_id == Work.tenant_id,
                             AssetScope.department_id == Work.department_id, Dataset.status == "ONLINE",
                             Dataset.owner_tenant_id == Work.tenant_id)
                      .order_by(Work.updated_at.desc(), Work.id))
    return stmt, identity


def list_tasks(db, user, limit=30, offset=0, *, reminders=False):
    stmt, identity = _history(db, user)
    if reminders:
        # Filter before pagination, so recent completed runs cannot crowd
        # out pending ones. Still revalidate each visible task in _view.
        stmt = stmt.where(Work.status.in_(("awaiting_input", "awaiting_review", "failed", "stale")))
    cache = {}
    items = [_view(db, row, identity, detail=False, cache=cache) for row in db.scalars(stmt.limit(limit).offset(offset))]
    if reminders:
        return [{key: item[key] for key in ("id", "kind", "status", "revision", "updatedAt")} for item in items]
    return items


def history_page(db, user, bucket, kind, limit, offset):
    """Filter by *live* state, including completed rows that no longer have valid evidence.

    The cursor counts inspected rows. Limit one request to 50 authorized checks so a
    long, sparse history never pins a policy lock for a full scan.
    """
    groups = {"active": ("queued", "running"), "done": ("completed",),
              "todo": ("awaiting_input", "awaiting_review", "failed", "stale"),
              "cancelled": ("cancelled",)}
    stmt, identity = _history(db, user)
    if kind:
        stmt = stmt.where(Work.kind == kind)
    if bucket == "todo":
        # A previously completed task may require a new review after dictionary changes.
        stmt = stmt.where(Work.status != "cancelled")
    elif bucket != "all":
        stmt = stmt.where(Work.status.in_(groups[bucket]))
    batch = db.scalars(stmt.offset(offset).limit(51)).all()
    cache, rows = {}, []
    cursor = None
    for i, row in enumerate(batch):
        if i == 50:
            cursor = offset + i
            break
        item = _view(db, row, identity, detail=False, cache=cache)
        if bucket != "all" and item["status"] not in groups[bucket]:
            continue
        if len(rows) == limit:
            cursor = offset + i
            break
        rows.append(item)
    return {"code": "OK", "data": rows, "nextOffset": cursor}


def get(db, user, task_id, after=0):
    require_enabled()
    identity = _identity(db, user.id, lock=True, actor=user)
    return _view(db, _owned(db, user, identity, task_id), identity, after=after)


def submit(db, user, body):
    _serialize_writers(db)
    identity = _identity(db, user.id, lock=True, actor=user)
    existing = db.scalar(select(Work).where(Work.user_id == user.id, Work.request_key == body["requestKey"]))
    if agent_policy.enabled():
        agent_evidence.clean(body)
        from backend.app.core.guidance import _validate_question
        _validate_question(body["question"].replace("SQL", "").replace("sql", ""))
    fingerprint = _digest(body)
    if existing:
        row = _owned(db, user, identity, existing.id)
        if row.request_hash != fingerprint:
            raise HTTPException(409, "提交标识已关联不同输入。")
    else:
        _admit(db, user.id, identity[0])
        plan = {key: body[key] for key in ("kind", "fields", "sqlBefore", "sqlAfter", "itemId", "period")
                if key in body}
        source = _source(db, user.id, identity, body["datasetId"], None, plan)
        if agent_policy.enabled():
            plan["authorization"] = agent_policy.access(db, user.id, identity[0], source["department"])["revision"]
        _validated(plan, source)
        needs_input = plan["kind"] == "extraction" and not plan["fields"]
        stamp = _now(db)
        title = body["question"]
        if agent_policy.enabled():
            title = ("字段定位" if body["kind"] == "extraction" else "结构差异核对") + " · " + source["name"]
        row = Work(id=str(uuid4()), user_id=user.id, tenant_id=identity[0],
                   department_id=source["department"], dataset_id=body["datasetId"],
                   request_key=body["requestKey"], request_hash=fingerprint,
                   question=title[:500], kind=body["kind"], plan=_json(plan), source_hash=_digest(source),
                   status="awaiting_input" if needs_input else "queued", version=1, revision=1, attempt=0,
                   created_at=stamp, updated_at=stamp, available_at=stamp)
        db.add(row)
        db.flush()
        _emit(db, row, "请补充所需物理字段。" if needs_input else "已进入部门任务队列。")
    value = _view(db, row, identity)
    db.commit()
    return value


def decide(db, user, task_id, body):
    _serialize_writers(db)
    identity = _identity(db, user.id, lock=True, actor=user)
    row = _owned(db, user, identity, task_id)
    replay = db.scalar(select(WorkEvent).where(WorkEvent.task_id == task_id,
                                              WorkEvent.request_key == body["requestKey"]))
    if replay:
        if replay.request_hash != _digest(body):
            raise HTTPException(409, "操作标识已被使用。")
        value = _view(db, row, identity)
        db.commit()
        return value
    if body["action"] == "cancel" and row.status == "cancelled" and row.version in (
            body["version"], body["version"] + 1):
        value = _view(db, row, identity)
        db.commit()
        return value
    if row.version != body["version"]:
        raise HTTPException(409, "任务已变化，请刷新后再操作。")
    if agent_policy.enabled():
        agent_evidence.clean(body)
    action = body["action"]
    current = _snapshot(db, row, identity)
    stale = row.status == "stale" or current is None
    if action == "cancel" and (row.status in ACTIVE or row.status == "stale"):
        _move(db, row, "cancelled", "本人取消了任务。", decision=body, error=CHANGED if stale else None)
    elif action == "approve" and row.status == "awaiting_review" and not stale:
        _artifact(db, row, current)
        message = "字段定位已复核" if row.kind == "extraction" else "SQL 结构差异已复核"
        _move(db, row, "completed", message + "，未发布或执行。", decision=body)
    elif (row.status != "cancelled" and
          ((action == "retry" and (stale or row.status == "failed")) or
           (action == "revise" and (stale or row.status in {"awaiting_input", "awaiting_review", "failed"})))):
        if row.revision >= MAX_REVISIONS:
            raise HTTPException(409, "已达修订上限，请新建任务。")
        _admit(db, user.id, identity[0], row.id)
        plan = json.loads(row.plan)
        if action == "revise":
            if row.kind == "extraction" and body.get("fields") and not (body.get("sqlBefore") or body.get("sqlAfter")):
                plan["fields"] = body["fields"]
            elif row.kind == "sql_diff" and body.get("sqlBefore") and body.get("sqlAfter") and not body.get("fields"):
                plan.update(sqlBefore=body["sqlBefore"], sqlAfter=body["sqlAfter"])
            else:
                raise HTTPException(422, "请提交新的字段清单或两段完整 SQL。")
        if row.kind == "extraction" and not plan["fields"]:
            raise HTTPException(422, "请先补充字段。")
        if agent_policy.enabled():
            plan["authorization"] = agent_policy.access(db, user.id, identity[0], row.department_id)["revision"]
        evidence = _source(db, user.id, identity, row.dataset_id, row.department_id, plan)
        _validated(plan, evidence)
        _move(db, row, "queued", "已按当前依据重新排队。", decision=body,
              revision=row.revision + 1, attempt=0, plan=_json(plan), source_hash=_digest(evidence))
    else:
        raise HTTPException(409, CHANGED if stale else "当前状态不支持该操作。")
    value = _view(db, row, identity)
    db.commit()
    return value


def _worker_snapshot(db, row, *, cache=None):
    try:
        identity = _identity(db, row.user_id, tenant=row.tenant_id, lock=True)
        if row.department_id not in identity[1]:
            return None
        return _snapshot(db, row, identity, cache)
    except HTTPException as exc:
        if exc.status_code in (403, 404):
            return None
        raise


def _live_count(stamp):
    other = aliased(Work)
    return (select(func.count()).select_from(other)
            .where(other.status == "running", other.lease_until > stamp))


def claim(db, *, lease_seconds=LEASE_SECONDS):
    if not 1 <= lease_seconds <= 300:
        raise ValueError("lease duration out of range")
    _serialize_writers(db)
    stamp = _now(db)
    if db.scalar(_live_count(stamp)) >= MAX_RUNNING:
        _release_stale(db, select(Work).where(Work.status == "running", Work.lease_until > stamp))
        if db.scalar(_live_count(stamp)) >= MAX_RUNNING:
            db.commit()
            return None
    other = aliased(Work)
    owner_running = (select(func.count()).select_from(other)
                     .where(other.status == "running", other.lease_until > stamp,
                            other.user_id == Work.user_id).correlate(Work).scalar_subquery())
    candidate = (select(Work).where(
        or_(and_(Work.status == "queued", Work.available_at <= stamp),
            and_(Work.status == "running", Work.lease_until <= stamp)),
        owner_running < MAX_RUNNING_USER)
        .order_by(Work.available_at, Work.id).limit(8).execution_options(populate_existing=True))
    for row in db.scalars(candidate).all():
        if row.attempt >= MAX_ATTEMPTS:
            _move(db, row, "failed", "执行租约多次失效。", error="请确认执行器状态后重试。")
            continue
        source = _worker_snapshot(db, row)
        if source is None:
            _move(db, row, "stale", CHANGED, error=CHANGED)
            continue
        message = "旧执行器已失联，新执行器重新领取。" if row.status == "running" else "执行器已领取，正在核对依据。"
        _move(db, row, "running", message, attempt=row.attempt + 1,
              lease_until=_now(db) + timedelta(seconds=lease_seconds))
        detached = Claim(row.id, row.version, json.loads(row.plan), source)
        db.commit()
        return detached
    db.commit()
    return None


def _active_claim(db, lease):
    _serialize_writers(db)
    row = db.get(Work, lease.task_id, populate_existing=True)
    if (not row or row.status != "running" or row.version != lease.fence or
            not row.lease_until or row.lease_until <= _now(db)):
        raise HTTPException(409, "任务租约已失效。")
    if _worker_snapshot(db, row) is None:
        _move(db, row, "stale", CHANGED, live=True, error=CHANGED)
        db.commit()
        return None
    return row


def finish(db, lease, result):
    row = _active_claim(db, lease)
    if row is None:
        return "stale"
    if (_digest(lease.source) != row.source_hash or _json(lease.plan) != row.plan
            or not isinstance(result, dict) or result.get("sqlExecuted") is not False
            or not result.get("evidence") or not result.get("summary")
            or len(_json(result).encode("utf-8")) > 256_000):
        raise work_analysis.PlanError("无法核验草案或结果超过限制。")
    if agent_policy.enabled():
        work_analysis.verify_delivery(lease.plan, lease.source, result)
    _move(db, row, "awaiting_review", "草案已生成，等待本人复核。", live=True)
    db.add(WorkArtifact(task_id=row.id, revision=row.revision, source_hash=row.source_hash,
                        payload=_json(result), content_hash=_digest(result), at=row.updated_at))
    db.commit()
    return "awaiting_review"


def fail(db, lease, *, retryable=True):
    row = _active_claim(db, lease)
    if row is None:
        return "stale"
    retry = retryable and row.attempt < MAX_ATTEMPTS
    message = ("执行暂时失败，将限次重试。" if retry else
               "执行失败，请核对字段、受支持的语法及任务预算。")
    state = "queued" if retry else "failed"
    _move(db, row, state, message, live=True, error=message,
          available_at=_now(db) + timedelta(seconds=2 ** row.attempt))
    db.commit()
    return state


def sweep(db):
    """Release idle review quotas without deleting decisions or submitted work."""
    _serialize_writers(db)
    cutoff = _now(db) - timedelta(days=7)
    released = _release_stale(db, select(Work).where(Work.status.in_(ACTIVE)), cutoff=cutoff)
    db.commit()
    return released


def run_once(factory):
    """One process claims one item. Slow work happens without a checked-out connection."""
    with factory() as db:
        lease = claim(db)
    if not lease:
        return "idle"
    try:
        result = work_analysis.analyze(lease.plan, lease.source)
        with factory() as db:
            return finish(db, lease, result)
    except HTTPException as exc:
        if exc.status_code == 409:
            return "superseded"
        raise
    except work_analysis.PlanError:
        retryable = False
    except Exception:
        # Never write SQL, user input, URLs or raw runtime errors to a task/event log.
        retryable = True
    with factory() as db:
        try:
            return fail(db, lease, retryable=retryable)
        except HTTPException as exc:
            if exc.status_code == 409:
                return "superseded"
            raise
