"""Static-only SQL checks. All metadata is local to these tests."""
from dataclasses import replace

import pytest

from agent3.contracts.authz import AuthzContext
from agent3.metadata.datacontrol_http import PortalMetadataError, PortalMetadataProvider
from agent3.metadata.demo import build_demo_metadata
from agent3.metadata.in_memory import InMemoryMetadataProvider
from agent3.semantic.compiler import SemanticCompileError, _filter_sql
from agent3.semantic.filter_contract import FILTER_OPERATORS
from agent3.semantic.models import MandatoryFilter, MetricDefinition, QueryIR
from agent3.semantic.registry import SemanticRegistry
from agent3.services.core import Agent3Core
from agent3.services.factory import build_demo_core

AUTH = AuthzContext.system()
FACT = "dw.dwd_loan_snapshot"

CASES = {
    "eq": "O'Brien", "ne": False, "gt": -10, "gte": 2.5, "lt": 3, "lte": 9,
    "in": ["a", "b"], "not_in": ["a", "c"], "between": [1, 9],
    "contains": "a%_b", "startswith": "a", "endswith": "b",
    "is_null": None, "is_not_null": None,
}


def _core(rule):
    metric = MetricDefinition("test_amount", "测试", "sum", "balance_amt", FACT,
                              mandatory_filters=(rule,))
    return Agent3Core(metadata=build_demo_metadata(), semantics=SemanticRegistry((metric,)))


def _codes(result):
    return {issue["code"] for issue in result["issues"]}


@pytest.mark.parametrize("op", sorted(FILTER_OPERATORS))
def test_every_governed_filter_round_trips_and_cannot_be_weakened(op):
    rule = MandatoryFilter("status", op, CASES[op])
    core = _core(rule)
    generated = core.compile_query(AUTH, QueryIR(metric_id="test_amount", time_values=("2026-09-30",)))
    assert generated["validation"]["valid"], generated
    condition = _filter_sql(rule)
    for change in ("org_id = 'A'", f"({condition} OR org_id='A')", condition.replace("status", "org_id")):
        altered = generated["sql"].replace(condition, change)
        result = core.validate_sql(AUTH, altered, metric_id="test_amount")
        assert not result["valid"] and "MISSING_MANDATORY_FILTER" in _codes(result)
        assert not result["execution_allowed"]


@pytest.mark.parametrize(("op", "value"), [
    ("eq", None), ("eq", float("nan")), ("between", [1]), ("in", [1, None]),
    ("is_not_null", "x"), ("not_in", []), ("unknown", 1),
])
def test_reject_invalid_filter_values(op, value):
    with pytest.raises(SemanticCompileError):
        _filter_sql(MandatoryFilter("status", op, value))


@pytest.mark.parametrize(("op", "value", "changed"), [
    ("eq", 1, "status = '1'"), ("eq", True, "status = 'True'"),
    ("eq", "A", "status = 'a'"), ("not_in", ["A", "B"], "status IN ('A', 'B')"),
    ("in", ["A", "B"], "status IN ('A', 'C')"), ("between", [2, 9], "status BETWEEN 2 AND 10"),
    ("is_null", None, "status IS NOT NULL"), ("endswith", "z", "status LIKE '%z%'"),
])
def test_filter_is_typed_and_value_sensitive(op, value, changed):
    result = _core(MandatoryFilter("status", op, value)).validate_sql(
        AUTH, f"SELECT SUM(balance_amt) FROM {FACT} WHERE {changed}", metric_id="test_amount"
    )
    assert "MISSING_MANDATORY_FILTER" in _codes(result)


@pytest.mark.parametrize("sql", [
    f"WITH q AS (SELECT * FROM {FACT}) SELECT q.missing FROM q",
    f"WITH q AS (SELECT * FROM {FACT}) SELECT missing FROM q",
    f"WITH q AS (SELECT dt FROM {FACT} UNION ALL SELECT org_id FROM dw.dim_org) SELECT q.org_id FROM q",
    f"SELECT dt FROM {FACT} UNION ALL SELECT dt FROM dw.dim_org",
    f"SELECT dt FROM {FACT} UNION ALL SELECT org_id, org_name FROM dw.dim_org",
    f"SELECT org_id FROM {FACT} f JOIN dw.dim_org o ON o.org_id=f.org_id",
    f"SELECT d.org_id FROM {FACT} f",
    f"SELECT org_id FROM (SELECT org_id AS org_id, dt AS org_id FROM {FACT}) s",
    f"SELECT x.dt FROM (SELECT org_id FROM {FACT}) x",
    f"WITH q AS (SELECT * FROM {FACT}) SELECT q.org_id FROM q JOIN dw.dim_org d ON d.missing=q.org_id",
    f"SELECT org_id FROM {FACT} WHERE EXISTS (SELECT missing FROM dw.dim_org)",
])
def test_no_global_cte_or_union_fallback(sql):
    result = build_demo_core().validate_sql(AUTH, sql)
    assert not result["valid"], result


