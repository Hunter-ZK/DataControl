# ruff: noqa: F811
"""Exercise the browser API with separate portal/admin tickets on SQLite and PostgreSQL."""
import pytest
import backend.app.main  # noqa: F401 - register scoped models before fixture initialization.
from backend.app.db.models import Dataset, Column
from backend.tests.test_scoped_reports import directory, factory, NOV, SEP  # noqa: F401

URL = "/api/v1/scoped/metrics"
ADMIN = "/api/v1/admin/organization/metrics"


@pytest.fixture
def users(directory, factory):
    with factory.begin() as db:
        db.get(Dataset, "a1").layer_code = "ADS"
    return directory[0]


def spec(code="LOAN", **extra):
    cell = dict(datasetId="a1", columnId="a1org", formCode="M01", itemCode="LOAN", position="B12",
                formVersion="2026.1", frequency="MONTH", dimensions=["地区"], additiveDimensions=["地区"],
                conditions="取本月最终批次，按报表编号和表项定位。")
    return dict(code=code, name="地区贷款余额", kind="BASE", topic="金融统计", unit="万元",
                definition="期末余额。", geography="机构所在地", timeBehavior="SNAPSHOT", validFrom="2026-01-01",
                filters="期末有效贷款", nullPolicy="空值单列", aggregation="同一时点汇总",
                sourceTitle="演练", sourceClause="第二条", results=[cell]) | extra


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()["data"]


def create(users, body, previous=None):
    return users["author_admin"].post(ADMIN, json={"departmentId": "a1", "spec": body, "baseVersionId": previous})


def change(users, row, action, who):
    return users[who + "_admin"].post(f"{ADMIN}/{row['versionId']}/actions", json=dict(
        action=action, revision=row["revision"], note="测试意见，已经复核报表和指标定义。"))


def publish(users, body, previous=None):
    row = ok(create(users, body, previous))
    for step, who in (("submit", "author"), ("approve", "review"), ("publish", "publish")):
        row = ok(change(users, row, step, who))
    return row


def read(users, date=SEP, **params):
    return ok(users["reader"].get(URL, params=dict(period=date, **params)))


def test_lifecycle_and_reuse_checks(users, monkeypatch):
    c = users["reader"]
    assert ok(users["author_admin"].get(ADMIN + "/assets?departmentId=a1"))[0]["columns"]
    assert users["hidden_admin"].get(ADMIN + "?departmentId=a1").status_code == 404
    row = ok(create(users, spec()))
    assert not read(users)
    pending = ok(change(users, row, "submit", "author"))
    assert change(users, row, "submit", "author").status_code == 409
    assert change(users, pending, "approve", "author").status_code == 403
    approved = ok(change(users, pending, "approve", "review"))
    assert change(users, approved, "publish", "review").status_code == 403
    assert not read(users)
    published = ok(change(users, approved, "publish", "publish"))
    assert published["version"] == 1
    first, = read(users, q="m01", datasetId="a1")
    assert first["references"][0]["position"] == "B12"
    assert "结果定位" in first["matchReasons"]
    assert read(users, reportVersionId=first["references"][0]["versionId"]) == [first | {"matchReasons": []}]
    url = URL + "/" + first["id"]
    for who in ("hidden", "other"):
        assert not ok(users[who].get(URL, params={"period": SEP}))
        assert users[who].get(url, params={"period": SEP}).status_code == 404
    need = dict(versionId=first["versionId"], period=SEP, frequency="MONTH", unit="万元",
                dimensions=["地区"], geography="机构所在地")
    for earlier, outcome in (({}, "DIRECT"), ({"dimensions": []}, "AGGREGATE"), ({"unit": "元"}, "REJECT"),
                             ({"frequency": "QUARTER"}, "REVIEW")):
        assert ok(c.post(url + "/assess", json=need | earlier))[0]["decision"] == outcome
    assert c.post(url + "/assess", json=need | {"period": NOV}).status_code == 409
    assert read(users, NOV)[0]["underReview"]
    assert c.post(url + "/assess", json=need | {"versionId": "expired"}).status_code == 409
    monkeypatch.setenv("DATACONTROL_SCOPED_METRICS", "0")
    assert c.get(URL, params={"period": SEP}).status_code == 404


def test_oversight_reject_revise_and_drift(users, factory):
    row = ok(create(users, spec()))
    row = ok(change(users, row, "submit", "author"))
    row = ok(change(users, row, "approve", "review"))
    with factory.begin() as db:
        db.get(Column, "a1org").data_type = "BIGINT"
    assert change(users, row, "publish", "publish").status_code == 409
    row = ok(change(users, row, "reject", "review"))
    row = ok(users["author_admin"].put(ADMIN + "/" + row["versionId"],
                                       json=dict(revision=row["revision"], spec=spec())))
    assert row["status"] == "DRAFT" and row["reviewerId"] is None


