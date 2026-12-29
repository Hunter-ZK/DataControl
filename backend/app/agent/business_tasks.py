"""P3 business-task state machine; no model loop or production execution.

All transitions use compare-and-swap version fencing. Workers commit their
artifact in the same transaction as the state transition. Never hold a DB
transaction across a model call.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from fastapi import HTTPException

from backend.app.agent.history import _safe_answer, public_answer
from backend.app.agent import admission, task_plan
from backend.app.agent.admission import now
from backend.app.core import knowledge_epoch, access_policy, scoped_boundary
from backend.app.db.application_models import AgentBusinessTask, AgentTaskArtifact, AgentTaskDecision, AgentTaskCheckpoint
from backend.app.db.models import User

TERMINAL = {"completed", "failed", "cancelled"}
LEASE_SECONDS = 180
MAX_ACTIVE_TASKS_PER_USER = 10
MAX_ACTIVE_TASKS_GLOBAL = 100


def database_enabled(db):
    dialect = db.get_bind().dialect.name
    return dialect == "sqlite" or (
        dialect == "postgresql" and os.getenv("DATACONTROL_AGENT_POSTGRES") == "1")


def running_limit(db):
    """Explicitly isolated legacy Agent queue, never the organization pilot."""
    if (access_policy.ENV not in {"development", "test"} or access_policy.scoped_pilot()
            or not database_enabled(db) or scoped_boundary.has_organizations(db)):
        raise HTTPException(503, "Business tasks disabled for this application profile")
    if db.get_bind().dialect.name == "postgresql" and access_policy.business_model_mode() == "deepseek":
        return 2  # Leave room for conversations under the four-run cap.
    return 1


def owned(db: Session, user_id: int, task_id: str):
    row = db.get(AgentBusinessTask, task_id, populate_existing=True)
    if row is None or row.user_id != user_id:
        raise HTTPException(404, "Business task not found")
    return row


def create(db: Session, user_id: int, request_key: str, question: str, task_type="general"):
    question = question.strip()
    if task_type not in {"general", "extraction"}:
        raise HTTPException(422, "Unsupported task type")
    if not question or len(question) > 4000:
        raise HTTPException(422, "Invalid business task question")
    def existing():
        row = db.scalar(select(AgentBusinessTask).where(
            AgentBusinessTask.user_id == user_id, AgentBusinessTask.request_key == request_key))
        if row and (row.question != question or row.task_type != task_type):
            raise HTTPException(409, "Request key already belongs to another task")
        return row
    running_limit(db)
    admission.lock(db)
    enabled = select(User.id).where(User.id == user_id, User.status == "ENABLED", User.role != "SCOPED")
    if db.scalar(enabled.with_for_update(read=True)) is None:
        db.rollback()
        raise HTTPException(403, "Task owner is not enabled")
    try:
        row = existing()
    except HTTPException:
        db.rollback()
        raise
    if row:
        db.commit()
        return row
    active = AgentBusinessTask.status.not_in(TERMINAL)
    active_total = db.scalar(select(func.count()).select_from(AgentBusinessTask).where(active))
    active_user = db.scalar(select(func.count()).select_from(AgentBusinessTask).where(
        active, AgentBusinessTask.user_id == user_id))
    if active_total >= MAX_ACTIVE_TASKS_GLOBAL or active_user >= MAX_ACTIVE_TASKS_PER_USER:
        db.rollback()
        raise HTTPException(429, "Active task quota reached", headers={"Retry-After": "30"})
    stamp = now(db)
    row = AgentBusinessTask(id=str(uuid4()), user_id=user_id, request_key=request_key,
                            question=question, task_type=task_type, plan_revision=1, status="queued", version=1, attempt=0,
                            max_attempts=3, created_at=stamp, updated_at=stamp)
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        row = existing()
        if row is None:
            raise
    return row


def _cas(db, row, *, require_live=False, require_expired=False, **values):
    conditions = [
        AgentBusinessTask.id == row.id, AgentBusinessTask.version == row.version,
        AgentBusinessTask.status == row.status,
    ]
    stamp = now(db)
    if require_live:
        conditions.append(AgentBusinessTask.lease_until > stamp)
    if require_expired:
        conditions.append(AgentBusinessTask.lease_until <= stamp)
    count = db.execute(update(AgentBusinessTask).where(*conditions).values(version=row.version + 1, updated_at=stamp, **values)
       .execution_options(synchronize_session=False)).rowcount
    if count != 1:
        db.rollback()
        raise HTTPException(409, "Task state changed; reload before retrying")


def claim(db: Session, *, lease_seconds: int = LEASE_SECONDS):
    """Claim a queued task or recover an expired attempt, using an atomic fence."""
    if not 1 <= lease_seconds <= 900:
        raise ValueError("Invalid lease duration")
    limit = running_limit(db)
    admission.lock(db)
    stamp = now(db)
    task = AgentBusinessTask
    busy = db.scalars(select(task.user_id).where(
        task.status == "running", task.lease_until > stamp)).all()
    if len(busy) >= limit:
        db.commit()
        return None
    # Exclude busy owners before LIMIT so a long backlog cannot block other owners.
    eligible = or_(task.status == "queued", and_(task.status == "running", task.lease_until <= stamp))
    rows = db.scalars(select(task).where(eligible, task.user_id.not_in(busy))
                      .order_by(task.created_at, task.id).limit(20)
                      .execution_options(populate_existing=True)).all()
    for row in rows:
        user = db.get(User, row.user_id, populate_existing=True)
        try:
            if user is None or user.status != "ENABLED" or user.role == "SCOPED" or row.attempt >= row.max_attempts:
                _cas(db, row, require_expired=row.status == "running", status="failed", lease_until=None,
                     error="Owner disabled or attempt budget exhausted")
                continue
            _cas(db, row, require_expired=row.status == "running",
                 status="running", attempt=row.attempt + 1,
                 lease_until=stamp + timedelta(seconds=lease_seconds), error=None)
            claimed = {"taskId": row.id, "fence": row.version + 1, "attempt": row.attempt + 1,
                       "question": row.question, "taskType": row.task_type,
                       "planRevision": row.plan_revision, "userId": row.user_id}
            db.commit()
            return claimed
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            # CAS rolled back and released the lock. Re-enter on the next poll.
            return None
    db.commit()
    return None


def _worker_row(db, task_id, fence):
    row = db.get(AgentBusinessTask, task_id, populate_existing=True)
    if (row is None or row.status != "running" or row.version != fence
            or row.lease_until is None or row.lease_until <= now(db)):
        raise HTTPException(409, "Worker lease expired or task changed")
    return row


def renew(db, task_id, fence, *, lease_seconds=LEASE_SECONDS):
    if not 1 <= lease_seconds <= 900:
        raise ValueError("Invalid lease duration")
    admission.lock(db)
    row = _worker_row(db, task_id, fence)
    user = db.get(User, row.user_id, populate_existing=True)
    if user is None or user.status != "ENABLED" or user.role == "SCOPED":
        raise HTTPException(409, "Task owner no longer enabled")
    stamp = now(db)
    changed = db.execute(update(AgentBusinessTask).where(
        AgentBusinessTask.id == task_id, AgentBusinessTask.version == fence,
        AgentBusinessTask.status == "running", AgentBusinessTask.lease_until > stamp
    ).values(lease_until=stamp + timedelta(seconds=lease_seconds), updated_at=stamp)
      .execution_options(synchronize_session=False)).rowcount
    if changed != 1:
        db.rollback()
        raise HTTPException(409, "Worker lease lost")
    db.commit()


def decisions(db, task_id):
    return db.scalars(select(AgentTaskDecision).where(AgentTaskDecision.task_id == task_id)
                      .order_by(AgentTaskDecision.task_version)).all()


def fail(db, task_id, fence, *, retryable=True, reason="Agent attempt failed"):
    row = _worker_row(db, task_id, fence)
    status = "queued" if retryable and row.attempt < row.max_attempts else "failed"
    _cas(db, row, require_live=True, status=status, lease_until=None, error=reason[:240])
    db.commit()


def restart_for_knowledge(db, task_id, fence):
    row = _worker_row(db, task_id, fence)
    status = "queued" if row.attempt < row.max_attempts else "failed"
    _cas(db, row, require_live=True, status=status, plan_revision=row.plan_revision + 1,
         lease_until=None, error="Knowledge changed; restart required")
    db.commit()


def defer_capacity(db, task_id, fence):
    """No failed model attempt occurred; preserve checkpoints and retry budget."""
    row = _worker_row(db, task_id, fence)
    _cas(db, row, require_live=True, status="queued", attempt=max(0, row.attempt - 1),
         lease_until=None, error="Waiting for model capacity")
    db.commit()


def _safe_result(result):
    if (not isinstance(result, dict) or result.get("sqlExecuted") is not False
            or result.get("hiddenReasoningExposed") is not False
            or not isinstance(result.get("answer"), str) or not result["answer"].strip()):
        raise ValueError("Invalid or unsafe Agent result")
    return public_answer(_safe_answer(result))


def _content(value):
    content = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(content.encode("utf-8")) > 512_000:
        raise ValueError("Artifact exceeds size budget")
    return content, hashlib.sha256(content.encode()).hexdigest()


def checkpoints(db, row):
    return {c.stage: c for c in db.scalars(select(AgentTaskCheckpoint).where(
        AgentTaskCheckpoint.task_id == row.id, AgentTaskCheckpoint.plan_revision == row.plan_revision)).all()}


def _checkpoint(db, row, stage, safe):
    content, digest = _content(safe)
    db.add(AgentTaskCheckpoint(id=str(uuid4()), task_id=row.id, plan_revision=row.plan_revision,
                              stage=stage, attempt=row.attempt, result_json=content,
                              content_sha256=digest, created_at=now(db)))


def save_checkpoint(db, task_id, fence, stage, result):
    row = _worker_row(db, task_id, fence)
    user = db.get(User, row.user_id, populate_existing=True)
    if user is None or user.status != "ENABLED" or user.role == "SCOPED":
        raise HTTPException(409, "Task owner no longer enabled")
    if row.task_type != "extraction" or stage not in task_plan.STAGE_IDS[:-1]:
        raise ValueError("Unknown intermediate stage")
    safe = _safe_result(result)
    knowledge_epoch.assert_current(db, safe.get("knowledgeRevision"))
    if task_plan.stage_issues(stage, safe):
        raise ValueError("Stage does not have sufficient evidence")
    prior = checkpoints(db, row)
    expected = task_plan.STAGE_IDS[:task_plan.STAGE_IDS.index(stage)]
    if any(s not in prior for s in expected):
        raise ValueError("Stage dependencies incomplete")
    if stage in prior:
        return  # first committed checkpoint remains immutable
    # Fence check and insert in one transaction; no lease/version change.
    stamp = now(db)
    changed = db.execute(update(AgentBusinessTask).where(
        AgentBusinessTask.id == task_id, AgentBusinessTask.version == fence,
        AgentBusinessTask.status == "running", AgentBusinessTask.lease_until > stamp
    ).values(updated_at=stamp).execution_options(synchronize_session=False)).rowcount
    if changed != 1:
        db.rollback()
        raise HTTPException(409, "Worker lease lost")
    _checkpoint(db, row, stage, safe)
    db.commit()


def publish_draft(db, task_id, fence, result, *, stage=None):
    row = _worker_row(db, task_id, fence)
    if (not isinstance(result, dict) or result.get("sqlExecuted") is not False
            or result.get("hiddenReasoningExposed") is not False
            or not isinstance(result.get("answer"), str) or not result["answer"].strip()):
        raise ValueError("Invalid or unsafe Agent result")
    user = db.get(User, row.user_id, populate_existing=True)
    if user is None or user.status != "ENABLED" or user.role == "SCOPED":
        _cas(db, row, require_live=True, status="failed", lease_until=None, error="Owner disabled")
        db.commit()
        raise HTTPException(409, "Task owner no longer enabled")
    safe = _safe_result(result)
    knowledge_epoch.assert_current(db, safe.get("knowledgeRevision"))
    if row.task_type == "extraction":
        prior = checkpoints(db, row)
        for checkpoint in prior.values():
            knowledge_epoch.assert_current(db, json.loads(checkpoint.result_json).get("knowledgeRevision"))
        issues = task_plan.stage_issues(stage, safe) if stage in task_plan.STAGE_IDS else ["unknown_stage"]
        missing = [s for s in task_plan.STAGE_IDS[:-1] if s not in prior]
        if stage == "delivery" and not issues and not missing:
            _checkpoint(db, row, stage, safe)
        safe["deliverable"] = {
            "planId": task_plan.PLAN_ID, "planRevision": row.plan_revision, "lastStage": stage,
            "sections": [{"stage": s, "sha256": prior[s].content_sha256,
                          "result": json.loads(prior[s].result_json)}
                         for s in task_plan.STAGE_IDS[:-1] if s in prior],
            "validation": {"complete": stage == "delivery" and not issues and not missing,
                           "issues": issues + ["missing_stage:" + s for s in missing],
                           "businessCorrectness": "manual_review_required", "productionExecution": False},
        }
    content, digest = _content(safe)
    status = "waiting_input" if safe.get("clarification") else "waiting_review"
    _cas(db, row, require_live=True, status=status, lease_until=None, error=None)
    db.add(AgentTaskArtifact(id=str(uuid4()), task_id=task_id, attempt=row.attempt,
                             content_json=content, content_sha256=digest,
                             created_at=now(db)))
    db.commit()


def latest_artifact(db, row):
    return db.scalar(select(AgentTaskArtifact).where(
        AgentTaskArtifact.task_id == row.id, AgentTaskArtifact.attempt == row.attempt))


def decide(db, user_id, task_id, version, kind, note, artifact_id=None):
    row = owned(db, user_id, task_id)
    note = note.strip()
    if row.version != version or row.status in TERMINAL:
        raise HTTPException(409, "Task state changed or is terminal")
    if not note or len(note) > 2000:
        raise HTTPException(422, "Decision requires a bounded note")
    artifact = latest_artifact(db, row)
    if kind == "cancel":
        target = "cancelled"
        artifact = None
    else:
        if not artifact or artifact.id != artifact_id:
            raise HTTPException(409, "Decision must reference current artifact")
        if kind == "clarify" and row.status == "waiting_input":
            target = "queued"
        elif kind == "revise" and row.status == "waiting_review":
            target = "queued"
        elif kind == "approve" and row.status == "waiting_review":
            if hashlib.sha256(artifact.content_json.encode()).hexdigest() != artifact.content_sha256:
                raise HTTPException(409, "Artifact integrity check failed")
            result = json.loads(artifact.content_json)
            try:
                knowledge_epoch.assert_current(db, result.get("knowledgeRevision"))
            except knowledge_epoch.KnowledgeChanged as exc:
                raise HTTPException(409, "Knowledge changed; revise task before approval") from exc
            calls = {(e.get("tool"), e.get("callId")) for e in result.get("events", [])
                     if e.get("type") == "tool_call" and e.get("callId")}
            completed = {(e.get("tool"), e.get("callId")) for e in result.get("events", [])
                         if e.get("type") == "tool_result" and e.get("status") in {"completed", "success"}
                         and (e.get("tool"), e.get("callId")) in calls}
            if result.get("clarification"):
                raise HTTPException(409, "Clarification remains unresolved")
            if row.task_type == "extraction":
                package = result.get("deliverable") or {}
                if access_policy.ENV != "test":
                    for checkpoint in checkpoints(db, row).values():
                        try:
                            knowledge_epoch.assert_current(db, json.loads(checkpoint.result_json).get("knowledgeRevision"))
                        except knowledge_epoch.KnowledgeChanged as exc:
                            raise HTTPException(409, "Checkpoint knowledge changed; revise task") from exc
                if (package.get("planRevision") != row.plan_revision
                        or (package.get("validation") or {}).get("complete") is not True
                        or set(checkpoints(db, row)) != set(task_plan.STAGE_IDS)
                        or task_plan.stage_issues("delivery", result)):
                    raise HTTPException(409, "Extraction deliverable has incomplete stage or validation evidence")
            if result.get("sql"):
                validation = result.get("validation") or {}
                trust = (result.get("evidence") or {}).get("sqlTrust") or {}
                source = result.get("sqlSourceCallId")
                if (not source or source != result.get("validationCallId")
                        or not any(cid == source and tool in {"validate_sql", "compile_query", "revise_query"}
                                   for tool, cid in completed)
                        or result.get("validationState") != "passed" or validation.get("valid") is not True
                        or validation.get("execution_allowed") is not False
                        or trust.get("status") != "static_checked"
                        or trust.get("sqlSha256") != hashlib.sha256(result["sql"].encode()).hexdigest()):
                    raise HTTPException(409, "SQL lacks current bound static evidence")
            elif not completed:
                raise HTTPException(409, "No successful tool evidence for business deliverable")
            target = "completed"
        else:
            raise HTTPException(409, "Decision not allowed in current state")
        if target == "queued" and row.attempt >= row.max_attempts:
            raise HTTPException(409, "Task attempt budget exhausted")
    revision = row.plan_revision + 1 if target == "queued" else row.plan_revision
    _cas(db, row, status=target, lease_until=None, error=None, plan_revision=revision)
    db.add(AgentTaskDecision(id=str(uuid4()), task_id=task_id, task_version=version,
                            actor_id=user_id, artifact_id=artifact.id if artifact else None,
                            kind=kind, note=note, created_at=now(db)))
    db.commit()
    db.refresh(row)
    return row


def serialize(db, row, *, detail=False):
    data = {"id": row.id, "question": row.question, "status": row.status,
            "version": row.version, "attempt": row.attempt, "maxAttempts": row.max_attempts,
            "taskType": row.task_type, "planRevision": row.plan_revision,
            "createdAt": row.created_at.isoformat() + "Z", "updatedAt": row.updated_at.isoformat() + "Z",
            "error": row.error, "productionExecution": False}
    if detail:
        if row.task_type == "extraction":
            prior = checkpoints(db, row)
            data["plan"] = {"id": task_plan.PLAN_ID, "stages": [
                {"id": s, "title": title, "dependsOn": list(task_plan.STAGE_IDS[:i]),
                 "status": "saved" if s in prior else "pending",
                 "attempt": prior[s].attempt if s in prior else None,
                 "sha256": prior[s].content_sha256 if s in prior else None,
                 "result": json.loads(prior[s].result_json) if s in prior else None}
                for i, (s, title, _) in enumerate(task_plan.STAGES)]}
        data["artifacts"] = [{"id": a.id, "attempt": a.attempt, "sha256": a.content_sha256,
                              "result": json.loads(a.content_json)}
                             for a in db.scalars(select(AgentTaskArtifact).where(
                                 AgentTaskArtifact.task_id == row.id).order_by(AgentTaskArtifact.attempt)).all()]
        data["decisions"] = [{"kind": d.kind, "note": d.note, "artifactId": d.artifact_id,
                              "taskVersion": d.task_version} for d in decisions(db, row.id)]
    return data