def test_valid_union_alias_and_star_outputs_and_unknown_dialect():
    core = build_demo_core()
    sql = f"""WITH q AS (SELECT * FROM {FACT} WHERE dt='A' UNION ALL
                         SELECT * FROM {FACT} WHERE dt='B')
              SELECT q.org_id AS k FROM q ORDER BY k"""
    result = core.validate_sql(AUTH, sql)
    assert result["valid"] and not result["issues"], result
    assert not core.validate_sql(AUTH, sql, dialect="no_such_dialect")["valid"]


def test_partitions_checked_for_each_alias_and_branch():
    core = build_demo_core()
    sql = f"SELECT a.dt FROM {FACT} a JOIN {FACT} b ON a.org_id=b.org_id WHERE a.dt='A'"
    result = core.validate_sql(AUTH, sql)
    assert [x["metadata"]["alias"] for x in result["issues"]] == ["b"]
    assert not core.validate_sql(AUTH, sql + " AND b.dt BETWEEN 'A' AND 'B'")["issues"]
    for expr in ("a.dt = a.dt", "a.dt = a.org_id", "a.dt = 'A' OR a.org_id=1", "a.dt IS NOT NULL"):
        assert "NO_PARTITION_FILTER" in _codes(core.validate_sql(AUTH, f"SELECT * FROM {FACT} a WHERE {expr}"))


def test_partition_policy_legacy_and_declared_tables():
    adapter = PortalMetadataProvider._detail
    row = {"tableName": "f", "columns": [{"columnName": "dt"}, {"columnName": "region"}]}
    unknown = adapter(row)
    assert not unknown.partition_metadata_known
    assert adapter({**row, "partitionFields": []}).partition_metadata_known
    partitioned = adapter({**row, "partitionFields": ["region", "dt"],
                           "partitionFilterRequired": True, "engine": "MaxCompute"})
    core = Agent3Core(metadata=InMemoryMetadataProvider((partitioned, replace(unknown, full_name="u"))),
                      semantics=SemanticRegistry(()))
    schema = core.get_schema(AUTH, "f")
    assert schema["engine"] == "MaxCompute" and schema["partition_fields"] == ["region", "dt"]
    assert schema["partition_filter_required"]
    evidence = core.build_task_context(AUTH, "f", table_names=("f",))["tables"][0]
    assert evidence["partitionFields"] == ["region", "dt"]
    assert evidence["engine"] == "MaxCompute" and all(c["required"] for c in evidence["columns"])
    assert not core.validate_sql(AUTH, "DELETE FROM f WHERE dt = dt")["valid"]
    assert core.validate_sql(AUTH, "UPDATE f SET region = 'X' WHERE dt = '1'")["valid"]
    assert not core.validate_sql(AUTH, "SELECT * FROM f")["valid"]
    assert core.validate_sql(AUTH, "SELECT * FROM f WHERE region = 'N'")["valid"]
    assert "PARTITION_METADATA_UNKNOWN" in _codes(core.validate_sql(AUTH, "SELECT * FROM u"))
    assert not core.validate_sql(AUTH, "SELECT * FROM f WHERE dt='1' UNION ALL SELECT * FROM f")["valid"]
    with pytest.raises(PortalMetadataError):
        adapter({**row, "partitionFields": ["missing"]})


def test_partition_order_and_unknown_membership_are_not_guessed():
    row = {"tableName": "f", "columns": [
        {"columnName": "dt", "isPartitionKey": True, "partitionOrdinal": 2},
        {"columnName": "r", "isPartitionKey": True, "partitionOrdinal": 1},
    ]}
    assert PortalMetadataProvider._detail(row).partition_fields == ("r", "dt")
    row["columns"][1].pop("partitionOrdinal")
    assert not PortalMetadataProvider._detail(row).partition_metadata_known
