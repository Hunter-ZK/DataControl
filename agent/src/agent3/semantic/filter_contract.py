"""Single declarative operator and value contract shared by planning and compilation."""
from __future__ import annotations

import math

from agent3.semantic.models import MandatoryFilter

SCALAR_OPERATORS = {"eq": "=", "ne": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
FILTER_OPERATORS = frozenset(SCALAR_OPERATORS) | {
    "in", "not_in", "between", "contains", "startswith", "endswith", "is_null", "is_not_null",
}


def valid_filter_value(item: MandatoryFilter) -> bool:
    op = item.op.strip().casefold()
    value = item.value
    if op not in FILTER_OPERATORS:
        return False
    if op in {"is_null", "is_not_null"}:
        return value is None
    if op in {"in", "not_in", "between"}:
        if not isinstance(value, (list, tuple, set)) or not value:
            return False
        if op == "between" and (isinstance(value, set) or len(value) != 2):
            return False
        values = value
    else:
        values = [value]
    return all(
        (isinstance(v, str) and bool(v.strip()))
        or isinstance(v, int)
        or (isinstance(v, float) and math.isfinite(v))
        for v in values
    )
