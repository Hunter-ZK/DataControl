"""Metadata-only release checks. No model, production credentials or external service."""
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from backend.app.api.agent import BoundTable, resolve_binding
from backend.app.core import agent_policy, work_queue
from backend.app.db.agent_policy_models import AgentClassification as Classification, AgentToolGrant as Grant
from backend.app.db.guidance_models import GuidanceRun
from backend.app.db.models import Dataset
from backend.app.db.organization_models import Department, AssetScope
from backend.tests.test_scoped_guidance import pilot, directory, session_factory, ask  # noqa: F401

ROOT = "/api/v1/scoped/"
DAY = "2026-11-30"


@pytest.fixture
def assistant(pilot, monkeypatch):  # noqa: F811
    client, factory, ids = pilot
    monkeypatch.setenv("DATACONTROL_AGENT_V2", "1")
    monkeypatch.setenv("DATACONTROL_SCOPED_WORK", "1")
    with factory.begin() as db:
        db.add(Department(id="b2", tenant_id="b", name="Technology"))
        db.flush()
        db.get(AssetScope, "hidden-111").department_id = "b2"
        db.flush()
        agent_policy.seed_demo(db, ["visible-000", "hidden-101", "hidden-110", "hidden-111"])
    return client, factory, ids


def test_two_by_two_roles_precede_search_count_and_history(assistant):
    client, factory, ids = assistant
    endpoint = ROOT + "agent/work-assets"
    result = client.get(endpoint).json()
    assert result["total"] == 1 and result["data"][0]["assetId"] == "visible-000"
    for hidden in ("hidden-101", "hidden-110", "hidden-111", "visible-001"):
        assert client.get(endpoint + "/" + hidden).status_code == 404
    assert client.get(endpoint + "?q=hidden-only").json()["total"] == 0
    assert client.get(ROOT + "datasets").json()["total"] == 100
    status = client.get(ROOT + "guidance/status").json()["data"]
    assert status["model"] is False and len(status["profiles"]) == 6
    first = ask(client, itemId=ids["monthly"])
    url = ROOT + "guidance/" + first["id"]
    perspectives = set()
    for profile in status["profiles"]:
        answer = client.get(url, params={"profile": profile["key"]}).json()["data"]
        assert answer["evidence"] == first["evidence"] and not answer["sqlExecuted"]
        perspectives.add(tuple(answer["perspective"]["lines"]))
    assert len(perspectives) == 6
    with factory.begin() as db:
        grant = db.get(Grant, ("a", "a1", 1))
        grant.tools = "guidance"
        grant.revision = str(uuid4())
    assert client.get(url).status_code == 409
    answer = ask(client, itemId=ids["monthly"], profile="developer")
    assert "client_region" not in str(answer) and "source0" not in str(answer)
    assert client.get(ROOT + "agent/report-items", params={"period": DAY, "q": "client_region"}).json()["total"] == 0
    assert client.get(endpoint).status_code == 403
    with factory.begin() as db:
        grant = db.get(Grant, ("a", "a1", 1))
        grant.tools = ",".join(agent_policy.TOOLS)
        grant.revision = str(uuid4())
    assert client.get(url).status_code == 409


def test_binding_and_content_rejected_before_persistence(assistant):
    client, factory, ids = assistant
    for key, value in [("itemVersionId", "wrong"), ("question", "请给出实际金额"),
                       ("question", "客户明细"), ("profile", "unknown"), ("query", "password=synthetic")]:
        response = client.post(ROOT + "guidance", json={"requestKey": str(uuid4()), "period": DAY,
                               "itemId": ids["monthly"], key: value})
        assert response.status_code in (409, 422) and value not in response.text
    with factory.begin() as db:
        assert db.scalar(select(GuidanceRun.id)) is None
        item = db.get(Classification, ("a", "a1", "visible-000", "visible-000-1"))
        item.level = "restricted"
        item.revision = str(uuid4())
    assert client.get(ROOT + "agent/report-items", params={"period": DAY, "q": "client_region"}).json()["total"] == 0
    assert "client_region" not in client.get(ROOT + "agent/work-assets/visible-000").text
    assert client.get("/api/v1/agent/conversations").status_code == 403


def test_draft_rechecked_after_grant_change_and_regrant(assistant):
    client, factory, ids = assistant
    body = dict(requestKey=str(uuid4()), datasetId="visible-000", kind="extraction",
                fields=["client_region"], question="定位字段")
    created = client.post(ROOT + "work", json=body)
    assert created.status_code == 201, created.text
    assert work_queue.run_once(factory) == "awaiting_review"
    url = ROOT + "work/" + created.json()["data"]["id"]
    verified = client.get(url).json()["data"]
    assert verified["result"]["sqlExecuted"] is False and "client_region" in verified["result"]["sql"]
    with factory.begin() as db:
        grant = db.get(Grant, ("a", "a1", 1))
        grant.tools = "guidance,technical,task,sql_validate"
        grant.revision = str(uuid4())
    assert client.get(url).status_code == 404
    assert client.get(ROOT + "work").json()["data"] == []
    with factory.begin() as db:
        grant = db.get(Grant, ("a", "a1", 1))
        grant.tools = ",".join(agent_policy.TOOLS)
        grant.revision = str(uuid4())
    stale = client.get(url).json()["data"]
    assert stale["status"] == "stale" and not stale["result"] and not stale["fields"]


def test_standard_binding_cannot_be_changed_by_client(assistant):
    _, factory, _ = assistant
    with factory.begin() as db:
        db.add(Dataset(asset_id="std", table_name="monthly", biz_name="月报", workspace_code="w",
                       layer_code="ADS", catalog_code="test"))
        db.flush()
        context = dict(assetId="std", tableName="monthly", period=DAY)
        ref = BoundTable(type="TABLE", id="std", period=DAY)
        assert resolve_binding(db, context, [ref])[0]["period"] == DAY
        for refs in ([], [BoundTable(type="TABLE", id="std", period="2026-10-31")],
                     [BoundTable(type="TABLE", id="visible-000", period=DAY)]):
            with pytest.raises(HTTPException):
                resolve_binding(db, context, refs)


def test_work_switch_has_its_own_capabilities(assistant, monkeypatch):
    client, _, _ = assistant
    monkeypatch.setenv("DATACONTROL_SCOPED_GUIDANCE", "0")
    data = client.get(ROOT + "guidance/status").json()["data"]
    assert not data["available"] and data["work"] and not data["profiles"] and not data["tools"]
    assert {"task", "technical", "sql_validate"} <= set(data["capabilities"])
    assert "guidance" not in data["capabilities"]
    assert client.get(ROOT + "agent/report-items?period=" + DAY).status_code == 403
    assert client.get(ROOT + "agent/work-assets").json()["total"] == 1


def test_pre_upgrade_reference_does_not_inherit_a_new_grant(assistant):
    client, factory, ids = assistant
    answer = ask(client, itemId=ids["monthly"])
    with factory.begin() as db:
        import json
        run = db.get(GuidanceRun, answer["id"])
        run.references_json = json.dumps([{k: v for k, v in r.items() if k in {"item", "version"}}
                                          for r in json.loads(run.references_json)])
    assert client.get(ROOT + "guidance/" + answer["id"]).status_code == 409
    assert not client.get(ROOT + "guidance").json()["data"]
    with factory() as db:
        assert db.get(GuidanceRun, answer["id"]) is not None
