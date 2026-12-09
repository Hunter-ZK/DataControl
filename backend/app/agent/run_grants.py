"""Run-scoped capability lifecycle owned by Portal, never by the model."""
from __future__ import annotations

import hashlib
import secrets
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update, delete
from sqlalchemy.exc import IntegrityError

from backend.app.core import access_policy, auth_sessions
from backend.app.db.application_models import AgentRunGrant, AgentBusinessTask, AgentTurn, AgentConversation
from backend.app.db.models import User
from backend.app.db.session import SessionLocal

TTL_SECONDS = 1800


class GrantDenied(PermissionError):
    pass


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _subject_live(db, grant):
    user = db.get(User, grant.user_id, populate_existing=True)
    if not user or user.status != "ENABLED":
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
                    and grant.model_mode == "local-deepseek" and grant.task_tier == "multi")
    return grant.purpose == "one_shot" and grant.resource_id is None and grant.fence is None


def issue(db, *, user_id, run_id, model_mode, task_tier, purpose, resource_id=None, fence=None,
          auth_session_digest=None):
    if user_id is None:
        raise GrantDenied("Run requires an authenticated user")
    stamp = now()
    token = secrets.token_urlsafe(48)
    row = AgentRunGrant(token_sha256=digest(token), run_id=run_id, user_id=user_id,
                        purpose=purpose, resource_id=resource_id, fence=fence, model_mode=model_mode,
                        auth_session_digest=auth_session_digest,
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
    return token


def verify(db, token):
    if not isinstance(token, str) or not 32 <= len(token) <= 128:
        raise GrantDenied("Invalid run capability")
    row = db.scalar(select(AgentRunGrant).where(AgentRunGrant.token_sha256 == digest(token))
                    .execution_options(populate_existing=True))
    if not row or row.revoked_at is not None or row.expires_at <= now() or not _subject_live(db, row):
        raise GrantDenied("Run capability expired, revoked or unauthorized")
    return {"principal": f"user:{row.user_id}", "runId": row.run_id,
            "purpose": row.purpose, "modelMode": row.model_mode, "taskTier": row.task_tier}


def revoke(db, token):
    db.execute(update(AgentRunGrant).where(AgentRunGrant.token_sha256 == digest(token),
                                          AgentRunGrant.revoked_at.is_(None)).values(revoked_at=now()))
    db.commit()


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
