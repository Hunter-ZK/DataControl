import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_initializer_preserves_existing_application_data(tmp_path):
    import sqlite3
    database = tmp_path / "application.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE sentinel (value TEXT)")
        connection.execute("INSERT INTO sentinel VALUES ('keep')")
    env = {**os.environ, "DATACONTROL_ENV": "test",
           "DATACONTROL_DATABASE_URL": "sqlite:///" + database.as_posix(),
           "DATACONTROL_SEARCH_DB": str(tmp_path / "search.db")}
    result = subprocess.run([sys.executable, "scripts/initialize_demo.py"], cwd=ROOT,
                            env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "skipping ALL" in result.stdout
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT value FROM sentinel").fetchone() == ("keep",)
    result = subprocess.run([sys.executable, "samples/generate_demo_data.py"], cwd=ROOT,
                            env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "Refusing to overwrite" in result.stderr
    env["DATACONTROL_ENV"] = "production"
    result = subprocess.run([sys.executable, "scripts/initialize_demo.py"], cwd=ROOT,
                            env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert "forbidden outside" in result.stderr


def test_epoch_singleton_does_not_make_fresh_database_populated(tmp_path):
    import sqlite3
    database = tmp_path / "fresh.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE sys_knowledge_epoch (id INTEGER PRIMARY KEY, revision INTEGER)")
        connection.execute("INSERT INTO sys_knowledge_epoch VALUES (1, 1)")
    env = {**os.environ, "DATACONTROL_ENV": "test",
           "DATACONTROL_DATABASE_URL": "sqlite:///" + database.as_posix()}
    command = [sys.executable, "-c",
               "from scripts.initialize_demo import database_is_empty; assert database_is_empty()"]
    subprocess.run(command, cwd=ROOT, env=env, check=True)
