"""Request correlation without collecting request values or buffering streams."""
import json
import os
import sys
from time import perf_counter_ns
from uuid import uuid4

from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def _record(scope: Scope, request_id: str, status: int, start: int, complete: bool) -> None:
    # The router installs the static template during dispatch. Early rejections
    # and unmatched requests do not have a safe template. Never infer one from
    # path, raw_path, root_path, query string or request headers.
    route = scope.get("route")
    template = route.path_format if isinstance(route, Route) else "unmatched"
    record = {
        "event": "http_request",
        "request_id": request_id,
        "route": template,
        "status": status,
        "duration_ms": round((perf_counter_ns() - start) / 1_000_000, 3),
        "complete": complete,
    }
    try:
        sys.stderr.write(json.dumps(record, separators=(",", ":")) + "\n")
    except (OSError, ValueError):
        # A closed log sink must not turn a successful request into an error.
        pass


class NativeObservability:
    """ASGI middleware. Register outermost among application middlewares."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        enabled = os.getenv("DATACONTROL_OBSERVABILITY") == "1"
        start = perf_counter_ns()
        request_id = uuid4().hex
        status = 500
        started = complete = False

        async def forward(message: Message) -> None:
            nonlocal status, started, complete
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-request-id"]
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                complete = True
            elif message["type"] == "http.response.pathsend":
                complete = True

        try:
            await self.app(scope, receive, forward)
        except Exception:
            # Starlette's outer ServerErrorMiddleware would otherwise build the
            # 500 outside our header hook. Do not start a second response once
            # any headers have been sent. Preserve ASGI error propagation.
            if not started:
                response = JSONResponse({"detail": "Internal Server Error"}, status_code=500,
                                        headers={"Cache-Control": "no-store"})
                await response(scope, receive, forward)
            raise
        finally:
            if enabled:
                _record(scope, request_id, status, start, complete)
