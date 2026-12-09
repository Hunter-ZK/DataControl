from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.core.security import decode_token, hash_password, verify_password
from backend.app.core import auth_sessions
from backend.app.core import access_policy, login_throttle
from backend.app.db.models import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
# Equalize the expensive password check for missing and existing accounts.
_DUMMY_HASH = hash_password("not-an-account-password")


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=512)


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    return token if scheme.lower() == "bearer" and token else None


def get_optional_user(
    authorization: str | None = Header(default=None), db: Session = Depends(get_db)
) -> User | None:
    token = _bearer_token(authorization)
    digest = auth_sessions.token_digest(token)
    user = auth_sessions.live_user(db, digest)
    if user is not None:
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


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return user


@router.post("/login")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    if access_policy.ENV != "test":
        source = request.client.host if request.client else "unknown"
        if not login_throttle.admit(source):
            raise HTTPException(429, "Too many login attempts", headers={"Retry-After": "60"})
    user = db.execute(select(User).where(User.username == body.username)).scalar_one_or_none()
    valid = verify_password(body.password, (user.password_hash if user and user.password_hash else _DUMMY_HASH))
    if user is None or user.status != "ENABLED" or not user.password_hash or not valid:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = auth_sessions.issue(db, user)
    return {
        "code": "OK",
        "data": {
            "accessToken": token,
            "tokenType": "bearer",
            "user": {"id": user.id, "username": user.username, "displayName": user.display_name, "role": user.role},
        },
    }


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"code": "OK", "data": {"id": user.id, "username": user.username, "displayName": user.display_name, "role": user.role}}


@router.post("/logout")
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    auth_sessions.revoke(db, getattr(user, "_auth_session_digest", None), user.id)
    return {"code": "OK", "data": {"revoked": True}}


@router.post("/logout-all")
def logout_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    auth_sessions.revoke(db, getattr(user, "_auth_session_digest", None), user.id, all_sessions=True)
    return {"code": "OK", "data": {"revoked": True}}
