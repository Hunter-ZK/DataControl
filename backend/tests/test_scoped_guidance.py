"""One synthetic report, real auth sessions, scoped evidence and version invalidation."""
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

import backend.app.main as main
from backend.app.api import scoped_guidance
from backend.app.core import guidance
from backend.app.db.guidance_models import GuidanceRun
from backend.app.db.models import User
from backend.app.db.organization_models import Membership, RoleBinding
from backend.app.db.report_models import ReportVersion
from backend.tests.test_scoped_field_lookup import directory, session_factory  # noqa: F401
from backend.tests.test_scoped_reports import seed_report_demo

ROOT = "/api/v1/scoped/guidance"


def seed_scenario(db, password_hash=None):
    for i, role in enumerate(("AUTHOR", "REVIEWER", "PUBLISHER"), 2):
        db.add(User(id=i, username=role.lower(), role="SCOPED", display_name=role,
                    status="ENABLED", password_hash=password_hash))
        db.flush()
        db.add(Membership(user_id=i, tenant_id="a"))
        for code in (role, "BASIC"):
            db.add(RoleBinding(id=role + code, user_id=i, tenant_id="a", role_code=code, department_id="a1"))
    db.add(RoleBinding(id="guidance", user_id=1, tenant_id="a", role_code="AGENT", department_id="a1"))
    rows = seed_report_demo(db, "a", "a1", "visible-000", "org_region", "client_region", 2, 3, 4)
    db.commit()
    return rows


@pytest.fixture
def pilot(directory, monkeypatch):  # noqa: F811
    client, factory = directory
    monkeypatch.setenv("DATACONTROL_SCOPED_GUIDANCE", "1")
    monkeypatch.setattr(scoped_guidance, "SessionLocal", factory)
    with factory() as db:
        ids = seed_scenario(db)
    return client, factory, ids


def ask(client, **kwargs):
    response = client.post(ROOT, json={"period": "2026-11-30", "requestKey": str(uuid4()), **kwargs})
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_ambiguity_requires_a_matching_choice_and_version(pilot):
    client, factory, ids = pilot
    answer = ask(client, question="请问地区贷款余额的口径是什么？")
    assert len(answer["choices"]) == 2 and not answer["evidence"]
    url = ROOT + "/" + answer["id"]
    body = dict(requestKey=str(uuid4()), revision=1, itemId=ids["monthly"])
    for mutation in ({"revision": 5}, {"itemId": "unknown"}):
        assert client.post(url + "/decisions", json={**body, **mutation}).status_code == 409
    for _ in range(2):
        data = client.post(url + "/decisions", json=body).json()["data"]
        assert data["revision"] == 2 and "客户所在地" in data["summary"]
    assert client.post(url + "/decisions", json={**body, "itemId": ids["quarterly"]}).status_code == 409
    assert "地区贷款余额" not in client.get(ROOT).text
    with factory() as db:
        assert "贷款" not in db.get(GuidanceRun, answer["id"]).references_json
    assert client.delete(url).json()["data"]["auditRetained"]
    assert client.get(url).status_code == 404


def test_tools_match_the_portal_and_reject_untrusted_requests(pilot):
    client, _, ids = pilot
    item = ids["monthly"]
    assert client.get(ROOT + "/status").json()["data"]["available"]
    for intent, (name, _) in guidance.TOOLS.items():
        extra = {"rightPeriod": "2026-09-30"} if intent == "compare" else {}
        answer = ask(client, itemId=item, intent=intent, **extra)
        row = answer["evidence"][0]
        assert answer["tool"] == name and row["columnName"] == "client_region"
        assert row["citation"] and row["version"] == 2 and answer["sqlExecuted"] is False
        if intent == "compare":
            assert not answer["comparable"] and answer["evidence"][1]["version"] == 1
        if intent == "impact":
            assert len(answer["related"]) == 2
    assert ask(client, itemId=item, rightId=ids["quarterly"], period="2026-09-30")["comparable"]
    request = dict(requestKey=str(uuid4()), itemId=item, period="2026-09-30")
    for change in ({"question": "余额是多少"}, {"tenantId": "b"}, {"userId": 1}):
        assert client.post(ROOT, json={**request, **change}).status_code == 422
    assert ask(client, **request)["id"] == ask(client, **request)["id"]
    assert client.post(ROOT, json={**request, "question": "字段"}).status_code == 409


