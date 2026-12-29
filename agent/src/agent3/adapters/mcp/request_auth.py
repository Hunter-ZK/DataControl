"""Request-scoped MCP identity. No model-supplied principal or shared static user."""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
from time import monotonic
from agent3.adapters import transport_telemetry
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from agent3.adapters.mcp.delegation import inspect_run, authz_from_identity, DelegationDenied

_current = ContextVar("datacontrol_mcp_authz", default=None)


def request_authz():
    authz = _current.get()
    if authz is None:
        raise PermissionError("Authenticated MCP request context required")
    return authz


class RunGrantMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            identity = await inspect_run(Headers(scope=scope).get("X-DataControl-Run"))
        except DelegationDenied:
            await JSONResponse({"detail": "Run capability denied"}, status_code=401)(scope, receive, send)
            return
        reset = _current.set(authz_from_identity(identity))
        run_id = identity["runId"]
        start = monotonic()
        outcome = "error"
        transport_telemetry.emit("mcp", "request_started", run_id)
        response_ok = False

        async def forward(message):
            nonlocal response_ok
            if message["type"] == "http.response.start":
                response_ok = 200 <= message["status"] < 300
            await send(message)

        try:
            await self.app(scope, receive, forward)
            # A 4xx/5xx ASGI response can return normally. Do not count it as success.
            # A 2xx means transport completion only, never tool or business correctness.
            if response_ok:
                outcome = "completed"
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        finally:
            _current.reset(reset)
            transport_telemetry.emit("mcp", "request_finished", run_id,
                                     elapsed_ms=transport_telemetry.elapsed(start), outcome=outcome)
