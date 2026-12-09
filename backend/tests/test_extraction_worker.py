"""Synthetic Gateway integration: real Portal persistence and worker, no LLM."""
import asyncio
import hashlib
import json
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy.orm import sessionmaker

from backend.app.agent import business_task_worker as worker, business_tasks as tasks
from backend.tests.test_task_plan import stage_result
from backend.tests.test_business_tasks import db  # noqa: F401


def final_result():
    result = stage_result()
    sql = "SELECT 1"
    result.update(sql=sql, validationState="passed", sqlSourceCallId="v", validationCallId="v",
                  validation={"valid": True, "execution_allowed": False, "operation": "query"})
    result["events"].extend([{"type": "tool_call", "tool": "validate_sql", "callId": "v"},
                             {"type": "tool_result", "tool": "validate_sql", "callId": "v", "status": "completed"}])
    result["evidence"]["sqlTrust"] = {"status": "static_checked",
                                      "sqlSha256": hashlib.sha256(sql.encode()).hexdigest(),
                                      "contextId": "context-1", "contextState": "assembled",
                                      "finalTextMismatch": False, "laterDraftNotSelected": False,
                                      "executionPerformed": False}
    return result


class StageGateway:
    def __init__(self, fail_design=False):
        self.stages = []
        self.fail_design = fail_design

    async def status(self, mode, tier):
        return SimpleNamespace(ready=True, modelMode=mode)

    async def stream(self, prompt, **kwargs):
        stage = prompt.split("当前阶段：", 1)[1].split("。", 1)[0]
        self.stages.append(stage)
        if stage == "design" and self.fail_design:
            yield json.dumps({"type": "error"}).encode()
            return
        result = final_result() if stage == "delivery" else stage_result()
        yield json.dumps({"type": "result", "result": result}).encode()

    async def cancel(self, run_id):
        return True


def test_extraction_retries_only_missing_stages_and_delivers_package(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(worker, "SessionLocal", sessionmaker(db.get_bind(), expire_on_commit=False))
    task = tasks.create(db, 1, str(uuid4()), "synthetic extraction", "extraction")
    first = StageGateway(fail_design=True)
    assert asyncio.run(worker.run_once(first)) == "attempt_failed_or_superseded"
    assert first.stages == ["scope", "design"]
    row = tasks.owned(db, 1, task.id)
    assert row.status == "queued"
    assert set(tasks.checkpoints(db, row)) == {"scope"}
    retry = StageGateway()
    assert asyncio.run(worker.run_once(retry)) == "draft_saved"
    assert retry.stages == ["design", "delivery"]
    row = tasks.owned(db, 1, task.id)
    assert row.status == "waiting_review"
    artifact = tasks.latest_artifact(db, row)
    package = json.loads(artifact.content_json)["deliverable"]
    assert package["validation"]["complete"] is True
    assert [s["stage"] for s in package["sections"]] == ["scope", "design"]
    assert tasks.decide(db, 1, row.id, row.version, "approve", "synthetic review", artifact.id).status == "completed"


def test_prompt_budget_does_not_silently_truncate():
    from backend.app.agent.task_plan import build_stage_prompt
    import pytest
    with pytest.raises(ValueError, match="prompt budget"):
        build_stage_prompt("x" * 16000, [], "scope", [])


def test_continuous_worker_polls_multiple_tasks(monkeypatch):
    import pytest
    outcomes = []
    async def fake_run_once(runtime):
        outcomes.append(runtime)
        return "no_task"
    async def stop_after_two_polls(seconds):
        assert seconds == 5
        if len(outcomes) == 2:
            raise asyncio.CancelledError()
    monkeypatch.setattr(worker, "run_once", fake_run_once)
    monkeypatch.setattr(worker.asyncio, "sleep", stop_after_two_polls)
    runtime = object()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(worker.serve(5, runtime))
    assert outcomes == [runtime, runtime]
