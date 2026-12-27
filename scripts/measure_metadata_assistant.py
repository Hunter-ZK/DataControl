"""Measure the isolated, non-streaming desktop contract flow. No remote URL or DB input.

Run in a new Python process. Only a freshly generated synthetic fixture is used.
Timings end at the local ASGI boundary, not at a rendered page or an LLM.
"""
import argparse
import asyncio
from collections import Counter
from contextlib import redirect_stdout
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

import httpx

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:5173"
PREFIX = "/api/v1/scoped/agent"
DAY = "2026-11-30"


def percentiles(values):
    ordered = sorted(values)
    return {f"p{p}": round(ordered[math.ceil(len(ordered) * p / 100) - 1], 2) if ordered else None
            for p in (50, 95, 99)}


async def measure(app, password, samples):
    timings = {}

    async def timed(scope, receive, send):
        key = dict(scope["headers"]).get(b"x-benchmark-id")
        if key is None:
            return await app(scope, receive, send)
        row = timings[key]
        start = row["start"]
        parts = bytearray()
        row["accepted"] = 1000 * (perf_counter() - start)

        async def observed(event):
            elapsed = 1000 * (perf_counter() - start)
            if event["type"] == "http.response.start":
                row["firstPacket"] = elapsed
            if event["type"] == "http.response.body":
                parts.extend(event.get("body", b""))
                if not event.get("more_body", False):
                    try:
                        data = json.loads(parts).get("data") or {}
                        if data.get("summary") and data.get("status") == "ready":
                            # A single non-streaming payload. All milestones use the same body timestamp.
                            row["firstUseful"] = row["firstAnswer"] = elapsed
                            if (data.get("sqlExecuted") is False and data.get("sql") and data.get("receipt")
                                    and data.get("checks") and all(c["status"] == "passed" for c in data["checks"])):
                                row["verified"] = elapsed
                    except (ValueError, TypeError, AttributeError, KeyError):
                        pass
            await send(event)

        await app(scope, receive, observed)

    groups = []
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app=timed, raise_app_exceptions=False),
                                 base_url=BASE, trust_env=False,
                                 headers={"Origin": BASE, "X-DataControl-Client": "browser"}) as client:
        auth = await client.post("/api/v1/auth/login", json=dict(username="reader", password=password, transport="cookie"))
        auth.raise_for_status()
        bundle = (await client.get(PREFIX + "/contracts/demo-green", params={"period": DAY})).raise_for_status().json()["data"]
        contract, relation = bundle["contract"], bundle["relations"][0]
        body = dict(datasetId="demo-green", contractId=contract["id"], relationId=relation["id"], period=DAY,
                    mode="snapshot", metricFieldId=contract["snapshotMeasures"][0])

        async def request(index):
            key = str(index).encode()
            row = timings[key] = {"start": perf_counter()}
            res = await client.post(PREFIX + "/plans", json=body, headers={"X-Benchmark-Id": str(index)})
            row["status"] = res.status_code
            return row

        for concurrency in (1, 2, 4):
            rows = []
            start = perf_counter()
            for offset in range(0, samples, concurrency):
                rows.extend(await asyncio.gather(*(request(i) for i in range(offset, min(offset + concurrency, samples)))))
            duration = perf_counter() - start
            ok = [r for r in rows if r["status"] == 200 and "verified" in r]
            groups.append(dict(concurrency=concurrency, attempts=samples, verified=len(ok),
                               responses=dict(Counter(r["status"] for r in rows)),
                               verifiedPerSecond=round(len(ok) / duration, 2),
                               ms={k: percentiles([r[k] for r in ok]) for k in (
                                   "accepted", "firstPacket", "firstUseful", "firstAnswer", "verified")}))
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=12, choices=range(4, 101), metavar="4..100")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    from scripts import native_demo
    native_demo.isolate()
    with TemporaryDirectory(prefix="dc-assistant-") as tmp:
        with redirect_stdout(sys.stderr):
            _, sample = native_demo.prepare(Path(tmp))
        from backend.app.main import app
        groups = asyncio.run(measure(app, sample["password"], args.samples))
    print(json.dumps(dict(source="fresh-synthetic-sqlite", transport="in-process-asgi", streaming=False,
                          model=False, warehouse=False, sessionCount=1, groups=groups), indent=2))
    return int(any(group["attempts"] != group["verified"] for group in groups))


if __name__ == "__main__":
    raise SystemExit(main())
