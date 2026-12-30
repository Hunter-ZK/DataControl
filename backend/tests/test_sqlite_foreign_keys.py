"""Every physical connection must enforce references, including a replacement pool."""
import pytest
from sqlalchemy.exc import IntegrityError

from backend.app.db.session import engine


@pytest.mark.skipif(engine.dialect.name != "sqlite", reason="SQLite connection policy")
def test_sqlite_new_connections_enforce_foreign_keys():
    with engine.connect() as first, engine.connect() as second:
        for connection in (first, second):
            assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1
        first.exec_driver_sql("CREATE TEMP TABLE fk_parent (id INTEGER PRIMARY KEY)")
        first.exec_driver_sql("CREATE TEMP TABLE fk_child (fk INTEGER REFERENCES fk_parent(id))")
        with pytest.raises(IntegrityError):
            first.exec_driver_sql("INSERT INTO fk_child VALUES (11)")
    engine.dispose()
    with engine.connect() as replacement:
        assert replacement.exec_driver_sql("PRAGMA foreign_keys").scalar_one() == 1


def test_wal_allows_writes_during_an_open_snapshot(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing
    from backend.app.db.session import _configure_sqlite
    monkeypatch.setenv("DATACONTROL_SQLITE_WAL", "1")
    app = tmp_path / "application.db"
    with closing(sqlite3.connect(app)) as reader, closing(sqlite3.connect(app)) as writer:
        for conn in (reader, writer):
            _configure_sqlite(conn, None)
            assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
            assert conn.execute("PRAGMA busy_timeout").fetchone() == (5000,)
        reader.execute("CREATE TABLE sample (v INTEGER)")
        reader.execute("BEGIN")
        assert not reader.execute("SELECT * FROM sample").fetchall()
        writer.execute("INSERT INTO sample VALUES (1)")
        writer.commit()
        assert not reader.execute("SELECT * FROM sample").fetchall()
        reader.rollback()
        assert reader.execute("SELECT * FROM sample").fetchall() == [(1,)]
        with closing(sqlite3.connect(tmp_path / "snapshot.db")) as snapshot:
            reader.backup(snapshot)
            assert snapshot.execute("SELECT * FROM sample").fetchall() == [(1,)]


def test_memory_and_opted_out_databases_keep_their_journal(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing
    from backend.app.db.session import _configure_sqlite
    with closing(sqlite3.connect(":memory:")) as db:
        _configure_sqlite(db, None)
        assert db.execute("PRAGMA journal_mode").fetchone() == ("memory",)
    monkeypatch.setenv("DATACONTROL_SQLITE_WAL", "0")
    with closing(sqlite3.connect(tmp_path / "compat.db")) as db:
        mode = db.execute("PRAGMA journal_mode").fetchone()
        _configure_sqlite(db, None)
        assert db.execute("PRAGMA journal_mode").fetchone() == mode
        assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_concurrent_first_connections_enable_wal(tmp_path, monkeypatch):
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    from threading import Barrier
    from backend.app.db.session import _configure_sqlite

    monkeypatch.setenv("DATACONTROL_SQLITE_WAL", "1")
    path = tmp_path / "workers.db"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE sample (v INTEGER)")
    ready = Barrier(2, timeout=10)

    def connect(_):
        with closing(sqlite3.connect(path)) as db:
            ready.wait()
            _configure_sqlite(db, None)
            return db.execute("PRAGMA journal_mode").fetchone()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(connect, range(2))) == [("wal",), ("wal",)]


@pytest.mark.parametrize("error_name", ["SQLITE_BUSY", "SQLITE_LOCKED"])
def test_wal_rechecks_mode_after_a_competing_switch(error_name):
    import sqlite3
    from unittest.mock import Mock, call
    from backend.app.db.session import _ensure_sqlite_wal

    lock = sqlite3.OperationalError("competing switch")
    lock.sqlite_errorcode = getattr(sqlite3, error_name)
    cursor = Mock()
    cursor.execute.side_effect = [cursor, lock, cursor]
    cursor.fetchone.side_effect = [("delete",), ("wal",)]
    _ensure_sqlite_wal(cursor)
    assert cursor.execute.call_args_list == [
        call("PRAGMA journal_mode"), call("PRAGMA journal_mode = WAL"), call("PRAGMA journal_mode"),
    ]


@pytest.mark.parametrize(("error_name", "attempts"), [("SQLITE_BUSY", 5), ("SQLITE_READONLY", 1)])
def test_wal_stops_on_persistent_lock_or_non_lock_error(error_name, attempts):
    import sqlite3
    from unittest.mock import Mock
    from backend.app.db.session import _ensure_sqlite_wal

    error = sqlite3.OperationalError("cannot read journal mode")
    error.sqlite_errorcode = getattr(sqlite3, error_name)
    cursor = Mock()
    cursor.execute.side_effect = error
    with pytest.raises(sqlite3.OperationalError) as caught:
        _ensure_sqlite_wal(cursor)
    assert caught.value is error
    assert cursor.execute.call_count == attempts
