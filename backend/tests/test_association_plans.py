"""End-to-end synthetic checks of scope, plans, history and one bounded correction."""
from copy import deepcopy
from datetime import timedelta
import json

from backend.app.core import auth_sessions
from backend.app.core.association_plan import Plan, compile_plan
from backend.app.db.agent_policy_models import AgentClassification, AgentToolGrant
from backend.app.db.application_models import KnowledgeEpoch
from backend.app.db.guidance_models import GuidanceRun
from backend.app.db.metadata_contract_models import MetadataContract
from backend.tests import test_metadata_contracts as fixture
from backend.tests.test_metadata_contracts import DAY, READ, get

pilot, seeded = fixture.pilot, fixture.seeded

PLANS = "/api/v1/scoped/agent/plans"


def example(c):
    data = get(c.get(READ + "/demo-green?period=" + DAY))
    contract, relation = data["contract"], data["relations"][0]
    request = dict(period=DAY, datasetId="demo-green", contractId=contract["id"],
                   relationId=relation["id"], profile="developer",
                   fieldIds=contract["keys"], targetFieldIds=relation["targetContract"]["keys"])
    return data, request


def test_restore_review_and_one_mechanical_change(pilot):
    c, factory, _ = pilot
    data, body = example(c)
    plan = get(c.post(PLANS, json=body))
    assert plan["status"] == "ready" and all(x["status"] == "passed" for x in plan["checks"])
    assert not plan["sqlExecuted"] and "LEFT JOIN" in plan["sql"] and plan["sql"].count(DAY) == 2
    path = PLANS + "/" + plan["id"]
    assert get(c.get(PLANS))[0]["id"] == plan["id"]
    assert get(c.get(path)) == plan
    with factory() as db:
        row = db.get(GuidanceRun, plan["id"])
        assert "SELECT" not in row.references_json and plan["receipt"] not in row.references_json
        state = json.loads(row.references_json)
        assert len(state["evidence"]) == 3 and state["grainKeys"][0] == data["contract"]["keys"]
    proof = {"receipt": plan["receipt"]}
    assert c.post(path + "/copy", json={"receipt": "0" * 64}).status_code == 409
    assert get(c.post(path + "/copy", json=proof)) == plan
    assert c.post(path + "/repair", json=proof | {"action": "edit"}).status_code == 422
    fixed = get(c.post(path + "/repair", json=proof | {"action": "normalize"}))
    assert fixed["normalized"] and fixed["receipt"] != plan["receipt"] and fixed == get(c.get(path))
    assert c.post(path + "/copy", json=proof).status_code == 409
    proof["receipt"] = fixed["receipt"]
    assert c.post(path + "/repair", json=proof | {"action": "normalize"}).status_code == 409
    assert get(c.post(path + "/copy", json=proof)) == fixed


def test_explicit_time_and_registered_measure_only(pilot):
    c, _, _ = pilot
    data, body = example(c)
    a = data["contract"]
    for bad in ({"period": 0}, {"period": "2026-02-29"}, {"sql": "untrusted"}, {"mode": "run"}, {"rows": []}):
        assert c.post(PLANS, json=body | bad).status_code == 422
    for mode in ("distinct", "snapshot", "quarter_end"):
        metric = a["distinctKeys" if mode == "distinct" else "snapshotMeasures"][0]
        request = body | dict(mode=mode, metricFieldId=metric, fieldIds=[], targetFieldIds=[])
        if mode == "quarter_end":
            denied = get(c.post(PLANS, json=request))
            assert denied["status"] == "blocked" and "sql" not in denied and "receipt" not in denied
            request["period"] = "2026-09-30"
        plan = get(c.post(PLANS, json=request))
        assert plan["status"] == "ready" and not plan["sqlExecuted"] and "SUM(" not in plan["sql"]
        assert ("COUNT(DISTINCT" in plan["sql"]) == (mode == "distinct")
        blocked = get(c.post(PLANS, json=request | {"metricFieldId": a["businessDate"]}))
        assert blocked["status"] == "blocked" and "sql" not in blocked and "receipt" not in blocked


def test_incomplete_or_ambiguous_relationship_never_returns_sql(pilot):
    c, _, _ = pilot
    data, body = example(c)
    relation = data["relations"][0]
    request = Plan.model_validate(body)
    one_to_many = relation | {"cardinality": "many_to_many"}
    assert compile_plan(request, data, relation | {"cardinality": "many_to_one"})["status"] == "ready"
    for bad in (one_to_many, relation | {"pairs": relation["pairs"][:-1]},
                relation | {"aggregateSide": "right"}, relation | {"status": "revoked"},
                relation | {"validTo": DAY}, relation | {"source": ""},
                relation | {"targetContract": relation["targetContract"] | {"unique": False}},
                relation | {"targetContract": relation["targetContract"] | {"partitionState": "unknown"}},
                relation | {"target": relation["target"] | {"departmentId": "b1"}}):
        reply = compile_plan(request, data, bad)
        assert reply["status"] == "blocked" and "sql" not in reply
    invalid = deepcopy(data)
    invalid["asset"]["tableName"] = "unsupported name"
    assert "sql" not in compile_plan(request, invalid, relation)


