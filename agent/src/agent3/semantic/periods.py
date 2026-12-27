"""Host-approved calendar rules. Neither model text nor a guessed fiscal calendar is a rule."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from agent3.semantic.models import Additivity, MetricDefinition, MetricKind


class PeriodMode(StrEnum):
    FLOW = "sum_months"
    SNAPSHOT = "quarter_end"
    DISTINCT = "distinct_over_window"


@dataclass(frozen=True, slots=True)
class RegisteredPeriod:
    metric_id: str
    source_id: str
    measure_id: str
    time_id: str
    knowledge_revision: str
    dialect: str
    mode: PeriodMode
    # This contract admits only an explicitly registered ISO month column.
    month_format: str
    tenant: str
    department: str
    approved: bool = False


def distinct_key(metric: MetricDefinition) -> str | None:
    """Only the single registered measure key, never a guessed or concatenated identifier."""
    return (metric.measure if metric.kind is MetricKind.BASE and metric.aggregation.casefold() == "count_distinct"
            and metric.measure != "" and metric.measure.casefold() != metric.time_field.casefold()
            and metric.measure in metric.grain else None)


def registered_months(rule: RegisteredPeriod, metric: MetricDefinition, period: str) -> tuple[str, ...]:
    if (rule.approved is not True or rule.metric_id != metric.id or metric.kind is not MetricKind.BASE
            or rule.month_format != "YYYY-MM" or metric.time_grain.upper() != "MONTH"
            or rule.dialect not in {"hive", "maxcompute"}
            or any(f.field.casefold() == metric.time_field.casefold() for f in metric.mandatory_filters)):
        raise ValueError("Incompatible calendar contract")
    match = re.fullmatch(r"([0-9]{4})-(0[1-9]|1[0-2]|Q[1-4])", period)
    if not match or match[1] == "0000":
        raise ValueError("Expected YYYY-MM or YYYY-Qn")
    if rule.mode is PeriodMode.SNAPSHOT:
        valid = metric.aggregation.casefold() == "sum" and metric.additivity_time is Additivity.NON_ADDITIVE
    elif rule.mode is PeriodMode.FLOW:
        valid = metric.aggregation.casefold() == "sum" and metric.additivity_time is Additivity.ADDITIVE
    elif rule.mode is PeriodMode.DISTINCT:
        # Recompute the distinct count over raw governed keys. Never SUM monthly counts.
        valid = bool(distinct_key(metric)) and metric.additivity_time is Additivity.ADDITIVE
    else:
        valid = False
    if not valid:
        raise ValueError("Incompatible period and aggregation semantics")
    if not match[2].startswith("Q"):
        return (period,)
    end = int(match[2][1]) * 3
    start = end if rule.mode is PeriodMode.SNAPSHOT else end - 2
    return tuple(f"{match[1]}-{month:02d}" for month in range(start, end + 1))
