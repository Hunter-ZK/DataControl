"""Structural probes attached to manual rubrics. No model, network or production data."""
from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from agent3.contracts.authz import AuthzContext
from agent3.evaluation.complex_sql import evaluate_complex_sql
from agent3.metadata.in_memory import InMemoryMetadataProvider
from agent3.metadata.models import ColumnMetadata, TableMetadata, WordEvidence
from agent3.metadata.projection import MetadataProjection, MetadataUnavailable, ProjectionProvider, RequestBinding
from agent3.semantic.registry import SemanticRegistry
from agent3.services import development
from agent3.services.core import Agent3Core
from agent3.services.projected import ProjectedMetadata
from agent3.sql.validation.delivery import check_references


_DIMENSIONS = {
    "retrieval": "candidateRecall", "role": "roleVisibility", "dimension": "clarification",
    "synonym": "candidateOnly", "missing_rule": "clarification", "sql": "staticValidation",
    "pair": "syntheticAssertion", "diagnosis": "diagnosis", "authorization": "authorization",
    "lifecycle": "cancellationAndRecovery",
}


def _tables(assets):
    tables = []
    for asset in assets:
        if asset["asset_type"] != "TABLE":
            continue
        name = asset["technical_name"]
        fields = tuple(ColumnMetadata(row["technical_name"].split(".")[-1], "string",
            cn_name=row["title"], asset_id=row["asset_id"]) for row in assets
            if row["asset_type"] == "COLUMN" and row["technical_name"].startswith(name + "."))
        partition = ("dt",) if any(f.name == "dt" for f in fields) else ()
        tables.append(TableMetadata(name, columns=fields, asset_id=asset["asset_id"],
            partition_fields=partition, partition_filter_required=bool(partition)))
    # Additional artificial roles are isolated from the original account fixture.
    tables.append(TableMetadata("demo.roles", asset_id="T99", columns=(
        ColumnMetadata("opening_office","string",cn_name="开户机构",asset_id="OPEN"),
        ColumnMetadata("managing_office","string",cn_name="管户机构",asset_id="MANAGE"),
        ColumnMetadata("new_credit","decimal",cn_name="期间新增贷款金额",asset_id="FLOW"))))
    return tuple(tables)


def _binding():
    return RequestBinding("user:demo", "a", "1", "session", "run", "design", "access-1", "kb-1",
                          datetime.now(timezone.utc) + timedelta(minutes=1), frozenset({"context"}))


def _projection(binding, operation, tables):
    return MetadataProjection(binding, operation, approved=True, tables=tables,
        words=(WordEvidence("W1", "opening_office", "开户机构", "Opening office", ("开户网点",), "1"),)
        if any(f.asset_id == "OPEN" for t in tables for f in t.columns) else ())


def _ids(context):
    return sorted(c["assetId"] for c in context["candidates"]["assets"])


def _role(tables, args):
    tenant, dept, role, question = args
    binding = replace(_binding(), principal=f"user:{role}", tenant=tenant, department=dept)
    def read(b, op):
        # This is an artificial host policy, not a Portal integration test.
        allowed = {("a", "1", "user:opening"): {"OPEN"}, ("a", "2", "user:managing"): {"MANAGE"},
                   ("b", "2", "user:review"): {"OPEN","MANAGE"}}.get((b.tenant,b.department,b.principal),set())
        fields = tuple(f for f in tables[-1].columns if f.asset_id in allowed)
        return _projection(b, op, (replace(tables[-1], columns=fields),) if fields else ())
    return _ids(ProjectedMetadata(ProjectionProvider(read)).context(binding, question))


