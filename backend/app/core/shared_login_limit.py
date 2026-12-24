"""Bounded, transaction-backed login admission."""
from __future__ import annotations
import hashlib
import time

from sqlalchemy import delete
from sqlalchemy.dialects import postgresql, sqlite

from backend.app.db.application_models import LoginThrottleBucket

WINDOW = 60
SOURCE_LIMIT = 20
SHARED_EXIT_LIMIT = 80
ACCOUNT_LIMIT = 10


def _key(kind, value):
    return hashlib.sha256((kind + ":" + value).encode("utf-8")).hexdigest()


def _consume(db, key, window, limit):
    dialect = db.get_bind().dialect.name
    if dialect not in {"sqlite", "postgresql"}:
        raise RuntimeError("Unsupported admission database")
    insert = postgresql.insert if dialect == "postgresql" else sqlite.insert
    stmt = insert(LoginThrottleBucket).values(key=key, window=window, attempts=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=["key", "window"],
        set_={"attempts": LoginThrottleBucket.attempts + 1},
        where=LoginThrottleBucket.attempts < limit)
    if dialect == "postgresql":
        return db.scalar(stmt.returning(LoginThrottleBucket.attempts)) is not None
    return db.execute(stmt).rowcount == 1


def admit(db, source, username, *, shared_exit=False):
    window = int(time.time()) // WINDOW
    # Source first; each source can only create a bounded number of account keys.
    db.execute(delete(LoginThrottleBucket).where(LoginThrottleBucket.window < window - 1))
    if not _consume(db, _key("source", source), window, SHARED_EXIT_LIMIT if shared_exit else SOURCE_LIMIT):
        db.commit()
        return False
    allowed = _consume(db, _key("account", username.strip().casefold()), window, ACCOUNT_LIMIT)
    db.commit()
    return allowed
