"""离线核验桌面样本升级、分权登录、检索、血缘、关联审批和纠错。

从仓库根目录运行，先构建 web 和 admin-web，再用项目 Python 执行
    npm --prefix web run build
    npm --prefix admin-web run build
    python scripts/check_review_desktop.py

只使用新建的临时 SQLite 样本。0032 与 0033 通过迁移及合成目录构造，无需旧安装包。
HTTP 通过 ASGI 在进程内传递，不覆盖真实端口、浏览器交互或安装包验收。
"""
import asyncio
from contextlib import AsyncExitStack, closing
import hashlib
import multiprocessing
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import native_demo as demo


def seed_previous(home):
    """Prepare only the governed directory needed to check the 0032 transition."""
    demo.isolate()
    folder = home / ("sample-" + secrets.token_hex(8))
    folder.mkdir()
    path = folder / "synthetic.db"
    os.environ.update(DATACONTROL_STATE_DIR=str(folder),
                      DATACONTROL_DATABASE_URL="sqlite:///" + path.as_posix(),
                      DATACONTROL_SEARCH_DB=str(folder / "search.db"),
                      DATACONTROL_AGENT_V2="1", DATACONTROL_METADATA_CONTRACTS="1")
    from alembic import command
    from alembic.config import Config
    config = Config()
    config.set_main_option("script_location", "migrations")
    catalog = home.name == "catalog"
    business = home.name == "business" or catalog
    review = home.name == "review" or business
    command.upgrade(config, "20261230_0036" if business else "20261229_0033" if review else "20261227_0032")
    from backend.app.core import agent_policy, metadata_contracts
    from backend.app.core.security import hash_password
    from backend.app.db.session import SessionLocal, engine
    from backend.app.demo_detail import _tables
    from backend.app.demo_directory import seed_directory, ensure_policy_checker
    password = secrets.token_urlsafe(30)
    encoded = hash_password(password)
    with SessionLocal.begin() as db:
        totals = seed_directory(db, encoded)
        if business and not catalog:
            from backend.app.db.models import Dataset
            clean = db.get(Dataset, "demo-loan-clean")
            clean.columns = [c for c in clean.columns if c.column_name not in ("customer_id", "loan_rate")]
            totals["fields"] -= 2
            for c in db.get(Dataset, "demo-loan").columns:
                if c.column_name == "loan_term_band":
                    c.code_table_no = None
            db.flush()
        agent_policy.seed_demo(db, list(_tables(db)))
        totals["users"] += int(ensure_policy_checker(db, encoded))
        metadata_contracts.seed_demo(db)
        if review:
            from backend.app.demo_directory import add_demo_maintainer
            add_demo_maintainer(db, encoded)
            totals["users"] += 1
    engine.dispose()
    # Controlled edits are confined to the fixture. All surface actions use real sessions.
    with closing(sqlite3.connect(path)) as db, db:
        assert bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='biz_metadata_correction'").fetchone()) == review
        for sql in (
            "DELETE FROM sys_role_binding WHERE id='reader-a2-AUTHOR'",
            "DELETE FROM sys_agent_tool_grant",
            "UPDATE ast_column SET biz_definition='自定义口径' WHERE rowid=(SELECT min(rowid) FROM ast_column)",
            "UPDATE sys_agent_classification SET level='restricted' WHERE rowid="
            "(SELECT min(rowid) FROM sys_agent_classification WHERE field_id <> '')",
            "UPDATE sys_metadata_contract SET status='revoked' WHERE kind='join'",
        ):
            assert db.execute(sql).rowcount == 1
        if catalog:
            # Model the immediately preceding directory edition, including its missing DIM.
            for target in ("sys_asset_scope", "ast_change_log", "ast_column"):
                db.execute(f"DELETE FROM {target} WHERE dataset_id='ref-org'")
            db.execute("DELETE FROM ast_dataset WHERE asset_id='ref-org'")
            db.execute("DELETE FROM ast_catalog WHERE catalog_code='org'")
            db.execute("UPDATE ast_dataset SET table_name=replace(table_name,'OLVER_', 'DQC_'), "
                       "layer_code='DQC' WHERE layer_code='OLVER'")
            totals["fields"] -= 4
            totals["datasets"] -= 1
            totals["readerDatasets"] -= 1
    demo.save(folder / "sample.json", {"password": password, "initial": totals})
    edition = "2026.12.30-business" if business else "2026.12.29-review1" if review else "2026.12.27-agent2"
    if catalog:
        edition = "2026.12.30-catalog"
    demo.save(home / "active.json", {"name": folder.name, "edition": edition})


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).digest()


