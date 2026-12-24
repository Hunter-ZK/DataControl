"""Synthetic PostgreSQL ASGI exercise and optional independent pg_restore.

No user-supplied web target. Use an empty local dc_test_* database with a
dedicated role. --restore requires pg_dump, pg_restore and CREATEDB on this
disposable cluster. Always deletes only randomly created test resources.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter, defaultdict
from contextlib import AsyncExitStack
import multiprocessing
import socket
import hashlib
import json
from math import ceil
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def db_url():
    if os.getenv("DATACONTROL_ENV") != "test":
        raise ValueError("This drill requires DATACONTROL_ENV=test")
    url = make_url(os.environ["DATACONTROL_TEST_POSTGRES_URL"])
    if (url.drivername != "postgresql+psycopg" or not url.database or not url.database.startswith("dc_test_")
            or url.host not in {"127.0.0.1", "::1"} or not url.username or url.query):
        raise ValueError("Require isolated postgresql+psycopg on a loopback address, dc_test_* without options")
    return url


def seed(factory, count):
    from backend.app.core import auth_sessions
    from backend.app.db.models import User
    from backend.app.db.organization_models import Membership, RoleBinding
    from backend.tests.test_scoped_field_lookup import seed_synthetic_directory
    from backend.tests.test_scoped_guidance import seed_scenario

    with factory() as db:
        reader = seed_synthetic_directory(db)
        ids = seed_scenario(db)
        readers = [reader]
        for n in range(1, count):
            member = User(id=n+4, username=f"load_{n}", display_name="Fixture", role="SCOPED", status="ENABLED")
            db.add(member)
            db.flush()
            db.add(Membership(user_id=member.id, tenant_id="a"))
            db.flush()
            for code in ("BASIC", "AGENT"):
                db.add(RoleBinding(id=f"{n}_{code}", user_id=member.id, tenant_id="a",
                                   department_id="a1", role_code=code))
            readers.append(member)
        return ids["monthly"], [auth_sessions.issue(db, u) for u in readers]


def stats(values):
    values = sorted(values)
    return {"count": len(values), **{
        f"p{n}Ms": round(1000 * values[ceil(n * len(values)/100)-1], 2) if values else None
        for n in (50, 95, 99)}}


def validate(name, data, key):
    if data.get("code") != "OK":
        return False
    rows = data.get("data")
    if name == "field":
        return (data["total"] == 100 and len(rows) == 50
                and all(r["assetId"].startswith("visible-") and r["matchedFields"] for r in rows))
    if name == "reports":
        return len(rows) == 2 and {r["reportCode"] for r in rows} == {"M01", "Q01"}
    if name == "table":
        return rows["assetId"] == key and len(rows["columns"]) >= 4
    if name == "definition":
        return rows["version"] == 2 and rows["columnName"] == "client_region" and bool(rows["citation"])
    return rows["role"] == "SCOPED"


def serve(listener):
    import uvicorn
    from backend.app.main import app
    if listener.getsockname()[0] != "127.0.0.1" or os.getenv("DATACONTROL_ENV") != "test":
        raise RuntimeError("Refuse external listeners")
    config = uvicorn.Config(app, log_level="critical", access_log=False, lifespan="on",
                            timeout_graceful_shutdown=5, proxy_headers=False)
    uvicorn.Server(config).run(sockets=[listener])


async def drill(factory, monthly, tokens, args):
    from backend.app.main import app
    # ASGITransport does not start lifespan by itself. Worker connection budgets
    # must not be borrowed from the web pool, even on a single-host exercise.
    pool = create_engine(factory.kw["bind"].url, pool_size=2, max_overflow=0, pool_timeout=3)
    listeners, children, urls = [], [], []
    try:
        async with AsyncExitStack() as stack:
            if args.api_processes:
                context = multiprocessing.get_context("spawn")
                for _ in range(args.api_processes):
                    sock = socket.socket()
                    listeners.append(sock)
                    sock.bind(("127.0.0.1", 0))
                    # Keep the socket reserved for the entire lifetime of the probe.
                    urls.append("http://127.0.0.1:" + str(sock.getsockname()[1]))
                    child = context.Process(target=serve, args=(sock,))
                    child.start()
                    children.append(child)
                async with httpx.AsyncClient(trust_env=False, timeout=1) as probe:
                    deadline = monotonic() + 60
                    for url in urls:
                        while monotonic() < deadline and all(c.is_alive() for c in children):
                            try:
                                if (await probe.get(url + "/health")).status_code == 200:
                                    break
                            except httpx.HTTPError:
                                pass
                            await asyncio.sleep(.1)
                        else:
                            raise RuntimeError("Test node startup failed")
            else:
                await stack.enter_async_context(app.router.lifespan_context(app))
            return await exercise(factory, sessionmaker(pool, expire_on_commit=False), monthly, tokens, args, urls)
    finally:
        for child in children:
            if child.is_alive():
                child.terminate()
        for child in children:
            child.join(timeout=10)
            if child.is_alive():
                child.kill()
                child.join()
        for sock in listeners:
            sock.close()
        pool.dispose()


async def exercise(factory, workers_db, monthly, tokens, args, urls):
    from backend.app.main import app
    from backend.app.core import work_queue

    prefix = "/api/v1/scoped"
    timings, errors = defaultdict(list), Counter()
    pending = set()
    submitted, finished, ack, ages = [], [], [], []
    stop = asyncio.Event()
    route_mix = ("field", "table", "reports", "definition", "field",
                 "table", "reports", "definition", "field", "me")
    transport = None if urls else httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url=urls[0] if urls else "http://localhost",
                                 trust_env=False, timeout=8) as client:
        def header(i):
            return {"Authorization": "Bearer " + tokens[i % len(tokens)]}

        async def hit(i, scheduled):
            key = f"visible-{(i * 7 + i//10) % 100:03}"
            name = route_mix[i % 10]
            path = {
                "field": prefix + "/datasets?q=地区代码",
                "reports": prefix + "/reports/items?period=2026-11-30&q=贷款",
                "table": prefix + "/datasets/" + key,
                "definition": prefix + "/reports/items/" + monthly + "?period=2026-11-30",
                "me": "/api/v1/auth/me",
            }[name]
            try:
                if urls:
                    path = urls[(i + i//10) % len(urls)] + path
                result = await client.get(path, headers=header(i))
                if result.status_code != 200:
                    errors[f"{name}.{result.status_code}"] += 1
                elif not validate(name, result.json(), key):
                    errors[f"{name}.wrong"] += 1
            except Exception:
                errors[name + ".exception"] += 1
            finally:
                timings[name].append(monotonic()-scheduled)

        async def submit(i):
            before = monotonic()
            res = await client.post(prefix + "/work", headers=header(i), json={
                "datasetId": "visible-000", "requestKey": str(uuid4()), "kind": "extraction",
                "question": "核对合成地区口径", "fields": ["client_region"],
                "itemId": monthly, "period": "2026-11-30"})
            ack.append(monotonic()-before)
            if res.status_code not in {200, 201, 202}:
                errors["work." + str(res.status_code)] += 1
                return
            submitted.append((res.json()["data"]["id"], i))

        async def worker():
            while not stop.is_set():
                outcome = await asyncio.to_thread(work_queue.run_once, workers_db)
                if outcome == "idle":
                    await asyncio.sleep(.15)

        for i in range(10 * max(1, len(urls))):
            await hit(i, monotonic())
        timings.clear()
        if errors:
            raise RuntimeError(f"Warmup failed: {dict(errors)}")
        workers = [asyncio.create_task(worker()) for _ in range(2)] if args.jobs else []
        start = monotonic()
        planned = args.rate * args.seconds
        jobs = []
        for i in range(planned):
            scheduled = start+i/args.rate
            await asyncio.sleep(max(0, scheduled-monotonic()))
            if args.jobs and i == len(jobs)*planned//args.jobs:
                jobs.append(asyncio.create_task(submit(len(jobs))))
            if len(pending) >= 100 or monotonic()-scheduled > 1:
                errors["missed"] += 1
                continue
            task = asyncio.create_task(hit(i, scheduled))
            pending.add(task)
            task.add_done_callback(pending.discard)
        await asyncio.gather(*pending, *jobs)
        elapsed = monotonic()-start
        deadline = monotonic()+32
        for task_id, idx in submitted:
            while monotonic() < deadline:
                res = await client.get(prefix + "/work/" + task_id, headers=header(idx))
                if res.status_code != 200:
                    break
                value = res.json()["data"]
                if value["status"] == "awaiting_review" and value["result"]["sqlExecuted"] is False:
                    finished.append(task_id)
                    break
                await asyncio.sleep(.2)
        stop.set()
        await asyncio.gather(*workers)
        with factory() as db:
            ages = list(db.scalars(text("""
                SELECT extract(epoch FROM (e.at - w.created_at))::float8
                FROM sys_scoped_work w JOIN sys_scoped_work_event e ON w.id=e.task_id
                WHERE e.status='running'
            """)))
    views = {name: stats(t) for name, t in timings.items()}
    within = (not errors and sum(len(t) for t in timings.values()) == planned
              and len(views) == 5 and all(v["p95Ms"] <= 1000 and v["p99Ms"] <= 2000 for v in views.values())
              and len(finished) == len(ages) == args.jobs
              and (not args.jobs or stats(ack)["p95Ms"] <= 1000 and stats(ages)["p95Ms"] <= 30000))
    return {"mode": "local-synthetic-http" if urls else "local-synthetic-asgi",
            "apiProcesses": len(urls) or 1, "sessions": len(tokens), "seconds": args.seconds, "rate": args.rate,
            "planned": planned, "elapsedSec": round(elapsed, 2), "responses": views, "errors": dict(errors),
            "workAck": stats(ack), "claimAge": stats(ages), "drafts": len(finished),
            "withinShortRunBudget": within, "productionApproved": False}


def fingerprint(engine):
    # All table contents, not just counts. Preserve duplicate rows. Never print rows or their digests.
    checks = {}
    with engine.connect() as conn:
        names = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname=current_schema()")).scalars().all()
        for name in names:
            safe = conn.dialect.identifier_preparer.quote(name)
            values = conn.scalars(text(f"SELECT row_to_json(t)::text FROM {safe} t ORDER BY 1"))
            digest = hashlib.sha256()
            for value in values:
                digest.update(value.encode()+b"\n")
            checks[name] = digest.digest()
    return checks


def restore(pg, url, schema, source, work):
    from scripts.native_operations import run as inspect
    name = "dc_test_restore_" + uuid4().hex
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG") and k in {"PATH", "SYSTEMROOT", "LANG"}}
    env.update(PGHOST=url.host, PGUSER=url.username, PGPORT=str(url.port or 5432),
               PGPASSWORD=url.password or os.getenv("PGPASSWORD", ""), PGCONNECT_TIMEOUT="5")
    file = Path(work, "restricted.dump")
    expected = fingerprint(source)
    before = monotonic()
    subprocess.run(["pg_dump", "-w", "-Fc", "-n", schema, "-d", url.database, "-f", str(file)],
                   env=env, check=True, timeout=180)
    with pg.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f"CREATE DATABASE {name} TEMPLATE template0"))
        try:
            subprocess.run(["pg_restore", "-w", "--exit-on-error", "--no-owner", "--no-privileges",
                            "-d", name, str(file)], env=env, check=True, timeout=180)
            copy = create_engine(url.set(database=name).update_query_dict({"options": "-csearch_path=" + schema}))
            try:
                found = fingerprint(copy)
                checks = inspect(sessionmaker(copy))
                if len(found) < 10 or expected != found or checks["status"] != "ok":
                    print({"differentTables":len(set(expected.items()) ^ set(found.items())),
                           "findings":{k:v for k,v in checks.get("checks", {}).items() if v}})
                    raise RuntimeError("Restored data or governance checks differed")
            finally:
                copy.dispose()
            return {"matchedTables": len(found), "dumpRestoreReconcileSeconds": round(monotonic()-before, 2)}
        finally:
            conn.execute(text(f"DROP DATABASE {name}"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-processes", type=int, choices=(0, 1, 2, 4), default=0,
                        help="0 = ASGI in process, 1/2/4 = loopback HTTP Uvicorn servers")
    parser.add_argument("--rate", type=int, choices=(20, 40), default=20)
    parser.add_argument("--seconds", type=int, default=15)
    parser.add_argument("--users", type=int, choices=(50, 200), default=50)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--restore", action="store_true")
    args = parser.parse_args()
    if not (1 <= args.seconds <= 28800 and 0 <= args.jobs <= min(40, args.seconds * args.rate)):
        parser.error("Use 1–28800 seconds and at most 40 tasks per run")
    url = db_url()
    schema = "dc_case_drill_" + uuid4().hex
    pg = create_engine(url)
    with pg.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        with tempfile.TemporaryDirectory(prefix="dc-drill-") as work:
            target = url.update_query_dict({"options": "-csearch_path=" + schema})
            os.environ.update(DATACONTROL_STATE_DIR=work, DATACONTROL_SCOPED_PILOT="1",
                              DATACONTROL_SCOPED_WORK="1", DATACONTROL_SCOPED_GUIDANCE="1",
                              DATACONTROL_DATABASE_URL=target.render_as_string(hide_password=False))
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, cwd=ROOT)
            from backend.app.db.session import SessionLocal, engine
            from scripts.native_operations import run as inspect
            try:
                with engine.connect() as conn:
                    if conn.scalar(text("SELECT current_schema()")) != schema:
                        raise RuntimeError("Refuse non-disposable schema")
                monthly, tokens = seed(SessionLocal, args.users)
                with engine.begin() as conn:
                    # Only collect statistics for the synthetic schema, never other schemas.
                    names = conn.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname=current_schema()")).all()
                    for name in names:
                        safe = conn.dialect.identifier_preparer.quote(name)
                        conn.execute(text(f"ANALYZE {schema}.{safe}"))
                report = asyncio.run(drill(SessionLocal, monthly, tokens, args))
                checks = inspect(SessionLocal)
                report["inspection"] = checks["status"]
                if checks["status"] != "ok":
                    report["alerts"] = {k: v for k, v in checks.get("checks", {}).items() if v}
                if args.restore:
                    report["restore"] = restore(pg, url, schema, engine, work)
                print(json.dumps(report, sort_keys=True))
                return 0 if report["withinShortRunBudget"] and checks["status"] == "ok" else 1
            finally:
                engine.dispose()
    finally:
        with pg.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        pg.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
