import asyncio
from uuid import uuid4

import pytest
from fastapi import HTTPException
from dataagent_gateway import app as gateway
from dataagent_gateway.resource_limits import child_environment, bounded_read, OutputLimitExceeded


def test_local_harness_env_never_inherits_secrets():
    env = {"PATH": "/bin", "DEEPSEEK_API_KEY": "secret", "AWS_SECRET_ACCESS_KEY": "secret",
           "DATACONTROL_AUTH_SECRET": "secret", "DATACONTROL_PORTAL_SERVICE_TOKEN": "secret",
           "DATACONTROL_GATEWAY_SERVICE_TOKEN": "secret", "DATACONTROL_DATABASE_URL": "secret",
           "NODE_OPTIONS": "--require bad.js", "HTTPS_PROXY": "http://external"}
    result = child_environment("local-deepseek", environ=env)
    assert result == {"PATH": "/bin", "DATACONTROL_LOCAL_MODEL_API_KEY": "local-no-key-required"}
    external = child_environment("deepseek", environ=env)
    assert external["DEEPSEEK_API_KEY"] == "secret"
    assert "DATACONTROL_AUTH_SECRET" not in external
    assert "NODE_OPTIONS" not in external


def test_bounded_output_rejects_excess():
    async def scenario():
        reader = asyncio.StreamReader()
        reader.feed_data(b"12345")
        reader.feed_eof()
        with pytest.raises(OutputLimitExceeded):
            await bounded_read(reader, 4)
    asyncio.run(scenario())


def test_one_shot_and_stream_share_local_capacity(monkeypatch):
    class Runner:
        def __init__(self, *args, **kwargs):
            pass
        async def run(self, *args, **kwargs):
            await asyncio.Event().wait()

    monkeypatch.setattr(gateway, "HeadlessHarnessRunner", Runner)
    async def scenario():
        request = gateway.QueryRequest(question="synthetic", modelMode="local-deepseek", runId=uuid4())
        task = asyncio.create_task(gateway.query(request))
        try:
            await asyncio.sleep(0)
            with pytest.raises(HTTPException) as exc:
                await gateway.query_stream(gateway.QueryRequest(question="other", modelMode="local-deepseek", runId=uuid4()))
            assert exc.value.status_code == 429
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert not gateway.ACTIVE_TURNS
    asyncio.run(scenario())