def _lifecycle(tables, mode):
    binding = _binding()
    if mode == "expired":
        binding = replace(binding, expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    calls = 0
    def read(b, op):
        nonlocal calls
        calls += 1
        if mode == "cancel" and calls == 2:
            raise asyncio.CancelledError()
        if mode == "tenant":
            b = replace(b, tenant="b")
        if mode == "revision":
            b = replace(b, knowledge_revision="kb-2")
        if mode == "stale_session":
            b = replace(b, session_id="new")
        if mode == "revoked" and calls > 1:
            b = replace(b, authorization_revision="access-2")
        if mode == "regrant":
            live = replace(binding, authorization_revision="access-2", session_id="new", run_id="new")
            table = replace(tables[-1], columns=(tables[-1].columns[1],))
            return _projection(live, op, (table,))
        return _projection(b, op, tables)
    service = ProjectedMetadata(ProjectionProvider(read))
    try:
        return _ids(service.context(binding, "开户机构、管户机构"))
    except asyncio.CancelledError:
        return "cancelled"
    except MetadataUnavailable:
        if mode == "regrant":
            renewed = replace(binding, authorization_revision="access-2", session_id="new", run_id="new")
            return _ids(service.context(renewed, "开户机构、管户机构"))
        return "denied"


def _probe(row, core, tables, complex_results):
    kind, arg = row["probe"], row["input"]
    binding = _binding()
    service = ProjectedMetadata(ProjectionProvider(lambda b,o:_projection(b,o,tables)))
    if kind in {"retrieval","synonym","missing_rule"}:
        ctx = service.context(binding,arg)
        if kind == "synonym":
            return [_ids(ctx),ctx["confirmed"]["assetIds"]]
        if kind == "missing_rule":
            return next(iter(ctx["blockers"]),None)
        return _ids(ctx)
    if kind == "sql":
        refs = check_references(_projection(binding,"context",tables),arg,"maxcompute",frozenset())
        return sorted(refs) if refs else []
    if kind == "dimension":
        table = next(t for t in tables if t.asset_id == arg[0])
        ctx = core.build_task_context(AuthzContext.system(),row["question"],table_names=(table.full_name,),
                                      dimensions=(arg[1],))
        return (ctx["dimensionLinks"][0]["assetId"] if ctx["dimensionLinks"]
                else next((g["code"] for g in ctx["blockingGaps"] if g["code"]=="DIMENSION_UNRESOLVED"),None))
    if kind == "time":
        ctx = core.build_task_context(AuthzContext.system(),row["question"],time_values=(arg,))
        return [ctx["time"]["defaultParameter"],ctx["time"]["actualLatestKnown"]]
    if kind == "role":
        return _role(tables,arg)
    if kind in {"authorization","lifecycle"}:
        return _lifecycle(tables,arg)
    if kind == "pair":
        result = complex_results.get(arg)
        if not result:
            return None
        if not result["passed"]:
            return "assertion_failed"
        return [result["referenceRows"][0][0],result["variantRows"][0][0]]
    if kind == "diagnosis":
        result = complex_results[arg]
        return [result["grade"], *result["codes"]] if result["passed"] else []
    if kind == "naming":
        return development.check_naming(arg, roots={"cust"})["unknownRoots"]
    if kind == "ddl":
        draft = development.generate_ddl(arg,[{"name":"account_id","type":"string"},
            {"name":"balance","type":"decimal(20,2)"}],partition_key="dt",grain_keys=["account_id"])
        return draft["sql"] if draft["requiresApproval"] and not draft["execution_allowed"] else ""
    if kind == "etl":
        draft = development.generate_etl("demo.deposit_account",arg,[{"source":"balance","target":"balance"}],
                                          {"balance","dt"},source_partition="dt",target_partition="dt")
        return [draft["sourcePeriodField"],draft["targetPartitionField"],draft["execution_allowed"]]
    if kind == "dq":
        draft = development.generate_dq_checks("demo.deposit_account",{"dt","product_type","balance"},
                                               required_columns=[arg],period_field="dt")
        return [c["rule"] for c in draft["checks"]] if not draft["execution_allowed"] else []
    raise ValueError("Unknown structural probe")


def evaluate_metadata_tasks(specs, fixture, assets, complex_fixture, *, with_synthetic=False):
    baseline, added = fixture["baseline"], fixture["additional"]
    if (len(specs) != 30 or set(baseline) != {s["id"] for s in specs}
            or len(set(baseline) | {x["id"] for x in added}) != 50
            or Counter(x["category"] for x in added) != {"角色":6,"权限":4,"关联及时间":4,"歧义":3,"取消恢复":3}):
        raise ValueError("Task IDs or category quotas do not match the frozen benchmark")
    rows = [{**s, **baseline[s["id"]]} for s in specs] + added
    tables = _tables(assets)
    core = Agent3Core(metadata=InMemoryMetadataProvider(tables),semantics=SemanticRegistry(()))
    pairs = {r["input"] for r in rows if r["probe"] == "pair"}
    if not pairs.issubset({p["id"] for p in complex_fixture["syntheticPairs"]}):
        raise ValueError("Missing synthetic case")
    selected = {r["input"] for r in rows if r["probe"] == "diagnosis"}
    p2 = evaluate_complex_sql({
        "staticCases": [x for x in complex_fixture["staticCases"] if x["id"] in selected],
        "syntheticPairs": [x for x in complex_fixture["syntheticPairs"] if x["id"] in pairs and with_synthetic],
    })
    complex_results = {r["id"]:r for r in p2["staticCases"] + p2["syntheticPairs"]}
    results, categories, dimensions = [], {}, {}
    for row in rows:
        kind, expected = row["probe"], row["expect"]
        got = _probe(row,core,tables,complex_results)
        if kind == "pair" and not with_synthetic:
            status = "not_run"
        else:
            if kind == "sql":
                passed = got == sorted(expected)
            elif kind in {"retrieval","ddl"}:
                passed = all(item in got for item in expected)
            elif kind == "diagnosis":
                passed = expected in got
            else:
                passed = got == expected
            status = "passed" if passed else "failed"
        dimension = _DIMENSIONS.get(kind,"draftEvidence")
        if kind == "dimension" and expected != "DIMENSION_UNRESOLVED":
            dimension = "correctBinding"
        for stats, key in ((categories,row["category"]), (dimensions,dimension)):
            stats.setdefault(key,{"passed":0,"failed":0,"not_run":0})[status] += 1
        results.append({"id":row["id"],"category":row["category"],"dimension":dimension,"probe":kind,
            "split":row.get("split","development"),"status":status,"observed":got,"expected":expected,
            "manual":"not_run"})
    return {"syntheticOnly":True,"productionExecution":False,"modelInvoked":False,"blindTest":False,
            "scope":"局部断言。角色、撤销和恢复使用合成宿主。静态检查使用预写 SQL，未测模型生成。",
            "manual":{"assessed":0,"pending":len(rows)},"categories":categories,"dimensions":dimensions,
            "uniqueSyntheticPairsRun":len(p2["syntheticPairs"]),"cases":results}
