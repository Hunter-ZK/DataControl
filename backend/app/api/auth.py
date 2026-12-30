from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from typing import Literal
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.core.security import decode_token, hash_password, password_needs_upgrade, verify_password
from backend.app.core import auth_sessions, browser_security
from backend.app.core.security import TOKEN_TTL_SECONDS
from backend.app.core import access_policy, login_throttle, shared_login_limit, account_management
from backend.app.db.models import User
from backend.app.core.permissions import allowed
from backend.app.core import scoped_permissions
from backend.app.db.organization_models import Membership, Tenant
from backend.app.db.application_models import AuthSession

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
admin_auth_router = APIRouter(prefix="/api/v1/admin/auth", tags=["admin-auth"])
# Equalize the expensive password check for missing and existing accounts.
_DUMMY_HASH = hash_password("not-an-account-password")


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=512)
    transport: Literal["bearer", "cookie"] = "bearer"


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    return token if scheme.lower() == "bearer" and token else None


def _admin_allowed(db, user):
    if user.role == "SCOPED":
        member = scoped_permissions.active_membership(db, user.id)
        return bool(member and (scoped_permissions.allowed_in(db, user.id, member.tenant_id, "org:manage")
                                or scoped_permissions.knowledge_departments(db, user.id)
                                or scoped_permissions.inventory_departments(db, user.id)))
    return allowed(user.role, "admin:access")


def _identity(db, user):
    member = db.get(Membership, user.id) if user.role == "SCOPED" else None
    org_manage = bool(member and scoped_permissions.allowed_in(db, user.id, member.tenant_id, "org:manage"))
    knowledge_manage = bool(member and scoped_permissions.knowledge_departments(db, user.id))
    inventory = bool(member and scoped_permissions.inventory_departments(db, user.id))
    return {"id": user.id, "username": user.username, "displayName": user.display_name,
            "orgManage": org_manage, "knowledgeManage": knowledge_manage,
            "correctionsEnabled": bool(member and access_policy.corrections_enabled()),
            "correctionManage": inventory and access_policy.corrections_enabled(),
            "inventoryManage": inventory,
            "role": user.role, "tenantId": member.tenant_id if member else None,
            "mustChangePassword": bool(member and member.must_change_password),
            "scopedPilot": access_policy.scoped_pilot(), "metricsEnabled": access_policy.metrics_enabled()}


def resolve_user(authorization, cookie, db, *, audience="portal"):
    # Explicit Authorization takes precedence; a malformed bearer never falls back.
    token = _bearer_token(authorization) if authorization else cookie
    digest = auth_sessions.token_digest(token)
    if digest and auth_sessions.token_audience(token) != audience:
        return None
    if digest:
        # One statement and one snapshot per authentication boundary. No cross-request cache.
        row = db.execute(select(User, Membership)
                         .join(AuthSession, AuthSession.user_id == User.id)
                         .outerjoin(Membership, Membership.user_id == User.id)
                         .outerjoin(Tenant, Tenant.id == Membership.tenant_id)
                         .where(AuthSession.token_sha256 == digest, AuthSession.revoked_at.is_(None),
                                AuthSession.expires_at > auth_sessions.now(), User.status == "ENABLED",
                                or_(User.role != "SCOPED", Tenant.status == "ENABLED"))
                         .execution_options(populate_existing=True)).one_or_none()
        if not row:
            return None
        user, member = row
        # Hold a strong reference just for this request's identity map.
        db.info["authenticated_membership"] = member
        if audience == "admin" and not _admin_allowed(db, user):
            return None
        # Internal request context, never accepted from client JSON.
        user._auth_session_digest = digest
        return user
    # Compatibility only for synthetic fixtures that mint legacy HMAC tokens.
    if access_policy.ENV == "test" and token and not digest:
        payload = decode_token(token)
        if payload:
            user = db.get(User, payload.user_id)
            if user is not None and user.status == "ENABLED":
                return user
    return None


def get_optional_user(request: Request, authorization: str | None = Header(default=None),
                      db: Session = Depends(get_db)) -> User | None:
    path = request.url.path
    return resolve_user(authorization, request.cookies.get(browser_security.cookie_name(path)), db,
                        audience="admin" if browser_security.is_admin_path(path) else "portal")


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    return _login(body, request, response, db, audience="portal")


@admin_auth_router.post("/login")
def admin_login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    if body.transport != "cookie":
        raise HTTPException(422, "Admin login requires a browser session")
    return _login(body, request, response, db, audience="admin")


