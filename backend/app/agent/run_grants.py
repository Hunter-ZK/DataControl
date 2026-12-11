"""Run-scoped capability lifecycle owned by Portal, never by the model."""
from __future__ import annotations

import hashlib
import secrets
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update, delete, func
from sqlalchemy.orm import aliased
from sqlalchemy.exc import IntegrityError

from backend.app.core import access_policy, auth_sessions, knowledge_epoch
from backend.app.agent import grant_telemetry
from backend.app.db.application_models import AgentRunGrant, AgentBusinessTask, AgentTurn, AgentConversation
from backend.app.db.models import User
from backend.app.db.session import SessionLocal

TTL_SECONDS = 1800
EXECUTION_LEASE_SECONDS = 45
MAX_ACTIVE_RUNS = 4
MAX_LOCAL_RUNS = 1


class CapacityUnavailable(RuntimeError):
    pass


class GrantDenied(PermissionError):
    pass


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _subject_live(db, grant):
    user = db.get(User, grant.user_id, populate_existing=True)
    if (not user or user.status != "ENABLED" or user.role == "SCOPED"
            or access_policy.scoped_pilot() or not access_policy.model_allowed(grant.model_mode)):
        return False
    if grant.knowledge_revision is not None and grant.knowledge_revision != knowledge_epoch.current(db):
        return False
    if grant.auth_session_digest:
        session_user = auth_sessions.live_user(db, grant.auth_session_digest)
        if not session_user or session_user.id != grant.user_id:
            return False
    elif grant.purpose != "business" and access_policy.ENV != "test":
        return False
    if grant.purpose == "conversation":
        turn = db.get(AgentTurn, grant.run_id, populate_existing=True)
        conversation = db.get(AgentConversation, turn.conversation_id, populate_existing=True) if turn else None
        return bool(turn and conversation and conversation.id == grant.resource_id
                    and conversation.user_id == grant.user_id and turn.status in {"queued", "running"}
                    and turn.model_mode == grant.model_mode and conversation.task_tier == grant.task_tier)
    if grant.purpose == "business":
        row = db.get(AgentBusinessTask, grant.resource_id, populate_existing=True)
        return bool(row and row.user_id == grant.user_id and row.status == "running"
                    and row.version == grant.fence and row.lease_until and row.lease_until > now()
                    and grant.model_mode == access_policy.business_model_mode() and grant.task_tier == "multi")
    return grant.purpose == "one_shot" and grant.resource_id is None and grant.fence is None


def issue(db, *, user_id, run_id, model_mode, task_tier, purpose, resource_id=None, fence=None,
          auth_session_digest=None):
    if user_id is None:
        raise GrantDenied("Run requires an authenticated user")
    stamp = now()
    revision = knowledge_epoch.current(db)
    token = secrets.token_urlsafe(48)
    row = AgentRunGrant(token_sha256=digest(token), run_id=run_id, user_id=user_id,
                        purpose=purpose, resource_id=resource_id, fence=fence, model_mode=model_mode,
                        auth_session_digest=auth_session_digest, knowledge_revision=revision,
                        task_tier=task_tier, created_at=stamp,
                        expires_at=stamp + timedelta(seconds=TTL_SECONDS))
    if not _subject_live(db, row):
        raise GrantDenied("Run subject is not authorized or is no longer active")
    # Retain recent revocation records for investigation; no clear credentials.
    db.execute(delete(AgentRunGrant).where(AgentRunGrant.expires_at < stamp - timedelta(days=7)))
    db.add(row)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise GrantDenied("Run identity already assigned") from exc
    grant_telemetry.emit("grant_issued", run_id)
    return token


