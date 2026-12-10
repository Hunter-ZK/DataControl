import asyncio
from uuid import uuid4

from sqlalchemy.orm import sessionmaker

from backend.app.agent import business_task_worker as worker, business_tasks as tasks
from backend.tests.test_business_tasks import db  # noqa: F401
from backend.tests.test_business_task_worker import FakeGateway


class SlowGateway(FakeGateway):
    def __init__(self):
        super().__init__()
        self.closed = False

    async def stream(self, prompt, **kwargs):
        try:
            await asyncio.Event().wait()
            yield b""  # pragma: no cover
        finally:
            self.closed = True


def test_timeout_closes_stream_and_preserves_retry_budget(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(worker, "SessionLocal", sessionmaker(db.get_bind(), expire_on_commit=False))
    monkeypatch.setattr(worker, "MAX_ATTEMPT_SECONDS", 0.05)
    task = tasks.create(db, 1, str(uuid4()), "synthetic timeout")
    gateway = SlowGateway()
    assert asyncio.run(worker.run_once(gateway)) == "attempt_failed_or_superseded"
    assert gateway.closed and gateway.cancelled
    row = tasks.owned(db, 1, task.id)
    assert row.status == "queued"
    assert row.attempt == 1 and row.lease_until is None
    assert row.error == "Agent attempt timed out"
    assert tasks.latest_artifact(db, row) is None
