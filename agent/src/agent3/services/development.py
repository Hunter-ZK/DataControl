"""Deterministic draft-only warehouse development helpers.

These functions generate proposed statements; none has a database execution path.
They require concrete source columns or user-supplied schema and reject raw SQL fragments.
"""
from __future__ import annotations

import re
from typing import Any

from agent3.metadata.models import TableMetadata

_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,127}$")
_QUALIFIED = re.compile(r"^[a-z][a-z0-9_]{0,127}(?:\.[a-z][a-z0-9_]{0,127})?$")
_TYPE = re.compile(r"^(?:STRING|BIGINT|INT|DOUBLE|BOOLEAN|DATE|DATETIME|TIMESTAMP|FLOAT|DECIMAL\([1-9][0-9]?,[0-9]{1,2}\))$", re.I)


def identifier(name: str, *, qualified: bool = False) -> str:
    pattern = _QUALIFIED if qualified else _IDENT
    if not isinstance(name, str) or not pattern.fullmatch(name):
        raise ValueError("Invalid warehouse identifier; expected lowercase snake_case")
    return name


def check_naming(name: str, *, roots: set[str] | None = None) -> dict[str, Any]:
    compliant = bool(_IDENT.fullmatch(name))
    parts = name.split("_")
    unknown = sorted(set(parts) - roots) if roots is not None else []
    return {
        "name": name, "validFormat": compliant, "parts": parts,
        "unknownRoots": unknown, "rootCoverageChecked": roots is not None,
        "status": "valid" if compliant and roots is not None and not unknown else "review_required",
        "execution_allowed": False,
    }


def generate_ddl(table: str, columns: list[dict[str, Any]], *,
                 comment: str = "", partition_key: str | None = None,
                 grain_keys: list[str] | None = None) -> dict[str, Any]:
    table = identifier(table, qualified=True)
    if not columns or len(columns) > 200:
        raise ValueError("1..200 explicitly specified columns are required")
    defs = []
    seen = set()
    for row in columns:
        if not isinstance(row, dict):
            raise ValueError("Each column requires name and type")
        name = identifier(row.get("name", ""))
        col_type = str(row.get("type", "")).upper()
        if not _TYPE.fullmatch(col_type):
            raise ValueError(f"Unsupported or unsafe type for {name}")
        decimal = re.fullmatch(r"DECIMAL\((\d+),(\d+)\)", col_type)
        if decimal and not (0 <= int(decimal[2]) <= int(decimal[1]) <= 38):
            raise ValueError(f"Invalid DECIMAL precision/scale for {name}")
        if name in seen:
            raise ValueError(f"Duplicate column: {name}")
        seen.add(name)
        label = str(row.get("comment") or "").replace("'", "''")[:240]
        defs.append(f"  {name} {col_type}" + (f" COMMENT '{label}'" if label else ""))
    if partition_key:
        partition_key = identifier(partition_key)
        if partition_key in seen:
            raise ValueError("Partition key must not appear twice")
    keys = [identifier(key) for key in (grain_keys or [])]
    if len(keys) > 20 or len(keys) != len(set(keys)) or any(key not in seen | {partition_key} for key in keys):
        raise ValueError("Declared grain keys must be unique and present in the proposed schema")
    text = f"CREATE TABLE IF NOT EXISTS {table} (\n" + ",\n".join(defs) + "\n)"
    if comment:
        text += " COMMENT '" + comment.replace("'", "''")[:240] + "'"
    if partition_key:
        text += f" PARTITIONED BY ({partition_key} STRING)"
    return {
        "sql": text + ";", "status": "draft_requires_human_review",
        "execution_allowed": False, "requiresApproval": True,
        "grainKeys": keys, "grainStatus": "declared_not_verified" if keys else "not_declared",
        "reviewChecklist": ["grain_and_key_uniqueness", "partition_strategy", "owner_and_lifecycle",
                            "data_types_and_comments", "enterprise_naming"],
        "warnings": ["DDL is a proposal only; no production SQL/DDL is executed."],
    }