def verify_upgrade(old, new):
    assert new != old
    with closing(sqlite3.connect(new)) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("SELECT version_num FROM alembic_version").fetchall() == [("20261230_0036",)]
        assert db.execute("SELECT count(*) FROM biz_metadata_correction").fetchone() == (0,)
        for name in ("biz_metric_case", "biz_reference_version"):
            assert db.execute(f"SELECT count(*) FROM {name}").fetchone() == (0,)
        kinds = {r[0] for r in db.execute("SELECT DISTINCT kind FROM biz_inventory_point")}
        assert kinds == ({"baseline", "register"} if old.parent.parent.name == "catalog" else {"baseline"})
        assert db.execute("SELECT count(*) FROM ast_dataset WHERE layer_code='OLVER'").fetchone() == (12,)
        assert db.execute("SELECT table_name FROM ast_dataset WHERE layer_code='DIM'").fetchall() == [("DIM_ORG",)]
        db.execute("ATTACH DATABASE ? AS prior", (str(old),))
        for table in ("ast_column", "rel_column_lineage", "sys_user", "sys_membership",
                      "sys_role_binding", "sys_agent_tool_grant", "sys_agent_classification",
                      "sys_metadata_contract", "sys_scoped_role_permission"):
            if old.parent.parent.name == "business" and table == "ast_column":
                assert db.execute("SELECT count(*) FROM ast_column WHERE dataset_id='demo-loan-clean' "
                                  "AND column_name IN ('customer_id','loan_rate')").fetchone() == (2,)
                assert db.execute("SELECT code_table_no FROM ast_column WHERE column_name='loan_term_band'").fetchone() == ("DC-TERM",)
                continue
            added = int(old.parent.parent.name == "previous" and table in ("sys_user", "sys_membership", "sys_role_binding"))
            if old.parent.parent.name == "catalog" and table == "ast_column":
                added = 4
            assert not db.execute(f"SELECT * FROM prior.{table} EXCEPT SELECT * FROM main.{table}").fetchall(), table
            counts = f"SELECT (SELECT count(*) FROM main.{table}) - (SELECT count(*) FROM prior.{table})"
            assert db.execute(counts).fetchone() == (added,), table


async def verify_discovery(clients):
    path = "/api/v1/scoped/datasets"
    for role, count in (("reader", 7), ("analyst", 0), ("external", 0)):
        response = await clients[role].get(path, params={"q": "绿色贷款 余额"})
        assert response.raise_for_status().json()["total"] == count
    reader = clients["reader"]
    lineage = path + "/demo-green/lineage/paths"
    result = (await reader.get(lineage)).raise_for_status().json()["data"]
    expected = ["demo-green-clean", "demo-green-daily", "demo-green"]
    assert any([n["datasetId"] for n in row["nodes"]] == expected for row in result)
    assert (await clients["external"].get(lineage)).status_code == 404
    table = (await reader.get(path + "/demo-green")).raise_for_status().json()["data"]
    date_id = next(f["assetId"] for f in table["columns"] if f["columnName"] == "stat_date")
    fields = (await reader.get(lineage, params={"fieldId": date_id})).raise_for_status().json()["data"]
    assert any([n["datasetId"] for n in r["nodes"]] == expected and
               all(n["column"] == "stat_date" for n in r["nodes"]) for r in fields)


