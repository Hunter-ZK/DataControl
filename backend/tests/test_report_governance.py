"""Historical feedback and replacement of an off-boarded report editor."""
from contextlib import closing
from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.core import auth_sessions
from backend.app.db.models import User
from backend.app.db.organization_models import RoleBinding
from backend.app.db.report_models import ReportIssueEvent, ReportTransfer, ReportVersion
from backend.tests.test_scoped_reports import (
    ADMIN, NOV, PORTAL, SEP, _act, _draft, _get, _post, directory, factory,  # noqa: F401
)
from scripts import native_operations as ops


def _ids(sessions):
    with sessions() as db:
        return {name.removeprefix("reports_"): uid for name, uid in db.execute(
            select(User.username, User.id).where(User.username.startswith("reports_")))}


def _grant(db, uid, roles):
    db.add_all([RoleBinding(id=str(uuid4()), tenant_id="reports-a", department_id="a1",
                            user_id=uid, role_code=role) for role in roles])
    db.flush()


def test_historical_case_escalation_explanation_objection_and_period_isolation(directory, factory):  # noqa: F811
    clients, keys = directory
    ids = _ids(factory)
    reader, review, publisher = (clients[k] for k in ("reader", "review_admin", "publish_admin"))
    path = PORTAL + "/items/" + keys["monthly"]

    def item(day):
        return _get(reader, path, period=day)["data"]

    sep, nov = item(SEP), item(NOV)
    assert (sep["version"], nov["version"]) == (1, 2)
    case = _post(reader, PORTAL + "/issues", {
        "versionId": sep["versionId"], "period": SEP, "reason": "请确认九月是否适用机构所在地"}, 201)
    url = ADMIN + "/issues/" + case["id"]
    for row in (sep, nov):
        _post(publisher, url + "/resolve", {"revision": 1, "resolution": "不可假借十一月结单",
                                           "versionId": row["versionId"]}, 409)
    reason = "核对当期有效的月报制度及归属口径"
    transfer = {"revision": 1, "reason": reason, "recipientId": ids["publish"],
                "dueDate": str(auth_sessions.now().date() + timedelta(days=2))}
    _post(review, url + "/escalate", {**transfer, "dueDate": "2000-01-01"}, 422)
    _post(review, url + "/escalate", {**transfer, "recipientId": ids["hidden"]}, 409)
    _post(clients["other_admin"], url + "/escalate", transfer, 404)
    assigned = _post(review, url + "/escalate", transfer)
    assert assigned["status"] == "OPEN" and assigned["stage"] == "ESCALATED"
    assert assigned["events"][0]["recipientId"] == ids["publish"]
    _post(review, url + "/escalate", transfer, 409)
    assert item(SEP)["underReview"] and not item(NOV)["underReview"]
    assert not item("2026-09-29")["underReview"]
    explain = {"revision": 2, "reason": "九月仍按机构所在地，无需修订", "clause": "第一条",
               "review": "已复核旧版条款与九月统计期"}
    _post(review, url + "/explain", explain, 409)  # this user could publish but isn't the recipient
    _post(publisher, url + "/explain", {**explain, "clause": " "}, 422)
    _post(publisher, url + "/explain", {**explain, "validFrom": SEP}, 422)
    closed = _post(publisher, url + "/explain", explain)
    assert closed["status"] == "RESOLVED" and closed["stage"] == "EXPLAINED"
    assert closed["resolvedVersionId"] is None and closed["reason"] == case["reason"]
    assert not item(SEP)["underReview"] and item(SEP)["version"] == 1 and item(NOV)["version"] == 2
    mine = _get(reader, PORTAL + "/issues")["data"][0]
    assert mine["events"][0]["dueDate"] == transfer["dueDate"]
    assert mine["events"][1]["clause"] == explain["clause"]
    assert "actorId" not in mine["events"][0] and "recipientId" not in mine["events"][0]
    objection = PORTAL + "/issues/" + case["id"] + "/object"
    body = {"revision": 3, "reason": "补充历史文号后仍有异议"}
    _post(clients["author"], objection, body, 404)
    reopened = _post(reader, objection, body)
    assert reopened["id"] == case["id"] and reopened["stage"] == "OBJECTED" and reopened["status"] == "OPEN"
    assert reopened["resolution"] == "" and reopened["events"][1]["note"] == explain["reason"]
    _post(reader, objection, body, 409)
    assert item(SEP)["underReview"]
    final = _post(publisher, url + "/explain", {**explain, "revision": 4})
    assert [e["action"] for e in final["events"]] == ["ESCALATED", "EXPLAINED", "OBJECTED", "EXPLAINED"]
    assert ops.run(factory)["status"] == "ok"
    with factory() as db:
        assert db.get(ReportIssueEvent, (case["id"], 5)).actor_id == ids["publish"]


