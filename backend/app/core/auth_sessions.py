"""Opaque server-side bearer sessions. No browser role or identity claims are trusted."""
from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update

from backend.app.core.security import TOKEN_TTL_SECONDS
from backend.app.db.application_models import AuthSession, AuditLog
from backend.app.db.models import User


def now():
    return datetime.now(UTC).replace(tzinfo=None)


PORTAL_PREFIX = "dc_session_"
ADMIN_PREFIX = "dc_admin_session_"


def token_audience(token):
    if not isinstance(token, str):
        return None
    if token.startswith(ADMIN_PREFIX):
        return "admin"
    if token.startswith(PORTAL_PREFIX):
        return "portal"
    return None


def token_digest(token):
    if not isinstance(token, str) or token_audience(token) is None or not 50 <= len(token) <= 128:
        return None
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def live_user(db, digest):
    if not digest:
        return None
    return db.scalar(select(User).join(AuthSession, AuthSession.user_id == User.id)
                     .where(AuthSession.token_sha256 == digest, AuthSession.revoked_at.is_(None),
                            AuthSession.expires_at > now(), User.status == "ENABLED")
                     .execution_options(populate_existing=True))


def issue(db, user, *, audience="portal"):
    if audience not in {"portal", "admin"}:
        raise ValueError("Unknown session audience")
    stamp = now()
    token = (ADMIN_PREFIX if audience == "admin" else PORTAL_PREFIX) + secrets.token_urlsafe(48)
    db.execute(delete(AuthSession).where(AuthSession.expires_at < stamp - timedelta(days=7)))
    db.add(AuthSession(token_sha256=token_digest(token), user_id=user.id,
                       created_at=stamp, expires_at=stamp + timedelta(seconds=TOKEN_TTL_SECONDS)))
    db.add(AuditLog(user_id=user.id, action="AUTH_ADMIN_LOGIN" if audience == "admin" else "AUTH_LOGIN", target_type="SESSION"))
    db.commit()
    return token


def revoke(db, digest, user_id=None, *, all_sessions=False):
    if not digest:
        return
    conditions = [AuthSession.revoked_at.is_(None)]
    if all_sessions:
        conditions.append(AuthSession.user_id == user_id)
    else:
        conditions.append(AuthSession.token_sha256 == digest)
        if user_id is not None:
            conditions.append(AuthSession.user_id == user_id)
    count = db.execute(update(AuthSession).where(*conditions).values(revoked_at=now())).rowcount
    if count:
        db.add(AuditLog(user_id=user_id, action="AUTH_LOGOUT_ALL" if all_sessions else "AUTH_LOGOUT",
                        target_type="SESSION"))
    db.commit()
