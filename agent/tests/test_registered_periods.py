"""Synthetic catalogue tests for reviewed period drafts. Never connect to a database."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from agent3.contracts.authz import AuthzContext
from agent3.metadata.in_memory import InMemoryMetadataProvider
from agent3.metadata.models import ColumnMetadata, TableMetadata
from agent3.metadata.projection import MetadataProjection, MetadataUnavailable, ProjectionProvider, RequestBinding
from agent3.semantic.compiler import SemanticCompileError, SemanticCompiler
from agent3.semantic.models import Additivity, MetricDefinition, QueryIR
from agent3.semantic.periods import PeriodMode, RegisteredPeriod
from agent3.semantic.registry import SemanticRegistry
from agent3.services.projected_period import compile_registered_period
from agent3.sql.validation.validator import SQLValidator


TABLE = TableMetadata("demo.monthly", asset_id="T", columns=(
    ColumnMetadata("entity_id", "string", asset_id="E"),
    ColumnMetadata("units", "bigint", asset_id="U"),
    ColumnMetadata("month_id", "string", asset_id="D")),
    partition_fields=("month_id",), partition_filter_required=True, engine="hive")
FLOW = MetricDefinition("total", "累计", "sum", "units", "demo.monthly",
                        time_field="month_id", time_grain="MONTH")
SNAPSHOT = replace(FLOW, id="closing", additivity_time=Additivity.NON_ADDITIVE)
UNIQUE = replace(FLOW, id="entities", aggregation="count_distinct", measure="entity_id",
                 grain=("month_id", "entity_id"))
CONFIRMED = frozenset({"T", "E", "U", "D", FLOW.id, SNAPSHOT.id, UNIQUE.id})
RULE = RegisteredPeriod(FLOW.id, "T", "U", "D", "k1", "hive", PeriodMode.FLOW, "YYYY-MM",
                        "tenant-a", "department-a", approved=True)
VOLUME = replace(RULE, metric_id=SNAPSHOT.id, mode=PeriodMode.SNAPSHOT)
DISTINCT = replace(RULE, metric_id=UNIQUE.id, measure_id="E", mode=PeriodMode.DISTINCT)


@pytest.fixture
def binding():
    return RequestBinding("user:1", "tenant-a", "department-a", "session-a", "run-a", "draft", "a1", "k1",
                          datetime.now(timezone.utc) + timedelta(minutes=1), frozenset({"display", "copy"}))


def projection(binding, op):
    return MetadataProjection(binding, op, True, (TABLE,), (FLOW, SNAPSHOT, UNIQUE))


def draft(b, rule=RULE, period="2026-Q1", ids=CONFIRMED, provider=projection, **kwargs):
    return compile_registered_period(ProjectionProvider(provider), b, rule=rule, period=period, confirmed_ids=ids,
                                     operation=kwargs.pop("operation", "display"), **kwargs)


@pytest.mark.parametrize(("rule", "period", "months", "expression"), [
    (RULE, "2026-Q1", ("2026-01", "2026-02", "2026-03"), "SUM(units)"),
    (VOLUME, "2026-Q1", ("2026-03",), "SUM(units)"),
    (VOLUME, "2026-Q4", ("2026-12",), "SUM(units)"),
    (DISTINCT, "2026-Q4", ("2026-10", "2026-11", "2026-12"), "COUNT(DISTINCT entity_id)"),
    (DISTINCT, "2024-02", ("2024-02",), "COUNT(DISTINCT entity_id)"),
])
@pytest.mark.parametrize("dialect", ["hive", "maxcompute"])
def test_registered_period_round_trip(binding, rule, period, months, expression, dialect):
    def metadata(b, op):
        return replace(projection(b, op), tables=(replace(TABLE, engine=dialect),))

    rule = replace(rule, dialect=dialect)
    result = draft(binding, rule, period, provider=metadata)
    assert result.months == months and result.sql.count(expression) == 1
    assert all(m in result.sql for m in months)
    assert result.receipt.public_status()["executionAllowed"] is False
    copied = draft(binding, rule, period, provider=metadata, operation="copy", displayed=result)
    assert copied.sql == result.sql and copied.receipt.operation == "copy"


@pytest.mark.parametrize("period", ["2026-Q5", "2026-00", "2026-13", "0000-Q1", "2026", "LATEST", "2026-01-01"])
def test_no_calendar_guess(binding, period):
    with pytest.raises(MetadataUnavailable):
        draft(binding, period=period)


@pytest.mark.parametrize("rule", [
    replace(RULE, tenant="tenant-b"), replace(RULE, department="department-b"),
    replace(RULE, approved=False), replace(RULE, dialect="spark"), replace(RULE, time_id="E"),
    replace(RULE, measure_id="D"), replace(RULE, knowledge_revision="k2"),
    replace(RULE, month_format="YYYYMM"), replace(VOLUME, mode=PeriodMode.FLOW),
    replace(DISTINCT, mode=PeriodMode.SNAPSHOT), replace(RULE, mode=PeriodMode.DISTINCT),
])
def test_unregistered_or_inconsistent_rule(binding, rule):
    with pytest.raises(MetadataUnavailable):
        draft(binding, rule)


def test_revalidate_copy_and_in_flight_versions(binding):
    shown = draft(binding)
    for other, displayed in ((replace(binding, authorization_revision="v2"), shown),
                             (binding, replace(shown, sql=shown.sql + " ")), (binding, None)):
        with pytest.raises(MetadataUnavailable):
            draft(other, operation="copy", displayed=displayed)
    with pytest.raises(MetadataUnavailable):
        draft(binding, ids=CONFIRMED - {"D"})
    reads = 0

    def stale(b, op):
        nonlocal reads
        reads += 1
        return replace(projection(b, op), approved=reads < 4)

    with pytest.raises(MetadataUnavailable):
        draft(binding, provider=stale)
    assert reads == 4


@pytest.mark.parametrize("agg", [
    "COUNT(entity_id)", "COUNT(DISTINCT units)", "COUNT(DISTINCT entity_id, units)",
    "COUNT(DISTINCT CAST(entity_id AS STRING))", "SUM(units)",
])
def test_distinct_validation_requires_one_original_key(agg):
    review = SQLValidator(InMemoryMetadataProvider((TABLE,)), SemanticRegistry((UNIQUE,)))
    sql = f"SELECT {agg} AS entities FROM demo.monthly WHERE month_id = '2026-01'"
    result = review.validate(AuthzContext("user:1"), sql, metric_id=UNIQUE.id)
    assert not result.valid and "METRIC_MISMATCH" in {i.code for i in result.issues}


def test_unregistered_key_and_nonadditive_crossing_rejected():
    for metric in (replace(UNIQUE, grain=()), replace(UNIQUE, measure="month_id"), SNAPSHOT):
        compiler = SemanticCompiler(SemanticRegistry((metric,)), InMemoryMetadataProvider((TABLE,)))
        with pytest.raises(SemanticCompileError):
            compiler.compile(AuthzContext("user:1"), QueryIR(metric_id=metric.id, time_values=("2026-01", "2026-02")))
