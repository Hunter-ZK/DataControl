"""Ranking is inside the authorized timeline, before paging."""
import pytest

from backend.tests.test_scoped_reports import (  # noqa: F401
    ADMIN, NOV, PORTAL, _act, _draft, _get, _post, directory, factory,
)


@pytest.mark.parametrize("reverse", [True, False])
def test_exact_name_and_code_first_even_on_one_row_pages(directory, reverse):  # noqa: F811
    clients, _ = directory
    author, reviewer, publisher = (clients[k + "_admin"] for k in ("author", "review", "publish"))
    name = "普惠小微贷款余额"
    order = [("SMALL", name, "D21"), ("SMALL_YOY", name + "同比增速", "D22")]
    result = {}
    for code, label, position in (order[::-1] if reverse else order):
        draft = _post(author, ADMIN + "/versions", _draft(itemCode=code, name=label, position=position), 201)
        approved = _act(reviewer, _act(author, draft, "submit"), "approve")
        result[code] = _act(publisher, approved, "publish")
    path = PORTAL + "/items"

    def lookup(q, offset=0, who="reader"):
        return _get(clients[who], path, period=NOV, q=q, offset=offset, limit=1)

    assert lookup(name)["total"] == 2
    assert lookup(name)["data"][0]["itemCode"] == "SMALL"
    assert lookup("small")["data"][0]["itemCode"] == "SMALL"
    assert lookup(name, 1)["data"][0]["itemCode"] == "SMALL_YOY"
    assert lookup("地区贷款余额")["total"] == 2
    assert lookup(name, who="hidden")["total"] == 0
    _act(publisher, result["SMALL"], "withdraw")
    assert lookup(name)["data"][0]["itemCode"] == "SMALL_YOY"
    assert lookup(name)["total"] == 1


def test_approved_alias_only_enters_search_on_publication(directory):  # noqa: F811
    clients, _ = directory
    path = PORTAL + "/items"
    author, reviewer, publisher = (clients[k + "_admin"] for k in ("author", "review", "publish"))
    draft = _post(author, ADMIN + "/versions", _draft(approvedAlias="地区贷款"), 201)
    query = dict(period=NOV, q="地区贷款")
    assert _get(clients["reader"], path, **query)["total"] == 2
    approved = _act(reviewer, _act(author, draft, "submit"), "approve")
    _act(publisher, approved, "publish")
    hit = _get(clients["reader"], path, **query)["data"][0]
    assert hit["itemCode"] == "OTHER" and "批准别名" in hit["matchReason"]
    assert _get(clients["reader"], path, period=NOV, q="M01/OTHER")["total"] == 1


def test_citation_requires_current_grant_and_resolves_original_period(directory):  # noqa: F811
    clients, ids = directory
    reader = clients["reader"]
    old = _get(reader, PORTAL + "/items/" + ids["monthly"], period="2026-09-30")["data"]
    url = PORTAL + "/citations/" + old["versionId"]
    assert _get(reader, url, period="2026-09-30")["data"]["sameVersion"]
    updated = _get(reader, url, period=NOV)["data"]
    assert not updated["sameVersion"] and updated["current"]["version"] == 2
    assert clients["other"].get(url, params={"period": NOV}).status_code == 404
