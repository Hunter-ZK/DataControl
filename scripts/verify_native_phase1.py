"""Reproduce all native phases on synthetic fixtures. No running Portal or model required."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def seed_browser():
    """Called only by a child with the runner's temporary SQLite URL."""
    url = os.environ["DATACONTROL_DATABASE_URL"]
    root = Path(os.environ["DATACONTROL_STATE_DIR"]).resolve()
    if (os.getenv("DATACONTROL_ENV") != "test" or not root.name.startswith("dc-phase1-")
            or root.parent != Path(tempfile.gettempdir()).resolve()
            or url != "sqlite:///" + (root / "synthetic.db").as_posix()):
        raise SystemExit("Browser review requires the runner's private SQLite fixture")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from backend.app.core.security import hash_password
    from backend.tests.test_scoped_field_lookup import seed_synthetic_directory
    engine = create_engine(url)
    with Session(engine) as session:
        reader = seed_synthetic_directory(session)
        reader.password_hash = hash_password(os.environ["NATIVE_REVIEW_PASSWORD"])
        from backend.tests.test_scoped_guidance import seed_scenario
        seed_scenario(session, reader.password_hash)
    engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install-js", action="store_true", help="Install required npm projects on a build host")
    parser.add_argument("--browser", action="store_true", help="Run local Chromium fixtures on ports 5173/5174")
    parser.add_argument("--postgres", action="store_true", help="Also run scripts/check_postgres.py")
    parser.add_argument("--review", action="store_true", help="Only open interactive synthetic Portal review")
    parser.add_argument("--portal", action="store_true", help="Only run the real browser-to-Portal check")
    args = parser.parse_args()
    quick = args.review or args.portal
    if (args.review and args.portal) or (quick and (args.browser or args.postgres)):
        parser.error("Choose one of --review, --portal or the broader --browser/--postgres checks")
    if os.environ.get("DATACONTROL_ENV", "development").strip().lower() not in {"test", "development"}:
        raise SystemExit("Use a development or CI checkout, never a deployed service environment")
    if sys.version_info[:2] not in {(3, 13), (3, 14)}:
        raise SystemExit("Activate Python 3.13 or 3.14 first")
    if args.postgres and not os.getenv("DATACONTROL_TEST_POSTGRES_URL"):
        raise SystemExit("Set DATACONTROL_TEST_POSTGRES_URL to a disposable dc_test_* database")
    node, npm = shutil.which("node"), shutil.which("npm")
    if not node or not npm:
        raise SystemExit("Install Node 24.9+ and npm first")
    if tuple(map(int, subprocess.check_output([node, "-p", "process.versions.node"],
                                               text=True).strip().split(".")[:2])) < (24, 9):
        raise SystemExit("Expected Node 24.9+")
    if args.browser or quick:
        for port in (5173, 5174, 8000):
            with socket.socket() as probe:
                probe.settimeout(1)
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    raise SystemExit(f"Stop the local service on {port} before the private browser checks")
    python = sys.executable
    with tempfile.TemporaryDirectory(prefix="dc-phase1-") as temp:
        env = {k: v for k, v in os.environ.items() if not k.startswith(
            ("DATACONTROL_", "AGENT3_", "DSH_", "DEEPSEEK_", "ANTHROPIC_", "OPENAI_",
             "LIVE_AUTH_", "NATIVE_REVIEW_", "PGPASSWORD", "PGSERVICE", "PGOPTIONS", "PGHOST", "PGDATABASE"))}
        env.update(DATACONTROL_ENV="test", DATACONTROL_STATE_DIR=str(Path(temp).resolve()),
                   DSH_HOME=str(Path(temp, "profiles-home")),
                   DATACONTROL_DATABASE_URL="sqlite:///" + Path(temp, "synthetic.db").resolve().as_posix(),
                   DATACONTROL_SEARCH_DB=str(Path(temp, "search.db")), DSH_TELEMETRY_MODE="DISABLED",
                   CI="true", PYTHONUTF8="1")
        env["PATH"] = os.pathsep.join((str(Path(python).parent), env["PATH"]))

        def run(*command, cwd="."):
            print(f"[{cwd}]", *command, flush=True)
            subprocess.run(command, cwd=ROOT / cwd, env=env, check=True)

        if args.install_js:
            projects = ("web", "admin-web") if quick else ("agent/dsh", "agent/guard-plugin", "web", "admin-web")
            for project in projects:
                run(npm, "install", "--no-package-lock", "--no-fund", "--no-audit", cwd=project)
            if args.browser or quick:
                run(node, "node_modules/@playwright/test/cli.js", "install", "chromium", cwd="web")
        run(python, "-m", "alembic", "upgrade", "head")
        if args.browser or quick:
            env.update(NATIVE_REVIEW_PASSWORD=secrets.token_urlsafe(30), DATACONTROL_SCOPED_PILOT="1",
                       DATACONTROL_SCOPED_GUIDANCE="1", DATACONTROL_SCOPED_WORK="1")
            run(python, "-c", "from scripts.verify_native_phase1 import seed_browser; seed_browser()")
            env.update(DATACONTROL_ENV="development", NATIVE_REVIEW_PAUSE="1" if args.review else "0")
            if args.review:
                print("Temporary reader / author / reviewer / publisher password:", env["NATIVE_REVIEW_PASSWORD"],
                      flush=True)
            worker = subprocess.Popen([python, "scripts/scoped_worker.py", "--poll", "0.5"], cwd=ROOT, env=env)
            try:
                run(node, "node_modules/@playwright/test/cli.js", "test", "--config", "playwright.native.config.ts",
                    *(["--headed", "directory.spec.ts"] if args.review else []), cwd="web")
            finally:
                worker.terminate()
                try:
                    worker.wait(6)
                except subprocess.TimeoutExpired:
                    worker.kill()
                    worker.wait()
            if quick:
                print("PORTAL BROWSER CHECK PASSED. Run --browser for the complete browser checks.")
                return
            for key in ("DATACONTROL_SCOPED_WORK", "DATACONTROL_SCOPED_GUIDANCE", "NATIVE_REVIEW_PASSWORD", "NATIVE_REVIEW_PAUSE", "DATACONTROL_SCOPED_PILOT"):
                env.pop(key)
            env["DATACONTROL_ENV"] = "test"
        run(python, "-m", "pytest", "-q", *[
            f"backend/tests/test_{name}.py" for name in (
                "migration_upgrade", "scoped_upgrade", "scoped_permissions", "scoped_field_lookup",
                "organization_api", "scoped_knowledge", "portal_runtime", "account_management",
                "scoped_reports", "scoped_guidance", "scoped_work", "native_operations", "native_observability",
                "login_throttle", "native_dictionary", "native_signoff", "portal_capacity"
            )])
        run(python, "-m", "pytest", "-q", "agent/tests/test_skill_catalog.py")
        run(npm, "run", "build", cwd="agent/guard-plugin")
        run(npm, "test", cwd="agent/guard-plugin")
        if os.name == "nt":
            run("powershell.exe", "-NoProfile", "-File", "agent/scripts/setup_dataagent.ps1",
                "-DshHome", env["DSH_HOME"])
        else:
            run("bash", "agent/scripts/setup_dataagent.sh")
        run(python, "agent/scripts/smoke_skill_invocation.py")
        run(python, "agent/scripts/smoke_scoped_harness.py")
        run(npm, "run", "test", cwd="web")
        for project in ("web", "admin-web"):
            run(npm, "run", "build", cwd=project)
            if args.browser:
                run(npm, "run", "test:e2e", "--", "--reporter=list", "--workers=2", cwd=project)
        if args.postgres:
            env["DATACONTROL_TEST_POSTGRES_URL"] = os.environ["DATACONTROL_TEST_POSTGRES_URL"]
            if "PGPASSWORD" in os.environ:
                env["PGPASSWORD"] = os.environ["PGPASSWORD"]
            run(python, "scripts/check_postgres.py")
        print("NATIVE SYNTHETIC CHECKS PASSED",
              "| Chromium:", "passed" if args.browser else "not run",
              "| PostgreSQL:", "passed" if args.postgres else "not run",
              "| Live model, site acceptance and production: NOT APPROVED")


if __name__ == "__main__":
    main()
