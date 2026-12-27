from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import date, datetime
from ipaddress import ip_address
from typing import Annotated, Any, Literal
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request, Header
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from dataagent_gateway.runner import HarnessRunError, HeadlessHarnessRunner, _debug_capture_enabled
from dataagent_gateway.quick import LocalQuickFailure, LocalQuickRunner

from dataagent_gateway import access_policy
from agent3.adapters import transport_telemetry
from dataagent_gateway.resource_limits import MAX_ACTIVITY_EVENTS
from agent3.adapters.mcp.delegation import inspect_run, DelegationDenied, ExecutionCapacityUnavailable

@asynccontextmanager
async def lifespan(app):
    access_policy.check_startup()
    yield


app = FastAPI(title="DataControl Embedded DataAgent Gateway", version="0.3.0-p3",
              lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def service_boundary(request: Request, call_next):
    if request.url.path.startswith("/v1/") and not access_policy.authorized(request.headers.get("X-DataControl-Service")):
        return JSONResponse({"detail": "Internal service authentication required"}, status_code=401)
    return await call_next(request)



class BoundAssetRef(BaseModel):
    """A Portal-verified metadata hint, never a grant or a query result."""
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    type: Literal["TABLE"]
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    tableName: str = Field(max_length=256, pattern=r"^[A-Za-z_][A-Za-z_0-9]*(\.[A-Za-z_][A-Za-z_0-9]*){0,2}$")
    period: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    asOf: str | None = Field(default=None, max_length=40, pattern=r"^\d{4}-\d{2}-\d{2}([T ][0-9:.+-]+Z?)?$")
    versionId: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_.:-]{1,100}$")

    @model_validator(mode="after")
    def check_dates(self):
        if self.period:
            date.fromisoformat(self.period)
        if self.asOf:
            datetime.fromisoformat(self.asOf)
        return self


class QueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=16000)
    sessionId: str | None = Field(default=None, max_length=200)
    runId: UUID | None = None
    modelMode: Literal["deepseek", "free-test", "local-deepseek"] = "deepseek"
    taskTier: Literal["standard", "multi", "quick"] = "standard"
    publicGatewayConsent: bool = False
    quickMaxTokens: Literal[128, 256, 512] = 256
    boundAssetRefs: list[BoundAssetRef] = Field(default_factory=list, max_length=1)

    def harness_input(self) -> str:
        if not self.boundAssetRefs:
            return self.question.strip()
        return json.dumps({
            "question": self.question.strip(),
            "boundAssetRefs": [item.model_dump(exclude_none=True) for item in self.boundAssetRefs],
            "scope": "current_request_only",
            "policy": "仅为本次请求的元数据定位依据。重新核验字段、时点及适用版本，不授予权限，不执行查询。",
        }, ensure_ascii=False, separators=(",", ":"))

    @model_validator(mode="after")
    def check_prompt_budget(self):
        if self.boundAssetRefs and self.runId is None:
            raise ValueError("Bound metadata requires a run")
        # Larger composed stage context is allowed only for trusted multi-mode tasks.
        # The Portal's public question input remains capped at 4000 characters.
        if len(self.question) > 4000 and not (self.modelMode in {"local-deepseek", "deepseek"} and self.taskTier == "multi"):
            raise ValueError("Question exceeds 4000 characters")
        return self


def allow_public_test(mode: str, consent: bool = False) -> None:
    if not access_policy.model_allowed(mode):
        raise HTTPException(403, "Selected model is disabled by development security policy")
    if mode != "free-test":
        return
    if consent is False:
        raise HTTPException(403, "Public model request requires the client's explicit consent")


# Process liveness must never invoke a model, profile check, or MCP request.
READINESS_TIMEOUT_SECONDS = 8.0


@app.get("/live")
async def live():
    return {"status": "ok", "component": "embedded-dataagent-gateway"}


