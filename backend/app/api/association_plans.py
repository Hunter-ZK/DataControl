"""Scoped, revision-bound static plans. Never persist or accept SQL text here."""
from datetime import timedelta
import json
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, ValidationError
from sqlalchemy import select, update

from backend.app.api.scoped_reports import Actor, DB, ID, Input
from backend.app.core import agent_evidence, agent_policy, auth_sessions, metadata_contracts
from backend.app.core.association_plan import Plan, compile_plan, digest
from backend.app.db.application_models import AuditLog
from backend.app.db.guidance_models import GuidanceRun as Record

router = APIRouter(prefix="/api/v1/scoped/agent/plans", tags=["association-plans"])
KIND = "association_plan"
CHANGED = "授权、版本或确认条件已变化，请重新核对。"


class Receipt(Input):
    receipt: str = Field(pattern="^[a-f0-9]{64}$")


class Repair(Receipt):
    action: Literal["normalize"]


def _view(db, ticket, request):
    bundle = metadata_contracts.explore(db, ticket, request.datasetId, request.period)
    contract = bundle.get("contract")
    relation = next((r for r in bundle.get("relations", []) if r["id"] == request.relationId), None)
    if not relation or not contract or contract["id"] != request.contractId or not relation.get("targetContract"):
        raise HTTPException(409, CHANGED)
    if any(asset["datasetId"] not in ticket.technical or asset["departmentId"] not in ticket
           or not all(f["id"] in ticket.fields for f in asset["fields"])
           for asset in (bundle["asset"], relation["target"])):
        raise HTTPException(409, CHANGED)
    # Persist only confirmed dictionary identifiers, including for blocked checkpoints.
    selected = set(request.fieldIds)
    if request.metricFieldId:
        selected.add(request.metricFieldId)
    if (selected - {f["id"] for f in bundle["asset"]["fields"]}
            or set(request.targetFieldIds) - {f["id"] for f in relation["target"]["fields"]}):
        raise HTTPException(409, CHANGED)
    return bundle, relation


def _compile(db, ticket, request, repair=False):
    bundle, relation = _view(db, ticket, request)
    profile = next(p for p in agent_policy.profiles(db, ticket.tenant) if p["key"] == request.profile)
    result = compile_plan(request, bundle, relation, repair=repair)
    result["checks"].insert(0, dict(label="部门与操作", status="passed", detail="双方均在当前授权范围内。"))
    result["evidence"].append(f"岗位指令 · {profile['label']} v{profile['version']}")
    left, right = bundle["contract"], relation["targetContract"]
    if result["status"] == "ready":
        notes = {
            "business": f"每行按{left['grain']}核对。右表未匹配时仍保留左表记录。",
            "developer": f"使用 {len(relation['pairs'])} 对等值键，右侧日期约束位于 ON，左侧日期约束位于 WHERE。",
            "report": f"两侧统计日统一为 {request.period.isoformat()}。本次核对不变更已发布的报表口径。",
            "governance": "两侧字段角色和右侧唯一性来自审批声明，仍需由字典负责人维护。",
            "manager": "适用范围限当前部门的已批关联。无法据此判断真实匹配率或业务规模。",
            "auditor": f"左表 v{left['version']}、右表 v{right['version']}、关联 v{relation['version']}。复制前将再次核验。",
        }
        result["summary"] += " " + notes[profile["focus"]]
    checkpoint = dict(request=request.model_dump(mode="json", exclude_none=True),
                      authorization=ticket.revision, epoch=ticket.epoch, normalized=repair,
                      evidence=[{"id": c["id"], "version": c["version"]} for c in (left, right, relation)],
                      grainKeys=[left["keys"], right["keys"]], profileVersion=profile["version"],
                      bindings=digest([bundle["asset"], left, relation]), draftHash=digest(result))
    return result, checkpoint


def _record(db, actor, ticket, key):
    row = db.scalar(select(Record).where(
        Record.intent == KIND, Record.tenant_id == ticket.tenant, Record.user_id == actor.id,
        Record.id == key, Record.expires_at > auth_sessions.now()).execution_options(populate_existing=True))
    if not row:
        raise HTTPException(404, "方案已过期或不可用。")
    return row


def _read(row, ticket):
    try:
        state = json.loads(row.references_json)
        if (not isinstance(state, dict) or digest(state) != row.fingerprint
                or state["authorization"] != ticket.revision or state["epoch"] != ticket.epoch):
            raise ValueError
        return Plan.model_validate(state["request"]), state["normalized"]
    except (KeyError, ValueError, TypeError, ValidationError):
        raise HTTPException(409, CHANGED) from None


def _rebuild(db, ticket, row):
    request, normalized = _read(row, ticket)
    result, checkpoint = _compile(db, ticket, request, normalized)
    if digest(checkpoint) != row.fingerprint:
        raise HTTPException(409, CHANGED)
    return result, checkpoint


def _deliver(db, actor, ticket, row, result, checkpoint):
    if row.expires_at <= auth_sessions.now():
        raise HTTPException(409, CHANGED)
    answer = dict(result, id=row.id, period=row.period.isoformat(), profile=checkpoint["request"]["profile"],
                  expiresAt=row.expires_at.isoformat() + "Z", request=checkpoint["request"],
                  normalized=checkpoint["normalized"])
    if result["status"] == "ready":
        answer["receipt"] = digest([row.id, row.fingerprint, row.revision])
    return ticket.deliver(db, actor, {"code": "OK", "data": answer})


