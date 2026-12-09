"""Bounded, metadata-grounded SQLGlot scope/lineage/diff adapter.

Analysis is a static evidence report, not a proof of query equivalence.
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from sqlglot import diff, exp
from sqlglot.lineage import lineage
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import build_scope, traverse_scope
from sqlglot.schema import MappingSchema

from agent3.contracts.authz import AuthzContext
from agent3.metadata.provider import MetadataProvider
from agent3.sql.analysis.analyzer import SQLAnalyzer, _dialect, _table_name

MAX_SQL = 40000
MAX_NODES = 5000
MAX_SCOPES = 80
MAX_TABLES = 40
MAX_OUTPUTS = 80


def _bounded_program(sql: str, dialect: str) -> tuple[exp.Expression, ...]:
    if len(sql) > MAX_SQL:
        raise ValueError("SQL exceeds analysis character budget")
    trees = SQLAnalyzer().parse_program(sql, dialect=dialect)
    if len(trees) > 10 or sum(sum(1 for _ in tree.walk()) for tree in trees if tree is not None) > MAX_NODES:
        raise ValueError("SQL exceeds statement/AST budget")
    if any(tree is None for tree in trees):
        raise ValueError("Empty SQL statement")
    return trees


def _query(tree):
    if isinstance(tree, (exp.Select, exp.SetOperation)):
        return tree
    if isinstance(tree, (exp.Insert, exp.Create)):
        source = tree.args.get("expression")
        if isinstance(source, (exp.Select, exp.SetOperation)):
            return source
    return None


def _render(node, dialect):
    return node.sql(dialect=dialect) if node is not None else ""


def _scope_facts(query, dialect):
    scopes = list(traverse_scope(query))
    if len(scopes) > MAX_SCOPES:
        raise ValueError("SQL exceeds scope budget")
    ids = {id(scope): f"S{i+1}" for i, scope in enumerate(scopes)}
    facts = []
    physical = {}
    for scope in scopes:
        tree = scope.expression
        sources = []
        for alias, (_, source) in sorted(scope.selected_sources.items()):
            if isinstance(source, exp.Table):
                name = _table_name(source)
                physical[name] = source
                sources.append({"alias": alias, "kind": "table", "name": name})
            else:
                sources.append({"alias": alias, "kind": "scope", "scopeId": ids.get(id(source))})
        joins = []
        for join in tree.args.get("joins") or []:
            joins.append({"type": " ".join(filter(None, (join.side, join.kind))) or "INNER",
                          "right": join.this.alias_or_name,
                          "on": _render(join.args.get("on"), dialect),
                          "using": [_render(item, dialect) for item in join.args.get("using") or []],
                          "cardinality": "unverified"})
        facts.append({
            "scopeId": ids[id(scope)], "scopeType": scope.scope_type.name,
            "sources": sources, "outputs": list(tree.named_selects),
            "projections": [_render(x, dialect) for x in tree.selects],
            "groupBy": [_render(x, dialect) for x in (tree.args["group"].expressions if tree.args.get("group") else [])],
            "groupClause": _render(tree.args.get("group"), dialect),
            "where": _render(tree.args.get("where"), dialect),
            "having": _render(tree.args.get("having"), dialect),
            "distinct": bool(tree.args.get("distinct")), "joins": joins,
            "windows": [_render(x, dialect) for x in tree.find_all(exp.Window)
                        if x.find_ancestor(exp.Select) is tree][:20],
            "setOperation": tree.key if isinstance(tree, exp.SetOperation) else None,
            "limit": _render(tree.args.get("limit"), dialect),
        })
    if len(physical) > MAX_TABLES:
        raise ValueError("SQL exceeds physical source budget")
    return facts, physical


def _lineage(query, dialect, schema):
    qualified = qualify(query.copy(), dialect=dialect, schema=schema,
                        validate_qualify_columns=True, identify=False)
    scope = build_scope(qualified)
    names = list(qualified.named_selects)
    if not names or len(names) > MAX_OUTPUTS or len(set(names)) != len(names) or "*" in names:
        raise ValueError("Output names must be unique and resolvable within the output budget")
    results = []
    for name in names:
        root = lineage(name, qualified, scope=scope, dialect=dialect, trim_selects=False)
        leaves = []
        unresolved = []
        for node in root.walk():
            if node.downstream:
                continue
            if isinstance(node.expression, exp.Table):
                leaves.append({"table": _table_name(node.expression),
                               "column": node.name.rsplit(".", 1)[-1].strip('"\x60')})
            elif isinstance(node.expression, exp.Placeholder):
                unresolved.append(node.name)
        results.append({"output": name, "sources": sorted(leaves, key=lambda x: (x["table"], x["column"])),
                        "unresolved": unresolved, "kind": "value_lineage"})
    return results


def analyze_program(metadata: MetadataProvider, authz: AuthzContext, sql: str, *, dialect: str = "maxcompute") -> dict[str, Any]:
    base = {"dialect": dialect, "parserDialect": _dialect(dialect),
            "executionPerformed": False, "businessCorrectness": "not_verified",
            "limitations": ["value_lineage_excludes_filter_and_join_dependencies",
                            "hive_is_maxcompute_approximation", "join_cardinality_not_proven"]}
    try:
        trees = _bounded_program(sql, dialect)
    except (ValueError, TypeError, RecursionError) as exc:
        return {**base, "status": "not_verified", "statements": [], "issues": [str(exc)[:400]]}
    statements = []
    for index, tree in enumerate(trees, 1):
        query = _query(tree)
        item = {"statement": index, "statementType": tree.key.upper(), "status": "not_verified",
                "scopes": [], "physicalSources": [], "lineage": [], "issues": []}
        statements.append(item)
        if query is None:
            item["issues"].append("Unsupported statement for scope analysis")
            continue
        try:
            facts, sources = _scope_facts(query, _dialect(dialect))
            item["scopes"] = facts
            schema = MappingSchema(dialect=_dialect(dialect))
            missing = []
            for name, table in sorted(sources.items()):
                meta = metadata.get_table(authz, name)
                item["physicalSources"].append({"name": name, "metadataFound": meta is not None,
                                                "grain": meta.grain if meta else None})
                if not meta or not meta.columns:
                    missing.append(name)
                    continue
                # Column names, not guessed warehouse type mappings, suffice for qualification.
                schema.add_table(table.copy(), {col.name: "UNKNOWN" for col in meta.columns},
                                 dialect=_dialect(dialect), match_depth=False)
            if missing:
                item["issues"].append("Missing source metadata: " + ", ".join(missing))
                item["status"] = "partial"
                continue
            if isinstance(query, exp.SetOperation):
                item["issues"].append("Set-operation output lineage requires separate verification")
                item["status"] = "partial"
                continue
            item["lineage"] = _lineage(query, _dialect(dialect), schema)
            item["status"] = "partial" if any(x["unresolved"] for x in item["lineage"]) else "analyzed"
        except Exception as exc:
            # SQLGlot can reject ambiguous scopes, dialect extensions or unsupported
            # qualification. Report the gap, never fabricate a source column.
            item["issues"].append(str(exc)[:400])
            item["status"] = "partial" if item["scopes"] else "not_verified"
    return {**base, "status": "analyzed" if all(x["status"] == "analyzed" for x in statements) else "partial",
            "statements": statements, "issues": []}


def compare_programs(metadata: MetadataProvider, authz: AuthzContext, before: str, after: str,
                     *, dialect: str = "maxcompute") -> dict[str, Any]:
    left = analyze_program(metadata, authz, before, dialect=dialect)
    right = analyze_program(metadata, authz, after, dialect=dialect)
    report = {"status": "not_verified", "equivalence": "not_proven", "executionPerformed": False,
              "before": left, "after": right, "changes": [], "astEdits": {}}
    try:
        a, b = _bounded_program(before, dialect), _bounded_program(after, dialect)
        if len(a) != len(b):
            report["changes"].append({"kind": "statement_count", "before": len(a), "after": len(b)})
        edits = Counter()
        # Bound the comparatively expensive SQLGlot semantic diff algorithm.
        for x, y in zip(a, b):
            if sum(1 for _ in x.walk()) + sum(1 for _ in y.walk()) > 1000:
                report["changes"].append({"kind": "ast_diff_budget_exceeded"})
                continue
            edits.update(type(edit).__name__ for edit in diff(x, y) if type(edit).__name__ != "Keep")
        report["astEdits"] = dict(edits)
        for x, y in zip(left["statements"], right["statements"]):
            for i, (s, t) in enumerate(zip(x["scopes"], y["scopes"]), 1):
                for key in ("sources", "projections", "where", "groupBy", "groupClause", "having", "joins", "distinct", "windows", "limit", "setOperation"):
                    if s[key] != t[key]:
                        report["changes"].append({"statement": x["statement"], "scopeOrdinal": i,
                                                   "kind": key, "before": s[key], "after": t[key]})
            if len(x["scopes"]) != len(y["scopes"]):
                report["changes"].append({"statement": x["statement"], "kind": "scope_count",
                                           "before": len(x["scopes"]), "after": len(y["scopes"])})
        report["status"] = "compared" if left["status"] == right["status"] == "analyzed" else "partial"
    except Exception as exc:
        report["error"] = str(exc)[:400]
    report["changes"] = report["changes"][:100]
    return report
