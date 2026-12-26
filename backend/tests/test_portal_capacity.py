import asyncio
from types import SimpleNamespace

from backend.app.core.portal_capacity import PortalCapacity


def test_bound_queue_and_unlimited_probe():
    async def run():
        entered = asyncio.Event()
        responses, dispatched = [], []

        async def app(scope, receive, send):
            dispatched.append(scope["path"])
            if scope["path"] == "/api/first":
                entered.set()
                await asyncio.Event().wait()

        async def send(message):
            responses.append(message)

        slots = asyncio.Semaphore(1)
        state = SimpleNamespace(portal_slots=slots)
        bounded = PortalCapacity(app, wait_seconds=0.02)

        async def hit(path):
            await bounded({"type": "http", "path": path, "app": SimpleNamespace(state=state)}, None, send)

        first = asyncio.create_task(hit("/api/first"))
        await entered.wait()
        await hit("/api/second")
        await hit("/health")
        assert responses[0]["status"] == 503 and (b"retry-after", b"2") in responses[0]["headers"]
        assert dispatched == ["/api/first", "/health"]
        first.cancel()
        await asyncio.gather(first, return_exceptions=True)
        await hit("/api/recovered")
        assert dispatched[-1] == "/api/recovered"
        assert not slots.locked()

    asyncio.run(run())


def test_queued_logins_do_not_block_the_portal():
    async def run():
        reached = []
        state = SimpleNamespace(login_slots=asyncio.Semaphore(0), portal_slots=asyncio.Semaphore(1))

        async def app(scope, receive, send):
            reached.append(scope["path"])

        async def hit(path):
            await PortalCapacity(app, wait_seconds=.05)(
                {"type": "http", "path": path, "app": SimpleNamespace(state=state)}, None, None)

        waiting = asyncio.create_task(hit("/api/v1/auth/login"))
        await asyncio.sleep(0)
        await hit("/api/v1/scoped/datasets")
        assert reached == ["/api/v1/scoped/datasets"]
        state.login_slots.release()
        await waiting
        assert len(reached) == 2 and reached[-1].endswith("login")

    asyncio.run(run())


def test_login_queue_timeout_releases_capacity_for_next_request():
    async def run():
        state = SimpleNamespace(login_slots=asyncio.Semaphore(0), portal_slots=asyncio.Semaphore(1))
        responses, reached = [], []

        async def app(scope, receive, send):
            reached.append(scope["path"])

        async def send(message):
            responses.append(message)

        capacity = PortalCapacity(app, login_wait_seconds=.015)
        scope = {"type": "http", "path": "/api/v1/admin/auth/login", "app": SimpleNamespace(state=state)}
        await capacity(scope, None, send)
        assert responses[0]["status"] == 503
        assert (b"retry-after", b"2") in responses[0]["headers"]
        assert (b"cache-control", b"no-store") in responses[0]["headers"]
        assert not reached and state.login_slots.locked() and not state.portal_slots.locked()
        state.login_slots.release()
        await capacity(scope, None, send)
        assert reached == [scope["path"]]
        assert not state.login_slots.locked() and not state.portal_slots.locked()

    asyncio.run(run())
