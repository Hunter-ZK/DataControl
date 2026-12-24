"""Exercise the unzipped kit on an isolated Linux CI host using a provisioned Python."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def verify(package, temp):
    with ZipFile(package) as archive:
        assert archive.testzip() is None
        for info in archive.infolist():
            assert info.filename.startswith("DataControl-Native/") and ".." not in Path(info.filename).parts
            assert not info.filename.endswith((".db", ".sqlite", ".pyc", ".env", ".map"))
            if info.filename.endswith(".command"):
                assert info.external_attr >> 16 & 0o111
            if info.filename.endswith(".cmd"):
                assert b"\n" not in archive.read(info).replace(b"\r\n", b"")
        archive.extractall(temp)
    root = temp / "DataControl-Native"
    app = root / "application"
    for line in (app / "SHA256SUMS").read_text("utf-8").splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest
    home = temp / "dc-kit-本机 数据"
    marker = home / "running.json"
    current = home / "active.json"
    guard = temp / "old.db"
    guard.write_bytes(b"existing profile, must not be opened")
    env = dict(os.environ, CI="1", DC_DEMO_HOME=str(home), DATACONTROL_ENV="production",
               DATACONTROL_ALLOW_EXTERNAL_TEST="1", DATACONTROL_DATABASE_URL="sqlite:///" + guard.as_posix())
    cmd = [sys.executable, "-I", "-X", "utf8", "-u", "scripts/native_demo.py"]

    def profile():
        return home / json.loads(current.read_text("utf-8"))["name"] / "synthetic.db"

    @contextmanager
    def running(*args):
        child = subprocess.Popen([*cmd, *args], cwd=app, env=env, stdin=subprocess.PIPE)
        try:
            if args:
                child.stdin.write(b"Y\n")
                child.stdin.flush()
            child.stdin.close()
            for _ in range(900):
                if marker.is_file():
                    break
                if child.poll() is not None:
                    raise RuntimeError("Server exited before readiness")
                time.sleep(.1)
            else:
                raise TimeoutError("Server readiness")
            yield profile()
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=12)
            assert not marker.exists()

    def statuses(dbfile):
        with sqlite3.connect(dbfile.as_uri() + "?mode=ro", uri=True) as db:
            return dict(db.execute("SELECT status, COUNT(*) FROM biz_report_version GROUP BY status"))

    with running() as original:
        assert statuses(original)["PENDING_REVIEW"] == 1
        subprocess.run(cmd, cwd=app, env=env, check=True, timeout=20)
        assert subprocess.run([*cmd, "--refresh"], cwd=app, env=env,
                              input=b"Y\n", timeout=15).returncode != 0
        subprocess.run(["node", ROOT / "scripts/check_demo_ui.cjs"], env=env, check=True, timeout=210)
        published = statuses(original)
        assert published.get("PENDING_REVIEW", 0) == 0
    with running() as same:
        assert same == original and statuses(same) == published
    subprocess.run([*cmd, "--refresh"], cwd=app, env=env, input=b"N\n", check=True, timeout=15)
    assert profile() == original
    with running("--refresh") as fresh:
        assert fresh != original and statuses(fresh)["PENDING_REVIEW"] == 1
    assert statuses(original) == published and guard.read_bytes() == b"existing profile, must not be opened"
    print("PACKAGE LIFECYCLE PASSED")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    with tempfile.TemporaryDirectory(prefix="native 中文 % ") as directory:
        verify(parser.parse_args().package, Path(directory))