@app.get("/health")
async def health(modelMode: Literal["deepseek", "free-test", "local-deepseek"] | None = None,
                 taskTier: Literal["standard", "multi", "quick"] = "standard"):
    modelMode = modelMode or ("deepseek" if access_policy.model_allowed("deepseek") else "local-deepseek")
    if not access_policy.model_allowed(modelMode):
        return {"status": "degraded", "ready": False, "modelMode": modelMode,
                "reason": "Selected model is disabled by development security policy"}
    if taskTier == "quick" and modelMode != "local-deepseek":
        raise HTTPException(422, "Quick mode only supports local DeepSeek")
    try:
        runner = (LocalQuickRunner() if taskTier == "quick"
                  else HeadlessHarnessRunner(model_mode=modelMode, task_tier=taskTier))
        status = await asyncio.wait_for(runner.health(), timeout=READINESS_TIMEOUT_SECONDS)
    except TimeoutError:
        status = {"ready": False, "modelMode": modelMode,
                  "reason": "Model/profile/MCP readiness probe timed out; Gateway process may still be live"}
    return {
        "status": "ok" if status["ready"] else "degraded",
        "component": "embedded-dataagent-gateway",
        "sqlExecutionEnabled": False,
        "hiddenReasoningExposed": False,
        **status,
    }


@app.get("/v1/debug/config")
async def debug_config(
    request: Request,
    modelMode: Literal["deepseek", "free-test", "local-deepseek"] = "deepseek",
    taskTier: Literal["standard", "multi", "quick"] = "standard",
):
    """Loopback-only config inventory for the authenticated Portal admin workbench."""
    host = request.client.host if request.client else ""
    try:
        is_loopback = ip_address(host).is_loopback
    except ValueError:
        is_loopback = host == "testclient"
    if not is_loopback:
        raise HTTPException(403, "Debug configuration is available only over loopback")
    if taskTier == "quick":
        if modelMode != "local-deepseek":
            raise HTTPException(422, "Quick mode only supports local DeepSeek")
        status = await LocalQuickRunner().health()
        return {
            "captureEnabled": _debug_capture_enabled(),
            "apiKeyPresent": False,
            "modelMode": modelMode, "taskTier": "quick",
            "provider": status["provider"], "model": status["model"],
            "profile": "local-quick-direct", "profileDir": "",
            "timeoutSeconds": 240, "sqlExecutionEnabled": False,
            "hiddenReasoningCaptured": False, "files": [],
            "limitations": [
                "极速回答仅调用本地模型一次，不调用 dsh/MCP，不查询真实元数据或校验 SQL。",
                "请求尝试将思考预算设为零，是否生效取决于 llama.cpp 版本及聊天模板。",
            ],
        }
    runner = HeadlessHarnessRunner(
        model_mode=modelMode,
        **({"task_tier": "multi"} if taskTier == "multi" else {}),
    )
    return runner.debug_config()


async def _run_options(body, token):
    if access_policy.environment() == "test":
        return {}
    try:
        identity = await inspect_run(token, action="activate", body={"runId": str(body.runId),
                                     "modelMode": body.modelMode, "taskTier": body.taskTier})
    except ExecutionCapacityUnavailable as exc:
        raise HTTPException(429, "Agent execution capacity unavailable", headers={"Retry-After":"5"}) from exc
    except DelegationDenied as exc:
        raise HTTPException(403, "Run capability denied") from exc
    if (str(body.runId) != identity["runId"] or body.modelMode != identity.get("modelMode")
            or body.taskTier != identity.get("taskTier")):
        raise HTTPException(403, "Run capability does not match request")
    if len(body.question) > 4000 and identity.get("purpose") != "business":
        raise HTTPException(403, "Extended prompt requires a business task capability")
    # The credential is passed to transport only, never appended to the question.
    return {"run_grant": token} if body.taskTier != "quick" else {}