def test_transfer_keeps_original_author_and_requires_independent_review_and_publication(directory, factory):  # noqa: F811
    clients, _ = directory
    ids = _ids(factory)
    author, reviewer, publisher = (clients[k + "_admin"] for k in ("author", "review", "publish"))
    base = ADMIN + "/versions"
    draft = _post(author, base, _draft(), 201)
    key = draft["versionId"]
    url = base + "/" + key
    change = {"revision": 1, "reason": "原经办人调岗，交接当期草稿", "recipientId": ids["reader"]}
    _post(publisher, url + "/transfer", change, 409)  # not granted author yet
    with factory() as db:
        successor = db.get(User, ids["reader"])
        _grant(db, successor.id, ("AUTHOR", "REVIEWER", "PUBLISHER"))
        token = auth_sessions.issue(db, successor, audience="admin")
    options = _get(publisher, ADMIN + "/assignees", departmentId="a1", purpose="transfer")["data"]
    assert {r["id"] for r in options} == {ids["reader"], ids["author"]}
    _post(clients["other_admin"], url + "/transfer", change, 404)
    _post(publisher, url + "/transfer", {**change, "reason": " "}, 422)
    for invalid in ("author", "hidden", "other", "publish"):
        _post(publisher, url + "/transfer", {**change, "recipientId": ids[invalid]}, 409)
    _post(author, url + "/transfer", change, 409)
    with closing(TestClient(author.app, headers={"Authorization": "Bearer " + token})) as replacement:
        moved = _post(publisher, url + "/transfer", change)
        assert moved["handlerId"] == ids["reader"] and moved["authorId"] == ids["author"]
        _post(publisher, url + "/transfer", change, 409)
        _post(publisher, url + "/transfer", {**change, "revision": 2}, 409)
        _act(author, moved, "submit", 409)
        assert author.put(url, json={**_draft(), "revision": 2}).status_code == 409
        assert _get(author, url + "/decisions")["data"][-1]["toId"] == ids["reader"]
        pending = _act(replacement, moved, "submit")
        _act(replacement, pending, "approve", 409)
        _act(author, pending, "approve", 409)
        _post(publisher, url + "/transfer", {**change, "revision": 3}, 409)
        approved = _act(reviewer, pending, "approve")
        _act(replacement, approved, "publish", 409)
        _act(author, approved, "publish", 409)
        released = _act(publisher, approved, "publish")
        assert released["authorId"] == ids["author"] and released["handlerId"] == ids["reader"]
        with factory() as db:
            assert db.get(ReportVersion, key).author_id == ids["author"]
            assert db.get(ReportTransfer, (key, 2)).from_id == ids["author"]
        assert ops.run(factory)["status"] == "ok"


def test_transfer_rejected_draft_after_author_disabled(directory, factory):  # noqa: F811
    clients, _ = directory
    ids = _ids(factory)
    author, reviewer, publisher = (clients[k + "_admin"] for k in ("author", "review", "publish"))
    draft = _post(author, ADMIN + "/versions", _draft(), 201)
    url = ADMIN + "/versions/" + draft["versionId"]
    rejected = _act(reviewer, _act(author, draft, "submit"), "reject")
    with factory() as db:
        db.get(User, ids["author"]).status = "DISABLED"
        successor = db.get(User, ids["reader"])
        _grant(db, successor.id, ("AUTHOR",))
        token = auth_sessions.issue(db, successor, audience="admin")
    moved = _post(publisher, url + "/transfer", {"recipientId": ids["reader"], "reason": "原编制人已离岗，安排交接",
                                               "revision": rejected["revision"]})
    assert moved["status"] == "REJECTED" and moved["reviewNote"] == rejected["reviewNote"]
    assert author.put(url, json={**_draft(), "revision": moved["revision"]}).status_code in (401, 403)
    assert ops.run(factory)["status"] == "ok"
    with closing(TestClient(author.app, headers={"Authorization": "Bearer " + token})) as replacement:
        edit = replacement.put(url, json={**_draft(name="交接后修订"), "revision": moved["revision"]})
        assert edit.status_code == 200, edit.text
        pending = _act(replacement, edit.json()["data"], "submit")
        approved = _act(reviewer, pending, "approve")
        assert _act(publisher, approved, "publish")["name"] == "交接后修订"
    assert ops.run(factory)["status"] == "ok"


def test_objection_cannot_reuse_the_same_publication_as_another_correction(directory, factory):  # noqa: F811
    clients, keys = directory
    reader, author, reviewer, publisher = (clients[k] for k in ("reader", "author_admin", "review_admin", "publish_admin"))
    path = PORTAL + "/items/" + keys["monthly"]
    old = _get(reader, path, period=NOV)["data"]
    case = _post(reader, PORTAL + "/issues", {
        "versionId": old["versionId"], "period": NOV, "reason": "请重核原报表行号与字段"}, 201)
    url = ADMIN + "/issues/" + case["id"]
    draft = _post(author, ADMIN + "/versions", _draft(itemCode="LOAN", baseVersionId=old["versionId"]), 201)
    revised = _act(publisher, _act(reviewer, _act(author, draft, "submit"), "approve"), "publish")
    body = {"versionId": revised["versionId"], "resolution": "已更正原报表行号和字段", "revision": 1}
    _post(publisher, url + "/resolve", body)
    _post(reader, PORTAL + "/issues/" + case["id"] + "/object", {"revision": 2, "reason": "修订后仍有疑问，请核对。"})
    disputed = _get(reader, path, period=NOV)["data"]
    assert disputed["versionId"] == revised["versionId"] and disputed["underReview"]
    _post(publisher, url + "/resolve", {**body, "revision": 3}, 409)
    closed = _post(publisher, url + "/explain", {"revision": 3, "reason": "已对照原表，不需再次修改。",
                                               "clause": "第二条", "review": "复核确认原处理正确"})
    assert closed["reviewVersionId"] == revised["versionId"] and closed["resolvedVersionId"] is None
    assert [event["action"] for event in closed["events"]] == ["CORRECTED", "OBJECTED", "EXPLAINED"]
    assert ops.run(factory)["status"] == "ok"