def test_validate_asset_and_cell(users):
    for fields in ({"columnId": "b1org"}, {"datasetId": "a2"}, {"position": "D22"},
                   {"itemCode": "INVALID"}, {"formVersion": "2026.2"}):
        assert create(users, spec(results=[spec()["results"][0] | fields])).status_code == 409
    assert create(users, spec(geography="客户所在地")).status_code == 409
    assert create(users, spec(kind="DERIVED", dependencies=["OTHER"], formula="余额差")).status_code == 409
    row = ok(create(users, spec()))
    assert create(users, spec(), row["versionId"]).status_code == 409


def test_graph_withdrawal_and_supersession(users):
    source = publish(users, spec())
    merged = publish(users, spec("CHANGE", results=[], kind="DERIVED", dependencies=["LOAN"], formula="期末减期初"))
    assert read(users, q="CHANGE")[0]["inputs"][0]["code"] == "LOAN"
    assert read(users, q="LOAN")[0]["dependents"][0]["id"] == merged["id"]
    assert create(users, spec(kind="DERIVED", results=[], dependencies=["CHANGE"], formula="循环"),
                  source["versionId"]).status_code == 409
    new = publish(users, spec(validFrom="2026-11-01", results=[]), source["versionId"])
    assert read(users, SEP, q="LOAN")[0]["version"] == 1
    assert read(users, NOV, q="CHANGE")[0]["underReview"]
    ok(change(users, new, "withdraw", "publish"))
    assert not read(users, NOV, q="LOAN")
    assert read(users, SEP, q="LOAN")[0]["version"] == 1


def test_search_total_with_next_page_last_page_and_past_end(users):
    for code in ("A", "B", "C"):
        publish(users, spec(code, results=[]))
    for start, codes, following in ((0, ["A", "B"], 2), (2, ["C"], None), (5, [], None)):
        params = dict(period=SEP, q="贷款", offset=start, limit=2)
        response = users["reader"].get(URL, params=params)
        assert [item["code"] for item in ok(response)] == codes
        assert (response.json()["total"], response.json()["nextOffset"]) == (3, following)
    assert not read(users, q="未命中")


def test_field_loss_masks_binding_search(users, factory):
    publish(users, spec())
    with factory.begin() as db:
        db.get(Dataset, "a1").status = "OFFLINE"
    item, = read(users)
    assert item["underReview"] and not item["results"]
    assert not read(users, datasetId="a1")
    assert not read(users, q="same")
    from scripts import native_operations
    assert native_operations.run(factory)["checks"]["invalidMetricSources"] == 1


def test_business_directory_search_and_visibility(users, factory):
    pub = publish(users, spec(systemCode="资产业务"))
    publish(users, spec("DEFINITION", results=[], systemCode="风险管理", topic="贷款风险"))
    first, = read(users, q="资产业务 期末 万元 M01 org", systemCode="资产业务", hasResult="yes",
                  frequency="MONTH", timeBehavior="SNAPSHOT")
    assert first["systemName"] == "资产业务" and first["departmentName"] == "a1"
    assert {"业务分类", "定义与口径", "结果定位"} <= set(first["matchReasons"])
    assert not read(users, q="第二条", frequency="YEAR")
    assert not read(users, q="%", systemCode="资产业务")
    assert read(users, hasResult="no")[0]["code"] == "DEFINITION"
    url = URL + "/discovery?period=" + SEP
    data = ok(users["reader"].get(url))
    assert data["total"] == 2 and data["withResults"] == 1
    assert sum(data["kinds"].values()) == data["total"]
    assert data["systems"][0]["topics"] == [{"name": "金融统计", "count": 1}]
    assert not data["rankings"] and not data["recent"]
    assert ok(users["hidden"].get(url))["systems"] == []
    assert users["reader"].get(url + "&days=45").status_code == 422
    query = ADMIN + "?departmentId=a1&systemCode=资产业务&q=期末&status=PUBLISHED"
    assert ok(users["author_admin"].get(query))[0]["id"] == pub["id"]
    with factory.begin() as db:
        db.get(Dataset, "a1").status = "OFFLINE"
    assert not read(users, q="org")
    assert not read(users, hasResult="yes")
    assert not ok(users["reader"].get(url))["withResults"]


