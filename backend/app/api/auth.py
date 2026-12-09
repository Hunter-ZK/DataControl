from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.core.security import decode_token, issue_token, verify_password
from backend.app.core import access_policy, login_throttle
from backend.app.db.models import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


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
    payload = decode_token(token) if token else None
    if payload is None:
        return None
    user = db.get(User, payload.user_id)
    if user is None or user.status != "ENABLED":
        return None
    return user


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
    if user is None or user.status != "ENABLED" or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = issue_token(user.id, user.username, user.role)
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
