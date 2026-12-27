"""Validate each query block against visible schemas, without rewriting the returned SQL."""
from __future__ import annotations

from collections.abc import Callable

from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import Scope, traverse_scope
from sqlglot.schema import MappingSchema

from agent3.contracts.authz import AuthzContext
from agent3.metadata.models import TableMetadata
from agent3.metadata.provider import MetadataProvider
from agent3.sql.analysis.analyzer import _dialect, _table_name
from agent3.sql.validation.models import IssueAction, Severity, ValidationIssue


def guaranteed(node: exp.Expression | None, matches: Callable[[exp.Expression], bool]) -> bool:
    """Conjunction needs one proof, disjunction needs a proof in every branch."""
    if node is None:
        return False
    if isinstance(node, exp.Paren):
        return guaranteed(node.this, matches)
    if isinstance(node, exp.And):
        return guaranteed(node.this, matches) or guaranteed(node.expression, matches)
    if isinstance(node, exp.Or):
        return guaranteed(node.this, matches) and guaranteed(node.expression, matches)
    return matches(node)


def _constant(node: exp.Expression | None) -> bool:
    return isinstance(node, (exp.Literal, exp.Boolean)) or (
        isinstance(node, exp.Neg) and isinstance(node.this, exp.Literal)
    )


def _partition_predicate(node: exp.Expression, alias: str, keys: set[str]) -> bool:
    # Only a direct comparison against a literal is evidence. A column in a
    # subquery, a self-comparison or a reference inside a function is not.
    column = node.this
    if isinstance(node, (exp.EQ, exp.GT, exp.GTE, exp.LT, exp.LTE)):
        other = node.expression
        if _constant(column):
            column, other = other, column
        bounded = _constant(other)
    elif isinstance(node, exp.In):
        bounded = bool(node.expressions) and all(_constant(e) for e in node.expressions)
    elif isinstance(node, exp.Between):
        bounded = _constant(node.args.get("low")) and _constant(node.args.get("high"))
    else:
        return False
    return (bounded and isinstance(column, exp.Column)
            and column.table.casefold() == alias.casefold() and column.name.casefold() in keys)


def _partition_issues(scope: Scope, tables: dict[str, TableMetadata], number: int):
    where = scope.expression.args.get("where")
    for alias, _ in scope.references:
        source = scope.sources.get(alias)
        if not isinstance(source, exp.Table):
            continue
        table = tables[_table_name(source).casefold()]
        details = {"table": table.full_name, "alias": alias, "scope": number}
        required = table.partition_filter_required
        action = IssueAction.BLOCK if required else IssueAction.ADVISORY
        severity = Severity.ERROR if required else Severity.WARNING
        if not table.partition_metadata_known or (required and not table.partition_fields):
            yield ValidationIssue(
                "PARTITION_METADATA_UNKNOWN", severity,
                f"{table.full_name} 未提供完整分区定义，无法核对分区过滤。",
                "核实分区登记后再评估扫描范围。", details, action,
            )
            continue
        keys = {name.casefold() for name in table.partition_fields}
        if keys and not guaranteed(
            where.this if where else None, lambda node: _partition_predicate(node, alias, keys)
        ):
            yield ValidationIssue(
                "NO_PARTITION_FILTER", severity,
                f"{table.full_name}（{alias}）未确认分区过滤 {', '.join(table.partition_fields)}",
                "在读取该表的查询块内为各条件分支指定明确的分区范围。", details, action,
            )


