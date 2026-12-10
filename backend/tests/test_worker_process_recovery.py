"""Independent-process SQLite task recovery, with synthetic fixtures only."""
import json
import subprocess
import sys
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.app.agent import business_tasks as tasks
from backend.tests.test_business_tasks import db, result  # noqa: F401

# The child does not run a model or connect to any service. It claims a task
# using its own SQLAlchemy engine, then exits without worker cleanup.
CHILD = """
import json
import os
import sys
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from backend.app.agent import business_tasks as tasks

with Session(create_engine(sys.argv[1])) as db:
    claim = tasks.claim(db)
    output = {k: claim[k] for k in ("taskId", "fence", "attempt")} if claim else None
    print(json.dumps(output), flush=True)
os._exit(17 if claim else 0)
"""


def spawn(session):
    return subprocess.Popen([sys.executable, "-c", CHILD, str(session.get_bind().url)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def finish(child):
    stdout, stderr = child.communicate(timeout=45)
    assert child.returncode in {0, 17}, stderr
    return json.loads(stdout)


def test_independent_process_claim_and_crash_recovery(db):  # noqa: F811
    first = tasks.create(db, 1, str(uuid4()), "synthetic first task")
    second = tasks.create(db, 2, str(uuid4()), "synthetic second task")
    children = []
    try:
        children.append(spawn(db))
        children.append(spawn(db))
        claims = [finish(child) for child in children]
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.communicate()
    accepted = [c for c in claims if c is not None]
    assert len(accepted) == 1  # global single live worker slot
    claim = accepted[0]
    assert claim["taskId"] in {first.id, second.id}
    row = tasks.owned(db, 1 if claim["taskId"] == first.id else 2, claim["taskId"])
    assert row.status == "running"
    assert tasks.claim(db) is None
    # Advance only the persisted synthetic lease; avoid timing-sensitive sleep.
    row.lease_until = tasks.now() - timedelta(seconds=1)
    db.commit()
    recovered = tasks.claim(db)
    assert recovered["taskId"] == claim["taskId"]
    assert recovered["attempt"] == 2
    with pytest.raises(HTTPException) as exc:
        tasks.publish_draft(db, claim["taskId"], claim["fence"], result())
    assert exc.value.status_code == 409
    tasks.publish_draft(db, recovered["taskId"], recovered["fence"], result())
    row = tasks.owned(db, row.user_id, row.id)
    assert row.status == "waiting_review"
    assert len(tasks.serialize(db, row, detail=True)["artifacts"]) == 1
