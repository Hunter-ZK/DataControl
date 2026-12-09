"""Internal capability introspection; no user-facing grant minting API."""
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from typing import Literal
from uuid import UUID
from backend.app.agent import run_grants
from backend.app.core.access_policy import is_grant_verifier
from backend.app.db.session import SessionLocal

router = APIRouter(prefix="/api/v1/internal", tags=["internal"])


@router.post("/run-grants/check", include_in_schema=False)
def check_run_grant(
    service: str | None = Header(default=None, alias="X-DataControl-Service"),
    token: str | None = Header(default=None, alias="X-DataControl-Run"),
):
    if not is_grant_verifier("POST", "/api/v1/internal/run-grants/check", service):
        raise HTTPException(401, "Internal service authentication required")
    with SessionLocal() as db:
        try:
            return {"code": "OK", "data": run_grants.verify(db, token, require_active=True)}
        except run_grants.GrantDenied as exc:
            raise HTTPException(403, "Run capability denied") from exc


class Activation(BaseModel):
    runId: UUID
    modelMode: Literal["deepseek", "free-test", "local-deepseek"]
    taskTier: Literal["standard", "multi", "quick"]


@router.post("/run-grants/activate", include_in_schema=False)
def activate_run_grant(body: Activation,
                       service: str | None = Header(default=None, alias="X-DataControl-Service"),
                       token: str | None = Header(default=None, alias="X-DataControl-Run")):
    if not is_grant_verifier("POST", "/api/v1/internal/run-grants/activate", service):
        raise HTTPException(401, "Internal service authentication required")
    with SessionLocal() as db:
        try:
            return {"code": "OK", "data": run_grants.activate(db, token, run_id=str(body.runId),
                    model_mode=body.modelMode, task_tier=body.taskTier)}
        except run_grants.CapacityUnavailable as exc:
            raise HTTPException(429, "Agent execution capacity unavailable", headers={"Retry-After":"5"}) from exc
        except run_grants.GrantDenied as exc:
            raise HTTPException(403, "Run capability denied") from exc


@router.post("/run-grants/heartbeat", include_in_schema=False)
def heartbeat_run_grant(service: str | None = Header(default=None, alias="X-DataControl-Service"),
                        token: str | None = Header(default=None, alias="X-DataControl-Run")):
    if not is_grant_verifier("POST", "/api/v1/internal/run-grants/heartbeat", service):
        raise HTTPException(401, "Internal service authentication required")
    with SessionLocal() as db:
        try:
            return {"code": "OK", "data": run_grants.heartbeat(db, token)}
        except run_grants.GrantDenied as exc:
            raise HTTPException(403, "Run capability denied") from exc
