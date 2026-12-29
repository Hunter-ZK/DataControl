import json
import logging
from uuid import uuid4

from agent3.adapters import transport_telemetry as telemetry


def test_transport_events_are_allowlisted_and_correlate(caplog, monkeypatch):
    monkeypatch.delenv("DATACONTROL_RUN_TELEMETRY", raising=False)
    run_id = str(uuid4())
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        telemetry.emit("gateway", "execution_started", run_id)
        telemetry.emit("mcp", "request_finished", run_id, elapsed_ms=3, outcome="completed")
        telemetry.emit("mcp", "request_finished", "private payload", outcome="completed")
        telemetry.emit("mcp", "request_finished", run_id, outcome="raw exception")
        telemetry.emit("unknown", "execution_finished", run_id)
    events = [json.loads(r.getMessage()) for r in caplog.records]
    assert len(events) == 2
    assert {r["runId"] for r in events} == {run_id}
    assert events[1]["elapsedMs"] == 3
    assert "private payload" not in caplog.text
    assert "raw exception" not in caplog.text


def test_transport_logging_can_be_disabled(caplog, monkeypatch):
    monkeypatch.setenv("DATACONTROL_RUN_TELEMETRY", "0")
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        telemetry.emit("gateway", "execution_started", str(uuid4()))
        telemetry.emit("mcp", "request_finished", str(uuid4()), elapsed_ms=1, outcome="error")
    assert not caplog.records


def test_mcp_observes_http_errors_without_capturing_payload(caplog, monkeypatch):
    import asyncio
    from agent3.adapters.mcp import request_auth

    run_id = str(uuid4())

    async def inspect(token):
        return {"principal": "user:1", "runId": run_id, "purpose": "conversation"}

    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": scope["testStatus"]})
        await send({"type": "http.response.body", "body": b"sensitive data"})

    sent = []

    async def send(message):
        sent.append(message)

    monkeypatch.setenv("DATACONTROL_RUN_TELEMETRY", "1")
    monkeypatch.setattr(request_auth, "inspect_run", inspect)
    middleware = request_auth.RunGrantMiddleware(app)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        for status in (200, 403, 503):
            asyncio.run(middleware({"type": "http", "headers": [], "testStatus": status}, None, send))
    assert len(sent) == 6
    assert "sensitive" not in caplog.text
    events = [json.loads(r.getMessage()) for r in caplog.records]
    assert {r["runId"] for r in events} == {run_id}
    assert [r["outcome"] for r in events if "outcome" in r] == ["completed", "error", "error"]
