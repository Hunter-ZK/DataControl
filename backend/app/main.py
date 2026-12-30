from contextlib import asynccontextmanager
from asyncio import Semaphore
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.agent_policy import router as agent_policy_router
from backend.app.api.metadata_contracts import router as metadata_contract_router
from backend.app.api.association_plans import router as association_plan_router
from backend.app.api.agent_metadata import router as agent_metadata_router
from backend.app.api.scoped_guidance import router as scoped_guidance_router
from backend.app.api.scoped_metrics import router as scoped_metrics_router, admin_router as metric_admin_router
from backend.app.api.scoped_references import router as scoped_references_router
from backend.app.api import inventory_admin, metric_cases, scoped_registry
from backend.app.api.scoped_reports import router as scoped_reports_router
from backend.app.api.scoped_reports import admin_router as scoped_reports_admin_router
from backend.app.api.scoped_work import router as scoped_work_router
from backend.app.api.organization import router as organization_router
from backend.app.api.corrections import router as corrections_router
from backend.app.api.scoped_assets import router as scoped_assets_router
from backend.app.api.scoped_overview import router as scoped_overview_router
from backend.app.api.scoped_knowledge import router as scoped_knowledge_router
from backend.app.api.activity import router as activity_router, admin_audit_router
from backend.app.api.admin import router as admin_router
from backend.app.api.agent import router as agent_router
from backend.app.api.agent_history import router as agent_history_router
from backend.app.api.internal_runs import router as internal_runs_router
from backend.app.api.business_tasks import router as business_tasks_router
from backend.app.api.agent_assets import router as agent_assets_router
from backend.app.api.business_rules import router as business_rules_router
from backend.app.api.sql_examples import admin_router as sql_examples_admin_router, router as sql_examples_router
from backend.app.api.assets import router as assets_router
from backend.app.api.auth import router as auth_router, admin_auth_router, resolve_user
from backend.app.core import access_policy, browser_security, scoped_boundary, portal_runtime
from backend.app.core.native_observability import NativeObservability
from backend.app.core.portal_capacity import PortalCapacity
from backend.app.db.session import SessionLocal
from backend.app.api.details import router as details_router
from backend.app.api.naming_workbench import router as naming_router
from backend.app.api.reference import router as reference_router
from backend.app.api.relations import router as relations_router
from backend.app.api.search import router as search_router, admin_search_router
from backend.app.api.semantic import router as semantic_router
from backend.app.core.config import MODEL_NAME, MODEL_PROVIDER, ROOT
from backend.app.db.application_models import AuditLog, SearchHistory, AgentConversation, AgentTurn, AgentToolEvent, AgentDebugEvent, NamingRun  # noqa: F401

P3_RUNTIME_CONTRACT = "embedded-agent-gateway-v1"

@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.scoped_staging_ready = False
    access_policy.check_startup()
    with SessionLocal() as db:
        # Eight reusable connections per process, with overflow reserved for probes and cleanup.
        app.state.portal_slots = (Semaphore(8) if access_policy.scoped_pilot()
                                  and db.get_bind().dialect.name == "postgresql" else None)
        if access_policy.ENV == "staging":
            portal_runtime.assert_ready(db)
            # Bound expensive password work before acquiring a DB session.
            app.state.login_slots = Semaphore(4)
            app.state.scoped_staging_ready = True
        if scoped_boundary.has_organizations(db) and not access_policy.scoped_pilot():
            raise RuntimeError("Organization database requires scoped pilot mode; do not use the legacy launcher")
    if not access_policy.scoped_pilot():
        from backend.app.agent.history import reconcile_startup
        reconcile_startup()
    try:
        yield
    finally:
        app.state.scoped_staging_ready = False


app = FastAPI(title="DataControl API", version="0.5.0-p2", lifespan=lifespan,
              docs_url="/docs" if access_policy.ENV == "test" else None,
              redoc_url=None, openapi_url="/openapi.json" if access_policy.ENV == "test" else None)


def _request_access(authorization, cookie, audience, path):
    with SessionLocal() as db:
        user = resolve_user(authorization, cookie, db, audience=audience)
        return user is not None, scoped_boundary.deny_reason(db, user, path)


