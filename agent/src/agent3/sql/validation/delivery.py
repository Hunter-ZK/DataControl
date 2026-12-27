"""No execution. Bind a static check to exact text and a fresh, approved projection."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re

from sqlglot import exp
from sqlglot.errors import SqlglotError

from agent3.contracts.authz import AuthzContext
from agent3.metadata.in_memory import InMemoryMetadataProvider
from agent3.metadata.projection import MetadataProjection, ProjectionProvider, RequestBinding
from agent3.semantic.registry import SemanticRegistry
from agent3.sql.analysis.analyzer import SQLAnalyzer
from agent3.sql.validation.validator import SQLValidator


@dataclass(frozen=True, slots=True)
class StaticReceipt:
    """Internal, unsigned record. Never use it to bypass a fresh copy check."""
    binding: RequestBinding
    operation: str
    sql_sha256: str
    dialect: str
    metric_ids: frozenset[str]
    references: frozenset[str]

    def public_status(self) -> dict:
        return {"status": "静态校验通过，未执行", "sqlSha256": self.sql_sha256,
                "dialect": self.dialect, "executionAllowed": False}


def check_references(view: MetadataProjection, sql: str, dialect: str,
                     metric_ids: frozenset[str], *, template: bool = False) -> frozenset[str] | None:
    """Verify physical references under all query blocks on this projection alone."""
    if (not sql or len(sql) > 100_000 or dialect not in {"maxcompute", "odps", "dataworks", "hive"}
            or not metric_ids.issubset({m.id for m in view.metrics})):
        return None
    try:
        statements = SQLAnalyzer().parse_program(sql, dialect=dialect)
        if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
            return None
        tree = statements[0]
        # A partial schema cannot establish what a wildcard would expand to.
        if (tree.find(exp.Star, exp.Into, exp.Command, exp.UDTF, exp.Unnest) is not None
                or any(node.comments for node in tree.walk())
                or any(j.args.get("method") or j.args.get("using") or not j.args.get("on")
                       for j in tree.find_all(exp.Join))):
            return None
        if template and any(not x.is_string or not re.fullmatch(r"\$\{[a-zA-Z_]\w*\}", x.this)
                            for x in tree.find_all(exp.Literal)):
            return None
        authz = AuthzContext(view.binding.principal, session_id=view.binding.session_id,
                             purpose=view.binding.purpose)
        # These private, ephemeral objects hold only the projection. No portal client.
        validator = SQLValidator(InMemoryMetadataProvider(view.tables), SemanticRegistry(view.metrics))
        refs = set()
        for metric_id in sorted(metric_ids) or [None]:
            result = validator.validate(authz, sql, dialect=dialect, metric_id=metric_id, reference_ids=refs)
            if not result.valid or any(i.code in {"PARTITION_METADATA_UNKNOWN", "NO_PARTITION_FILTER"}
                                       for i in result.issues):
                return None
        if not refs.intersection(t.asset_id for t in view.tables):
            return None
        if not refs.intersection(f.asset_id for t in view.tables for f in t.columns):
            return None
        return frozenset(refs)
    except (SqlglotError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
        return None


def review_delivery(provider: ProjectionProvider, binding: RequestBinding, *, operation: str,
                    sql: str, dialect: str, metric_ids: frozenset[str],
                    confirmed_ids: frozenset[str]) -> StaticReceipt | None:
    """Host calls for display and again for copy, passing the final, unchanged SQL."""
    if operation not in {"display", "copy"}:
        return None
    view = provider.read(binding, operation)
    refs = check_references(view, sql, dialect, metric_ids)
    if not refs or not refs.issubset(confirmed_ids):
        return None
    for rule in view.rules:
        if rule.dependencies.intersection(refs | metric_ids) and (
                rule.conflicts_with_definition or not rule.applicability_confirmed or not rule.version):
            return None
    provider.confirm(view)
    return StaticReceipt(binding, operation, sha256(sql.encode()).hexdigest(), dialect, metric_ids, refs)
