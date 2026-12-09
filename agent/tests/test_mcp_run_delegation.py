import asyncio

from agent3.adapters.mcp import request_auth
from agent3.adapters.mcp.delegation import DelegationDenied
import pytest


def test_missing_request_context_fails_closed():
    with pytest.raises(PermissionError):
        request_auth.request_authz()


def test_parallel_request_identities_do_not_leak(monkeypatch):
    async def inspect(token):
        if token is None:
            raise DelegationDenied()
        return {"principal": token, "runId": token, "purpose": "conversation"}
    monkeypatch.setattr(request_auth, "inspect_run", inspect)
    async def app(scope, receive, send):
        before = request_auth.request_authz()
        await asyncio.sleep(0)
        assert request_auth.request_authz() == before
        assert before.principal == dict(scope["headers"])[b"x-datacontrol-run"].decode()
    async def scenario():
        middleware = request_auth.RunGrantMiddleware(app)
        await asyncio.gather(*(middleware({"type":"http", "headers":[(b"x-datacontrol-run", p.encode())]},
                                           None, None) for p in ("user:1","user:2")))
        with pytest.raises(PermissionError):
            request_auth.request_authz()
    asyncio.run(scenario())
