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