async def verify_product(clients):
    """Check cross-page decisions against the same fresh, authorized desktop data."""
    base, reader = "/api/v1/scoped/", clients["reader"]

    async def read(path, **params):
        response = await reader.get(base + path, params=params)
        return response.raise_for_status().json()["data"]

    period = "2026-09-30"
    table = await read("datasets/demo-green")
    assert table["queryProfile"]["state"] == "approved"
    fields = {c["columnName"]: c for c in table["columns"]}
    assert fields["stat_date"]["isBusinessDate"] and fields["stat_date"]["partitionOrder"] == 1
    assert fields["green_balance"]["fieldKind"] == "measure"
    loan = await read("datasets/demo-loan")
    fields = {c["columnName"]: c for c in loan["columns"]}
    assert fields["org_id"]["fieldKind"] == "dimension" and fields["loan_term_band"]["fieldKind"] == "code"
    assert fields["pt_month"]["dateFormat"] == "YYYYMM" and fields["pt_month"]["partitionOrder"] == 1
    assert fields["stat_date"]["isBusinessDate"] and fields["stat_date"]["dateFormat"] == "DATE"
    assert (await read("registry", period=period, q="DC-AREA", kind="codes"))[0]["version"] == 1
    assert (await read("registry", period="2026-11-30", q="DC-AREA", kind="codes"))[0]["version"] == 2
    cases = await read("metric-cases", period=period)
    assert len(cases) == 2 and all(r["canUse"] for r in cases)
    assert [r["code"] for r in await read("metric-cases", period="2026-11-30") if r["canUse"]] == ["LOAN_BALANCE"]
    candidates = {m["code"]: m for m in await read("metrics", q="存款余额", period=period)}
    assert candidates["DEPOSIT_AVG"]["timeBehavior"] == "AVERAGE"
    for code, outcome in (("DEPOSIT_END", "AGGREGATE"), ("DEP_Q", "REJECT")):
        metric = candidates[code]
        assert metric["timeBehavior"] == "SNAPSHOT"
        need = dict(period=period, versionId=metric["versionId"], frequency="MONTH", dimensions=["机构"],
                    geography="机构所在地", unit="元")
        result = await reader.post(base + "metrics/" + metric["id"] + "/assess", json=need)
        assert result.raise_for_status().json()["data"][0]["decision"] == outcome

    standards = await read("references/standards", q="DC-ORG_REGION")
    assert standards[0]["key"] == "DC-ORG_REGION"
    for term in ("CNY", "人民币"):
        codes = await read("references/codes", q=term)
        assert codes[0]["key"] == "DC-CURRENCY" and codes[0]["valueMatches"] == 1

    period = "2026-11-30"
    # Keep the six discovery panels in sync with their actual API envelopes.
    for path, term in (("datasets", "绿色贷款"), ("metrics", "存款余额"),
                       ("reports/items", "地区贷款余额"), ("references/definitions", "地区贷款余额"),
                       ("references/standards", "DC-ORG_REGION"), ("references/codes", "CNY")):
        params = {"q": term, "limit": 4}
        if path in ("metrics", "reports/items", "references/definitions"):
            params["period"] = period
        result = (await reader.get(base + path, params=params)).raise_for_status().json()
        assert len(result["data"]) == min(4, result["total"]) > 0, path
    source = (await read("references/definitions", q="地区贷款余额", period=period))[0]
    rows = await read("references/clauses", period=period, key=source["key"],
                      departmentId=source["departmentId"], limit=50)
    assert {("M01", "客户所在地"), ("Q01", "机构所在地")} <= {
        (r["reportCode"], r["geography"]) for r in rows}
    done = await read("work", bucket="done", kind="extraction")
    assert done and all(t["status"] == "completed" and t["sourceTable"] for t in done)
    artifact = await read("work/" + done[0]["id"])
    assert artifact["result"]["mappings"] and artifact["result"]["sqlExecuted"] is False
    assert any(t["status"] == "awaiting_review" for t in await read("work", bucket="todo"))

    dates = {"from": "2026-12-01", "to": "2026-12-31"}
    overview = await read("overview", **dates)
    groups = overview["catalogs"]
    keys = ("tables", "fields", "added", "changed", "changes", "active")
    assert tuple(sum(row[key] for row in groups) for key in keys) == (185, 1906, 30, 48, 53, 70)
    assert overview["total"] == 70
    ledger = await read("overview/history", **dates)
    assert not ledger["drift"] and not ledger["missing"]
    assert [ledger["totals"][key] for key in ("opening", "closing", "changed", "revisions", "balance")] == [
        155, 185, 48, 53, 0]
    events = await read("overview/history", catalog="green", kind="changed", **dates)
    event = next(r for r in events["rows"] if r["tableName"] == "DWS_GREEN_MONTHLY")
    info = await read("overview/history/" + event["pointId"], period="2026-12-30")
    assert "G01" in {item["reportCode"] for item in info["impact"]["reports"]}
    assert "GREEN_BALANCE" in {item["code"] for item in info["impact"]["metrics"]}
    changed = await read("overview", catalog="green", kind="changed", **dates)
    assert changed["total"] == 3 and all(row["catalog"] == "green" for row in changed["items"])


