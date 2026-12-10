"""Explicit synthetic fixtures and independent expected results for local tests.

No production connections, arbitrary DDL, uploaded files, or external paths.
This module is not exposed to MCP or the Portal until OS isolation is accepted.
"""
from collections import Counter
import hashlib
import json
import math
from datetime import date
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Scalar = str | int | float | bool | None
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}", re.ASCII)


class ColumnSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str
    type: Literal["VARCHAR", "BIGINT", "DOUBLE", "BOOLEAN", "DATE"]


class FixtureTable(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str
    columns: list[ColumnSpec] = Field(min_length=1, max_length=32)
    rows: list[list[Scalar]] = Field(max_length=500)

    @model_validator(mode="after")
    def check_shape(self):
        names = [col.name for col in self.columns]
        if not all(_IDENT.fullmatch(name) for name in [self.name, *names]):
            raise ValueError("Invalid fixture identifier")
        if len({name.casefold() for name in names}) != len(names):
            raise ValueError("Duplicate fixture column")
        if any(len(row) != len(names) for row in self.rows):
            raise ValueError("Fixture row width mismatch")
        for row in self.rows:
            for column, cell in zip(self.columns, row):
                if cell is None:
                    continue
                kind = column.type
                if kind in {"VARCHAR", "DATE"}:
                    valid = type(cell) is str
                    if valid and kind == "DATE":
                        try:
                            valid = date.fromisoformat(cell).isoformat() == cell
                        except ValueError:
                            valid = False
                elif kind == "BIGINT":
                    valid = type(cell) is int
                elif kind == "DOUBLE":
                    valid = (type(cell) is int and -(2**63) <= cell < 2**63
                             or type(cell) is float and math.isfinite(cell))
                else:
                    valid = type(cell) is bool
                if not valid:
                    raise ValueError("Fixture cell type does not match declared column")
        return self


class SQLTestCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    sql: str = Field(min_length=1, max_length=12000)
    dialect: Literal["maxcompute", "hive", "duckdb"] = "maxcompute"
    tables: list[FixtureTable] = Field(min_length=1, max_length=8)
    expected_columns: list[str] = Field(min_length=1, max_length=32)
    expected_rows: list[list[Scalar]] = Field(max_length=100)
    ordered: bool = False

    @model_validator(mode="after")
    def check_case(self):
        if len({t.name.casefold() for t in self.tables}) != len(self.tables):
            raise ValueError("Duplicate fixture table")
        if any(not c or len(c) > 256 for c in self.expected_columns):
            raise ValueError("Invalid expected column label")
        if any(len(row) != len(self.expected_columns) for row in self.expected_rows):
            raise ValueError("Expected row width mismatch")
        for row in [r for t in self.tables for r in t.rows] + self.expected_rows:
            for cell in row:
                if isinstance(cell, float) and not math.isfinite(cell):
                    raise ValueError("Non-finite fixture number")
                if isinstance(cell, str) and len(cell) > 256:
                    raise ValueError("Fixture cell too long")
                if isinstance(cell, int) and not -(2**63) <= cell < 2**63:
                    raise ValueError("Fixture integer out of range")
        if len(self.model_dump_json().encode("utf-8")) > 200_000:
            raise ValueError("Fixture payload too large")
        return self


def _row_key(row):
    return json.dumps(row, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def evaluate_case(case: SQLTestCase) -> dict:
    from agent3.evaluation.synthetic_sandbox import run_synthetic_query

    result = run_synthetic_query(case.sql, dialect=case.dialect, fixture=case)
    if result["status"] != "completed":
        return {**result, "assertion": "not_run"}
    actual = [_row_key(row) for row in result["rows"]]
    expected = [_row_key(row) for row in case.expected_rows]
    actual_counts, expected_counts = Counter(actual), Counter(expected)
    rows_match = actual == expected if case.ordered else actual_counts == expected_counts
    columns_match = result["columns"] == case.expected_columns
    passed = rows_match and columns_match

    def samples(counts):
        return [{"row": json.loads(key), "count": count}
                for key, count in sorted(counts.items())[:10]]

    missing = expected_counts - actual_counts
    unexpected = actual_counts - expected_counts
    mismatch = None
    if case.ordered and not rows_match:
        mismatch = next((i for i, pair in enumerate(zip(actual, expected))
                         if pair[0] != pair[1]), min(len(actual), len(expected)))
    comparison = {"columnsMatch": columns_match, "rowsMatch": rows_match,
                  "ordered": case.ordered, "firstMismatchIndex": mismatch,
                  "expectedRowCount": len(expected), "actualRowCount": len(actual),
                  "missingRowCount": sum(missing.values()),
                  "unexpectedRowCount": sum(unexpected.values()),
                  "missingSamples": samples(missing), "unexpectedSamples": samples(unexpected)}
    return {**result, "comparison": comparison, "assertion": "passed" if passed else "failed",
            "businessCorrectness": "fixture_assertions_passed" if passed else "fixture_assertions_failed",
            "expectedColumns": case.expected_columns, "expectedRows": case.expected_rows}


def evaluate_input(raw: bytes) -> tuple[dict, int]:
    """Bind the report to exact source bytes, not to a browser reserialization."""
    if len(raw) > 200_000:
        raise ValueError("Fixture payload too large")
    result = evaluate_case(SQLTestCase.model_validate_json(raw))
    result = {**result, "schemaVersion": 1, "inputSha256": hashlib.sha256(raw).hexdigest()}
    return result, 0 if result.get("assertion") == "passed" else 1


def main():
    import argparse
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Local synthetic JSON file; defaults to stdin")
    parser.add_argument("--output", type=Path, help="New local UTF-8 report file; defaults to stdout")
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("Use a new report filename")
    try:
        if args.input:
            with args.input.open("rb") as stream:
                raw = stream.read(200_001)
        else:
            raw = sys.stdin.buffer.read(200_001)
        result, code = evaluate_input(raw)
    except (ValueError, TypeError):
        result, code = {"schemaVersion": 1, "status": "invalid_test_case", "assertion": "not_run",
                        "syntheticOnly": True, "productionExecution": False}, 2
    output = json.dumps(result, ensure_ascii=True, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(output)
    else:
        print(output, end="")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