def validate_sources(
    metadata: MetadataProvider,
    authz: AuthzContext,
    tree: exp.Expression,
    dialect: str,
    *, reference_ids: set[str] | None = None,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    parser = _dialect(dialect)
    try:
        statement = normalize_identifiers(tree.copy(), dialect=parser)
        # A simple UPDATE or DELETE has no SQLGlot Select scope. Check the
        # affected source and WHERE exactly as a read, including its partition
        # policy, but do not attempt to rewrite multi-source mutations.
        if isinstance(statement, (exp.Update, exp.Delete, exp.Merge)):
            if (not isinstance(statement.this, exp.Table)
                    or len(list(statement.find_all(exp.Table))) != 1
                    or statement.find(exp.Select) is not None):
                return [ValidationIssue(
                    "SCOPE_NOT_VERIFIED", Severity.ERROR, "多来源数据变更需单独核对目标表和来源范围。",
                    action=IssueAction.HUMAN_REVIEW,
                )]
            affected = exp.select(*(c.copy() for c in statement.find_all(exp.Column)) or ["*"])
            affected = affected.from_(statement.this.copy())
            where = statement.args.get("where")
            if where is not None:
                affected.set("where", where.copy())
            statement = affected
        scopes = list(traverse_scope(statement))
        # Identify individual CTE references by node, never by a global name.
        # A physical table in another scope may have the very same name.
        virtual = {
            id(ref) for scope in scopes for alias, ref in scope.references
            if isinstance(scope.sources.get(alias), Scope)
        }
        target = statement.this if isinstance(statement, exp.Create) else None
        if isinstance(target, exp.Schema):
            target = target.this
        tables: dict[str, TableMetadata] = {}
        schema = MappingSchema(dialect=parser)
        for node in statement.find_all(exp.Table):
            if node is target or id(node) in virtual:
                continue
            name = _table_name(node)
            if name.casefold() in tables:
                continue
            try:
                table = metadata.get_table(authz, name)
            except RuntimeError:
                return [ValidationIssue(
                    "METADATA_UNAVAILABLE", Severity.ERROR, "元数据暂不可用或分区定义不一致。",
                    "核对来源表与元数据版本。", action=IssueAction.CONTEXT_REQUIRED,
                )]
            if table is None:
                issues.append(ValidationIssue(
                    "UNKNOWN_TABLE", Severity.ERROR, f"表不存在或元数据不可见: {name}",
                    "先调用 search_tables/get_schema 选择已授权表。", {"table": name},
                ))
                continue
            if reference_ids is not None:
                if not table.asset_id or name.casefold() != table.full_name.casefold():
                    return [ValidationIssue("SCOPE_NOT_VERIFIED", Severity.ERROR, "来源需通过完整技术名称确认。")]
                reference_ids.add(table.asset_id)
            tables[name.casefold()] = table
            if scopes and not table.columns:
                issues.append(ValidationIssue(
                    "UNKNOWN_COLUMNS", Severity.ERROR, f"{name} 缺少可验证的字段清单",
                    "补齐可见字段后重试。", {"table": name}, IssueAction.CONTEXT_REQUIRED,
                ))
                continue
            schema.add_table(node.copy(), {c.name: "UNKNOWN" for c in table.columns},
                             dialect=parser, match_depth=False)
        if issues:
            return issues
        if not scopes:
            # DDL without a source query has no SELECT scope.
            for ref in statement.find_all(exp.Column):
                if not any(t.column(ref.name) for t in tables.values()):
                    issues.append(ValidationIssue(
                        "UNKNOWN_COLUMN", Severity.ERROR, f"字段不存在: {ref.name}",
                        "调用 get_schema 核对字段。", {"column": ref.name},
                    ))
            return issues

        try:
            qualified = qualify(statement, dialect=parser, schema=schema, infer_schema=False,
                                expand_stars=True, validate_qualify_columns=True, identify=False)
        except SqlglotError as exc:
            # Retain the public error code for missing qualified CTE outputs.
            cte_reference = any(
                c.table and isinstance(scope.sources.get(c.table), Scope)
                and scope.sources[c.table].is_cte and c.name not in scope.sources[c.table].expression.named_selects
                for scope in scopes for c in scope.columns
            )
            return [ValidationIssue(
                "UNKNOWN_CTE_COLUMN" if cte_reference else "UNKNOWN_COLUMN",
                Severity.ERROR, "字段不存在、来源不明确或未由当前查询块输出。",
                "检查来源别名与每个查询分支的字段清单。", {"reason": str(exc)[:240]},
            )]

        for number, scope in enumerate(traverse_scope(qualified), 1):
            block = scope.expression
            if scope.is_cte or scope.is_derived_table:
                outputs = [name.casefold() for name in block.named_selects]
                if len(set(outputs)) != len(outputs):
                    issues.append(ValidationIssue(
                        "AMBIGUOUS_OUTPUT", Severity.ERROR, "子查询输出包含重复字段名。",
                        "为重复的输出字段指定不同别名。",
                    ))
            if isinstance(block, exp.SetOperation):
                widths = {len(branch.expression.selects) for branch in scope.union_scopes}
                if len(widths) != 1 or block.args.get("by_name"):
                    issues.append(ValidationIssue(
                        "SET_OUTPUT_MISMATCH", Severity.ERROR, "集合分支的输出列无法按位置对应。",
                        "逐一核对分支的输出列和顺序。",
                    ))
            elif not isinstance(block, exp.Select) or any(e.is_star for e in block.selects):
                issues.append(ValidationIssue(
                    "SCOPE_NOT_VERIFIED", Severity.ERROR, "查询块的输出字段无法确认。",
                    "请改为列出明确的来源表与字段。", action=IssueAction.HUMAN_REVIEW,
                ))
            else:
                if reference_ids is not None:
                    # No inferred sources or unresolved nested references at delivery.
                    for column in scope.find_all(exp.Column):
                        source = scope.sources.get(column.table)
                        if isinstance(source, exp.Table):
                            field = tables[_table_name(source).casefold()].column(column.name)
                            if field is not None and field.asset_id:
                                reference_ids.add(field.asset_id)
                                continue
                        elif isinstance(source, Scope) and column.name in source.expression.named_selects:
                            continue
                        elif (not column.table and column.name in block.named_selects
                              and column.find_ancestor(exp.Order) is block.args.get("order")
                              and block.args.get("order") is not None):
                            continue
                        issues.append(ValidationIssue("SCOPE_NOT_VERIFIED", Severity.ERROR, "引用无法确认。"))
                issues.extend(_partition_issues(scope, tables, number))

    except (SqlglotError, KeyError, TypeError, ValueError, RecursionError) as exc:
        issues.append(ValidationIssue(
            "SCOPE_NOT_VERIFIED", Severity.ERROR, "无法可靠解析 SQL 查询块与字段来源。",
            "请核对方言、别名及子查询结构后再试。", {"reason": str(exc)[:240]},
            IssueAction.HUMAN_REVIEW,
        ))
    return issues
