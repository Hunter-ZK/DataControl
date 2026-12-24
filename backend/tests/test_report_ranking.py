"""Ranking is inside the authorized timeline, before paging."""
import pytest

from backend.tests.test_scoped_reports import (  # noqa: F401
    ADMIN, NOV, PORTAL, _act, _draft, _get, _post, directory, factory,
)


@pytest.mark.parametrize("reverse", [True, False])
def test_exact_name_and_code_first_even_on_one_row_pages(directory, reverse):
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
