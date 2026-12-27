"""Internal static draft compiler for an already authorized, host-supplied calendar rule."""
from __future__ import annotations

from dataclasses import dataclass

from agent3.contracts.authz import AuthzContext
from agent3.metadata.in_memory import InMemoryMetadataProvider
from agent3.metadata.projection import MetadataUnavailable, ProjectionProvider, RequestBinding
from agent3.semantic.compiler import SemanticCompiler
from agent3.semantic.models import QueryIR
from agent3.semantic.periods import RegisteredPeriod, registered_months
from agent3.semantic.registry import SemanticRegistry
from agent3.sql.validation.delivery import StaticReceipt, review_delivery


@dataclass(frozen=True, slots=True)
class PeriodDraft:
    rule: RegisteredPeriod
    period: str
    months: tuple[str, ...]
    sql: str
    receipt: StaticReceipt


def compile_registered_period(provider: ProjectionProvider, binding: RequestBinding, *,
                              rule: RegisteredPeriod, period: str, confirmed_ids: frozenset[str],
                              operation: str, displayed: PeriodDraft | None = None) -> PeriodDraft:
    """Only a trusted host supplies the registered rule; no raw SQL, connectors or execution.

    Display and copy each compile from a fresh projection. Copy additionally requires the
    same displayed result, rule, session, permissions and knowledge revision.
    """
    if (operation not in {"display", "copy"} or (operation == "copy") != (displayed is not None)
            or not isinstance(rule, RegisteredPeriod) or rule.knowledge_revision != binding.knowledge_revision
            or rule.tenant != binding.tenant or rule.department != binding.department
            or not {rule.metric_id, rule.measure_id, rule.time_id, rule.source_id}.issubset(confirmed_ids)):
        raise MetadataUnavailable()
    view = provider.read(binding, operation)
    metric = next((m for m in view.metrics if m.id == rule.metric_id), None)
    table = next((t for t in view.tables if t.asset_id == rule.source_id), None)
    if (not metric or not table or metric.source_entity != table.full_name
            or table.engine.casefold() != rule.dialect or not table.partition_metadata_known
            or table.partition_fields != (metric.time_field,)
            or not (measure := table.column(metric.measure)) or measure.asset_id != rule.measure_id
            or not (date := table.column(metric.time_field)) or date.asset_id != rule.time_id
            or date.data_type.casefold() not in {"string", "varchar", "varchar(7)", "char(7)"}):
        raise MetadataUnavailable()
    try:
        months = registered_months(rule, metric, period)
        compiler = SemanticCompiler(SemanticRegistry(view.metrics), InMemoryMetadataProvider(view.tables))
        auth = AuthzContext(binding.principal, session_id=binding.session_id, purpose=binding.purpose)
        sql = compiler.compile(auth, QueryIR(metric_id=metric.id, time_values=months))
    except (TypeError, ValueError, AttributeError):
        raise MetadataUnavailable() from None
    receipt = review_delivery(provider, binding, operation=operation, sql=sql, dialect=rule.dialect,
                              metric_ids=frozenset({metric.id}), confirmed_ids=confirmed_ids)
    if not receipt or (displayed is not None and (
            displayed.receipt.operation != "display" or displayed.receipt.binding != binding
            or displayed.rule != rule or displayed.period != period or displayed.months != months
            or displayed.sql != sql or displayed.receipt.sql_sha256 != receipt.sql_sha256
            or displayed.receipt.references != receipt.references)):
        raise MetadataUnavailable()
    provider.confirm(view)
    return PeriodDraft(rule, period, months, sql, receipt)
