"""User-local native review launcher. Not an entry point for shared deployments."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import ExitStack
import errno
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
HOST = "127.0.0.1"
PORTS = (5173, 5174)
ORIGIN = f"http://{HOST}:{PORTS[0]}"
EDITION = "2026.12.30-directory"
UPGRADES = {"2026.12.30-catalog": "20261230_0036", "2026.12.30-business": "20261230_0036",
            "2026.12.24-1": "20261224_0027", "2026.12.24-2": "20261224_0028",
            "2026.12.25-3": "20261225_0029", "2026.12.25-4": "20261225_0030",
            "2026.12.27-agent1": "20261227_0031", "2026.12.27-agent2": "20261227_0032",
            "2026.12.29-review1": "20261229_0033"}
ROLES = {5173: ("reader", "basic", "analyst", "external"),
         5174: ("author", "reviewer", "publisher", "manager", "successor", "supervisor", "policy_checker", "maintainer")}


def isolate():
    # Do this before imports that initialize settings, DB engines or service credentials.
    for key in list(os.environ):
        if key.upper().startswith(("DATACONTROL_", "AGENT3_", "DSH_", "DEEPSEEK_", "ANTHROPIC_",
                                   "OPENAI_", "PG", "VITE_", "BROWSER", "PYTHONPATH")):
            os.environ.pop(key)
    os.environ.update(DATACONTROL_ENV="development", DATACONTROL_SCOPED_PILOT="1",
                      DATACONTROL_SCOPED_COMPOSE="1", DATACONTROL_SCOPED_CORRECTIONS="1", DATACONTROL_SCOPED_METRICS="1", DATACONTROL_SCOPED_WORK="1", DATACONTROL_SCOPED_GUIDANCE="1",
                      DATACONTROL_PORTAL_SERVICE_TOKEN="", DATACONTROL_GATEWAY_SERVICE_TOKEN="",
                      DATACONTROL_AUTH_SECRET=secrets.token_urlsafe(48),
                      DATACONTROL_DESKTOP_FIXTURE="1", DATACONTROL_MODEL_PROVIDER="disabled", DATACONTROL_MODEL_NAME="none")


def build_tools():
    """Source checkouts only. The desktop distribution already ships the two builds."""
    npm, node = shutil.which("npm"), shutil.which("node")
    if npm and node:
        version = subprocess.check_output([node, "-p", "process.versions.node"], text=True)
        if tuple(map(int, version.split(".")[:2])) >= (24, 9):
            return [npm]
    uv = os.environ.get("DC_DEMO_UV")
    if not uv:
        raise RuntimeError("请双击对应系统的 Start 启动器以自动安装构建工具。")
    target = Path(uv).parent / "node-24.19.0"
    base = target / "nodejs_wheel"
    node = base / ("node.exe" if os.name == "nt" else "bin/node")
    cli = (base if os.name == "nt" else base / "lib") / "node_modules/npm/bin/npm-cli.js"
    if not node.is_file() or not cli.is_file():
        subprocess.run([uv, "pip", "install", "--no-config", "--system-certs", "--target", target,
                        "--no-build", "--require-hashes", "-r", ROOT / "scripts/demo_node.lock"], check=True)
    os.environ["PATH"] = str(node.parent) + os.pathsep + os.environ["PATH"]
    return [node, cli]


def frontend():
    tools = None
    for surface in ("web", "admin-web"):
        directory = ROOT / surface
        index = directory / "dist/index.html"
        if (directory / "package.json").exists():
            inputs = [directory / "package.json", directory / "index.html", directory / "vite.config.ts",
                      *(directory / "src").rglob("*"), *(ROOT / "web/src").rglob("*")]
            if not index.exists() or any(p.stat().st_mtime > index.stat().st_mtime for p in inputs if p.is_file()):
                print("正在从源码构建", surface, flush=True)
                tools = tools or build_tools()
                subprocess.run([*tools, "install", "--no-package-lock", "--no-audit", "--no-fund"],
                               cwd=directory, check=True)
                subprocess.run([*tools, "run", "build"], cwd=directory, check=True)
        if not index.is_file() or not (directory / "dist/assets").is_dir():
            raise RuntimeError(f"{surface} 文件不完整，请完整解压安装包后重试。")


def save(path, obj):
    tmp = path.with_suffix("." + secrets.token_hex(8))
    with tmp.open("x", encoding="utf8") as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def prepare(home, refresh=False):
    """Never import or modify a user-supplied DB. Promote by one pointer replacement."""
    pointer = home / "active.json"
    previous = read(pointer) if pointer.exists() else None
    upgrade = bool(previous and not refresh and previous.get("edition") in UPGRADES)
    if previous and not refresh and previous.get("edition") not in {EDITION, *UPGRADES}:
        raise RuntimeError("样本版本不兼容，已保留旧目录。")
    fresh = refresh or previous is None or previous["edition"] != EDITION
    name = ("sample-" + secrets.token_hex(8)) if fresh else previous["name"]
    if not re.fullmatch(r"sample-[0-9a-f]{16}", name):
        raise RuntimeError("当前样本目录无效。请检查 active.json。")
    folder = home / name
    dbfile = folder / "synthetic.db"
    if fresh:
        folder.mkdir(mode=0o700)
    elif (folder.is_symlink() or dbfile.is_symlink() or not dbfile.is_file()
          or not (folder / "sample.json").is_file()):
        raise RuntimeError("样本缺失，已停止。请使用 Refresh 重新创建独立样本。")
    os.environ.update(DATACONTROL_STATE_DIR=str(folder),
                      DATACONTROL_DATABASE_URL="sqlite:///" + dbfile.as_posix(),
                      DATACONTROL_SEARCH_DB=str(folder / "search.db"))
    if upgrade:
        # Stage the upgrade in an independent snapshot. Never migrate the old file in place.
        import sqlite3
        from contextlib import closing
        if not re.fullmatch(r"sample-[0-9a-f]{16}", previous["name"]):
            raise RuntimeError("旧样本名称无效。")
        source = home / previous["name"]
        old = source / "synthetic.db"
        if source.is_symlink() or any(f.is_symlink() or not f.is_file() for f in (old, source / "sample.json")):
            raise RuntimeError("旧样本不完整，已停止升级。")
        sample = read(source / "sample.json")
        with closing(sqlite3.connect(old.as_uri() + "?mode=ro", uri=True)) as src, closing(sqlite3.connect(dbfile)) as dst:
            if src.execute("SELECT version_num FROM alembic_version").fetchall() != [(UPGRADES[previous["edition"]],)]:
                raise RuntimeError("旧版结构不匹配，已停止升级。")
            src.backup(dst)
        from alembic import command
        from alembic.config import Config
        config = Config()
        config.set_main_option("script_location", "migrations")
        command.upgrade(config, "head")
        from backend.app.db.session import SessionLocal
        from backend.app.demo_detail import enrich
        from backend.app.demo_directory import upgrade_accounts
        from backend.app.core.security import hash_password
        from backend.app.demo_detail import upgrade_catalog_layers
        with SessionLocal.begin() as db:
            upgrade_catalog_layers(db, sample["initial"])
        if previous["edition"] == "2026.12.24-1":
            with SessionLocal.begin() as db:
                enrich(db)
                upgrade_accounts(db, hash_password(sample["password"]))
                sample["initial"]["users"] += 2
        elif previous["edition"] not in {"2026.12.25-4", "2026.12.27-agent1", "2026.12.27-agent2", "2026.12.29-review1", "2026.12.30-business", "2026.12.30-catalog"}:
            from backend.app.demo_detail import seed_lineage
            with SessionLocal.begin() as db:
                seed_lineage(db)
        if previous["edition"] not in {"2026.12.25-4", "2026.12.27-agent1", "2026.12.27-agent2", "2026.12.29-review1", "2026.12.30-business", "2026.12.30-catalog"}:
            from backend.app.demo_metrics import extend_library, seed_metrics
            with SessionLocal() as db:
                seed = extend_library if previous["edition"] == "2026.12.25-3" else seed_metrics
                sample["initial"].update(seed(db, upgrade=True))
                db.commit()
        save(folder / "sample.json", sample)
        print("已升级样本副本，原目录保留在", source, flush=True)
    elif fresh:
        print("正在建立独立样本，准备报送口径、权限与任务…", flush=True)
        from alembic import command
        from alembic.config import Config
        # Avoid ConfigParser interpolation of the checkout path (it may contain %).
        config = Config()
        config.set_main_option("script_location", "migrations")
        command.upgrade(config, "head")
        from backend.app.core.security import hash_password
        from backend.app.db.session import SessionLocal
        from backend.app.demo_directory import seed_directory
        from backend.app.demo_scenarios import seed_scenarios
        password = secrets.token_urlsafe(30)
        from backend.app.core import agent_policy
        from backend.app.demo_detail import _tables
        with SessionLocal.begin() as db:
            totals = seed_directory(db, hash_password(password))
            agent_policy.seed_demo(db, list(_tables(db)))
        os.environ["DATACONTROL_AGENT_V2"] = "1"
        with SessionLocal() as db:
            totals.update(seed_scenarios(db))
            db.commit()
            from backend.app.demo_metrics import seed_metrics
            totals.update(seed_metrics(db))
            db.commit()
        from scripts.native_operations import run
        if run(SessionLocal)["status"] != "ok":
            raise RuntimeError("样本完整性检查未通过，未启用新样本。")
        save(folder / "sample.json", {"password": password, "initial": totals})
        # Only switch after both servers and the worker have actually started.
        if previous:
            print("原样本保留在", home / previous["name"], flush=True)
    contracts = os.getenv("DC_DEMO_DISABLE_CONTRACTS") != "1" and os.getenv("DC_DEMO_DISABLE_AGENT") != "1"
    os.environ["DATACONTROL_METADATA_CONTRACTS"] = "1" if contracts else "0"
    if fresh:
        # Only the built-in fixture IDs qualify. Never auto-classify user imports.
        from backend.app.demo_directory import ensure_policy_checker
        from backend.app.demo_detail import _tables
        from backend.app.core import agent_policy
        sample = read(folder / "sample.json")
        with SessionLocal.begin() as db:
            ids = list(_tables(db))
            if not upgrade or previous["edition"] not in {"2026.12.27-agent1", "2026.12.27-agent2", "2026.12.29-review1", "2026.12.30-business", "2026.12.30-catalog"}:
                if ensure_policy_checker(db, hash_password(sample["password"])):
                    sample["initial"]["users"] += 1
                if upgrade:
                    agent_policy.seed_demo(db, ids)
            # No second pass over V1 grants. In particular, never restore revoked rights.
            from backend.app.core import metadata_contracts
            os.environ["DATACONTROL_AGENT_V2"] = "1"
            if not upgrade or previous["edition"] not in {"2026.12.27-agent2", "2026.12.29-review1", "2026.12.30-business", "2026.12.30-catalog"}:
                metadata_contracts.seed_demo(db)
            from backend.app.demo_directory import add_demo_maintainer
            if not upgrade or previous["edition"] not in {"2026.12.29-review1", "2026.12.30-business", "2026.12.30-catalog"}:
                add_demo_maintainer(db, hash_password(sample["password"]))
                sample["initial"]["users"] += 1
            if upgrade and previous["edition"] == "2026.12.30-business":
                from backend.app.demo_detail import upgrade_loan_examples
                sample["initial"]["fields"] += upgrade_loan_examples(db)
        if not upgrade:
            # Fixture roles use real login, review and publication transactions.
            with SessionLocal() as db:
                from backend.app import demo_registry, demo_metric_cases
                from backend.app.core import inventory_history
                demo_registry.seed_demo(db)
                demo_metric_cases.seed_demo(db)
                inventory_history.seed_demo(db)
                db.commit()
        save(folder / "sample.json", sample)
    # Terminal rollback switch. Keep the catalog online without falling through
    # to the old coarse-grained assistant when policy must be suspended.
    if os.getenv("DC_DEMO_DISABLE_AGENT") == "1":
        os.environ.update(DATACONTROL_AGENT_V2="0", DATACONTROL_SCOPED_GUIDANCE="0",
                          DATACONTROL_SCOPED_WORK="0")
    else:
        os.environ["DATACONTROL_AGENT_V2"] = "1"
    return {"edition": EDITION, "name": name}, read(folder / "sample.json")


def challenge(token, nonce):
    return hmac.digest(token.encode(), nonce.encode(), "sha256").hex()


def reopen(home):
    import httpx
    try:
        token = read(home / "running.json")["token"]
        nonce = secrets.token_hex(16)
        result = httpx.get(ORIGIN + "/__demo/ping/" + nonce, timeout=1, trust_env=False)
        if result.status_code == 200 and hmac.compare_digest(result.content, challenge(token, nonce).encode()):
            open_start(token)
            return True
    except (httpx.HTTPError, OSError, ValueError, KeyError):
        pass
    return False


def open_start(token):
    url = ORIGIN + "/__demo#" + token
    print("DataControl 已启动。保留当前窗口，按 Ctrl+C 停止。再次双击 Start 可重开入口。", flush=True)
    if not os.getenv("CI") and not webbrowser.open(url):
        print("未找到默认浏览器。请在本机打开以下临时地址，勿分享给他人。", url, flush=True)


def make_surface(token, sample):
    import httpx
    from starlette.requests import Request
    from starlette.responses import HTMLResponse, Response
    from starlette.staticfiles import StaticFiles
    from backend.app.main import app
    roots = {port: ROOT / name / "dist" for port, name in zip(PORTS, ("web", "admin-web"))}
    static = {port: StaticFiles(directory=path) for port, path in roots.items()}
    page = (ROOT / "scripts/native_demo.html").read_text(encoding="utf8")
    # Session-only capability. No role-switch endpoint exists on the shared server.
    switch_cookie = "dc_desktop_switch"
    switch_key = challenge(token, "local-account-selector")
    pages = {port: (root / "index.html").read_text(encoding="utf8").replace(
        "<head>", '<head><meta name="dc-desktop" content="1">', 1) for port, root in roots.items()}
    headers = {"Cache-Control": "no-store", "X-Frame-Options": "DENY",
               "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}

    async def surface(scope, receive, send):
        if scope["type"] == "lifespan":
            return await app(scope, receive, send)
        if scope["type"] != "http":
            return await send({"type": "websocket.close"})
        req = Request(scope, receive)
        port = scope["server"][1]
        path = scope["path"]
        host = f"{HOST}:{port}"
        origin = "http://" + host
        admin = port == PORTS[1]
        result = Response(status_code=404, headers=headers)
        if (port not in roots or req.headers.getlist("host") != [host]
                or req.headers.get("origin", origin) != origin
                or req.headers.get("sec-fetch-site") == "cross-site"
                or "\\" in path or ".." in path.split("/") or "//" in path):
            result = Response(status_code=403, headers=headers)
        elif path in {"/__demo", "/__demo/roles"} and req.method == "GET":
            if path.endswith("/roles") and not hmac.compare_digest(
                    req.cookies.get(switch_cookie, "").encode(), switch_key.encode()):
                return await HTMLResponse("请重新双击 Start 打开 DataControl。", status_code=403,
                                          headers=headers)(scope, receive, send)
            result = HTMLResponse(page, headers={**headers, "Content-Security-Policy":
                                  "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                  "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})
        elif re.fullmatch("/__demo/ping/[0-9a-f]{32}", path) and req.method == "GET":
            result = Response(challenge(token, path.split("/")[-1]), headers=headers)
        elif path == "/__demo/enter" and req.method == "POST":
            role = req.headers.get("x-demo-role", "")
            key = req.headers.get("x-demo-key", "").encode()
            from_launcher = hmac.compare_digest(token.encode(), key)
            from_selector = not key and hmac.compare_digest(
                req.cookies.get(switch_cookie, "").encode(), switch_key.encode())
            if (role not in ROLES[port] or req.headers.get("origin") != origin
                    or not (from_launcher or from_selector)):
                result = Response(status_code=403, headers=headers)
            else:
                # Use the actual scoped login and its throttling, cookie and permission checks.
                endpoint = "/api/v1/" + ("admin/" if admin else "") + "auth/login"
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin,
                                             trust_env=False) as client:
                    auth = await client.post(endpoint, headers={"Origin": origin, "X-DataControl-Client": "browser"},
                                             json={"username": role, "password": sample["password"],
                                                   "transport": "cookie"})
                result = Response(auth.content, status_code=auth.status_code,
                                  media_type="application/json", headers=headers)
                if "set-cookie" in auth.headers:
                    result.headers["set-cookie"] = auth.headers["set-cookie"]
                    if from_launcher and auth.status_code == 200:
                        result.set_cookie(switch_cookie, switch_key, path="/__demo", httponly=True,
                                          samesite="strict")
        elif path in ("/health", "/ready") or path.startswith(
                ("/api/v1/admin/organization/", "/api/v1/admin/auth/") if admin
                else ("/api/v1/auth/", "/api/v1/scoped/")):
            if path.endswith("/auth/logout") or path.endswith("/auth/logout-all"):
                async def sign_out(message):
                    if message["type"] == "http.response.start":
                        message["headers"].append((b"set-cookie",
                            b"dc_desktop_switch=; Path=/__demo; Max-Age=0; HttpOnly; SameSite=Strict"))
                    await send(message)
                return await app(scope, receive, sign_out)
            return await app(scope, receive, send)
        elif req.method in {"GET", "HEAD"} and not path.startswith(("/api", "/__demo")):
            if path.startswith("/assets/"):
                result = await static[port].get_response(path[1:], scope) if (
                    roots[port] / path[1:]).is_file() else result
            else:
                result = HTMLResponse(pages[port], headers=headers)
        return await result(scope, receive, send)

    return surface


def worker_step(sweep):
    if os.getenv("DC_DEMO_DISABLE_AGENT") == "1":
        return "idle"
    from backend.app.core import work_queue
    from backend.app.db.session import SessionLocal
    work_queue.require_enabled()
    if sweep:
        with SessionLocal() as db:
            work_queue.sweep(db)
    return work_queue.run_once(SessionLocal)


def smoke_test(token, sample):
    import httpx
    for port in PORTS:
        origin = f"http://{HOST}:{port}"
        admin = port == PORTS[1]
        with httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=15) as client:
            assert client.get("/ready").json()["status"] == "ready"
            assert "/assets/" in client.get("/").text
            assert client.get("/__demo").status_code == 200
            assert client.post("/__demo/enter").status_code == 403
            assert client.get("/api/v1/" + ("" if admin else "admin/") + "auth/me").status_code == 404
            assert client.get("/ready", headers={"Host": "example.invalid"}).status_code == 403
            for role in ROLES[port]:
                login = client.post("/__demo/enter", headers={"X-Demo-Role": role, "X-Demo-Key": token})
                assert login.status_code == 200, (role, login.status_code)
                identity = client.get("/api/v1/" + ("admin/" if admin else "") + "auth/me")
                assert identity.json()["data"]["username"] == role
                if role == "reader":
                    datasets = "/api/v1/scoped/datasets"
                    assert client.get(datasets).json()["total"] == sample["initial"]["readerDatasets"]
                    assert client.get(datasets, params={"q": "hidden-only"}).json()["total"] == 0
                    disabled = os.getenv("DC_DEMO_DISABLE_AGENT") == "1"
                    assert client.get("/api/v1/scoped/work").status_code == (404 if disabled else 200)
                    status = client.get("/api/v1/scoped/guidance/status").json()["data"]
                    assert not status["model"] and status["available"] != disabled
                    assert client.get("/api/v1/scoped/reports/items?period=2026-11-30").json()["data"]
    print("NATIVE DEMO SMOKE PASSED", json.dumps(sample["initial"], ensure_ascii=False), flush=True)


async def serve(home, sockets, active, sample, smoke):
    import uvicorn
    token = secrets.token_urlsafe(32)
    server = uvicorn.Server(uvicorn.Config(make_surface(token, sample), proxy_headers=False,
                                           access_log=False, log_level="warning", ws="none",
                                           timeout_graceful_shutdown=4))
    # Uvicorn replays shutdown signals after closing its sockets. Handle the
    # replay here so that the desktop token and database pool are closed too.
    def shutdown(*_):
        server.should_exit = True

    signals = {sig: signal.signal(sig, shutdown) for sig in (signal.SIGINT, signal.SIGTERM)}
    running = asyncio.create_task(server.serve(sockets=sockets))
    marker = home / "running.json"
    try:
        while not server.started and not running.done():
            await asyncio.sleep(0.05)
        if not server.started:
            await running
            raise RuntimeError("应用未能启动，请检查上方提示。")
        await asyncio.to_thread(worker_step, True)
        if smoke:
            await asyncio.to_thread(smoke_test, token, sample)
            return
        save(home / "active.json", active)
        save(marker, {"token": token})
        await asyncio.to_thread(open_start, token)
        next_sweep = time.monotonic() + 60
        while not running.done() and not server.should_exit:
            sweep = time.monotonic() >= next_sweep
            if sweep:
                next_sweep = time.monotonic() + 60
            if await asyncio.to_thread(worker_step, sweep) == "idle":
                await asyncio.sleep(0.5)
    finally:
        server.should_exit = True
        try:
            await running
        finally:
            for sig, previous in signals.items():
                signal.signal(sig, previous)
            if marker.exists() and read(marker).get("token") == token:
                marker.unlink(missing_ok=True)
            from backend.app.db.session import engine
            engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--refresh", action="store_true")
    mode.add_argument("--smoke", "--check", dest="smoke", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    os.umask(0o077)
    isolate()
    with ExitStack() as stack:
        home = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="dc-review-")) if args.smoke
                    else os.environ["DC_DEMO_HOME"]).resolve()
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        sockets = []
        for port in PORTS:
            sock = stack.enter_context(socket.socket())
            if os.name == "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((HOST, port))
                sock.listen(128)
            except OSError as exc:
                if exc.errno != errno.EADDRINUSE:
                    raise RuntimeError(f"无法监听本机端口 {port}，请检查系统网络权限（{exc.strerror}）。") from exc
                if not args.refresh and not args.smoke and port == PORTS[0] and reopen(home):
                    return
                raise RuntimeError(f"端口 {port} 正在使用。请先关闭已启动的 DataControl 或释放端口，再双击。") from exc
            sockets.append(sock)
        if args.refresh and (home / "active.json").exists():
            if input("刷新会启用一套全新样本，保留旧目录。输入 Y 确认，其他键取消 > ").strip().lower() != "y":
                print("已取消刷新，原数据未变动。")
                return
        frontend()
        active, sample = prepare(home, args.refresh)
        asyncio.run(serve(home, sockets, active, sample, args.smoke))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("DataControl 已停止。")
    except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"DataControl 启动失败 · {exc}") from None