@app.middleware("http")
async def access_boundary(request: Request, call_next):
    path = request.url.path
    admin = browser_security.is_admin_path(path)
    if access_policy.ENV not in {"test", "development", "staging"}:
        return JSONResponse({"detail": "Release gate closed"}, status_code=503)
    if access_policy.ENV == "staging":
        if not getattr(request.app.state, "scoped_staging_ready", False):
            return JSONResponse({"detail": "Staging startup required"}, status_code=503)
        if not portal_runtime.allow_request(request, admin):
            return JSONResponse({"detail": "Surface rejected"}, status_code=403)
        if path not in {"/health", "/ready"} and not path.startswith((
            "/api/v1/auth/", "/api/v1/admin/auth/", "/api/v1/admin/organization/", "/api/v1/scoped/"
        )):
            return JSONResponse({"detail": "Not found"}, status_code=404)
    cookie = request.cookies.get(browser_security.cookie_name(path))
    authorization = request.headers.get("Authorization")
    if (path.startswith("/api/") and cookie and not authorization
            and request.method not in browser_security.SAFE_METHODS
            and not browser_security.browser_write_allowed(request)):
        return JSONResponse({"detail":"Browser origin or client header rejected"}, status_code=403,
                            headers={"Cache-Control":"no-store"})
    if path == "/api" or path.startswith("/api/"):
        if not (request.method == "POST" and path in {"/api/v1/auth/login", "/api/v1/admin/auth/login"}):
            credential = request.headers.get("X-DataControl-Service")
            service = (access_policy.is_metadata_service(request.method, path, credential)
                       or access_policy.is_grant_verifier(request.method, path, credential))
            if access_policy.scoped_pilot() and service:
                return JSONResponse({"detail": "Unscoped service disabled in pilot"}, status_code=403)
            if access_policy.ENV != "test" or authorization or cookie or access_policy.scoped_pilot():
                authenticated, denied = await run_in_threadpool(_request_access, authorization, cookie, "admin" if admin else "portal", path)
                if not authenticated and not service and (access_policy.ENV != "test" or access_policy.scoped_pilot()):
                    return JSONResponse({"detail": "Authentication required"}, status_code=401,
                                        headers={"Cache-Control": "no-store", "WWW-Authenticate": "Bearer"})
                if denied:
                    return JSONResponse({"detail": denied}, status_code=403, headers={"Cache-Control": "no-store"})
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response

app.add_middleware(PortalCapacity)
app.add_middleware(NativeObservability)

# FastAPI's default validation error includes a copy of the rejected input.
# Keep rejected metadata, candidate SQL and credentials out of assistant responses.


@app.exception_handler(RequestValidationError)
async def reject_invalid_assistant_input(request: Request, exc: RequestValidationError):
    if request.url.path.startswith(("/api/v1/scoped/agent/", "/api/v1/scoped/guidance",
                                    "/api/v1/scoped/work", "/api/v1/agent/")):
        return JSONResponse({"detail": "请求参数不符合元数据服务要求。"}, status_code=422,
                            headers={"Cache-Control": "no-store"})
    return await request_validation_exception_handler(request, exc)


app.include_router(agent_policy_router)
app.include_router(metadata_contract_router)
app.include_router(association_plan_router)
app.include_router(agent_metadata_router)
app.include_router(scoped_guidance_router)
app.include_router(scoped_reports_router)
app.include_router(scoped_references_router)
app.include_router(scoped_registry.router)
app.include_router(scoped_registry.admin_router)
app.include_router(metric_cases.router)
app.include_router(metric_cases.admin_router)
app.include_router(inventory_admin.router)
app.include_router(scoped_metrics_router)
app.include_router(metric_admin_router)
app.include_router(scoped_reports_admin_router)
app.include_router(scoped_work_router)
app.include_router(organization_router)
app.include_router(scoped_assets_router)
app.include_router(scoped_overview_router)
app.include_router(corrections_router)
app.include_router(scoped_knowledge_router)
app.include_router(auth_router)
app.include_router(admin_auth_router)
app.include_router(assets_router)
app.include_router(details_router)
app.include_router(naming_router)
app.include_router(reference_router)
app.include_router(search_router)
app.include_router(admin_search_router)
app.include_router(relations_router)
app.include_router(semantic_router)
app.include_router(agent_router)
app.include_router(agent_history_router)
app.include_router(internal_runs_router)
app.include_router(business_tasks_router)
app.include_router(agent_assets_router)
app.include_router(business_rules_router)
app.include_router(sql_examples_admin_router)
app.include_router(sql_examples_router)
app.include_router(activity_router)
app.include_router(admin_audit_router)
app.include_router(admin_router)


@app.get("/ready", include_in_schema=False)
def ready():
    from sqlalchemy.exc import SQLAlchemyError
    from sqlalchemy import text
    try:
        with SessionLocal() as db:
            if access_policy.ENV == "staging":
                portal_runtime.assert_ready(db)
            else:
                db.execute(text("SELECT 1"))
    except (SQLAlchemyError, RuntimeError):
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready"}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "phase": "P3",
        "developmentIncrement": "Next-P2",
        "runtimeContract": P3_RUNTIME_CONTRACT,
    }


@app.get("/api/v1/system/info")
def system_info():
    return {
        "code": "OK",
        "data": {
            "phase": "P3",
            "developmentIncrement": "Next-P2",
            "runtimeContract": P3_RUNTIME_CONTRACT,
            "modelProvider": MODEL_PROVIDER,
            "modelName": MODEL_NAME,
            "platforms": ["windows", "macos"],
            "sqlExecutionEnabled": False,
            "externalResearchEnabled": False,
        },
    }


prototype = ROOT / "web" / "prototype"
if prototype.exists():
    app.mount("/prototype", StaticFiles(directory=prototype), name="prototype")

dist = ROOT / "web" / "dist"
if (dist / "assets").exists():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="web-assets")


def _spa_response(path: str = ""):
    if (dist / "index.html").exists():
        return FileResponse(dist / "index.html")
    suffix = f"/{path}" if path else "/"
    return RedirectResponse(f"http://127.0.0.1:5173{suffix}", status_code=307)


@app.get("/", include_in_schema=False)
def ui():
    return _spa_response()


@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    """Serve Vue history-mode routes without masking unknown API paths."""
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API route not found")
    return _spa_response(full_path)
