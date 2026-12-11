"""Gateway liveness must be independent of slow or unavailable model dependencies."""
import asyncio

import httpx

import dataagent_gateway.app as gateway


def test_liveness_does_not_wait_for_model_or_mcp(monkeypatch):
    class ForbiddenRunner:
        def __init__(self, **kwargs):
            raise AssertionError("Liveness must not instantiate a runner")

    monkeypatch.setattr(gateway, "HeadlessHarnessRunner", ForbiddenRunner)
    monkeypatch.setattr(gateway, "LocalQuickRunner", ForbiddenRunner)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                     base_url="http://test") as client:
            response = await asyncio.wait_for(client.get("/live"), timeout=1)
            assert response.status_code == 200
            assert response.json() == {"status": "ok", "component": "embedded-dataagent-gateway"}

    asyncio.run(run())


def test_slow_readiness_is_degraded_not_a_liveness_failure(monkeypatch):
    class SlowRunner:
        def __init__(self, **kwargs):
            pass

        async def health(self):
            await asyncio.sleep(60)

    monkeypatch.setattr(gateway, "HeadlessHarnessRunner", SlowRunner)
    monkeypatch.setattr(gateway, "LocalQuickRunner", SlowRunner)
    monkeypatch.setattr(gateway, "READINESS_TIMEOUT_SECONDS", 0.05)

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                     base_url="http://test") as client:
            for tier in ("standard", "quick"):
                response = await asyncio.wait_for(client.get(
                    "/health", params={"modelMode": "local-deepseek", "taskTier": tier}), timeout=2)
                assert response.status_code == 200
                payload = response.json()
                assert payload["ready"] is False and payload["status"] == "degraded"
                assert "timed out" in payload["reason"]
                assert (await client.get("/live")).status_code == 200

    asyncio.run(run())


def test_readiness_preserves_real_model_failure(monkeypatch):
    class OfflineRunner:
        def __init__(self, **kwargs):
            pass

        async def health(self):
            return {"ready": False, "reason": "Local model unavailable"}

    monkeypatch.setattr(gateway, "HeadlessHarnessRunner", OfflineRunner)

    async def run():
        status = await gateway.health("local-deepseek", "standard")
        assert status["ready"] is False
        assert status["reason"] == "Local model unavailable"
        assert status["sqlExecutionEnabled"] is False

    asyncio.run(run())