async def _authorized_run_inner(runner, body, token, options, **kwargs):
    """Renew the execution lease independently of model activity; deny stale results."""
    if access_policy.environment() == "test":
        return await runner.run(body.harness_input(), session_id=body.sessionId, **kwargs, **options)
    async def renew():
        while True:
            await asyncio.sleep(10)
            await inspect_run(token, action="heartbeat")
    work = asyncio.create_task(runner.run(body.harness_input(), session_id=body.sessionId, **kwargs, **options))
    lease = asyncio.create_task(renew())
    try:
        done, _ = await asyncio.wait({work, lease}, return_when=asyncio.FIRST_COMPLETED)
        if lease in done:
            lease.result()
            raise DelegationDenied("Execution lease ended")
        result = work.result()
        identity = await inspect_run(token)
        # Authoritative host metadata, never the model's assertion.
        return {**result, "knowledgeRevision": identity["knowledgeRevision"]}
    except DelegationDenied as exc:
        raise HarnessRunError("Run authorization expired or revoked") from exc
    finally:
        for job in (work, lease):
            if not job.done():
                job.cancel()
        await asyncio.gather(work, lease, return_exceptions=True)


async def _authorized_run(runner, body, token, options, *, trace_run_id=None, **kwargs):
    # The request UUID was checked by _run_options in non-test mode.
    run_id = trace_run_id or str(body.runId)
    start = transport_telemetry.monotonic()
    outcome = "error"
    transport_telemetry.emit("gateway", "execution_started", run_id)
    try:
        result = await _authorized_run_inner(runner, body, token, options, **kwargs)
        outcome = "completed"
        return result
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    finally:
        transport_telemetry.emit("gateway", "execution_finished", run_id,
                                 elapsed_ms=transport_telemetry.elapsed(start), outcome=outcome)


@app.post("/v1/query")
async def query(body: QueryRequest, token: Annotated[str | None, Header(alias="X-DataControl-Run")] = None):
    allow_public_test(body.modelMode, body.publicGatewayConsent)
    if body.taskTier == "quick" and body.modelMode != "local-deepseek":
        raise HTTPException(422, "Quick mode only supports local DeepSeek")
    runner = (
        LocalQuickRunner(body.quickMaxTokens) if body.taskTier == "quick"
        else HeadlessHarnessRunner(model_mode=body.modelMode, **(
            {"task_tier": "multi"} if body.taskTier == "multi" else {}
        ))
    )
    options = await _run_options(body, token)
    run_id = str(body.runId or uuid4())
    _admit(run_id, body.modelMode)
    task = asyncio.create_task(_authorized_run(runner, body, token, options, trace_run_id=run_id))
    _register(run_id, body.modelMode, task)
    try:
        result = await task
    except HarnessRunError as exc:
        raise HTTPException(status_code=503, detail="Agent execution failed") from exc
    finally:
        _forget(run_id, task)
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    if result.get("sqlExecuted") is True:
        raise HTTPException(status_code=500, detail="SQL execution is forbidden in P3")
    return result

# Local, in-process cancellation registry. This is not a distributed job queue;
# a later R1 increment will persist completed sessions and audit records.
ACTIVE_TURNS: dict[str, asyncio.Task[dict[str, Any]]] = {}
ACTIVE_LOCAL_TURNS: set[str] = set()
LOG = logging.getLogger("uvicorn.error")


def _admit(run_id, mode):
    if run_id in ACTIVE_TURNS:
        raise HTTPException(409, detail="Agent run is already active")
    if sum(not task.done() for task in ACTIVE_TURNS.values()) >= 4:
        raise HTTPException(429, detail="Agent gateway is at its concurrent run limit")
    if mode == "local-deepseek" and any(
        not ACTIVE_TURNS[local_id].done()
        for local_id in ACTIVE_LOCAL_TURNS if local_id in ACTIVE_TURNS
    ):
        raise HTTPException(429, detail="Local CPU model allows one active Agent task")


def _forget(run_id, task):
    if ACTIVE_TURNS.get(run_id) is task:
        ACTIVE_TURNS.pop(run_id, None)
        ACTIVE_LOCAL_TURNS.discard(run_id)


def _register(run_id, mode, task):
    ACTIVE_TURNS[run_id] = task
    if mode == "local-deepseek":
        ACTIVE_LOCAL_TURNS.add(run_id)
    task.add_done_callback(lambda done: _forget(run_id, done))


