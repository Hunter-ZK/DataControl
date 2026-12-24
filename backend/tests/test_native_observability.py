"""Standalone ASGI protocol checks without portal startup, DB or credentials."""
import asyncio
import json
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from starlette.routing import Route

from backend.app.core.native_observability import NativeObservability


def setup_app():
    app = FastAPI()
    app.add_middleware(NativeObservability)

    @app.get("/demo/{item_id}")
    async def get(item_id: str):
        return {"name": item_id}

    @app.get("/broken/{item_id}")
    async def fail(item_id: str):
        raise RuntimeError("private-error-" + item_id)

    return app


def test_request_ids_always_generated_even_with_logging_disabled(monkeypatch, capsys):
    monkeypatch.delenv("DATACONTROL_OBSERVABILITY", raising=False)
    with TestClient(setup_app()) as client:
        ids = [client.get("/demo/value", headers={"X-Request-ID": "client"}).headers["x-request-id"]
               for _ in range(2)]
    assert ids[0] != ids[1] and all(UUID(value).version == 4 for value in ids)
    assert capsys.readouterr().err == ""


def test_template_only_including_unmatched_and_failed_requests(monkeypatch, capsys):
    monkeypatch.setenv("DATACONTROL_OBSERVABILITY", "1")
    with TestClient(setup_app(), raise_server_exceptions=False) as client:
        for path, template, status in (("/demo/private-id", "/demo/{item_id}", 200),
                                       ("/unmatched/private-id", "unmatched", 404),
                                       ("/broken/private-id", "/broken/{item_id}", 500)):
            response = client.get(path + "?q=private-input", headers={"Authorization": "Bearer private-token",
                                                                       "X-Request-Id": "private-id"})
            assert response.status_code == status
            raw = capsys.readouterr().err
            assert "private" not in raw and "RuntimeError" not in raw
            event = json.loads(raw)
            assert event["duration_ms"] >= 0
            assert event == {"event": "http_request", "route": template, "status": status,
                             "duration_ms": event["duration_ms"], "complete": True,
                             "request_id": response.headers["x-request-id"]}
            if status == 500:
                assert response.json() == {"detail": "Internal Server Error"}


@pytest.mark.parametrize("abort", [False, True])
def test_stream_forwards_chunks_immediately_and_preserves_failures(monkeypatch, capsys, abort):
    monkeypatch.setenv("DATACONTROL_OBSERVABILITY", "1")
    frames = []

    async def send(message):
        frames.append(message)

    async def stream(scope, receive, transmit):
        await transmit({"type": "http.response.start", "status": 206,
                        "headers": [(b"X-Request-Id", b"upstream"), (b"content-type", b"text/event-stream")]})
        await transmit({"type": "http.response.body", "body": b"private-data", "more_body": True})
        assert len(frames) == 2 and frames[1]["body"] == b"private-data"
        if abort:
            raise RuntimeError("private-error")
        await transmit({"type": "http.response.body", "body": b"end"})

    scope = {"type": "http", "route": Route("/stream/{owner}", stream), "path": "/stream/private"}
    run = NativeObservability(stream)(scope, None, send)
    if abort:
        with pytest.raises(RuntimeError, match="private-error"):
            asyncio.run(run)
    else:
        asyncio.run(run)
    assert len(frames) == (2 if abort else 3)
    headers = frames[0]["headers"]
    assert len(headers) == 2 and headers[0] == (b"content-type", b"text/event-stream")
    raw = capsys.readouterr().err
    assert "private" not in raw and "upstream" not in raw
    event = json.loads(raw)
    assert event["request_id"].encode() == headers[1][1]
    assert event["route"] == "/stream/{owner}" and event["status"] == 206
    assert event["complete"] is not abort


def test_non_http_unchanged(monkeypatch, capsys):
    monkeypatch.setenv("DATACONTROL_OBSERVABILITY", "1")
    calls = []

    async def handler(scope, receive, send):
        calls.append((scope, receive, send))

    scope = {"type": "websocket"}
    asyncio.run(NativeObservability(handler)(scope, None, None))
    assert calls == [(scope, None, None)]
    assert capsys.readouterr().err == ""
