"""Portal-owned durable Agent conversation and run state.

Only completed business answers and allowlisted tool metadata are persisted.
Gateway remains the sole owner of Harness execution; Portal owns history and identity.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.db.application_models import AgentConversation, AgentDebugEvent, AgentToolEvent, AgentTurn
from backend.app.db.session import SessionLocal
from backend.app.core import knowledge_epoch, access_policy

ACTIVE = ("queued", "running", "cancel_requested")
TERMINAL = ("completed", "failed", "cancelled", "timeout", "interrupted")


def _allowed_tools() -> frozenset[str]:
    # The standalone staging Portal ships no Agent files and must never
    # accept tool events. An Agent-enabled checkout still requires its manifest.
    if access_policy.ENV == "staging" or access_policy.scoped_pilot():
        return frozenset()
    source = Path(__file__).resolve().parents[3] / "agent" / "tool-catalog.json"
    return frozenset(json.loads(source.read_text(encoding="utf-8"))["tools"])


TOOL_NAMES = _allowed_tools()


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _decode(raw, fallback):
    if not raw:
        return fallback
    try:
        value = json.loads(raw)
        return value if isinstance(value, type(fallback)) else fallback
    except (ValueError, TypeError):
        return fallback


def owned(db: Session, user_id: int, conversation_id: str) -> AgentConversation:
    conv = db.get(AgentConversation, conversation_id)
    if conv is None or conv.user_id != user_id:
        raise HTTPException(404, "Agent conversation not found")
    return conv


def create(db: Session, user_id: int, title: str, mode: str, *,
           legacy_messages=None, session_id=None, pinned=False, context_asset=None,
           task_tier="standard") -> AgentConversation:
    conv = AgentConversation(
        id=str(uuid4()), user_id=user_id, title=title[:200] or "新会话",
        model_mode=mode, task_tier=task_tier, pinned=pinned, session_id=session_id,
        legacy_messages_json=_json(legacy_messages[:80]) if legacy_messages is not None else None,
        context_asset_json=_json(context_asset) if context_asset else None,
        created_at=datetime.utcnow(), updated_at=datetime.utcnow(),
    )
    db.add(conv)
    db.commit()
    return conv


def _safe_answer(result: dict) -> dict:
    # Exclude raw tool inputs, model thinking, and unexpected provider payloads.
    permitted = (
        "sessionId", "answer", "summary", "stopReason", "sql", "validation",
        "validationState", "sqlSourceCallId", "validationCallId",
        "clarification", "researchPolicy", "semanticPlan",
        "semanticValidation", "evidence", "sqlExecuted", "hiddenReasoningExposed",
        "durationMs", "toolCallCount", "knowledgeRevision", "harnessPin",
    )
    clean = {key: result[key] for key in permitted if key in result}
    clean["sqlExecuted"] = False
    clean["hiddenReasoningExposed"] = False
    clean["events"] = [
        {"type": e["type"], "tool": e["tool"], "callId": e.get("callId"),
         **({"status": e.get("status")} if e["type"] == "tool_result" else {})}
        for e in result.get("events", []) if isinstance(e, dict)
        and e.get("type") in ("tool_call", "tool_result")
        and e.get("tool") in TOOL_NAMES
    ][:120]
    return clean


def public_answer(result: dict) -> dict:
    """Remove internal dsh session handles from all browser-visible responses."""
    return {key: value for key, value in result.items() if key != "sessionId"}


def _epoch_ms(value: datetime) -> int:
    # Legacy database timestamps are naive UTC, irrespective of the portal host's timezone.
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return int(value.timestamp() * 1000)


def current_result(db, payload):
    try:
        knowledge_epoch.assert_current(db, payload.get("knowledgeRevision"))
    except knowledge_epoch.KnowledgeChanged:
        return {"answer": "知识版本已变化，请重新生成。", "sqlExecuted": False}
    if payload.get("sql") and payload.get("validationState") != "passed":
        return {"answer": "旧稿缺少静态核验，请重新生成。", "sqlExecuted": False}
    return payload


def serialize(db: Session, conv: AgentConversation) -> dict:
    messages = _decode(conv.legacy_messages_json, [])[:80]
    messages = [m for m in messages if isinstance(m, dict) and not m.get("sql")]
    turns = db.execute(
        select(AgentTurn).where(AgentTurn.conversation_id == conv.id)
        .order_by(AgentTurn.created_at, AgentTurn.id)
    ).scalars().all()
    for turn in turns:
        messages.append({"role": "user", "text": turn.display_question or turn.question})
        if turn.status == "completed":
            result = current_result(db, _decode(turn.result_json, {}))
            messages.append({
                "role": "assistant", "text": result.get("answer") or "分析完成。",
                **{k: result[k] for k in ("summary", "sql", "validation", "validationState",
                    "evidence", "events", "clarification", "durationMs", "toolCallCount") if k in result},
            })
        elif turn.status in TERMINAL:
            messages.append({
                "role": "assistant",
                "text": "本轮任务已结束（" + turn.status + "），没有可采信的最终结果。",
            })
    return {
        "id": conv.id, "serverId": conv.id, "title": conv.title,
        "modelMode": conv.model_mode, "taskTier": conv.task_tier,
        # The user has a conversation ID; model session handles stay server-side.
        "sessionId": None,
        "pinned": conv.pinned, "messages": messages[-80:],
        "contextAsset": _decode(conv.context_asset_json, {}) if conv.context_asset_json else None,
        "createdAt": _epoch_ms(conv.created_at),
        "updatedAt": _epoch_ms(conv.updated_at),
        "lastRunStatus": turns[-1].status if turns else None,
    }


def resumable_session(db, conv):
    if access_policy.ENV == "test" or not conv.session_id:
        return conv.session_id
    last = db.scalar(select(AgentTurn).where(AgentTurn.conversation_id == conv.id,
                            AgentTurn.status == "completed").order_by(AgentTurn.created_at.desc()).limit(1))
    result = _decode(last.result_json, {}) if last else {}
    return conv.session_id if (result.get("knowledgeRevision") == knowledge_epoch.current(db)
                               and result.get("harnessPin") == "0.2.2-rc.5") else None


def reserve(db: Session, user_id: int, conversation_id: str, run_id: str,
            question: str, mode: str, display_question: str | None = None) -> tuple[AgentTurn, bool]:
    conv = owned(db, user_id, conversation_id)
    if conv.model_mode != mode:
        raise HTTPException(409, "Cannot resume conversation with another model")
    previous = db.get(AgentTurn, run_id)
    if previous is not None:
        if previous.conversation_id != conv.id or previous.question != question or previous.model_mode != mode:
            raise HTTPException(409, "runId is already assigned to a different request")
        if previous.status in ACTIVE:
            raise HTTPException(409, "Agent run is already active")
        return previous, True
    if db.execute(select(AgentTurn.id).where(
        AgentTurn.conversation_id == conv.id, AgentTurn.status.in_(ACTIVE)
    ).limit(1)).first():
        raise HTTPException(409, "Conversation already has an active run")
    if db.execute(select(AgentTurn.id).join(AgentConversation).where(
        AgentConversation.user_id == user_id, AgentTurn.status.in_(ACTIVE)
    ).limit(2)).all().__len__() >= 2:
        raise HTTPException(429, "User has reached the concurrent run limit")
    turn = AgentTurn(
        id=run_id, conversation_id=conversation_id, model_mode=mode,
        question=question, display_question=display_question or question,
        status="queued", created_at=datetime.utcnow()
    )
    db.add(turn)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Concurrent Agent run or duplicate runId") from exc
    return turn, False


def run_state(run_id):
    with SessionLocal() as db:
        row = db.get(AgentTurn, run_id)
        return row.status if row else None


def transition(run_id: str, status: str, *, result=None, error=None):
    """CAS the observed state; a late result must not override cancellation."""
    if status not in (*ACTIVE, *TERMINAL):
        raise ValueError("Unknown Agent status")
    with SessionLocal() as db:
        turn = db.get(AgentTurn, run_id)
        if not turn or turn.status in TERMINAL:
            return False
        old = turn.status
        if old == "cancel_requested" and status in ("running", "completed"):
            return False
        values = {"status": status}
        safe = None
        if status in TERMINAL:
            values["finished_at"] = datetime.utcnow()
            if result is not None and status == "completed":
                if result.get("sqlExecuted") is True or result.get("hiddenReasoningExposed") is True:
                    values["status"] = "failed"
                    error = "Agent result violated execution or reasoning policy"
                else:
                    safe = _safe_answer(result)
                    try:
                        knowledge_epoch.assert_current(db, safe.get("knowledgeRevision"))
                    except knowledge_epoch.KnowledgeChanged:
                        safe = None
                        values["status"] = "failed"
                        error = "Knowledge revision changed; regenerate"
                    if safe is not None:
                        values["result_json"] = _json(safe)
            values["error"] = str(error)[:240] if error else None
        changed = db.execute(update(AgentTurn).where(
            AgentTurn.id == run_id, AgentTurn.status == old
        ).values(**values).execution_options(synchronize_session=False)).rowcount
        if changed != 1:
            db.rollback()
            return False
        if status in TERMINAL:
            conv = db.get(AgentConversation, turn.conversation_id)
            if conv:
                conv.session_id = safe.get("sessionId") if safe is not None else None
                conv.updated_at = datetime.utcnow()
        db.commit()
        return values["status"] == status


def append_activity(run_id: str, activity: dict):
    e = activity.get("event") if activity.get("type") == "activity" else None
    if not isinstance(e, dict) or e.get("type") not in ("tool_call", "tool_result"):
        return
    if e.get("tool") not in TOOL_NAMES:
        return
    call_id = e.get("callId")
    if not isinstance(call_id, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", call_id):
        return
    status = e.get("status")
    if status not in (None, "completed", "error", "failed", "success", "unknown"):
        status = "unknown"
    with SessionLocal() as db:
        turn = db.get(AgentTurn, run_id)
        if not turn or turn.status in TERMINAL:
            return
        sequence = db.query(AgentToolEvent).filter_by(turn_id=run_id).count() + 1
        if sequence > 120:
            return
        db.add(AgentToolEvent(
            turn_id=run_id, sequence=sequence, event_type=e["type"],
            call_id=call_id, tool=e["tool"], status=status,
            created_at=datetime.utcnow(),
        ))
        db.commit()



_DEBUG_SECRET_KEY = re.compile(r"(?:api[_-]?key|password|secret|credential|authorization|cookie|session[_-]?id|access[_-]?token|refresh[_-]?token)", re.I)
_DEBUG_PRIVATE_KEY = re.compile(r"^(?:thinking|reasoning|chain[_-]?of[_-]?thought|cot)$", re.I)
_DEBUG_UNSAFE_KEY = re.compile(r"(?:question|prompt|sql|query|input|result|output|answer|final|content|text|stdout|stderr|message|command|arguments|body|response)", re.I)
_DEBUG_SECRET_VALUE = re.compile(r"(?i)(?:bearer\s+)[A-Za-z0-9._~+/-]+=*|\bsk-[A-Za-z0-9_-]{16,}\b")


def _sanitize_debug(value, key: str = "", depth: int = 0):
    """Retain safe trace metadata while dropping prompts, SQL, and model/tool payloads."""
    if key and _DEBUG_SECRET_KEY.search(key):
        return "[REDACTED]"
    if key and _DEBUG_PRIVATE_KEY.fullmatch(key):
        return "[NOT CAPTURED: private model reasoning]"
    if depth > 12:
        return "[TRUNCATED: nesting limit]"
    if isinstance(value, dict):
        return {
            str(k): _sanitize_debug(v, str(k), depth + 1)
            for k, v in list(value.items())[:300]
            if not _DEBUG_UNSAFE_KEY.search(str(k))
        }
    if isinstance(value, list):
        return [_sanitize_debug(item, "", depth + 1) for item in value[:500]]
    if isinstance(value, str):
        text = _DEBUG_SECRET_VALUE.sub("[REDACTED]", value)
        text = re.sub(
            r"(?i)\b(api[_-]?key|password|secret|credential|authorization|token|access[_-]?token|refresh[_-]?token)\s*[:=]\s*[^\s,;]+",
            r"\1=[REDACTED]", text,
        )
        if len(text) > 90_000:
            return text[:90_000] + "\n[TRUNCATED: event content exceeded 90 KB]"
        return text
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:2000]


def append_debug_event(run_id: str, event: dict):
    """Persist bounded, sanitized trace metadata; only the admin API can read it."""
    if not isinstance(event, dict) or event.get("type") != "debug_event":
        return
    event_type = str(event.get("eventType") or "unknown")[:64]
    source = str(event.get("source") or "gateway")[:32]
    payload = _sanitize_debug(event.get("payload", {}))
    serialized = _json(payload)
    if len(serialized) > 100_000:
        serialized = _json({
            "truncated": True,
            "originalChars": len(serialized),
            "preview": serialized[:94_000],
        })
    with SessionLocal() as db:
        turn = db.get(AgentTurn, run_id)
        if not turn or turn.status in TERMINAL:
            return
        sequence = db.query(AgentDebugEvent).filter_by(turn_id=run_id).count() + 1
        if sequence > 500:
            return
        db.add(AgentDebugEvent(
            turn_id=run_id,
            sequence=sequence,
            event_type=event_type,
            source=source,
            payload_json=serialized,
            created_at=datetime.utcnow(),
        ))
        db.commit()


def reconcile_startup():
    """Portal restarts cannot truthfully claim an in-memory Gateway run finished."""
    from sqlalchemy import inspect
    from backend.app.db.session import engine
    if not inspect(engine).has_table(AgentTurn.__tablename__):
        return
    with SessionLocal() as db:
        turns = db.execute(select(AgentTurn).where(AgentTurn.status.in_(ACTIVE))).scalars().all()
        for turn in turns:
            turn.status = "interrupted"
            turn.error = "Portal restarted before observing a terminal event"
            turn.finished_at = datetime.utcnow()
            conv = db.get(AgentConversation, turn.conversation_id)
            if conv:
                conv.session_id = None
                conv.updated_at = datetime.utcnow()
        db.commit()