async def verify_plans(clients):
    """Exercise the public review endpoints on the disposable fresh sample only."""
    from backend.app.core.metadata_contracts import JoinSpec
    reader, editor, reviewer = (clients[role] for role in ("reader", "manager", "policy_checker"))
    admin = "/api/v1/admin/organization/tenants/a/metadata-contracts/a1"
    plans = "/api/v1/scoped/agent/plans"
    period = "2026-09-30"
    async def explore():
        response = await reader.get("/api/v1/scoped/agent/contracts/demo-green", params={"period": period})
        return response.raise_for_status().json()["data"]

    assert len((await explore())["relations"]) == 1
    candidates = (await editor.get(admin)).raise_for_status().json()["data"]["candidates"]
    item = next(c for c in candidates if c.get("templateId"))
    request = {k: v for k, v in item.items() if k in JoinSpec.model_fields}
    request["cardinality"] = "one_to_one"
    proposed = (await editor.post(admin + "/joins", json=request)).raise_for_status().json()["data"]
    assert len((await explore())["relations"]) == 1
    decision = {"ids": [proposed["id"]], "action": "approve"}
    (await reviewer.post(admin + "/decisions", json=decision)).raise_for_status()
    view = await explore()
    assert len(view["relations"]) == 2
    sources = []
    for relation in view["relations"]:
        body = dict(datasetId="demo-green", contractId=view["contract"]["id"], relationId=relation["id"],
                    fieldIds=view["contract"]["keys"], targetFieldIds=relation["targetContract"]["keys"],
                    profile="developer", period=period)
        plan = (await reader.post(plans, json=body)).raise_for_status().json()["data"]
        assert plan["status"] == "ready" and plan["sqlExecuted"] is False
        sources.append(dict(id=plan["id"], receipt=plan["receipt"]))
    response = await reader.post(plans + "/compose", json={"sources": sources})
    preview = response.raise_for_status().json()["data"]
    assert preview["sqlExecuted"] is False and preview["sql"].count("LEFT JOIN") == 2
    repeated = await reader.post(plans + "/compose", json={"sources": sources, "previewReceipt": preview["receipt"]})
    assert repeated.raise_for_status().json()["data"] == preview