def test_usage_scope_dedup_and_withdrawal(users, factory):
    from backend.app.core import auth_sessions
    from backend.app.db.metric_models import MetricVisit
    from datetime import timedelta
    from sqlalchemy import update

    row = publish(users, spec())
    url = URL + "/" + row["id"]
    board = URL + "/discovery?period=" + SEP
    data = dict(period=SEP, versionId=row["versionId"])
    assert ok(users["reader"].get(url + "?period=" + SEP))
    assert not ok(users["reader"].get(board))["rankings"]
    for who in ("hidden", "other"):
        assert users[who].post(url + "/views", json=data).status_code == 404
        assert users[who].get(url + "/history?period=" + SEP).status_code == 404
    assert users["reader"].post(url + "/views", json=data | {"versionId": "wrong"}).status_code == 409
    for who in ("reader", "reader", "author"):
        ok(users[who].post(url + "/views", json=data))
    top, = ok(users["review"].get(board))["rankings"]
    assert top["views"] == top["visitors"] == 2 and top["lastViewedAt"] is None
    assert not ok(users["review"].get(board))["recent"]
    assert not ok(users["review"].get(board + "&systemCode=不存在"))["rankings"]
    assert not ok(users["other"].get(board))["rankings"]
    assert ok(users["reader"].get(board))["recent"][0]["lastViewedAt"].endswith("Z")
    with factory.begin() as db:
        past = auth_sessions.now() - timedelta(days=7)
        db.execute(update(MetricVisit).values(visited_on=past.date(), last_viewed_at=past))
    assert not ok(users["reader"].get(board))["rankings"]
    ok(users["reader"].post(url + "/views", json=data))
    top, = ok(users["reader"].get(board + "&days=30"))["rankings"]
    assert top["views"] == 3 and top["visitors"] == 2
    ok(change(users, row, "withdraw", "publish"))
    assert not ok(users["reader"].get(board))["rankings"]
    assert users["reader"].post(url + "/views", json=data).status_code == 404


def test_history_respects_date_and_never_includes_drafts(users):
    row = publish(users, spec())
    new = publish(users, spec(systemCode="资产", validFrom="2026-11-01", results=[]), row["versionId"])
    ok(create(users, spec(name="内部待审", validFrom="2026-11-10", results=[]), new["versionId"]))
    url = URL + "/" + row["id"] + "/history?period="
    item, = ok(users["reader"].get(url + SEP))
    assert item["grain"] == "月 × 地区" and item["version"] == 1
    after = ok(users["reader"].get(url + NOV))
    assert [v["version"] for v in after] == [2, 1] and after[1]["effectiveTo"] == "2026-11-01"
    assert after[0]["systemName"] == "资产" and after[1]["grain"] == "无可见结果粒度"


def test_cancelled_metric_keeps_boundary_until_replacement_is_published(users, factory):
    from scripts import native_operations

    original = publish(users, spec(results=[]))
    future = publish(users, spec(validFrom="2099-01-01", results=[]), original["versionId"])
    replacement = spec(validFrom="2098-12-01", results=[])
    assert create(users, replacement, future["versionId"]).status_code == 409
    ok(change(users, future, "withdraw", "publish"))
    assert not read(users, "2099-01-01")
    assert read(users, "2098-11-30")[0]["version"] == 1

    row = ok(create(users, replacement, future["versionId"]))
    for step, who in (("submit", "author"), ("approve", "review"), ("publish", "publish")):
        assert not read(users, "2099-01-01")
        row = ok(change(users, row, step, who))
    assert read(users, "2098-11-30")[0]["validTo"] == "2098-12-01"
    assert read(users, "2098-12-01")[0]["version"] == 3
    assert read(users, "2099-02-01")[0]["version"] == 3
    url = URL + "/" + row["id"] + "/history?period=2099-02-01"
    assert [(v["version"], v["effectiveTo"]) for v in ok(users["reader"].get(url))] == [
        (3, None), (1, "2098-12-01")]
    assert native_operations.run(factory)["status"] == "ok"


def test_metric_withdrawal_after_effective_date_cannot_backdate(users):
    first = publish(users, spec(validFrom="2000-01-01", results=[]))
    second = publish(users, spec(validFrom="2001-01-01", results=[]), first["versionId"])
    ok(change(users, second, "withdraw", "publish"))
    assert not read(users, "2001-01-01")
    assert create(users, spec(validFrom="2000-12-31", results=[]), second["versionId"]).status_code == 409
    publish(users, spec(validFrom="2001-01-01", results=[]), second["versionId"])
    assert read(users, "2001-01-01")[0]["version"] == 3


