"""Offline-only synthetic SQL experiments; deliberately not an Agent/MCP tool.

A fresh child process runs one bounded SELECT against hard-coded artificial rows.
DuckDB's external-access restrictions are defense in depth, not an OS sandbox.
Never use this runner for hostile multi-tenant workloads or real business data.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from agent3.evaluation.sql_test_cases import SQLTestCase

from sqlglot import exp, parse
from sqlglot.errors import ErrorLevel
from sqlglot.optimizer.scope import traverse_scope

_DIALECTS = {"maxcompute": "hive", "hive": "hive", "duckdb": "duckdb"}
_TABLES = {"deposit_snapshot", "customer_dim"}
_FUNCTIONS = {"SUM", "COUNT", "AVG", "MIN", "MAX", "COALESCE", "CASE", "IF", "CAST",
              "ABS", "ROUND", "NULLIF", "ROW_NUMBER", "RANK", "DENSE_RANK", "LAG", "LEAD",
              "AND", "OR", "NOT", "IN", "BETWEEN"}
_MAX_SQL = 12000
_MAX_NODES = 1200
_MAX_ROWS = 100


class SandboxRejected(ValueError):
    pass


def _checked_query(sql: str, dialect: str, tables: set[str] | None = None) -> exp.Expression:
    tables = _TABLES if tables is None else tables
    if not isinstance(sql, str) or not sql.strip() or len(sql) > _MAX_SQL:
        raise SandboxRejected("SQL is empty or exceeds the size limit")
    try:
        trees = parse(sql, read=dialect)
        if len(trees) != 1 or not isinstance(trees[0], (exp.Select, exp.SetOperation)):
            raise SandboxRejected("Exactly one SELECT query is required")
        tree = trees[0]
        nodes = list(tree.walk())
        if len(nodes) > _MAX_NODES:
            raise SandboxRejected("AST budget exceeded")
        forbidden = {"command", "attach", "detach", "copy", "pragma", "set", "use",
                     "insert", "update", "delete", "create", "drop", "alter", "into",
                     "parameter", "placeholder", "pivot", "unpivot", "lateral", "unnest"}
        for node in nodes:
            if node.key in forbidden or isinstance(node, exp.With) and node.args.get("recursive"):
                raise SandboxRejected("Unsupported or unsafe query construct")
            if isinstance(node, exp.Func) and (isinstance(node, exp.Anonymous) or node.sql_name() not in _FUNCTIONS):
                raise SandboxRejected("Function outside the synthetic allowlist")
            if isinstance(node, exp.Table):
                if not isinstance(node.this, exp.Identifier) or node.db or node.catalog:
                    raise SandboxRejected("External or qualified table references are not allowed")
        scopes = list(traverse_scope(tree))
        if not scopes or len(scopes) > 20:
            raise SandboxRejected("Unsupported scope or scope budget exceeded")
        for scope in scopes:
            for _, (_, source) in scope.selected_sources.items():
                if isinstance(source, exp.Table) and source.name.casefold() not in tables:
                    raise SandboxRejected("Table outside the synthetic fixture")
        return tree
    except SandboxRejected:
        raise
    except Exception as exc:
        raise SandboxRejected("Query cannot be safely parsed: " + str(exc)[:180]) from exc


def translate_query(sql: str, dialect: str, tables: set[str] | None = None) -> str:
    if dialect not in _DIALECTS:
        raise SandboxRejected("Dialect is not supported by the fixture runner")
    tree = _checked_query(sql, _DIALECTS[dialect], tables)
    try:
        translated = tree.sql(dialect="duckdb", unsupported_level=ErrorLevel.RAISE)
    except Exception as exc:
        raise SandboxRejected("Dialect translation is not supported") from exc
    _checked_query(translated, "duckdb", tables)
    return translated


def run_synthetic_query(sql: str, *, dialect: str = "maxcompute", fixture: SQLTestCase | None = None) -> dict[str, Any]:
    """Parent validates both source and translated SQL; the worker validates again."""
    base = {"syntheticOnly": True, "productionExecution": False,
            "businessCorrectness": "not_verified", "sourceDialect": dialect}
    try:
        tables = {table.name.casefold() for table in fixture.tables} if fixture else None
        translated = translate_query(sql, dialect, tables)
    except SandboxRejected as exc:
        return {**base, "status": "rejected", "syntheticExecuted": False, "error": str(exc)}
    # Keep only OS bootstrap environment. Do not inherit API keys or database credentials.
    keep = {"PATH", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "TEMP", "TMP", "TMPDIR"}
    env = {key: value for key, value in os.environ.items() if key.upper() in keep}
    env["PYTHONIOENCODING"] = "utf-8"
    with tempfile.TemporaryDirectory(prefix="agent3-synthetic-") as directory:
        try:
            child = subprocess.run([sys.executable, "-m", "agent3.evaluation.synthetic_sandbox"],
                input=json.dumps({"sql": translated, "fixture": fixture.model_dump(mode="json") if fixture else None}, ensure_ascii=False), text=True, encoding="utf-8",
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=directory, env=env,
                timeout=12, check=False)
        except subprocess.TimeoutExpired:
            return {**base, "status": "timeout", "syntheticExecuted": None}
        except OSError:
            return {**base, "status": "worker_failed", "syntheticExecuted": False}
    if child.returncode:
        return {**base, "status": "worker_failed", "syntheticExecuted": None}
    try:
        result = json.loads(child.stdout)
        if not isinstance(result, dict):
            raise ValueError("Invalid worker result")
    except (ValueError, TypeError):
        return {**base, "status": "worker_failed", "syntheticExecuted": None}
    return {**base, **result, "translatedSql": translated}


def _worker(sql: str, fixture: SQLTestCase | None = None) -> dict:
    import duckdb

    tables = {table.name.casefold() for table in fixture.tables} if fixture else None
    _checked_query(sql, "duckdb", tables)
    connection = duckdb.connect(":memory:", config={
        "enable_external_access": "false", "allow_unsigned_extensions": "false",
        "autoinstall_known_extensions": "false", "autoload_known_extensions": "false",
        "threads": "1", "memory_limit": "128MB", "max_temp_directory_size": "0B",
    })
    executed = False
    try:
        if fixture is not None:
            # Identifiers and column types have been validated; rows are bound parameters.
            for table in fixture.tables:
                columns = ", ".join(f'"{col.name}" {col.type}' for col in table.columns)
                connection.execute(f'CREATE TABLE "{table.name}" ({columns})')
                if table.rows:
                    placeholders = ", ".join("?" for _ in table.columns)
                    connection.executemany(f'INSERT INTO "{table.name}" VALUES ({placeholders})', table.rows)
        else:
            # All data are fictional and deliberately exercise edge cases:
            # A has two institutions; B falls; C has no history; D is history-only;
            # E is zero balance; F is unchanged; G moves between categories.
            connection.execute("""CREATE TABLE deposit_snapshot (
                period VARCHAR, customer_id VARCHAR, org_id VARCHAR,
                customer_type VARCHAR, balance BIGINT)""")
            connection.executemany("INSERT INTO deposit_snapshot VALUES (?, ?, ?, ?, ?)", [
                ("202610", "A", "X", "R", 60), ("202610", "A", "Y", "R", 50),
                ("202510", "A", "X", "R", 80),
                ("202610", "B", "X", "R", 30), ("202510", "B", "X", "R", 40),
                ("202610", "C", "Y", "R", 25), ("202510", "D", "X", "R", 100),
                ("202610", "E", "X", "R", 0), ("202610", "F", "X", "R", 20),
                ("202510", "F", "X", "R", 20), ("202610", "G", "X", "R", 45),
                ("202510", "G", "X", "C", 60),
            ])
            connection.execute("CREATE TABLE customer_dim (customer_id VARCHAR, tag VARCHAR)")
            connection.executemany("INSERT INTO customer_dim VALUES (?, ?)",
                                   [("A", "one"), ("A", "two"), ("B", "one"), ("C", "one")])
        connection.execute("SET lock_configuration = true")
        executed = True
        cursor = connection.execute("SELECT * FROM (" + sql + ") AS synthetic_result LIMIT 101")
        if len(cursor.description) > 32:
            return {"status": "column_limit", "syntheticExecuted": True}
        rows = cursor.fetchmany(_MAX_ROWS + 1)
        if len(rows) > _MAX_ROWS:
            return {"status": "row_limit", "syntheticExecuted": True}
        # Restrict result transport; don't serialize arbitrary engine objects.
        def scalar(value):
            if value is None or isinstance(value, (str, int, float, bool)):
                if isinstance(value, str) and len(value) > 256:
                    raise ValueError("Result cell exceeds limit")
                return value
            value = str(value)
            if len(value) > 256:
                raise ValueError("Result cell exceeds limit")
            return value
        return {"status": "completed", "syntheticExecuted": True,
                "columns": [x[0] for x in cursor.description],
                "rows": [[scalar(value) for value in row] for row in rows]}
    except Exception as exc:
        return {"status": "execution_error", "syntheticExecuted": executed, "error": str(exc)[:240]}
    finally:
        connection.close()


if __name__ == "__main__":
    try:
        request = json.loads(sys.stdin.read(450001))
        from agent3.evaluation.sql_test_cases import SQLTestCase
        fixture = SQLTestCase.model_validate(request["fixture"]) if request.get("fixture") is not None else None
        print(json.dumps(_worker(request["sql"], fixture), ensure_ascii=True, allow_nan=False))
    except Exception:
        raise SystemExit(1)