async def exercise(sample, *, fresh):
    token = secrets.token_urlsafe(32)
    surface = demo.make_surface(token, sample)
    clients = {}
    async with AsyncExitStack() as stack:
        for port, roles in demo.ROLES.items():
            origin = f"http://{demo.HOST}:{port}"
            identity = "/api/v1/" + ("admin/" if port == demo.PORTS[1] else "") + "auth/me"
            for role in roles:
                client = clients[role] = await stack.enter_async_context(httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=surface), base_url=origin, trust_env=False,
                    headers={"Origin": origin, "X-DataControl-Client": "browser"}))
                assert (await client.get("/ready")).json()["status"] == "ready"
                assert (await client.post("/__demo/enter")).status_code == 403
                login = await client.post("/__demo/enter", headers={"X-Demo-Key": token, "X-Demo-Role": role})
                assert login.status_code == 200, role
                assert (await client.get(identity)).json()["data"]["username"] == role
        selector = (await clients["reader"].get("/__demo/roles")).raise_for_status().text
        assert sorted(re.findall(r'data-role="(\w+)"', selector)) == sorted(clients)
        if fresh:
            await verify_discovery(clients)
            await verify_product(clients)
            await verify_plans(clients)
        portal, inbox = "/api/v1/scoped/corrections", "/api/v1/admin/organization/corrections"
        reader, staff = clients["reader"], clients["maintainer"]
        assert (await clients["author"].get(inbox)).status_code == 403
        assert (await reader.get(inbox)).status_code == (await staff.get(portal)).status_code == 404
        form = dict(kind="table", targetId="demo-green", attribute="口径", description="未说明统计期", proposal="标注期末")
        opened = (await reader.post(portal, json=form)).raise_for_status().json()["data"]
        key = opened["id"]
        assert opened["status"] == "OPEN"
        assert any(r["id"] == key for r in (await staff.get(inbox)).json()["data"])
        reply = dict(revision=1, note="已补充说明")
        endpoint = f"{inbox}/{key}/reply"
        assert (await staff.post(endpoint, json=reply)).json()["data"]["status"] == "ANSWERED"
        assert (await staff.post(endpoint, json=reply)).status_code == 409
        assert not any(r["id"] == key for r in (await clients["external"].get(portal)).json()["data"])
        result = await reader.post(f"{portal}/{key}/decision", json={"revision": 2, "action": "close"})
        closed = result.raise_for_status().json()["data"]
        assert closed["status"] == "CLOSED" and len(closed["events"]) == 3


def check(home):
    demo.isolate()
    pointer = home / "active.json"
    old = home / demo.read(pointer)["name"] / "synthetic.db" if pointer.exists() else None
    original = fingerprint(old) if old else None
    active, sample = demo.prepare(home)
    current = home / active["name"] / "synthetic.db"
    if old:
        verify_upgrade(old, current)
        assert fingerprint(old) == original
    demo.save(pointer, active)
    assert demo.prepare(home) == (active, sample)
    asyncio.run(exercise(sample, fresh=old is None))
    from backend.app.db.session import engine
    engine.dispose()


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so all checks are active")
    os.environ.pop("DC_DEMO_DISABLE_CONTRACTS", None)
    os.environ.pop("DC_DEMO_DISABLE_AGENT", None)
    os.chdir(ROOT)
    # Database settings are bound at import time. Spawn each phase on all platforms.
    ctx = multiprocessing.get_context("spawn")
    with tempfile.TemporaryDirectory(prefix="dc-review-check-") as folder:
        fresh, previous = Path(folder) / "fresh", Path(folder) / "previous"
        fresh.mkdir()
        previous.mkdir()
        review = Path(folder) / "review"
        review.mkdir()
        business = Path(folder) / "business"
        business.mkdir()
        catalog = Path(folder) / "catalog"
        catalog.mkdir()
        for function, home in ((seed_previous, previous), (check, previous), (seed_previous, review),
                               (check, review), (seed_previous, business), (check, business),
                               (seed_previous, catalog), (check, catalog), (check, fresh)):
            process = ctx.Process(target=function, args=(home,))
            process.start()
            process.join()
            if process.exitcode:
                raise SystemExit(f"Desktop check failed in {function.__name__} ({home.name})")
    print("PASS: upgrade, fresh sample, logins, discovery, reuse, references, work, overview, "
          "lineage, reviewed joins and corrections (in-process ASGI)")


if __name__ == "__main__":
    main()