def verify(db, token, *, require_active=False):
    if not isinstance(token, str) or not 32 <= len(token) <= 128:
        raise GrantDenied("Invalid run capability")
    row = db.scalar(select(AgentRunGrant).where(AgentRunGrant.token_sha256 == digest(token))
                    .execution_options(populate_existing=True))
    if not row or row.revoked_at is not None or row.expires_at <= now() or not _subject_live(db, row):
        raise GrantDenied("Run capability expired, revoked or unauthorized")
    if require_active and (row.activated_at is None or row.execution_lease_until is None
                           or row.execution_lease_until <= now()):
        raise GrantDenied("Run execution lease is inactive")
    return {"principal": f"user:{row.user_id}", "runId": row.run_id,
            "purpose": row.purpose, "modelMode": row.model_mode, "taskTier": row.task_tier,
            "knowledgeRevision": row.knowledge_revision}


def activate(db, token, *, run_id, model_mode, task_tier):
    """Single-use admission; conditional update shares SQLite capacity across callers.

    Formal multi-writer database support requires separate transaction tests.
    """
    identity = verify(db, token)
    if (identity["runId"], identity["modelMode"], identity["taskTier"]) != (run_id, model_mode, task_tier):
        raise GrantDenied("Run capability does not match request")
    stamp = now()
    other = aliased(AgentRunGrant)
    active = (other.activated_at.is_not(None), other.revoked_at.is_(None),
              other.expires_at > stamp, other.execution_lease_until > stamp)
    conditions = [
        AgentRunGrant.token_sha256 == digest(token),
        AgentRunGrant.activated_at.is_(None), AgentRunGrant.revoked_at.is_(None),
        AgentRunGrant.expires_at > stamp,
        select(func.count()).select_from(other).where(*active).scalar_subquery() < MAX_ACTIVE_RUNS,
    ]
    if model_mode == "local-deepseek":
        conditions.append(select(func.count()).select_from(other).where(
            *active, other.model_mode == "local-deepseek").scalar_subquery() < MAX_LOCAL_RUNS)
    count = db.execute(update(AgentRunGrant).where(*conditions).values(
        activated_at=stamp, execution_lease_until=stamp + timedelta(seconds=EXECUTION_LEASE_SECONDS)
    ).execution_options(synchronize_session=False)).rowcount
    if count != 1:
        db.rollback()
        row = db.get(AgentRunGrant, digest(token), populate_existing=True)
        if row is None or row.activated_at is not None or row.revoked_at is not None or row.expires_at <= now():
            raise GrantDenied("Run capability was already used or revoked")
        raise CapacityUnavailable("Agent execution capacity unavailable")
    db.commit()
    verified = verify(db, token, require_active=True)
    grant_telemetry.emit("grant_activated", run_id)
    return verified


def heartbeat(db, token):
    identity = verify(db, token, require_active=True)
    stamp = now()
    count = db.execute(update(AgentRunGrant).where(
        AgentRunGrant.token_sha256 == digest(token), AgentRunGrant.revoked_at.is_(None),
        AgentRunGrant.expires_at > stamp, AgentRunGrant.execution_lease_until > stamp
    ).values(execution_lease_until=stamp + timedelta(seconds=EXECUTION_LEASE_SECONDS))
       .execution_options(synchronize_session=False)).rowcount
    if count != 1:
        db.rollback()
        raise GrantDenied("Run execution lease lost")
    db.commit()
    return identity


def revoke(db, token):
    row = db.get(AgentRunGrant, digest(token), populate_existing=True)
    run_id = row.run_id if row else None
    count = db.execute(update(AgentRunGrant).where(AgentRunGrant.token_sha256 == digest(token),
                                                  AgentRunGrant.revoked_at.is_(None)).values(revoked_at=now())).rowcount
    db.commit()
    if count == 1:
        grant_telemetry.emit("grant_revoked", run_id)


@contextmanager
def grant_headers(**identity):
    if access_policy.ENV == "test":
        # Explicit synthetic fixture profile keeps legacy unit adapters working.
        yield {}
        return
    with SessionLocal() as db:
        token = issue(db, **identity)
    try:
        yield {"X-DataControl-Run": token}
    finally:
        with SessionLocal() as db:
            revoke(db, token)