def generate_etl(source_table: str, target_table: str,
                 mappings: list[dict[str, str]], available_columns: set[str],
                 *, source_partition: str | None = None, target_partition: str | None = None,
                 source_metadata: TableMetadata | None = None,
                 target_metadata: TableMetadata | None = None) -> dict[str, Any]:
    source_table = identifier(source_table, qualified=True)
    target_table = identifier(target_table, qualified=True)
    if source_table == target_table:
        raise ValueError("Source and target must not be the same table")
    if not mappings or len(mappings) > 200:
        raise ValueError("Explicit 1..200 field mappings are required")
    sources = []
    targets = []
    for mapping in mappings:
        if not isinstance(mapping, dict):
            raise ValueError("Mappings must be objects")
        src = identifier(mapping.get("source", ""))
        dst = identifier(mapping.get("target", ""))
        if src not in available_columns:
            raise ValueError(f"Source column is not governed: {src}")
        sources.append(src)
        targets.append(dst)
    if len(set(targets)) != len(targets):
        raise ValueError("Duplicate target columns")
    if target_partition:
        target_partition = identifier(target_partition)
        if target_partition in targets:
            raise ValueError("Static target partition must not also be a projected column")
        if not source_partition:
            raise ValueError("Static period overwrite requires an explicit source period filter")
    if source_partition:
        source_partition = identifier(source_partition)
        if source_partition not in available_columns:
            raise ValueError("Partition field not present in governed source")
    target_partition_fields = target_metadata.partition_fields if target_metadata else ()
    if target_partition_fields and tuple(target_partition_fields) != (target_partition,):
        raise ValueError("Explicit target partition does not match the single governed partition field")
    mapping_by_target = dict(zip(targets, sources))
    if target_metadata:
        if not target_metadata.columns:
            raise ValueError("Target metadata has no usable field schema")
        if target_partition and target_metadata.column(target_partition) is None and target_partition not in target_partition_fields:
            raise ValueError("Explicit target partition is not present in target metadata")
        ordered = [column.name for column in target_metadata.columns
                   if column.name != target_partition and column.name not in target_partition_fields]
        if set(ordered) != set(targets) or len(ordered) != len(targets):
            raise ValueError("Target projection must cover every non-partition target field exactly once")
        targets = ordered
        sources = [mapping_by_target[name] for name in targets]
    projection = ",\n  ".join(
        f"src.{source} AS {target}" for source, target in zip(sources, targets)
    )
    select_sql = f"SELECT\n  {projection}\nFROM {source_table} src"
    if source_partition:
        select_sql += "\nWHERE src." + source_partition + " = '${dt}'"
    partition_clause = " PARTITION (" + target_partition + "='${dt}')" if target_partition else ""
    statement = f"INSERT OVERWRITE TABLE {target_table}{partition_clause}\n{select_sql}"
    evidence = []
    for source, target in zip(sources, targets):
        source_col = source_metadata.column(source) if source_metadata else None
        target_col = target_metadata.column(target) if target_metadata else None
        source_type = source_col.data_type if source_col else None
        target_type = target_col.data_type if target_col else None
        type_status = "unknown"
        if source_type and target_type:
            type_status = ("same_declared_type" if "".join(source_type.upper().split()) == "".join(target_type.upper().split())
                           else "review_required")
        evidence.append({"source": source, "target": target, "sourceType": source_type,
                         "targetType": target_type, "typeStatus": type_status})
    warnings = ["Target grain, partition strategy and deployment require human confirmation.",
                "This is a single-source direct mapping draft without inferred joins."]
    if not target_metadata:
        warnings.append("Target schema and field order have not been verified against metadata.")
    if not target_partition_fields:
        warnings.append("Target partition declaration is not confirmed by metadata; do not use as an approved overwrite.")
    if any(row["typeStatus"] != "same_declared_type" for row in evidence):
        warnings.append("Type compatibility is not fully established; confirm conversions without guessing casts.")
    return {
        "sql": statement + ";", "sourceProjectionSql": select_sql + ";",
        "status": "draft_requires_human_review", "execution_allowed": False, "requiresApproval": True,
        "sourceTable": source_table, "targetTable": target_table, "mappings": evidence,
        "targetMetadataFound": target_metadata is not None,
        "sourcePeriodField": source_partition, "targetPartitionField": target_partition,
        "targetPartitionStatus": "declared_match" if target_partition_fields else "not_verified",
        "warnings": warnings,
    }


def generate_dq_checks(table: str, available_columns: set[str], *,
                       required_columns: list[str] | None = None,
                       unique_keys: list[str] | None = None, period_field: str | None = None) -> dict[str, Any]:
    table = identifier(table, qualified=True)
    required = required_columns or []
    keys = unique_keys or []
    for name in [*required, *keys]:
        if identifier(name) not in available_columns:
            raise ValueError(f"Unknown governed column: {name}")
    if len(required) > 40 or len(keys) > 10:
        raise ValueError("Too many quality rules")
    if period_field and identifier(period_field) not in available_columns:
        raise ValueError("Unknown period field")
    period_predicate = period_field + " = '${dt}'" if period_field else ""
    where = " WHERE " + period_predicate if period_predicate else ""
    checks = [{
        "rule": "row_count", "sql": f"SELECT COUNT(*) AS row_count FROM {table}{where};",
        "expected": "Review against an agreed source reconciliation count",
    }]
    for col in dict.fromkeys(required):
        checks.append({
            "rule": f"not_null:{col}",
            "sql": f"SELECT COUNT(*) AS null_count FROM {table}{where + ' AND ' if where else ' WHERE '}{col} IS NULL;",
            "expected": "null_count = 0 if the field is governed as required",
        })
    if keys:
        key_names = ", ".join(dict.fromkeys(keys))
        checks.append({
            "rule": "unique_key",
            "sql": (f"SELECT {key_names}, COUNT(*) AS duplicate_count FROM {table}{where} "
                    f"GROUP BY {key_names} HAVING COUNT(*) > 1;"),
            "expected": "No duplicate key rows if the target grain is confirmed",
        })
    return {"checks": checks, "periodField": period_field, "execution_allowed": False, "status": "draft_only",
            "warnings": ["No check has been executed; thresholds must be confirmed by data owners."]}
