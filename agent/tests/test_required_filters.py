import pytest

from agent3.metadata.datacontrol_http import PortalMetadataError
from agent3.semantic.datacontrol import _mandatory_filters
from agent3.semantic.models import MandatoryFilter


def test_required_filters_need_an_explicit_definition():
    assert _mandatory_filters("[]") == ()
    normal = {"field": "currency_cd", "op": "eq", "value": "CNY"}
    assert _mandatory_filters([normal]) == (MandatoryFilter("currency_cd", "eq", "CNY"),)
    for invalid in (None, "", "[", "null", "{}", [normal, None], [{"op": "eq", "value": "CNY"}],
                    [{**normal, "value": None}], [{**normal, "op": "unknown"}],
                    [{**normal, "op": "between", "value": [1]}], [{**normal, "value": float("inf")}],
                    '[{"field":"currency_cd","op":"eq","value":"CNY","value":"USD"}]'):
        with pytest.raises(PortalMetadataError):
            _mandatory_filters(invalid)
