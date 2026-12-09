"""Internal capability introspection; no user-facing grant minting API."""
from fastapi import APIRouter, Header, HTTPException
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
            return {"code": "OK", "data": run_grants.verify(db, token)}
        except run_grants.GrantDenied as exc:
            raise HTTPException(403, "Run capability denied") from exc
