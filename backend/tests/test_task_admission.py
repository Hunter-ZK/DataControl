from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.orm import sessionmaker

from backend.app.agent import business_tasks as tasks
from backend.tests.test_business_tasks import db  # noqa: F401


def test_quota_keeps_idempotent_replay_and_frees_terminal_task(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tasks, "MAX_ACTIVE_TASKS_PER_USER", 1)
    key = str(uuid4())
    first = tasks.create(db, 1, key, "synthetic question")
    assert tasks.create(db, 1, key, "synthetic question").id == first.id
    try:
        tasks.create(db, 1, str(uuid4()), "other question")
    except HTTPException as exc:
        assert exc.status_code == 429
    else:
        raise AssertionError("quota did not reject")
    assert tasks.create(db, 2, str(uuid4()), "other owner").id != first.id
    tasks.decide(db, 1, first.id, first.version, "cancel", "stop")
    assert tasks.create(db, 1, str(uuid4()), "next question").id != first.id


def test_concurrent_submissions_share_sqlite_quota(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tasks, "MAX_ACTIVE_TASKS_GLOBAL", 2)
    factory = sessionmaker(db.get_bind(), expire_on_commit=False)
    def submit(index):
        with factory() as session:
            try:
                tasks.create(session, 1 + index % 2, str(uuid4()), "synthetic question")
                return 200
            except HTTPException as exc:
                return exc.status_code
    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = list(pool.map(submit, range(4)))
    assert sorted(codes) == [200, 200, 429, 429]
