"""Local account lifecycle and credential revocation, atomic in the application DB."""
from __future__ import annotations

from sqlalchemy import update, select
from backend.app.core import auth_sessions
from backend.app.core.security import hash_password
from backend.app.db.application_models import AuthSession, AgentRunGrant, AuditLog
from backend.app.db.models import User
from backend.app.db.organization_models import Membership


class AccountConflict(RuntimeError):
    pass


def validate_password(password, username):
    if not 15 <= len(password) <= 128:
        raise ValueError("Password must contain 15–128 characters")
    lower = password.casefold()
    if lower in {"datacontrol123!", "datacontroladmin123!", "passwordpassword", "123456789012345"} or (
        len(username) >= 4 and username.casefold() in lower
    ) or len(set(password)) < 5:
        raise ValueError("Choose a less predictable password")


def revoke_credentials(db, user_id):
    stamp = auth_sessions.now()
    for model in (AuthSession, AgentRunGrant):
        db.execute(update(model).where(model.user_id == user_id,
                       model.revoked_at.is_(None)).values(revoked_at=stamp))


def replace_password(db, user, password, *, actor_id, previous_hash, force_change=False):
    validate_password(password, user.username)
    changed = db.execute(update(User).where(User.id == user.id, User.password_hash == previous_hash,
                             User.status == user.status).values(password_hash=hash_password(password))
                         .execution_options(synchronize_session=False)).rowcount
    if changed != 1:
        db.rollback()
        raise AccountConflict("Account changed; reload before retrying")
    db.execute(update(Membership).where(Membership.user_id == user.id).values(must_change_password=force_change))
    revoke_credentials(db, user.id)
    db.add(AuditLog(user_id=actor_id, action="ACCOUNT_PASSWORD_CHANGED",
                    target_type="USER", target_id=str(user.id)))
    db.commit()


def set_status(db, user, status, *, actor_id):
    if status not in {"ENABLED", "DISABLED"}:
        raise ValueError("Unsupported account status")
    if status == "DISABLED" and user.role == "ADMIN":
        another = select(User.id).where(User.id != user.id, User.role == "ADMIN",
                                        User.status == "ENABLED").exists()
    else:
        another = True
    changed = db.execute(update(User).where(User.id == user.id, User.status == user.status,
                       another).values(status=status).execution_options(synchronize_session=False)).rowcount
    if changed != 1:
        db.rollback()
        raise AccountConflict("Account changed or would disable the last enabled administrator")
    revoke_credentials(db, user.id)
    db.add(AuditLog(user_id=actor_id, action="ACCOUNT_" + status,
                    target_type="USER", target_id=str(user.id)))
    db.commit()
