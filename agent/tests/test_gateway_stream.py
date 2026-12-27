"""R1 streaming/cancellation contracts: no raw model data in activity updates."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from dataagent_gateway.app import ACTIVE_TURNS, cancel_query, query_stream, QueryRequest
from dataagent_gateway.runner import HeadlessHarnessRunner


def test_live_activity_projects_only_allowlisted_tool_and_status(monkeypatch):
    monkeypatch.setenv("DATACONTROL_AGENT_DEBUG_CAPTURE", "0")
    secret = "user-sensitive-SQL-secret"
    seen: list[dict] = []

    async def collect():
        reader = asyncio.StreamReader()
        items = [
            {"type": "thinking", "text": secret},
            {"type": "tool_call", "callId": "a1", "tool": "mcp__agent3__resolve_metric",
             "input": {"sql": secret}},
            {"type": "tool_result", "callId": "a1", "status": "completed",
             "result": {"answer": secret}},
            {"type": "tool_call", "callId": "b1", "tool": "tool-bash",
             "input": {"command": secret}},
            {"type": "tool_result", "callId": "b1", "status": "failed",
             "result": secret},
            {"type": "final", "text": secret},
        ]
        reader.feed_data(("\n".join(json.dumps(x) for x in items) + "\n").encode())
        reader.feed_eof()
        return await HeadlessHarnessRunner()._capture_trace(reader, "safe-id", seen.append)

    raw = asyncio.run(collect())
    assert secret in raw  # raw stream is used only internally for final result parsing
    assert seen == [
        {"type": "tool_call", "callId": "a1", "tool": "resolve_metric"},
        {"type": "tool_result", "callId": "a1", "tool": "resolve_metric", "status": "completed"},
    ]
    assert secret not in json.dumps(seen)


def test_debug_trace_captures_only_sanitized_event_metadata(monkeypatch):
    monkeypatch.setenv("DATACONTROL_AGENT_DEBUG_CAPTURE", "1")
    secret = "trace-input-value"
    seen: list[dict] = []

    async def collect():
        reader = asyncio.StreamReader()
        items = [
            {"type": "thinking", "text": "do not persist hidden reasoning"},
            {"type": "tool_call", "callId": "a1", "tool": "mcp__agent3__resolve_metric",
             "input": {"metric_id": "loan_balance", "query": secret}},
            {"type": "tool_result", "callId": "a1", "status": "completed",
             "result": {"metric": "loan_balance", "answer": secret}},
            {"type": "final", "text": "Final answer containing private business details"},
        ]
        reader.feed_data(("\n".join(json.dumps(x) for x in items) + "\n").encode())
        reader.feed_eof()
        return await HeadlessHarnessRunner()._capture_trace(reader, "debug-id", seen.append)

    raw = asyncio.run(collect())
    debug = [item for item in seen if item.get("type") == "debug_event"]
    assert [item["eventType"] for item in debug] == ["thinking", "tool_call", "tool_result", "final"]
    serialized = json.dumps(debug)
    assert secret not in serialized
    assert "do not persist hidden reasoning" not in serialized
    assert "Final answer containing private business details" not in serialized
    assert "contentCaptured" in serialized
    tool_call = next(item for item in debug if item["eventType"] == "tool_call")
    assert tool_call["payload"]["event"]["tool"] == "resolve_metric"
    assert "input" not in tool_call["payload"]["event"]
    assert "Final answer containing private business details" in raw


def test_unparsed_stdout_is_not_captured_in_debug_trace(monkeypatch):
    monkeypatch.setenv("DATACONTROL_AGENT_DEBUG_CAPTURE", "1")
    secret = "unparsed-private-output"
    seen: list[dict] = []

    async def collect():
        reader = asyncio.StreamReader()
        reader.feed_data((secret + "\n").encode())
        reader.feed_eof()
        return await HeadlessHarnessRunner()._capture_trace(reader, "debug-id", seen.append)

    asyncio.run(collect())
    assert secret not in json.dumps(seen)
    debug = next(item for item in seen if item.get("eventType") == "unparsed_stdout")
    assert debug["payload"]["contentCaptured"] is False
def test_cancel_endpoint_cancels_server_task():
    # Direct route function uses runtime UUID parsing only on HTTP boundary.
    from uuid import UUID
    async def wrapped():
        run_id = UUID("6be1d2c2-54eb-426d-ab6e-69d5914705f1")
        async def pending():
            await asyncio.Event().wait()
            return {}
        task = asyncio.create_task(pending())
        ACTIVE_TURNS[str(run_id)] = task
        try:
            assert await cancel_query(run_id) == {"cancelled": True}
            try:
                await task
            except asyncio.CancelledError:
                pass
            assert task.cancelled()
            assert await cancel_query(run_id) == {"cancelled": False}
        finally:
            ACTIVE_TURNS.pop(str(run_id), None)
    asyncio.run(wrapped())


def test_stream_only_emits_sanitized_events_and_final_result(monkeypatch):
    from uuid import UUID
    import dataagent_gateway.app as gateway_app

    class FakeRunner:
        def __init__(self, *, model_mode=None):
            assert model_mode == "deepseek"

        async def run(self, question, *, session_id=None, on_activity=None):
            assert question == "本期贷款余额"
            on_activity({"type": "tool_call", "callId": "c1", "tool": "resolve_metric"})
            on_activity({"type": "tool_result", "callId": "c1", "tool": "resolve_metric", "status": "completed"})
            return {
                "sessionId": "safe-session",
                "answer": "可信结论",
                "sqlExecuted": False,
                "hiddenReasoningExposed": False,
            }

    monkeypatch.setattr(gateway_app, "HeadlessHarnessRunner", FakeRunner)
    async def scenario():
        response = await query_stream(QueryRequest(
            question="本期贷款余额",
            runId=UUID("a2114722-952b-48e0-bd09-88497178da8b"),
        ))
        chunks = [json.loads(chunk) async for chunk in response.body_iterator]
        assert [item["type"] for item in chunks] == ["started", "activity", "activity", "result"]
        assert chunks[-1]["result"]["answer"] == "可信结论"
        assert chunks[1]["event"]["tool"] == "resolve_metric"
        assert all("input" not in item for item in chunks)
        assert not ACTIVE_TURNS

    asyncio.run(scenario())


def test_cancelled_runner_kills_child_process(monkeypatch):
    async def scenario():
        runner = HeadlessHarnessRunner()
        async def ready():
            return {"ready": True}
        monkeypatch.setattr(runner, "health", ready)
        child_done = asyncio.Event()
        class FakeProcess:
            def __init__(self):
                self.returncode = None
                self.stdout = asyncio.StreamReader()
                self.stderr = asyncio.StreamReader()
                self.stdin = SimpleNamespace(write=lambda b: None, drain=self.drain, close=lambda: None)
                self.killed = False
            async def drain(self):
                return None
            async def wait(self):
                await child_done.wait()
                return -9
            def kill(self):
                self.killed = True
                self.returncode = -9
                child_done.set()
        process = FakeProcess()
        async def spawn(*args, **kwargs):
            return process
        monkeypatch.setattr(runner, "_spawn", spawn)
        task = asyncio.create_task(runner.run("test"))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        assert process.killed
    asyncio.run(scenario())


def test_public_model_requests_require_explicit_consent():
    from uuid import UUID
    from fastapi import HTTPException
    from dataagent_gateway.app import query as direct_query

    async def scenario():
        free_request = QueryRequest(
            question="synthetic test", modelMode="free-test",
            runId=UUID("46b6c16a-627c-4ea4-bdbd-f58f85fe362b")
        )
        for handler in (query_stream, direct_query):
            try:
                await handler(free_request)
            except HTTPException as exc:
                assert exc.status_code == 403
            else:
                raise AssertionError("Public gateway access requires consent")

    asyncio.run(scenario())


def test_selected_model_uses_independent_harness_profile(monkeypatch):
    monkeypatch.delenv("DATACONTROL_AGENT_MODEL_MODE", raising=False)
    standard = HeadlessHarnessRunner(model_mode="deepseek")
    import pytest
    assert standard.profile == "dataagent-headless"
    assert standard._command(None)[-3:] == ["--profile", "dataagent-headless", "--json"]
    free = HeadlessHarnessRunner(model_mode="free-test")
    assert free.profile == "dataagent-headless-free"
    assert free._command(None)[-3:] == ["--profile", "dataagent-headless-free", "--json"]


def test_early_cancel_before_stream_iterator_consumed(monkeypatch):
    from uuid import UUID
    import dataagent_gateway.app as gateway_app

    start = asyncio.Event()

    class SlowRunner:
        def __init__(self, *, model_mode=None):
            pass

        async def run(self, question, *, session_id=None, on_activity=None):
            start.set()
            await asyncio.Event().wait()
            return {}

    monkeypatch.setattr(gateway_app, "HeadlessHarnessRunner", SlowRunner)

    async def scenario():
        run_id = UUID("b2933fa8-ab90-4299-96c9-4e47be01f0ab")
        response = await query_stream(QueryRequest(question="synthetic question", runId=run_id))
        assert str(run_id) in ACTIVE_TURNS
        assert await cancel_query(run_id) == {"cancelled": True}
        chunks = [json.loads(line) async for line in response.body_iterator]
        assert chunks[0]["type"] == "started"
        assert chunks[-1]["type"] == "cancelled"
        assert str(run_id) not in ACTIVE_TURNS

    asyncio.run(scenario())


def test_duplicate_run_is_rejected_before_stream_consumption(monkeypatch):
    from uuid import UUID
    from fastapi import HTTPException
    import dataagent_gateway.app as gateway_app

    class SlowRunner:
        def __init__(self, *, model_mode=None):
            pass

        async def run(self, question, *, session_id=None, on_activity=None):
            await asyncio.Event().wait()
            return {}

    monkeypatch.setattr(gateway_app, "HeadlessHarnessRunner", SlowRunner)

    async def scenario():
        run_id = UUID("b2933fa8-ab90-4299-96c9-4e47be01f0ac")
        response = await query_stream(QueryRequest(question="synthetic question", runId=run_id))
        try:
            await query_stream(QueryRequest(question="synthetic question", runId=run_id))
        except HTTPException as exc:
            assert exc.status_code == 409
        else:
            raise AssertionError("duplicate runId must fail")
        assert await cancel_query(run_id) == {"cancelled": True}
        _ = [line async for line in response.body_iterator]

    asyncio.run(scenario())



def test_long_running_cpu_request_emits_heartbeat_without_fake_tool_events(monkeypatch):
    """Prove a slow model keeps the browser stream open without exposing internals."""
    from types import SimpleNamespace
    from uuid import UUID
    import dataagent_gateway.app as gateway_app

    ticks = iter([0.0, 11.0, 22.0, 33.0])
    monkeypatch.setattr(gateway_app, "time", SimpleNamespace(monotonic=lambda: next(ticks)))

    class SlowRunner:
        def __init__(self, **_):
            pass

        async def run(self, question, *, session_id=None, on_activity=None):
            await asyncio.sleep(0.35)
            return {"answer": "OK", "sqlExecuted": False, "hiddenReasoningExposed": False}

    monkeypatch.setattr(gateway_app, "HeadlessHarnessRunner", SlowRunner)

    async def scenario():
        response = await gateway_app.query_stream(gateway_app.QueryRequest(
            question="synthetic slow question",
            runId=UUID("a2114722-952b-48e0-bd09-88497178dacc"),
        ))
        events = [json.loads(chunk) async for chunk in response.body_iterator]
        assert events[0]["type"] == "started"
        assert any(item["type"] == "heartbeat" and item["elapsedMs"] == 11000 for item in events)
        assert events[-1]["type"] == "result"
        assert not any(item["type"] == "activity" for item in events)

    asyncio.run(scenario())


def test_quick_failure_exposes_safe_code_and_not_reasoning(monkeypatch):
    from uuid import UUID
    import dataagent_gateway.app as gateway_app
    from dataagent_gateway.quick import LocalQuickFailure

    class FailingQuickRunner:
        def __init__(self, max_tokens):
            assert max_tokens == 128

        async def run(self, question, *, session_id=None, on_activity=None):
            raise LocalQuickFailure(
                "LOCAL_EMPTY_ANSWER",
                "模型只输出了思考内容，没有最终回答。",
            )

    monkeypatch.setattr(gateway_app, "LocalQuickRunner", FailingQuickRunner)

    async def scenario():
        response = await gateway_app.query_stream(gateway_app.QueryRequest(
            question="synthetic quick question",
            runId=UUID("a2114722-952b-48e0-bd09-88497178dacd"),
            modelMode="local-deepseek", taskTier="quick", quickMaxTokens=128,
        ))
        events = [json.loads(chunk) async for chunk in response.body_iterator]
        assert events[-1] == {
            "type": "error",
            "reason": "failed",
            "code": "LOCAL_EMPTY_ANSWER",
            "message": "模型只输出了思考内容，没有最终回答。",
        }
        assert "reasoning_content" not in json.dumps(events)

    asyncio.run(scenario())



def test_harness_without_final_answer_has_actionable_error_code(monkeypatch):
    from uuid import UUID
    import dataagent_gateway.app as gateway_app
    from dataagent_gateway.runner import HarnessRunError

    class NoFinalRunner:
        def __init__(self, **_):
            pass

        async def run(self, question, *, session_id=None, on_activity=None):
            raise HarnessRunError("dsh completed without a final assistant answer")

    monkeypatch.setattr(gateway_app, "HeadlessHarnessRunner", NoFinalRunner)

    async def scenario():
        response = await gateway_app.query_stream(gateway_app.QueryRequest(
            question="synthetic local question",
            runId=UUID("a2114722-952b-48e0-bd09-88497178dace"),
            modelMode="local-deepseek", taskTier="standard",
        ))
        events = [json.loads(chunk) async for chunk in response.body_iterator]
        assert events[-1]["code"] == "HARNESS_NO_FINAL_ANSWER"
        assert "最终回答" in events[-1]["message"]
        assert events[-1]["reason"] == "failed"

    asyncio.run(scenario())


def test_bound_metadata_is_structured_validated_and_local_to_one_run(monkeypatch):
    from uuid import uuid4

    import pytest
    from pydantic import ValidationError

    bound = {"type":"TABLE", "id":"DS42", "tableName":"dw.test_table", "period":"2026-09-30",
             "asOf":"2026-10-01T04:05:06+00:00", "versionId":"V1"}
    fields = {"question":"显示结构", "runId":uuid4(), "boundAssetRefs":[bound]}
    for invalid in ([bound,bound], [{**bound,"period":"2026-02-30"}], [{**bound,"asOf":"some date"}],
                    [{**bound,"tableName":"dw.test table"}], [{**bound,"secret":"invalid"}],
                    [{**bound,"type":"COLUMN"}]):
        with pytest.raises(ValidationError):
            QueryRequest(**{**fields,"boundAssetRefs":invalid})
    with pytest.raises(ValidationError):
        QueryRequest(question="显示结构",boundAssetRefs=[bound])

    monkeypatch.setenv("DATACONTROL_ENV","test")
    seen = []
    async def fake_run(self, question, **kwargs):
        seen.append(question)
        return {"status":"completed","sqlExecuted":False,"answer":"synthetic"}
    monkeypatch.setattr(HeadlessHarnessRunner,"run",fake_run)

    async def collect():
        for body in (QueryRequest(**fields), QueryRequest(question="显示结构", runId=uuid4())):
            response = await query_stream(body)
            async for part in response.body_iterator:
                assert "dw.test_table" not in str(part)
    asyncio.run(collect())
    assert json.loads(seen[0])["boundAssetRefs"] == [bound]
    assert json.loads(seen[0])["scope"] == "current_request_only"
    assert seen[1] == "显示结构"