def _login(body, request, response, db, *, audience):
    if access_policy.ENV == "staging" and body.transport != "cookie":
        raise HTTPException(403, "Staging requires a browser session")
    if body.transport == "cookie" and not browser_security.browser_write_allowed(request):
        raise HTTPException(403, "Browser origin or client header rejected")
    if access_policy.ENV != "test":
        source = request.client.host if request.client else "unknown"
        shared_exit = access_policy.ENV == "staging"
        if (not login_throttle.admit(source, shared_exit=shared_exit)
                or not shared_login_limit.admit(db, source, body.username, shared_exit=shared_exit)):
            raise HTTPException(429, "Too many login attempts", headers={"Retry-After": "60"})
    # Admission has committed separately. Copy only scalar values from this
    # read, then return its connection before verification or a legacy rehash.
    observed = db.execute(
        select(User.id, User.password_hash, User.status, User.role, Membership.tenant_id,
               Membership.must_change_password).outerjoin(Membership, Membership.user_id == User.id)
        .where(User.username == body.username)
    ).one_or_none()
    grants = (set(scoped_permissions.grants(db, observed.id))
              if observed and observed.role == "SCOPED" else None)
    db.rollback()

    encoded = observed.password_hash if observed else None
    valid = verify_password(body.password, encoded or _DUMMY_HASH)
    if not valid or not encoded or observed.status != "ENABLED":
        raise HTTPException(401, "Invalid username or password")
    if access_policy.ENV == "staging" and observed.role != "SCOPED" and not (
            audience == "admin" and observed.role == "ADMIN"):
        raise HTTPException(403, "Organization access required")
    upgraded = hash_password(body.password) if password_needs_upgrade(encoded) else encoded

    # Match organization writers' tenant-before-user lock order. PostgreSQL
    # allows other logins through a shared lock. SQLite serializes on UPDATE.
    if observed.role == "SCOPED" and db.get_bind().dialect.name == "postgresql":
        db.scalar(select(Tenant.id).where(Tenant.id == observed.tenant_id).with_for_update(read=True))
    changed = db.execute(
        update(User).where(User.id == observed.id, User.username == body.username,
                           User.status == "ENABLED", User.password_hash == encoded,
                           User.role == observed.role).values(password_hash=upgraded)
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(401, "Invalid username or password")

    user = db.get(User, observed.id, populate_existing=True)
    if user.role == "SCOPED":
        member = scoped_permissions.active_membership(db, user.id)
        if (not member or member.tenant_id != observed.tenant_id
                or member.must_change_password != observed.must_change_password
                or set(scoped_permissions.grants(db, user.id)) != grants):
            db.rollback()
            raise HTTPException(403, "Organization access denied")
    if audience == "admin" and not _admin_allowed(db, user):
        db.rollback()
        raise HTTPException(403, "Management access denied")
    identity = _identity(db, user)
    token = auth_sessions.issue(db, user, audience=audience)
    if body.transport == "cookie":
        response.set_cookie(browser_security.ADMIN_COOKIE if audience == "admin" else browser_security.COOKIE, token, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https", max_age=TOKEN_TTL_SECONDS, path=browser_security.ADMIN_PATH if audience == "admin" else "/api")
    return {
        "code": "OK",
        "data": {
            **({"accessToken": token, "tokenType": "bearer"} if body.transport == "bearer" else {"tokenType": "cookie"}),
            "user": identity,
        },
    }


@admin_auth_router.get("/me")
@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"code": "OK", "data": _identity(db, user)}


@admin_auth_router.post("/logout")
@router.post("/logout")
def logout(request: Request, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    auth_sessions.revoke(db, getattr(user, "_auth_session_digest", None), user.id)
    admin = browser_security.is_admin_path(request.url.path)
    response.delete_cookie(browser_security.cookie_name(request.url.path), path=browser_security.ADMIN_PATH if admin else "/api", httponly=True, samesite="strict")
    return {"code": "OK", "data": {"revoked": True}}


@router.post("/logout-all")
def logout_all(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    auth_sessions.revoke(db, getattr(user, "_auth_session_digest", None), user.id, all_sessions=True)
    response.delete_cookie(browser_security.COOKIE, path="/api", httponly=True, samesite="strict")
    return {"code": "OK", "data": {"revoked": True}}


class PasswordChange(BaseModel):
    currentPassword: str = Field(min_length=1, max_length=512)
    newPassword: str = Field(min_length=15, max_length=128)


@admin_auth_router.post("/password")
@router.post("/password")
def change_password(body: PasswordChange, request: Request, response: Response,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    previous = user.password_hash
    if not verify_password(body.currentPassword, previous):
        raise HTTPException(401, "Current password is incorrect")
    if verify_password(body.newPassword, previous):
        raise HTTPException(422, "Choose a different password")
    try:
        account_management.replace_password(db, user, body.newPassword, actor_id=user.id,
                                             previous_hash=previous)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except account_management.AccountConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    response.delete_cookie(browser_security.cookie_name(request.url.path), path=browser_security.ADMIN_PATH if browser_security.is_admin_path(request.url.path) else "/api", httponly=True, samesite="strict")
    return {"code":"OK", "data":{"changed":True, "sessionsRevoked":True}}
