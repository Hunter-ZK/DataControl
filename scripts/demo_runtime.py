"""Bootstrap the locked review runtime. Invoked only by the two platform launchers."""
from __future__ import annotations

from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "demo-requirements.lock"


def prepare(runtime: Path, uv: Path) -> Path:
    # Separate locks for distinct interpreters and dependency sets. Never sync an
    # active project environment or replace packages in a running review server.
    base = Path(sys._base_executable).resolve()
    abi = sysconfig.get_config_var("SOABI")
    identity = f"{base}-{sys.version_info[:3]}-{abi}".encode()
    key = hashlib.sha256(identity + LOCK.read_bytes()).hexdigest()[:16]
    env = runtime / f"v-{key}"
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    ready = env / ".ready"
    # OS-backed writer lock automatically released on a crash or interrupted install.
    with closing(sqlite3.connect(runtime / "install.lock", timeout=240)) as mutex:
        mutex.execute("BEGIN EXCLUSIVE")
        if ready.is_file() and python.is_file():
            return python
        print("正在安装并校验验收版依赖，完成后将自动启动。", flush=True)
        if not python.is_file():
            subprocess.run([uv, "venv", "--no-config", "--no-project", "--quiet",
                            "--python", base, env], check=True)
        subprocess.run([uv, "pip", "sync", "--no-config", "--system-certs", "--strict",
                        "--python", python, "--require-hashes", "--no-build", LOCK], check=True)
        subprocess.run([python, "-I", "-c",
                        "import alembic, argon2, casbin, fastapi, httpx, openpyxl, "
                        "sqlalchemy, sqlglot, uvicorn"], check=True)
        ready.touch()
    return python


def main() -> int:
    os.chdir(ROOT)
    os.umask(0o077)
    runtime = Path(os.environ["DC_DEMO_HOME"]).resolve() / "runtime"
    uv = Path(os.environ["DC_DEMO_UV"]).resolve()
    if uv.parent != runtime or not LOCK.is_file():
        raise RuntimeError("请完整解压后双击对应系统的启动文件。")
    for key in list(os.environ):
        if key.upper().startswith(("UV_", "PYTHON")) or key == "VIRTUAL_ENV":
            os.environ.pop(key)
    os.environ["UV_CACHE_DIR"] = str(runtime / "cache")
    os.environ["UV_PYTHON_INSTALL_DIR"] = str(runtime / "python")
    python = prepare(runtime, uv)
    args = [str(python), "-I", "-X", "utf8", "-u",
            str(ROOT / "scripts/native_demo.py"), *sys.argv[1:]]
    if os.name != "nt":
        os.execv(python, args)
    # Windows execv returns control to the console too early. Keep the parent alive.
    return subprocess.run(args).returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except (OSError, RuntimeError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"DataControl 环境准备失败 · {exc}") from None