def test_revoke_epoch_ownership_expiry_and_feature_gate(pilot, monkeypatch):
    c, factory, actor = pilot
    _, body = example(c)
    plan = get(c.post(PLANS, json=body))
    path = PLANS + "/" + plan["id"]
    actor[0] = "manager"
    assert c.get(path).status_code == 403
    actor[0] = "reader"
    monkeypatch.setenv("DATACONTROL_METADATA_CONTRACTS", "0")
    assert c.get(path).status_code == 404 and c.post(PLANS, json=body).status_code == 404
    monkeypatch.setenv("DATACONTROL_METADATA_CONTRACTS", "1")
    with factory.begin() as db:
        db.get(KnowledgeEpoch, 1).revision += 1
    assert c.get(path).status_code == 409 and not get(c.get(PLANS))
    assert c.post(path + "/copy", json={"receipt": plan["receipt"]}).status_code == 409
    fresh = get(c.post(PLANS, json=body))
    with factory.begin() as db:
        db.get(GuidanceRun, fresh["id"]).expires_at = auth_sessions.now() - timedelta(seconds=1)
    assert c.get(PLANS + "/" + fresh["id"]).status_code == 404
    another = get(c.post(PLANS, json=body))
    with factory.begin() as db:
        db.get(MetadataContract, body["relationId"]).status = "revoked"
    assert c.get(PLANS + "/" + another["id"]).status_code == 409
    assert not get(c.get(PLANS))


def test_field_and_operation_revocation_apply_to_every_delivery(pilot):
    c, factory, _ = pilot
    _, body = example(c)
    plan = get(c.post(PLANS, json=body))
    path = PLANS + "/" + plan["id"]
    with factory.begin() as db:
        uid = db.get(GuidanceRun, plan["id"]).user_id
        db.get(AgentClassification, ("a", "a1", "demo-green-daily", body["targetFieldIds"][0])).level = "restricted"
    for response in (c.get(path), c.post(path + "/copy", json={"receipt": plan["receipt"]}),
                     c.post(path + "/repair", json={"receipt": plan["receipt"], "action": "normalize"})):
        assert response.status_code == 409 and "SELECT" not in response.text
    assert not get(c.get(PLANS))
    with factory.begin() as db:
        grant = db.get(AgentToolGrant, ("a", "a1", uid))
        grant.tools = ",".join(t for t in grant.tools.split(",") if t != "sql_validate")
    assert c.get(PLANS).status_code == 403 and c.post(PLANS, json=body).status_code == 403


def test_only_dictionary_identifiers_are_saved_and_profile_does_not_grant_access(pilot):
    c, factory, _ = pilot
    _, body = example(c)
    for change in ({"fieldIds": ["unlisted"]}, {"targetFieldIds": body["fieldIds"]},
                   {"metricFieldId": "unlisted"}):
        assert c.post(PLANS, json=body | change).status_code == 409
    with factory() as db:
        assert not db.query(GuidanceRun).filter_by(intent="association_plan").count()
    rows = [get(c.post(PLANS, json=body | {"profile": profile}))
            for profile in ("business", "developer", "manager", "report", "auditor", "governance")]
    assert len({row["summary"] for row in rows}) == 6
    assert len({row["sql"] for row in rows}) == 1


def test_extra_day_predicate_and_dated_dimension_still_require_every_declared_key(pilot):
    c, _, _ = pilot
    data, body = example(c)
    request = Plan.model_validate(body)
    link = data["relations"][0]
    left, right = data["contract"], link["targetContract"]
    for side in (left, right):
        side["keys"] = [key for key in side["keys"] if key != side["businessDate"]]
    assert compile_plan(request, data, link)["status"] == "ready"
    right.update(tableType="dimension", snapshotCycle="none", snapshotMeasures=[])
    assert compile_plan(request, data, link)["status"] == "ready"
    for missing in (right["businessDate"], right["keys"][0]):
        pairs = [pair for pair in link["pairs"] if pair["right"] != missing]
        assert "sql" not in compile_plan(request, data, link | {"pairs": pairs})
    for invalid in ({"businessDate": None}, {"partitionState": "unknown"}, {"tableType": "history"},
                    {"unique": False}, {"keys": []}):
        assert "sql" not in compile_plan(request, data, link | {"targetContract": right | invalid})


