from __future__ import annotations

import re

from sqlglot import exp

from agent3.contracts.authz import AuthzContext
from agent3.metadata.provider import MetadataProvider
from agent3.semantic.compiler import SemanticCompileError, _filter_sql
from agent3.semantic.models import Additivity, MandatoryFilter
from agent3.semantic.periods import distinct_key
from agent3.semantic.registry import SemanticRegistry
from agent3.sql.analysis.analyzer import SQLAnalysisError, SQLAnalyzer
from agent3.sql.validation.scopes import guaranteed, validate_sources
from agent3.sql.validation.models import (
    IssueAction,
    SQLOperation,
    SQLRiskLevel,
    Severity,
    ValidationIssue,
    ValidationResult,
)


_QUERY_KEYS = {"select", "union", "except", "intersect"}
_DML_KEYS = {"insert", "update", "delete", "merge"}
_DDL_KEYS = {"create", "alter", "drop", "truncate", "truncatetable", "rename"}
_ACCESS_KEYS = {"grant", "revoke"}
_DESTRUCTIVE_KEYS = {"drop", "truncate", "truncatetable"}


class SQLValidator:
    """Deterministic static quality gate for generated MaxCompute SQL.

    Validation answers whether SQL is structurally and semantically trustworthy.
    It does not grant execution permission. DataControl remains generation-only for
    SELECT, DML, DDL and access-control statements alike.
    """

    def __init__(self, metadata: MetadataProvider, semantics: SemanticRegistry) -> None:
        self._metadata = metadata
        self._semantics = semantics
        self._analyzer = SQLAnalyzer()

    def validate(
        self,
        authz: AuthzContext,
        sql: str,
        *,
        dialect: str = "maxcompute",
        metric_id: str | None = None,
        reference_ids: set[str] | None = None,
    ) -> ValidationResult:
        issues: list[ValidationIssue] = []

        if dialect.strip().casefold() in {"maxcompute", "odps", "dataworks"}:
            normalized_text = " ".join(sql.strip().lower().split())
            if re.search(r"\binsert\s+overwrite\s+(?!table\b)", normalized_text):
                issues.append(
                    ValidationIssue(
                        "MAXCOMPUTE_INSERT_OVERWRITE_TABLE_REQUIRED",
                        Severity.ERROR,
                        "检测到 INSERT OVERWRITE 后未使用 TABLE 关键字。",
                        "改为 INSERT OVERWRITE TABLE 目标表 ...",
                        {"dialect": dialect},
                        IssueAction.AUTO_FIX,
                        True,
                    )
                )

        try:
            statements = self._analyzer.parse_program(sql, dialect=dialect)
        except SQLAnalysisError as exc:
            if issues:
                return ValidationResult(False, dialect, tuple(issues))
            return ValidationResult(
                False,
                dialect,
                (
                    ValidationIssue(
                        "SQL_PARSE_ERROR",
                        Severity.ERROR,
                        str(exc),
                        "检查 SQL 语法与方言",
                        action=IssueAction.BLOCK,
                    ),
                ),
            )

        if len(statements) != 1:
            return ValidationResult(
                False,
                dialect,
                (
                    ValidationIssue(
                        "MULTI_STATEMENT_NOT_ALLOWED",
                        Severity.ERROR,
                        f"一次 validate_sql 只能提交一条语句，当前检测到 {len(statements)} 条",
                        "拆分 SQL 后逐条校验",
                        {"statement_count": len(statements)},
                        IssueAction.BLOCK,
                    ),
                ),
            )

        try:
            analysis = self._analyzer.analyze(sql, dialect=dialect)
            tree = statements[0]
        except SQLAnalysisError as exc:
            return ValidationResult(
                False,
                dialect,
                (
                    ValidationIssue(
                        "SQL_PARSE_ERROR",
                        Severity.ERROR,
                        str(exc),
                        action=IssueAction.BLOCK,
                    ),
                ),
            )

        statement_key = tree.key.casefold()
        operation = self._operation(statement_key)
        risk_level = self._risk_level(statement_key, operation)

        if operation is SQLOperation.UNKNOWN:
            issues.append(
                ValidationIssue(
                    "UNCLASSIFIED_STATEMENT",
                    Severity.ERROR,
                    f"当前静态校验器尚不能可靠识别语句类型 {analysis.statement_type}",
                    "补充该 MaxCompute 语句类型的静态规则后再纳入可信 SQL",
                    {"statement_type": analysis.statement_type},
                    IssueAction.BLOCK,
                )
            )
        elif statement_key in _DESTRUCTIVE_KEYS:
            issues.append(
                ValidationIssue(
                    "DESTRUCTIVE_STATEMENT_GENERATION_ONLY",
                    Severity.WARNING,
                    f"检测到高风险语句 {analysis.statement_type}；DataControl 仅校验和生成，不执行。",
                    "执行前必须在 DataControl 之外走人工变更与审批流程。",
                    {"statement_type": analysis.statement_type},
                    IssueAction.ADVISORY,
                )
            )
        elif operation in {SQLOperation.DML, SQLOperation.DDL, SQLOperation.ACCESS_CONTROL}:
            issues.append(
                ValidationIssue(
                    "MUTATING_STATEMENT_GENERATION_ONLY",
                    Severity.INFO,
                    f"检测到 {analysis.statement_type}；当前结果仅用于代码生成与静态校验，不具备执行能力。",
                    "如需上线执行，请在生产开发平台中按既有变更流程处理。",
                    {"statement_type": analysis.statement_type, "operation": operation.value},
                    IssueAction.ADVISORY,
                )
            )

        issues.extend(validate_sources(self._metadata, authz, tree, dialect, reference_ids=reference_ids))

        if metric_id:
            issues.extend(self._validate_metric(authz, tree, metric_id))

        return ValidationResult(
            valid=not any(issue.blocking for issue in issues),
            dialect=dialect,
            issues=tuple(issues),
            normalized_sql=analysis.normalized_sql,
            statement_type=analysis.statement_type,
            operation=operation,
            risk_level=risk_level,
            execution_allowed=False,
        )

    @staticmethod
    def _operation(statement_key: str) -> SQLOperation:
        if statement_key in _QUERY_KEYS:
            return SQLOperation.QUERY
        if statement_key in _DML_KEYS:
            return SQLOperation.DML
        if statement_key in _DDL_KEYS:
            return SQLOperation.DDL
        if statement_key in _ACCESS_KEYS:
            return SQLOperation.ACCESS_CONTROL
        return SQLOperation.UNKNOWN

    @staticmethod
    def _risk_level(statement_key: str, operation: SQLOperation) -> SQLRiskLevel:
        if statement_key in _DESTRUCTIVE_KEYS:
            return SQLRiskLevel.CRITICAL
        if operation in {SQLOperation.DML, SQLOperation.ACCESS_CONTROL}:
            return SQLRiskLevel.HIGH
        if operation is SQLOperation.DDL:
            return SQLRiskLevel.MEDIUM
        if operation is SQLOperation.QUERY:
            return SQLRiskLevel.LOW
        return SQLRiskLevel.HIGH

    @staticmethod
    def _table_name(table: exp.Table) -> str:
        parts = [part for part in (table.catalog, table.db, table.name) if part]
        return ".".join(parts)

    def _validate_metric(
        self,
        authz: AuthzContext,
        tree: exp.Expression,
        metric_id: str,
    ) -> list[ValidationIssue]:
        metric = self._semantics.get(authz, metric_id)
        if metric is None:
            return [
                ValidationIssue(
                    "UNKNOWN_METRIC",
                    Severity.ERROR,
                    f"未知指标: {metric_id}",
                    "先调用 resolve_metric 获取认证指标",
                    action=IssueAction.BLOCK,
                )
            ]

        issues: list[ValidationIssue] = []
        # Governed single-metric validation is conservative for the standard
        # projection. A nested unrelated aggregate cannot satisfy it.
        projections = [node.this if isinstance(node, exp.Alias) else node
                       for node in tree.selects] if isinstance(tree, exp.Select) else []
        def matching_aggregate(node: exp.Expression) -> bool:
            if metric.aggregation.casefold() == "count_distinct":
                key = distinct_key(metric)
                if (not key or not isinstance(node, exp.Count) or node.expressions
                        or not isinstance(node.this, exp.Distinct) or len(node.this.expressions) != 1):
                    return False
                column = node.this.expressions[0]
                return isinstance(column, exp.Column) and column.name.casefold() == key.casefold()
            return (isinstance(node, exp.AggFunc) and node.key.casefold() == metric.aggregation.casefold()
                    and isinstance(node.this, exp.Column) and node.this.name.casefold() == metric.measure.casefold())

        matched_agg = any(matching_aggregate(node) for node in projections)
        if not matched_agg:
            issues.append(
                ValidationIssue(
                    "METRIC_MISMATCH",
                    Severity.ERROR,
                    f"指标 {metric.id} 要求 {metric.aggregation}({metric.measure})",
                    f"使用 {metric.aggregation}({metric.measure})",
                    {
                        "metric_id": metric.id,
                        "aggregation": metric.aggregation,
                        "measure": metric.measure,
                    },
                    IssueAction.BLOCK,
                )
            )

        from_clause = tree.args.get("from_") if isinstance(tree, exp.Select) else None
        source = from_clause.this if from_clause is not None else None
        if (not isinstance(source, exp.Table)
                or self._table_name(source).casefold() != metric.source_entity.casefold()
                or tree.args.get("joins")
                or len(list(tree.find_all(exp.Table))) != 1):
            issues.append(ValidationIssue(
                "METRIC_SCOPE_UNSUPPORTED", Severity.ERROR,
                "标准指标校验要求唯一且明确的治理来源表；复杂查询需要单独分析。",
                "按治理指标编译标准查询，或明确复杂SQL的来源与口径后独立核验。",
                action=IssueAction.BLOCK,
            ))
        where = tree.args.get("where") if isinstance(tree, exp.Select) else None
        for required in metric.mandatory_filters:
            if not self._has_filter(where, required):
                issues.append(
                    ValidationIssue(
                        "MISSING_MANDATORY_FILTER",
                        Severity.ERROR,
                        f"指标 {metric.id} 缺少强制过滤 {required.field} {required.op} {required.value}",
                        "按语义模型补充强制过滤",
                        {"metric_id": metric.id, "field": required.field},
                        IssueAction.BLOCK,
                    )
                )

        if metric.additivity_time is Additivity.NON_ADDITIVE and not self._has_single_period(
            where, metric.time_field
        ):
            issues.append(
                ValidationIssue(
                    "NON_ADDITIVE_OVER_TIME",
                    Severity.ERROR,
                    f"指标 {metric.id} 为时间非可加快照指标，必须限定单个 {metric.time_field}",
                    f"限定单个 {metric.time_field}，或使用 MAX({metric.time_field}) 选择最新快照；不要跨期 SUM",
                    {"metric_id": metric.id, "time_field": metric.time_field},
                    IssueAction.BLOCK,
                )
            )
        return issues

    @staticmethod
    def _has_filter(where: exp.Where | None, required: MandatoryFilter) -> bool:
        if where is None:
            return False
        # Compile the governed predicate once and compare its parsed structure.
        # This shares every operator (including NOT, ESCAPE and typed values)
        # without accepting unrelated literals or predicates in a subquery.
        try:
            expected = SQLAnalyzer().parse("SELECT 1 WHERE " + _filter_sql(required)).args["where"].this
        except (SQLAnalysisError, SemanticCompileError):
            return False

        def matches(node: exp.Expression) -> bool:
            if type(node) is not type(expected):
                return False
            candidate = node.copy()
            columns = list(candidate.find_all(exp.Column))
            if len(columns) != 1 or columns[0].name.casefold() != required.field.casefold():
                return False
            # The source is checked separately by the single-table metric gate.
            columns[0].replace(exp.column(required.field))
            return candidate == expected

        return guaranteed(where.this, matches)

    @classmethod
    def _has_single_period(cls, where: exp.Where | None, field: str) -> bool:
        """Conservatively prove that every boolean branch selects one snapshot.

        In particular, `dt = 'A' OR dt = 'B'` is rejected, while a literal
        equality, a one-value IN, or `dt = (SELECT MAX(dt) ...)` is accepted.
        """
        if where is None:
            return False
        return cls._period_constraint(where.this, field.casefold()) is not None

    @classmethod
    def _period_constraint(
        cls,
        node: exp.Expression | None,
        target: str,
    ) -> tuple[str, str] | None:
        if node is None:
            return None
        if isinstance(node, exp.Paren):
            return cls._period_constraint(node.this, target)

        if isinstance(node, exp.And):
            left = cls._period_constraint(node.this, target)
            right = cls._period_constraint(node.expression, target)
            if left is None:
                return right
            if right is None:
                return left
            return left if left == right else None

        if isinstance(node, exp.Or):
            left = cls._period_constraint(node.this, target)
            right = cls._period_constraint(node.expression, target)
            if left is None or right is None:
                return None
            return left if left == right else None

        if isinstance(node, exp.EQ):
            left, right = node.this, node.expression
            if isinstance(right, exp.Column) and not isinstance(left, exp.Column):
                left, right = right, left
            if not isinstance(left, exp.Column) or left.name.casefold() != target:
                return None
            if isinstance(right, exp.Literal):
                return ("literal", right.sql())
            for aggregate in right.find_all(exp.Max):
                columns = {
                    column.name.casefold()
                    for column in aggregate.find_all(exp.Column)
                }
                if target in columns:
                    return ("max", target)
            return None

        if isinstance(node, exp.In):
            left = node.this
            if not isinstance(left, exp.Column) or left.name.casefold() != target:
                return None
            expressions = list(node.expressions)
            if len(expressions) == 1 and isinstance(expressions[0], exp.Literal):
                return ("literal", expressions[0].sql())
            return None

        return None
