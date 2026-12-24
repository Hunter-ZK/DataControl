import json

import pytest
from fastapi import HTTPException

from backend.app.api.semantic import _json_list


def test_only_explicit_empty_or_valid_governed_filters_are_accepted():
    normal = {"field": "currency_cd", "op": "eq", "value": "CNY", "label": "人民币"}
    assert _json_list("[]") == []
    assert _json_list(json.dumps([normal])) == [normal]
    for invalid in (None, "", "[", "null", "{}", "[{}]", json.dumps([normal, {"field": "amount"}]),
                    json.dumps([{**normal, "op": "unused"}]), json.dumps([{**normal, "value": None}]),
                    '[{"field":"currency_cd","op":"eq","value":"CNY","value":"USD"}]'):
        with pytest.raises(HTTPException) as err:
            _json_list(invalid)
        assert err.value.status_code == 409