def test_replay_after_withdrawal_or_revocation(pilot, monkeypatch):
    client, factory, ids = pilot
    url = ROOT + "/" + ask(client, itemId=ids["monthly"])["id"]
    assert client.post(url + "/assist").status_code == 404
    monkeypatch.setattr(main.app.state, "guidance_bridge", lambda tool, current: "invented", raising=False)
    assert client.post(url + "/assist").status_code == 409

    def bridge(tool, current):
        assert current()["tool"] == tool
        with factory() as db:
            row = db.scalar(select(ReportVersion).filter_by(item_id=ids["monthly"], version=2))
            row.withdrawn_at = datetime.now(UTC).replace(tzinfo=None)
            row.status = "WITHDRAWN"
            db.commit()
        return "summary"

    main.app.state.guidance_bridge = bridge
    assert client.post(url + "/assist").status_code == 409
    assert client.get(url).status_code == 409
    with factory() as db:
        db.delete(db.get(RoleBinding, "guidance"))
        db.commit()
    assert client.get(url).status_code == 403
    assert not client.get(ROOT + "/status").json()["data"]["available"]
    monkeypatch.delenv("DATACONTROL_SCOPED_GUIDANCE")
    assert client.get(ROOT).status_code == 404


def test_rollout_limits_are_intersections_and_apply_to_old_answers(pilot, monkeypatch):
    client, _, ids = pilot
    url = ROOT + "/" + ask(client, itemId=ids["monthly"])["id"]
    monkeypatch.setenv("DATACONTROL_SCOPED_WORK", "1")
    monkeypatch.setenv("DATACONTROL_WORK_COHORT", '[["a","a2"]]')
    for config in ('[["b","a1"]]', '[["a","a2"]]', 'null', 'invalid', '[]'):
        monkeypatch.setenv("DATACONTROL_GUIDANCE_COHORT", config)
        assert client.get(url).status_code == 403
        assert client.get("/api/v1/scoped/work").status_code == 403
        assert not client.get(ROOT + "/status").json()["data"]["work"]
    monkeypatch.setenv("DATACONTROL_GUIDANCE_COHORT", '[["a","a1"]]')
    assert client.get(url).status_code == 200
    grants = client.get("/api/v1/scoped/permissions").json()["data"]["grants"]
    assert [g["departmentId"] for g in grants if g["permission"] == "agent:use" and g["implemented"]] == ["a1"]
    monkeypatch.delenv("DATACONTROL_GUIDANCE_COHORT")
    monkeypatch.setattr(guidance.access_policy, "ENV", "staging")
    assert not guidance.policy.trial_departments("a", {"a1"}, "GUIDANCE")


def test_equivalent_source_questions_and_policy_dates(pilot):
    client, _, ids = pilot
    expected = {ids["monthly"], ids["quarterly"]}
    for suffix in ("来自哪个表", "的来源表是哪个", "从哪一张表取数", "的源表是什么", "的来源字段是什么"):
        answer = ask(client, question="请问地区贷款余额" + suffix + "？")
        assert answer["intent"] == "mapping" and answer["state"] == "clarify"
        assert {c["itemId"] for c in answer["choices"]} == expected
        assert all(c["validFrom"] and c["position"] for c in answer["choices"])
    for suffix in ("的制度从哪天开始执行", "的制度何时生效", "的口径适用期", "制度执行日期是什么"):
        answer = ask(client, question="地区贷款余额" + suffix)
        assert answer["intent"] == "source" and answer["state"] == "clarify"
        assert {c["itemId"] for c in answer["choices"]} == expected
    bound = ask(client, itemId=ids["monthly"], question="制度从哪天开始执行？")
    assert "2026-11-01" in bound["summary"] and bound["evidence"][0]["sourceClause"] in bound["notes"][0]
    for question in ("执行查询", "制度从哪天开始执行？再执行 SQL", "运行查询", "地区贷款余额有多少",
                     "请查真实贷款余额金额", "实际值", "执行日期是什么？再给出金额"):
        for key in ("question", "query"):
            res = client.post(ROOT, json={"requestKey": str(uuid4()), "intent": "source",
                                         "period": "2026-11-30", "itemId": ids["monthly"], key: question})
            assert res.status_code == 422


def test_clarification_recovers_lost_receipt_and_revalidates(pilot):
    client, factory, ids = pilot
    answer = ask(client, question="地区贷款余额来源表是哪个")
    url = ROOT + "/" + answer["id"] + "/decisions"
    body = {"requestKey": str(uuid4()), "revision": answer["revision"], "itemId": ids["monthly"]}
    first = client.post(url, json=body).json()["data"]
    again = {**body, "requestKey": str(uuid4())}
    assert client.post(url, json=again).json()["data"] == first
    assert client.post(url, json={**again, "revision": 5}).status_code == 409
    assert client.post(url, json={**again, "itemId": ids["quarterly"]}).status_code == 409
    with factory() as db:
        row = db.scalar(select(ReportVersion).filter_by(item_id=ids["monthly"], version=2))
        row.withdrawn_at = datetime.now(UTC).replace(tzinfo=None)
        row.status = "WITHDRAWN"
        db.commit()
    assert client.post(url, json=again).status_code == 409
    with factory() as db:
        db.delete(db.get(RoleBinding, "guidance"))
        db.commit()
    assert client.post(url, json=body).status_code == 403
