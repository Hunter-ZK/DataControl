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
