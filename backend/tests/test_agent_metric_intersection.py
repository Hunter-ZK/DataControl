"""Synthetic two-department case. Only the first department has granted Agent use."""

# ruff: noqa: F811,F401
from sqlalchemy import select
from backend.tests.test_scoped_metrics import (
    users,
    directory,
    factory,
    spec,
    ok,
    publish,
    change,
    read,
    ADMIN,
    SEP,
)
from backend.app.core import agent_policy
from backend.app.db.models import User, Dataset
from backend.app.db.organization_models import RoleBinding
from backend.app.db.agent_policy_models import AgentClassification


def test_agent_metric_intersection(users, factory, monkeypatch):
    for key in (
        "DATACONTROL_SCOPED_GUIDANCE",
        "DATACONTROL_AGENT_V2",
        "DATACONTROL_SCOPED_METRICS",
    ):
        monkeypatch.setenv(key, "1")
    with factory.begin() as db:
        people = {u.username.removeprefix("reports_"): u.id for u in db.scalars(select(User))}
        db.get(Dataset, "a2").layer_code = "ADS"
        for who, role, dept in [
            ("reader", "AGENT", "a1"),
            ("reader", "BASIC", "a2"),
            ("review", "REVIEWER", "a2"),
            ("publish", "PUBLISHER", "a2"),
            ("review", "BASIC", "a2"),
            ("publish", "BASIC", "a2"),
        ]:
            db.add(
                RoleBinding(
                    id=who + dept + role,
                    user_id=people[who],
                    tenant_id="reports-a",
                    department_id=dept,
                    role_code=role,
                )
            )
        agent_policy.seed_demo(db, ["a1", "a2"])
    publish(users, spec())
    result = spec()["results"][0] | dict(
        datasetId="a2", columnId="a2org", formCode="Z99", itemCode="SEPARATE"
    )
    other = spec("ONLY_SECOND", name="独立部门口径", topic="次部门专题", results=[result])
    row = ok(users["hidden_admin"].post(ADMIN, json=dict(departmentId="a2", spec=other)))
    for action, who in [("submit", "hidden"), ("approve", "review"), ("publish", "publish")]:
        row = ok(change(users, row, action, who))
    direct = read(users)
    assert {item["code"] for item in direct} == {"LOAN", "ONLY_SECOND"}
    c = users["reader"]
    base = "/api/v1/scoped/agent/metrics"
    visible = c.get(base, params=dict(period=SEP)).json()
    assert visible["total"] == 1 and visible["data"][0]["code"] == "LOAN"
    assert "次部门专题" not in str(visible)
    assert c.get(base, params=dict(q="ONLY_SECOND", period=SEP)).json()["total"] == 0
    hidden = next(x for x in direct if x["code"] == "ONLY_SECOND")
    path = base + "/" + hidden["id"]
    assert c.get(path, params={"period": SEP}).status_code == 404
    need = dict(
        versionId=hidden["versionId"],
        period=SEP,
        frequency="MONTH",
        unit="万元",
        dimensions=["地区"],
        geography="机构所在地",
    )
    assert c.post(path + "/assess", json=need).status_code == 404
    item = visible["data"][0]
    assert (
        c.post(
            base + "/" + item["id"] + "/assess", json=need | dict(versionId=item["versionId"])
        ).status_code
        == 200
    )
    with factory.begin() as db:
        db.get(AgentClassification, ("reports-a", "a1", "a1", "a1org")).level = "unclassified"
    assert c.get(base, params=dict(period=SEP)).json()["total"] == 0
    assert c.get(base + "/" + item["id"], params={"period": SEP}).status_code == 404
    assert len(read(users)) == 2