def _json_line(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"


@app.post("/v1/query/stream")
async def query_stream(body: QueryRequest, token: Annotated[str | None, Header(alias="X-DataControl-Run")] = None):
    allow_public_test(body.modelMode, body.publicGatewayConsent)
    if body.runId is None:
        raise HTTPException(422, detail="runId is required for cancellation")
    options = await _run_options(body, token)
    run_id = str(body.runId)
    _admit(run_id, body.modelMode)
    if body.taskTier == "quick" and body.modelMode != "local-deepseek":
        raise HTTPException(422, "Quick mode only supports local DeepSeek")
    runner = (
        LocalQuickRunner(body.quickMaxTokens) if body.taskTier == "quick"
        else HeadlessHarnessRunner(model_mode=body.modelMode, **(
            {"task_tier": "multi"} if body.taskTier == "multi" else {}
        ))
    )
    events: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=MAX_ACTIVITY_EVENTS)

    def on_activity(activity: dict[str, Any]) -> None:
        # Activity is a bounded live projection; final evidence is separate.
        # Drop excess activity rather than blocking the subprocess reader.
        if not events.full():
            events.put_nowait({"type": "activity", "event": activity})

    # Register eagerly: cancellation or a second request can arrive before the
    # StreamingResponse iterator is first consumed.
    task = asyncio.create_task(
        _authorized_run(runner, body, token, options, trace_run_id=run_id, on_activity=on_activity)
    )
    _register(run_id, body.modelMode, task)

    async def stream():
        started = time.monotonic()
        last_heartbeat = started
        try:
            yield _json_line({"type": "started", "runId": run_id})
            while not task.done() or not events.empty():
                try:
                    update = await asyncio.wait_for(events.get(), timeout=0.25)
                    yield _json_line(update)
                except TimeoutError:
                    now = time.monotonic()
                    if now - last_heartbeat >= 10:
                        yield _json_line({
                            "type": "heartbeat", "runId": run_id,
                            "elapsedMs": int((now - started) * 1000),
                        })
                        last_heartbeat = now
                    continue
            try:
                answer = await task
                yield _json_line({"type": "result", "result": answer})
            except asyncio.CancelledError:
                yield _json_line({"type": "cancelled"})
            except LocalQuickFailure as exc:
                LOG.warning("[AgentStream:%s] local quick failure: %s", run_id[:8], exc.code)
                yield _json_line({
                    "type": "error", "reason": "timeout" if exc.code == "LOCAL_TIMEOUT" else "failed",
                    "code": exc.code, "message": exc.user_message,
                })
            except HarnessRunError as exc:
                LOG.warning("[AgentStream:%s] task failed (%s)", run_id[:8], type(exc).__name__)
                lower = str(exc).lower()
                if "exceeded" in lower or "timeout" in lower:
                    reason, code = "timeout", "HARNESS_TIMEOUT"
                    message = "完整 Agent 推理超时。当前 CPU 模型速度较低，可改用极速回答测试基础能力。"
                elif "without a final assistant answer" in lower:
                    reason, code = "failed", "HARNESS_NO_FINAL_ANSWER"
                    message = "模型未生成 Harness 可识别的最终回答；可能是模型/模板不兼容或工具调用能力不足。请查看管理员 Trace。"
                elif "dsh exited with code" in lower:
                    reason, code = "failed", "HARNESS_EXIT_ERROR"
                    message = "dsh Harness 进程异常退出。请查看管理员 Trace 中的 stderr 和本地 Gateway 日志。"
                else:
                    reason, code = "failed", "HARNESS_FAILURE"
                    message = "完整 Agent 执行失败，请查看管理员工作台 Trace 或 Gateway 日志。"
                yield _json_line({
                    "type": "error", "reason": reason, "code": code, "message": message,
                })
            except Exception:
                LOG.warning("[AgentStream:%s] unexpected failure", run_id[:8])
                yield _json_line({"type": "error", "message": "Agent 处理异常，请查看服务端日志。"})
        finally:
            _forget(run_id, task)
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@app.post("/v1/query/{run_id}/cancel")
async def cancel_query(run_id: UUID):
    task = ACTIVE_TURNS.get(str(run_id))
    if task and not task.done():
        task.cancel()
        return {"cancelled": True}
    return {"cancelled": False}
