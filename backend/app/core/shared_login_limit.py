"""Bounded, transaction-backed SQLite login admission."""
from __future__ import annotations
import hashlib
import time

from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert

from backend.app.db.application_models import LoginThrottleBucket

WINDOW = 60
SOURCE_LIMIT = 20
ACCOUNT_LIMIT = 10


def _key(kind, value):
    return hashlib.sha256((kind + ":" + value).encode("utf-8")).hexdigest()


def _consume(db, key, window, limit):
    stmt = insert(LoginThrottleBucket).values(key=key, window=window, attempts=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=["key", "window"],
        set_={"attempts": LoginThrottleBucket.attempts + 1},
        where=LoginThrottleBucket.attempts < limit)
    return db.execute(stmt).rowcount == 1


def admit(db, source, username):
    window = int(time.time()) // WINDOW
    # Source first; each source can only create a bounded number of account keys.
    db.execute(delete(LoginThrottleBucket).where(LoginThrottleBucket.window < window - 1))
    if not _consume(db, _key("source", source), window, SOURCE_LIMIT):
        db.commit()
        return False
    allowed = _consume(db, _key("account", username.strip().casefold()), window, ACCOUNT_LIMIT)
    db.commit()
    return allowed
