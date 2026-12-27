from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
import json
import logging
from uuid import UUID
from typing import Literal

from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from backend.app.core import agent_evidence, knowledge_epoch, report_service

from backend.app.agent.runtime import AgentRuntimeError, AgentCapacityUnavailable, EmbeddedAgentGateway
from backend.app.core.access_policy import model_allowed
from backend.app.agent import history
from backend.app.api.auth import get_current_user, get_optional_user
from backend.app.db.models import User, Dataset
from backend.app.db.application_models import AgentTurn
from backend.app.db.session import SessionLocal

router = APIRouter(prefix="/api/v1/agent", tags=["agent"])


class BoundTable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["TABLE"]
    id: str = Field(min_length=1, max_length=32)
    period: date | None = None
    asOf: datetime | None = None
    versionId: str | None = Field(default=None, min_length=1, max_length=64)


def resolve_binding(db, context, refs):
    if not context and not refs:
        return []
    if not context or not refs or len(refs) != 1:
        raise HTTPException(409, "对象绑定已变化，请重新选择。")
    ref = refs[0]
    day = ref.period.isoformat() if ref.period else None
    if (context.get("assetId") != ref.id or context.get("period") != day
            or context.get("versionId") != ref.versionId or bool(ref.asOf) != bool(context.get("asOf"))
            or ref.asOf and report_service._cutoff(context["asOf"]) != report_service._cutoff(ref.asOf)):
        raise HTTPException(409, "对象绑定已变化，请重新选择。")
    actual = db.scalar(select(Dataset.table_name).where(Dataset.asset_id == ref.id, Dataset.status == "ONLINE",
                                                        Dataset.owner_tenant_id.is_(None)))
    epoch = str(knowledge_epoch.current(db))
    if (not actual or actual != context.get("tableName") or ref.versionId and ref.versionId != epoch
            or str(context.get("catalogRevision", epoch)) != epoch):
        raise HTTPException(409, "当前资料版本不可用，请重新选择。")
    return [{**ref.model_dump(mode="json", exclude_none=True), "tableName": actual, "versionId": epoch}]


class AgentQuery(BaseModel):
    boundAssetRefs: list[BoundTable] = Field(default_factory=list, max_length=1)
    question: str = Field(min_length=2, max_length=4000)
    sessionId: str | None = Field(default=None, max_length=200)
    runId: UUID | None = None
    conversationId: UUID | None = None
    displayQuestion: str | None = Field(default=None, max_length=4000)
    modelMode: Literal["deepseek", "free-test", "local-deepseek"] = "deepseek"
    taskTier: Literal["standard", "multi", "quick"] = "standard"
    publicGatewayConsent: bool = False
    quickMaxTokens: Literal[128, 256, 512] = 256


def check_public_test(mode: str, consent: bool = False) -> None:
    if not model_allowed(mode):
        raise HTTPException(403, "Selected model is disabled by development security policy")
    if mode != "free-test":
        return
    if not consent:
        raise HTTPException(403, "Public model request requires the client's explicit consent")


@router.get("/status")
async def agent_status(modelMode: Literal["deepseek", "free-test", "local-deepseek"] = "deepseek",
                       taskTier: Literal["standard", "multi", "quick"] = "standard"):
    status = await EmbeddedAgentGateway().status(modelMode, taskTier)
    return {
        "code": "OK",
        "data": {
            **asdict(status),
            "metadataOnly": True,
            "sqlExecutionEnabled": False,
            "hiddenReasoningExposed": False,
        },
    }


@router.post("/query")
async def agent_query(body: AgentQuery, user: User = Depends(get_current_user)):
    # Legacy one-shot API: authenticated and deliberately stateless.
    # A caller-controlled dsh session could otherwise cross user boundaries.
    agent_evidence.clean([body.question, body.displayQuestion])
    if body.sessionId or body.conversationId or body.boundAssetRefs:
        raise HTTPException(400, detail="Use authenticated conversation stream for continuation")
    check_public_test(body.modelMode, body.publicGatewayConsent)
    if body.taskTier == "quick" and body.modelMode != "local-deepseek":
        raise HTTPException(422, "Quick mode only supports local DeepSeek")
    runtime = EmbeddedAgentGateway()
    status = await runtime.status(body.modelMode, body.taskTier)
    if not status.ready:
        raise HTTPException(
            503,
            detail={
                "message": "Intelligent Q&A runtime is not ready",
                "reason": status.reason,
                "mode": status.mode,
                "source": status.source,
                "sessionBridgeImplemented": status.sessionBridgeImplemented,
                "integrated": status.integrated,
                "serviceReachable": status.serviceReachable,
            },
        )
    try:
        data = await runtime.run(
            body.question.strip(), session_id=body.sessionId,
            model_mode=body.modelMode, public_gateway_consent=body.publicGatewayConsent,
            task_tier=body.taskTier, quick_max_tokens=body.quickMaxTokens, user_id=user.id,
            auth_session_digest=getattr(user, "_auth_session_digest", None),
        )
    except AgentCapacityUnavailable as exc:
        raise HTTPException(429, "Agent execution capacity unavailable", headers={"Retry-After":"5"}) from exc
    except AgentRuntimeError as exc:
        raise HTTPException(502, detail=str(exc)) from exc
    return {"code": "OK", "data": history.public_answer(data)}