def test_missing_metric_cancellation_audit_blocks_backdating(users, factory):
    from sqlalchemy import delete
    from backend.app.db.organization_models import OrganizationAudit

    row = publish(users, spec(validFrom="2099-01-01", results=[]))
    ok(change(users, row, "withdraw", "publish"))
    with factory.begin() as db:
        db.execute(delete(OrganizationAudit).where(OrganizationAudit.object_id == row["versionId"],
                                                   OrganizationAudit.action == "METRIC_WITHDRAW"))
    assert create(users, spec(validFrom="2098-12-31", results=[]), row["versionId"]).status_code == 409


def test_reuse_fence_ignores_drafts_but_blocks_binding_drift_and_replaced_results(users, factory):
    from backend.app.db.metric_models import ResultBinding

    original = publish(users, spec())
    url = URL + "/" + original["id"]
    need = dict(versionId=original["versionId"], period=SEP, frequency="MONTH", unit="万元",
                dimensions=["地区"], geography="机构所在地")
    client = users["reader"]
    row = ok(create(users, spec(), original["versionId"]))
    assert ok(client.post(url + "/assess", json=need))[0]["decision"] == "DIRECT"
    for step, who in (("submit", "author"), ("approve", "review"), ("publish", "publish")):
        row = ok(change(users, row, step, who))
    assert client.post(url + "/assess", json=need).status_code == 409
    need["versionId"] = row["versionId"]
    assert ok(client.post(url + "/assess", json=need))[0]["decision"] == "DIRECT"
    with factory.begin() as db:
        db.get(ResultBinding, (row["versionId"], 0)).frequency = "DAY"
    assert client.post(url + "/assess", json=need).status_code == 409
    item, = read(users, SEP)
    assert not item["results"] and item["underReview"]
    history, = ok(client.get(url + "/history?period=" + SEP))
    assert history["grain"] == "无可见结果粒度"
    ok(change(users, row, "withdraw", "publish"))
    assert client.post(url + "/assess", json=need).status_code == 404


def test_only_nonempty_future_intervals_reserve_cells(users):
    result = spec()["results"][0] | {"formCode": "OTHER"}
    scheduled = publish(users, spec(validFrom="2099-01-01", results=[result]))
    alternative = spec("OTHER", validFrom="2098-01-01", results=[result])
    assert create(users, alternative).status_code == 409
    publish(users, spec(validFrom="2099-01-01", results=[]), scheduled["versionId"])
    assert ok(create(users, alternative))["status"] == "DRAFT"


def test_admin_previous_published_version_respects_scope_and_version(users):
    publish(users, spec("AAA", results=[]))
    first = publish(users, spec(results=[]))
    second = publish(users, spec(results=[], validFrom="2026-11-01"), first["versionId"])
    draft = ok(create(users, spec(results=[], validFrom="2026-12-01"), second["versionId"]))
    params = dict(departmentId="a1", metricId=first["id"], beforeVersion=draft["version"],
                  status="PUBLISHED", limit=1)
    client = users["review_admin"]
    previous, = ok(client.get(ADMIN, params=params))
    assert draft["isLatest"] and not previous["isLatest"]
    assert previous["versionId"] == second["versionId"]
    older, = ok(client.get(ADMIN, params=params | {"beforeVersion": second["version"]}))
    assert older["versionId"] == first["versionId"]
    assert not ok(client.get(ADMIN, params=params | {"beforeVersion": first["version"]}))
    assert users["hidden_admin"].get(ADMIN, params=params).status_code == 404


def test_usage_window_sort_and_scope(users):
    publish(users, spec("AAAA", results=[]))
    row = publish(users, spec("ZZZZ", name="资本余额"))
    url = URL + "/" + row["id"]
    payload = dict(period=SEP, versionId=row["versionId"])
    action = dict(**payload, action="COPY")
    c = users["reader"]
    for who in ("hidden", "other"):
        assert users[who].post(url + "/usage", json=action).status_code == 404
    assert c.post(url + "/usage", json=action | {"versionId": "wrong"}).status_code == 409
    assert c.post(url + "/usage", json=action | {"action": "INVALID"}).status_code == 422
    for _ in range(2):
        ok(c.post(url + "/usage", json=action))
        ok(c.post(url + "/views", json=payload))
    first, = read(users, days=7, sort="uses", limit=1)
    assert (first["code"], first["uses"], first["views"]) == ("ZZZZ", 2, 1)
    assert read(users, days=30, sort="viewsAsc")[0]["code"] == "AAAA"
    assert sum(r["uses"] for r in read(users, days=7, usage="COMPARE")) == 0
    for who, total in (("other", 0), ("hidden", 0), ("reader", 2)):
        points = ok(users[who].get(URL + "/discovery?period=" + SEP))["activity"]
        assert len(points) == 7 and sum(p["uses"] for p in points) == total
