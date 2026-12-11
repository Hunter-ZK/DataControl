import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy.orm import sessionmaker

from backend.app.agent import business_task_worker as worker, business_tasks as tasks
from backend.tests.test_business_tasks import db as task_db  # noqa: F401


class FakeGateway:
    def __init__(self):
        self.prompt = None
        self.cancelled = False

    async def status(self, mode, tier):
        assert (mode, tier) == ("local-deepseek", "multi")
        return SimpleNamespace(ready=True, modelMode=mode)

    async def stream(self, prompt, **kwargs):
        self.prompt = prompt
        assert kwargs["model_mode"] == "local-deepseek"
        yield json.dumps({"type": "result", "result": {
            "answer": "draft", "sqlExecuted": False, "hiddenReasoningExposed": False,
            "events": [{"type": "tool_call", "tool": "search_assets", "callId": "c"},
                       {"type": "tool_result", "tool": "search_assets", "callId": "c", "status": "completed"}],
        }}).encode()

    async def cancel(self, run_id):
        self.cancelled = True
        return True


def test_worker_uses_existing_gateway_and_persists_draft(task_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(worker, "SessionLocal", sessionmaker(task_db.get_bind(), expire_on_commit=False))
    row = tasks.create(task_db, 1, str(uuid4()), "synthetic request")
    gateway = FakeGateway()
    assert asyncio.run(worker.run_once(gateway)) == "draft_saved"
    assert "synthetic request" in gateway.prompt
    row = tasks.owned(task_db, 1, row.id)
    assert row.status == "waiting_review"
    assert tasks.latest_artifact(task_db, row) is not None


def test_capacity_busy_does_not_spend_task_attempt(task_db, monkeypatch):  # noqa: F811
    from backend.app.agent.runtime import AgentCapacityUnavailable
    monkeypatch.setattr(worker, "SessionLocal", sessionmaker(task_db.get_bind(), expire_on_commit=False))
    row = tasks.create(task_db, 1, str(uuid4()), "synthetic capacity request")
    class BusyGateway(FakeGateway):
        async def stream(self, prompt, **kwargs):
            raise AgentCapacityUnavailable("busy")
            yield  # pragma: no cover
    for _ in range(4):
        assert asyncio.run(worker.run_once(BusyGateway())) == "waiting_for_capacity"
        current = tasks.owned(task_db, 1, row.id)
        assert current.status == "queued" and current.attempt == 0
        assert current.lease_until is None


def test_official_development_worker_uses_deepseek(task_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(worker.access_policy, "ENV", "development")
    monkeypatch.setenv("DATACONTROL_OFFICIAL_DEEPSEEK_DEV", "1")
    monkeypatch.setattr(worker, "SessionLocal", sessionmaker(task_db.get_bind(), expire_on_commit=False))
    from backend.app.db.application_models import KnowledgeEpoch
    task_db.add(KnowledgeEpoch(id=1, revision=1))
    task_db.commit()
    row = tasks.create(task_db, 1, str(uuid4()), "synthetic official API request")

    class OfficialGateway(FakeGateway):
        async def status(self, mode, tier):
            assert (mode, tier) == ("deepseek", "multi")
            return SimpleNamespace(ready=True, modelMode=mode)

        async def stream(self, prompt, **kwargs):
            assert kwargs["model_mode"] == "deepseek"
            yield json.dumps({"type": "result", "result": {
                "answer": "draft", "sqlExecuted": False, "hiddenReasoningExposed": False,
                "knowledgeRevision": 1,
                "events": [{"type": "tool_call", "tool": "search_assets", "callId": "c"},
                           {"type": "tool_result", "tool": "search_assets", "callId": "c", "status": "completed"}],
            }}).encode()

    assert asyncio.run(worker.run_once(OfficialGateway())) == "draft_saved"
    assert tasks.owned(task_db, 1, row.id).status == "waiting_review"