def test_all_32_approved_pairs_survive_compilation_and_normalization(pilot):
    c, _, _ = pilot
    data, body = example(c)
    link = data["relations"][0]
    for i in range(len(link["pairs"]), 32):
        role = f"维度{i}"
        pair = {"left": f"left-{i}", "right": f"right-{i}", "role": role}
        link["pairs"].append(pair)
        for key, asset, spec in (("left", data["asset"], data["contract"]),
                                 ("right", link["target"], link["targetContract"])):
            asset["fields"].append({"id": pair[key], "type": "STRING", "name": f"dim_{i}"})
            spec["keys"].append(pair[key])
            spec["roles"][pair[key]] = role
    request = Plan.model_validate(body)
    assert len(request.fieldIds) == len(request.targetFieldIds) == 32
    for repair in (False, True):
        result = compile_plan(request, data, link, repair=repair)
        assert result["status"] == "ready" and not result["sqlExecuted"]
        assert "dim_31" in result["sql"]
    assert "sql" not in compile_plan(request, data, link | {"pairs": link["pairs"][:-1]})
    extra = dict(link["pairs"][0], role="多余字段")
    assert "sql" not in compile_plan(request, data, link | {"pairs": [*link["pairs"], extra]})
    assert c.post(PLANS, json=body | {"fieldIds": body["fieldIds"] + ["overflow"]}).status_code == 422


def test_compose_only_reviewed_plans_and_recheck_both_receipts(pilot, monkeypatch):
    c, factory, actor = pilot
    path = PLANS+"/compose"
    actor[0] = "manager"
    candidate = next(v for v in get(c.get(fixture.ADMIN))["candidates"] if v.get("templateId"))
    submitted = get(c.post(fixture.ADMIN+"/joins", json=fixture.proposed(candidate)))
    actor[0] = "policy_checker"
    get(c.post(fixture.ADMIN+"/decisions", json={"ids": [submitted["id"]], "action": "approve"}))
    actor[0] = "reader"
    period = "2026-09-30"
    view = get(c.get(READ+"/demo-green?period="+period))
    sources = []
    for rel in view["relations"]:
        request = dict(period=period, datasetId="demo-green", contractId=view["contract"]["id"],
                       relationId=rel["id"], profile="developer", fieldIds=view["contract"]["keys"],
                       targetFieldIds=rel["targetContract"]["keys"])
        result = get(c.post(PLANS, json=request))
        sources.append({"id": result["id"], "receipt": result["receipt"]})
    body = dict(sources=sources)
    assert c.post(path, json=body).status_code == 404
    monkeypatch.setenv("DATACONTROL_SCOPED_COMPOSE", "1")
    assert c.post(path, json=body | {"sql": "untrusted"}).status_code == 422
    assert c.post(path, json={"sources": [sources[0], sources[0]]}).status_code == 409
    result = get(c.post(path, json=body))
    assert result["topology"] == "shared_source" and not result["sqlExecuted"]
    assert result["sql"].count("LEFT JOIN") == 2 and result["sql"].count(period) == 3
    assert c.post(path, json=body | {"previewReceipt": "0"*64}).status_code == 409
    copy = body | {"previewReceipt": result["receipt"]}
    assert get(c.post(path, json=copy)) == result
    with factory.begin() as db:
        db.get(MetadataContract, submitted["id"]).status = "revoked"
    denied = c.post(path, json=copy)
    assert denied.status_code == 409 and "SELECT" not in denied.text


def test_chain_keeps_middle_date_on_join_and_refuses_incompatible_sources():
    import pytest
    from backend.app.core.plan_composition import compose, Incompatible
    def pair(a, b):
        return {"sql": f"""SELECT l.id AS l_id, r.id AS r_id FROM {a} AS l
        LEFT JOIN {b} AS r ON l.id = r.id AND l.dt = r.dt AND r.dt = CAST('2026-09-30' AS DATE)
        WHERE l.dt = CAST('2026-09-30' AS DATE)""", "evidence":[]}

    def state(a, b):
        return {"request":{"mode":"fields", "period":"2026-09-30", "profile":"developer"},
                "evidence":[{"id":key,"version":1} for key in (a,b)]}
    source = [pair("aa","bb"),pair("bb","cc")]
    states = [state("aa","bb"),state("bb","cc")]
    result = compose(source, states)
    assert result["topology"] == "chain" and result["sql"].split("WHERE")[1].count("CAST") == 1
    for x, y in (("bb","aa"), ("zz","cc"), ("aa","bb")):
        with pytest.raises(Incompatible):
            compose(source, [states[0],state(x,y)])
    for name, value in (("profile","business"), ("period",DAY), ("mode","distinct")):
        other = deepcopy(states)
        other[1]["request"][name] = value
        with pytest.raises(Incompatible):
            compose(source, other)
