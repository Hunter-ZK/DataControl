"""Scoped, referenced answers with session-bound tool invocation."""

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from backend.app.api.assets import get_db
from backend.app.api.auth import get_current_user
from backend.app.core import agent_policy, agent_evidence, auth_sessions, guidance, scoped_permissions as policy, access_policy
from backend.app.db.application_models import AuditLog
from backend.app.db.guidance_models import GuidanceRun
from backend.app.db.models import User
from backend.app.db.session import SessionLocal

router = APIRouter(prefix="/api/v1/scoped/guidance", tags=["scoped-guidance"])


def ok(value):
    return {"code": "OK", "data": value}


def has_bridge(request):
    return not agent_policy.enabled() and access_policy.ENV in {"test", "development"} and callable(getattr(request.app.state, "guidance_bridge", None))


@router.get("/status")
def status(request: Request, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        _, departments = guidance.scope(db, actor)
    except HTTPException as exc:
        if exc.status_code not in (403, 404):
            raise
        departments = set()
    member = policy.active_membership(db, actor.id)
    grants = set(policy.grants(db, actor.id))
    eligible = {d for d, p in grants if p == "agent:use" and (d, "asset:read") in grants}
    work = (member is not None and not member.must_change_password
            and bool(policy.trial_departments(member.tenant_id, eligible, "WORK")))
    if agent_policy.enabled():
        capabilities = set(getattr(departments, "tools", []))
        if work:
            try:
                task_scope = agent_evidence.issue(db, actor, "task")
                capabilities.update(task_scope.tools & {"technical", "task", "sql_validate", "sql_generate", "draft"})
            except HTTPException:
                work = False
        return ok({"available": bool(departments), "v2": True, "model": False, "work": work,
                   "capabilities": sorted(capabilities),
                   "composePlans": agent_policy.composition_enabled() and getattr(departments, "can_plan", False),
                   "associationPlans": agent_policy.contracts_enabled() and getattr(departments, "can_plan", False),
                   "contracts": agent_policy.contracts_enabled() and "lineage" in getattr(departments, "tools", ()),
                   "profiles": agent_policy.profiles(db, member.tenant_id) if departments else [],
                   "tools": [v for k, v in guidance.TOOLS.items()
                             if agent_evidence.OPERATIONS.get(k, "guidance") in getattr(departments, "tools", ())]})
    return ok({"available": bool(departments), "model": bool(departments) and has_bridge(request),
               "work": work,
               "tools": list(guidance.TOOLS.values()) if departments else []})


@router.post("")
def ask(body: guidance.Ask, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ok(guidance.ask(db, actor, body))


@router.get("")
def recent(actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant, scope = guidance.scope(db, actor)
    # Replays always re-resolve. The index contains no asset identifiers or labels.
    rows = db.scalars(select(GuidanceRun).where(GuidanceRun.tenant_id == tenant,
                      GuidanceRun.user_id == actor.id, GuidanceRun.intent.in_(guidance.TOOLS),
                      GuidanceRun.expires_at > auth_sessions.now())
                      .order_by(GuidanceRun.created_at.desc(), GuidanceRun.id).limit(20))
    if agent_policy.enabled():
        revisions = {"guidance": scope.revision}
        active = []
        for row in rows:
            op = agent_evidence.OPERATIONS.get(row.intent, "guidance")
            if op not in scope.tools:
                continue
            if op not in revisions:
                revisions[op] = agent_evidence.issue(db, actor, op).revision
            refs = json.loads(row.references_json)
            if refs and all(r.get("authorization") == revisions[op] for r in refs):
                active.append(row)
        rows = active
    return ok([{"id": row.id, "period": row.period.isoformat(), "label": guidance.TOOLS[row.intent][1],
                "createdAt": row.created_at.isoformat() + "Z"} for row in rows])


@router.get("/{key}")
def replay(key: str, profile: str = "business", actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ok(guidance.render(db, actor, key, profile))


@router.post("/{key}/decisions")
def decide(key: str, body: guidance.Decision, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ok(guidance.decide(db, actor, key, body))


@router.delete("/{key}")
def forget(key: str, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant, _ = guidance.scope(db, actor)
    deleted = db.execute(delete(GuidanceRun).where(GuidanceRun.id == key, GuidanceRun.tenant_id == tenant, GuidanceRun.intent.in_(guidance.TOOLS),
                                                    GuidanceRun.user_id == actor.id))
    if deleted.rowcount != 1:
        raise HTTPException(404, "记录不可见")
    db.add(AuditLog(user_id=actor.id, action="GUIDANCE_DELETE", target_type="GUIDANCE", target_id=key))
    db.commit()
    return ok({"deleted": True, "auditRetained": True})


@router.post("/{key}/assist")
def assist(key: str, request: Request, actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not has_bridge(request):
        raise HTTPException(404, "未开放模型协助")
    original = guidance.render(db, actor, key)
    if original["state"] != "ready":
        raise HTTPException(409, "请先完成表项确认")
    digest, user_id = actor._auth_session_digest, actor.id
    tool, revision = original["tool"], original["revision"]
    db.close()  # Never hold a pool connection while waiting for dsh.

    def current():
        with SessionLocal() as fresh:
            owner = auth_sessions.live_user(fresh, digest)
            if not owner or owner.id != user_id:
                raise HTTPException(401, "会话失效")
            owner._auth_session_digest = digest
            value = guidance.render(fresh, owner, key)
            if value["state"] != "ready" or value["revision"] != revision or value["tool"] != tool:
                raise HTTPException(409, "需要重新核对")
            return value

    try:
        selected = request.app.state.guidance_bridge(tool, current)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "模型核对未完成，保留已核实的口径卡。") from None
    # Never promote free-form model text to authoritative facts.
    value = current()
    if selected not in ("summary", "evidence", "dimensions", "notes", "related") or not value[selected]:
        raise HTTPException(409, "模型没有选择可核实的展示内容")
    value["focus"] = selected
    value["checkedByHarness"] = True
    db.add(AuditLog(user_id=user_id, action="GUIDANCE_ASSIST", target_type="GUIDANCE", target_id=key))
    db.commit()
    return ok(value)