def _audit(db, actor, key, action):
    db.add(AuditLog(user_id=actor.id, action="PLAN_" + action, target_type="METADATA_PLAN", target_id=key))


@router.post("")
def create(body: Plan, actor: Actor, db: DB):
    ticket = agent_evidence.issue(db, actor, KIND)
    result, state = _compile(db, ticket, body)
    now = auth_sessions.now()
    row = Record(id=str(uuid4()), tenant_id=ticket.tenant, user_id=actor.id, intent=KIND,
                 request_key=str(uuid4()), fingerprint=digest(state), period=body.period,
                 right_period=body.period, created_at=now, expires_at=now + timedelta(hours=24),
                 references_json=json.dumps(state, ensure_ascii=False), revision=1)
    db.add(row)
    _audit(db, actor, row.id, "CHECKED" if result["status"] == "ready" else "BLOCKED")
    db.flush()
    answer = _deliver(db, actor, ticket, row, result, state)
    db.commit()
    return answer


@router.get("")
def recent(actor: Actor, db: DB, limit: Annotated[int, Query(ge=1, le=20)] = 10):
    ticket = agent_evidence.issue(db, actor, KIND)
    rows = db.scalars(select(Record).where(
        Record.intent == KIND, Record.user_id == actor.id, Record.tenant_id == ticket.tenant,
        Record.expires_at > auth_sessions.now()).order_by(Record.created_at.desc(), Record.id).limit(40)).all()
    items = []
    for row in rows:
        try:
            request, _ = _read(row, ticket)
            _view(db, ticket, request)
        except HTTPException as exc:
            if exc.status_code not in (404, 409):
                raise
            continue
        items.append(dict(id=row.id, period=row.period.isoformat(), mode=request.mode,
                          profile=request.profile, createdAt=row.created_at.isoformat() + "Z"))
        if len(items) == limit:
            break
    return ticket.deliver(db, actor, dict(code="OK", data=items))


@router.get("/{key}")
def restore(key: ID, actor: Actor, db: DB):
    ticket = agent_evidence.issue(db, actor, KIND)
    row = _record(db, actor, ticket, key)
    result, state = _rebuild(db, ticket, row)
    return _deliver(db, actor, ticket, row, result, state)


def _verify(row, body, result):
    if result["status"] != "ready" or body.receipt != digest([row.id, row.fingerprint, row.revision]):
        raise HTTPException(409, CHANGED)


@router.post("/{key}/copy")
def copy(key: ID, body: Receipt, actor: Actor, db: DB):
    ticket = agent_evidence.issue(db, actor, KIND)
    row = _record(db, actor, ticket, key)
    result, state = _rebuild(db, ticket, row)
    _verify(row, body, result)
    _audit(db, actor, row.id, "COPY_REVIEW")
    answer = _deliver(db, actor, ticket, row, result, state)
    db.commit()
    return answer


@router.post("/{key}/repair")
def repair(key: ID, body: Repair, actor: Actor, db: DB):
    ticket = agent_evidence.issue(db, actor, KIND)
    row = _record(db, actor, ticket, key)
    result, prior = _rebuild(db, ticket, row)
    _verify(row, body, result)
    if prior["normalized"] or row.revision != 1:
        raise HTTPException(409, "此方案已完成一次规范化，请重建方案。")
    result, state = _compile(db, ticket, Plan.model_validate(prior["request"]), True)
    if result["status"] != "ready":
        raise HTTPException(409, CHANGED)
    changed = db.execute(update(Record).where(
        Record.id == row.id, Record.revision == 1, Record.fingerprint == row.fingerprint,
        Record.expires_at > auth_sessions.now()).values(
        references_json=json.dumps(state, ensure_ascii=False), fingerprint=digest(state), revision=2))
    if changed.rowcount != 1:
        raise HTTPException(409, CHANGED)
    db.refresh(row)
    _audit(db, actor, row.id, "NORMALIZE")
    answer = _deliver(db, actor, ticket, row, result, state)
    db.commit()
    return answer


class Source(Receipt):
    id: ID


class Composition(Input):
    sources: tuple[Source, Source]
    # Must match the exact previously viewed composition before any copy.
    previewReceipt: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


@router.post("/compose")
def compose_fields(body: Composition, actor: Actor, db: DB):
    from backend.app.core.plan_composition import Incompatible, compose
    if not agent_policy.composition_enabled():
        raise HTTPException(404, "三表核对未开放")
    ticket = agent_evidence.issue(db, actor, KIND)
    if body.sources[0].id == body.sources[1].id:
        raise HTTPException(409, "请选择两份不同的方案。")
    compiled, states, rows = [], [], []
    for source in body.sources:
        row = _record(db, actor, ticket, source.id)
        result, state = _rebuild(db, ticket, row)
        _verify(row, source, result)
        compiled.append(result)
        states.append(state)
        rows.append(row)
    try:
        result = compose(compiled, states)
    except Incompatible as exc:
        raise HTTPException(409, str(exc)) from None
    until = min(row.expires_at for row in rows)
    if until <= auth_sessions.now():
        raise HTTPException(409, CHANGED)
    receipt = digest([body.model_dump(mode="json")["sources"], result])
    if body.previewReceipt and body.previewReceipt != receipt:
        raise HTTPException(409, CHANGED)
    for row in rows:
        _audit(db, actor, row.id, "COMPOSE_COPY" if body.previewReceipt else "COMPOSE")
    result.update(receipt=receipt, expiresAt=until.isoformat()+"Z")
    answer = ticket.deliver(db, actor, {"code": "OK", "data": result})
    db.commit()
    return answer
