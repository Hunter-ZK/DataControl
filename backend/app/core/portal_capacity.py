"""Bound database-backed requests before thread-pool and connection checkout."""
import asyncio

from starlette.responses import JSONResponse


class PortalCapacity:
    def __init__(self, app, wait_seconds=1.5, login_wait_seconds=15):
        self.app = app
        self.wait_seconds = wait_seconds
        # Separate queue budget for shared exits. A full login queue must not
        # occupy portal slots, worker threads or database connections.
        self.login_wait_seconds = login_wait_seconds

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        login = getattr(scope["app"].state, "login_slots", None)
        if login is not None and scope["path"] in {"/api/v1/auth/login", "/api/v1/admin/auth/login"}:
            # Wait outside the shared capacity limit. A login burst must never
            # reserve all slots while it is waiting for the password budget.
            try:
                await asyncio.wait_for(login.acquire(), self.login_wait_seconds)
            except TimeoutError:
                response = JSONResponse({"detail": "登录请求较多，请稍后重试。"}, status_code=503,
                                        headers={"Retry-After": "2", "Cache-Control": "no-store"})
                return await response(scope, receive, send)
            try:
                return await self.dispatch(scope, receive, send)
            finally:
                login.release()
        return await self.dispatch(scope, receive, send)

    async def dispatch(self, scope, receive, send):
        slots = getattr(scope["app"].state, "portal_slots", None)
        if slots is None:
            return await self.app(scope, receive, send)
        try:
            await asyncio.wait_for(slots.acquire(), self.wait_seconds)
        except TimeoutError:
            response = JSONResponse({"detail": "请求较多，请稍后重试。"}, status_code=503,
                                    headers={"Retry-After": "2", "Cache-Control": "no-store"})
            return await response(scope, receive, send)
        try:
            # Keep the slot through final response and dependency cleanup.
            await self.app(scope, receive, send)
        finally:
            slots.release()