LOG = logging.getLogger("uvicorn.error")


@router.post("/query/stream")
async def agent_query_stream(body: AgentQuery, user: User | None = Depends(get_optional_user)):
    agent_evidence.clean([body.question, body.displayQuestion])
    if body.runId is None:
        raise HTTPException(422, detail="runId is required")
    check_public_test(body.modelMode, body.publicGatewayConsent)
    if body.taskTier == "quick" and body.modelMode != "local-deepseek":
        raise HTTPException(422, "Quick mode only supports local DeepSeek")
    if user is None:
        raise HTTPException(401, detail="Agent login is required")
    if body.conversationId is None:
        raise HTTPException(422, detail="conversationId is required")
    if body.sessionId:
        raise HTTPException(400, detail="Provider session is server-owned")
    runtime = EmbeddedAgentGateway()
    run_id = str(body.runId)
    persisted = body.conversationId is not None
    replay = False
    effective_session = None

    if persisted:
        if user is None:
            raise HTTPException(401, detail="Authentication required for server history")
        with SessionLocal() as db:
            conv = history.owned(db, user.id, str(body.conversationId))
            context = json.loads(conv.context_asset_json) if conv.context_asset_json else None
            bindings = resolve_binding(db, context, body.boundAssetRefs)
            if conv.task_tier != body.taskTier:
                raise HTTPException(409, "Cannot mix task tiers within a conversation")
            effective_session = history.resumable_session(db, conv)  # Never reuse stale provider context.
            previous, replay = history.reserve(
                db, user.id, conv.id, run_id, body.question.strip(), body.modelMode,
                display_question=body.displayQuestion,
            )
    if replay:
        with SessionLocal() as db:
            cached_result = history.current_result(db, json.loads(previous.result_json)) if previous.result_json else {}

        async def cached():
            yield (json.dumps({"type": "started", "runId": run_id}, ensure_ascii=False) + "\n").encode("utf-8")
            if previous.status == "completed" and previous.result_json:
                yield (json.dumps({
                    "type": "result",
                    "result": history.public_answer(cached_result),
                }, ensure_ascii=False) + "\n").encode("utf-8")
            elif previous.status == "cancelled":
                yield b'{"type":"cancelled"}\n'
            else:
                yield (json.dumps({"type": "error", "message": "该次任务已结束，未产生可采信结果。",
                                   "runStatus": previous.status}, ensure_ascii=False) + "\n").encode("utf-8")
        return StreamingResponse(cached(), media_type="application/x-ndjson")

    status = await runtime.status(body.modelMode, body.taskTier)
    if not status.ready:
        if persisted:
            history.transition(run_id, "failed", error="Agent runtime not ready")
        raise HTTPException(503, detail=status.reason or "Agent runtime is not ready")

    async def events():
        terminal = False
        try:
            async for line in runtime.stream(
                body.question.strip(), run_id=run_id, session_id=effective_session,
                model_mode=body.modelMode, public_gateway_consent=body.publicGatewayConsent,
                task_tier=body.taskTier, quick_max_tokens=body.quickMaxTokens,
                user_id=user.id, conversation_id=str(body.conversationId),
                auth_session_digest=getattr(user, "_auth_session_digest", None),
                **({"bound_asset_refs": bindings} if bindings else {}),
            ):
                try:
                    event = json.loads(line)
                except (ValueError, TypeError):
                    raise AgentRuntimeError("Invalid Agent NDJSON event")
                event_type = event.get("type") if isinstance(event, dict) else None
                if event_type == "started":
                    if persisted:
                        history.transition(run_id, "running")
                elif event_type == "activity":
                    item = event.get("event")
                    if isinstance(item, dict) and item.get("type") == "debug_event":
                        # Only retain the operation and decision, never a prompt or SQL trace.
                        if persisted:
                            history.append_debug_event(run_id, {"type": "debug_event",
                                                                "stage": "metadata", "status": "redacted"})
                        continue
                    if persisted:
                        history.append_activity(run_id, event)
                    # The ordinary chat stream only receives allowlisted tool metadata.
                    if (not isinstance(item, dict) or item.get("type") not in ("tool_call", "tool_result")
                        or item.get("tool") not in history.TOOL_NAMES):
                        continue
                    event = {"type": "activity", "event": {
                        key: item[key] for key in ("type", "callId", "tool", "status") if key in item
                    }}
                elif event_type == "heartbeat":
                    # Keep long CPU model requests alive end-to-end, without persisting
                    # a fake tool event or exposing any sensitive model content.
                    elapsed_ms = event.get("elapsedMs")
                    event = {
                        "type": "heartbeat", "runId": run_id,
                        "elapsedMs": int(elapsed_ms) if isinstance(elapsed_ms, int)
                        and 0 <= elapsed_ms < 86_400_000 else 0,
                    }
                elif event_type == "result":
                    result = event.get("result")
                    if not isinstance(result, dict) or result.get("sqlExecuted") is True or result.get("hiddenReasoningExposed") is True:
                        raise AgentRuntimeError("Agent result violates safety contract")
                    clean = history._safe_answer(result)
                    accepted = not persisted or history.transition(run_id, "completed", result=clean)
                    if not accepted:
                        if history.run_state(run_id) == "cancel_requested":
                            history.transition(run_id, "cancelled")
                        if history.run_state(run_id) == "cancelled":
                            event = {"type": "cancelled"}
                        else:
                            event = {"type": "error", "reason": "failed", "code": "RESULT_REJECTED",
                                     "message": "Agent result is no longer authorized or current."}
                    else:
                        event = {"type": "result", "result": history.public_answer(clean)}
                    terminal = True
                elif event_type == "cancelled":
                    if persisted:
                        history.transition(run_id, "cancelled")
                    terminal = True
                elif event_type == "error":
                    reason = "timeout" if event.get("reason") == "timeout" else "failed"
                    code = str(event.get("code") or "GATEWAY_FAILURE")
                    if code not in {
                        "LOCAL_TIMEOUT", "LOCAL_HTTP_ERROR", "LOCAL_TRANSPORT_ERROR",
                        "LOCAL_MALFORMED_RESPONSE", "LOCAL_EMPTY_ANSWER",
                        "HARNESS_FAILURE", "HARNESS_TIMEOUT", "HARNESS_NO_FINAL_ANSWER",
                        "HARNESS_EXIT_ERROR", "GATEWAY_FAILURE",
                    }:
                        code = "GATEWAY_FAILURE"
                    if persisted:
                        history.transition(
                            run_id, reason,
                            error=code,
                        )
                    terminal = True
                    event = {
                        "type": "error", "reason": reason, "code": code,
                        "message": str(event.get("message") or "Agent failed")[:240],
                    }
                else:
                    continue
                yield (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            if not terminal:
                if persisted:
                    history.transition(run_id, "interrupted", error="Stream ended without terminal event")
                yield (json.dumps({"type": "error", "message": "Agent 连接中断，结果未确认。"}, ensure_ascii=False) + "\n").encode("utf-8")
                terminal = True
        except AgentCapacityUnavailable:
            if persisted:
                history.transition(run_id, "failed", error="CAPACITY_BUSY: retry with a new run")
            yield b'{"type":"error","reason":"failed","code":"CAPACITY_BUSY","message":"Agent execution capacity unavailable; retry later"}\n'
            terminal = True
        except AgentRuntimeError:
            LOG.warning("Agent stream failed")
            if persisted:
                history.transition(run_id, "interrupted", error="Agent stream disconnected")
            yield (json.dumps({
                "type": "error", "message": "Agent 数据流已中断，请查看 Gateway 日志。"
            }, ensure_ascii=False) + "\n").encode("utf-8")
            terminal = True
        finally:
            if persisted and not terminal:
                history.transition(run_id, "interrupted", error="Browser disconnected before terminal event")

    return StreamingResponse(
        events(), media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.get("/runs/{run_id}")
async def agent_run_status(run_id: UUID, user: User = Depends(get_optional_user)):
    if user is None:
        raise HTTPException(401, "Authentication required")
    with SessionLocal() as db:
        turn = db.get(AgentTurn, str(run_id))
        if turn is None:
            raise HTTPException(404, "Agent run not found")
        history.owned(db, user.id, turn.conversation_id)
        return {"code": "OK", "data": {
            "runId": turn.id, "conversationId": turn.conversation_id,
            "status": turn.status, "modelMode": turn.model_mode,
        }}


@router.post("/query/{run_id}/cancel")
async def agent_cancel(run_id: UUID, user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        turn = db.get(AgentTurn, str(run_id))
        if turn is None:
            raise HTTPException(404, "Agent run not found")
        if turn is not None:
            history.owned(db, user.id, turn.conversation_id)
            if turn.status in history.TERMINAL:
                return {"code": "OK", "data": {"cancelled": False, "status": turn.status}}
    # Record cancellation before contacting Gateway, closing the authorization fence.
    requested = history.transition(str(run_id), "cancel_requested")
    cancelled = await EmbeddedAgentGateway().cancel(str(run_id)) if requested else False
    if requested and not cancelled:
        history.transition(str(run_id), "cancelled")
    return {"code": "OK", "data": {
        "cancelled": bool(requested), "status": "cancel_requested" if cancelled else "cancelled" if requested else "unknown"
    }}
