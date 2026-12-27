"""Host-only, request-local organization metadata contract.

The host validates the delegation, live session, grants, classification and
sanitization BEFORE constructing the projection. A binding is not a bearer
credential. There is intentionally no HTTP, model tool, registry or default
service-account fallback in this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Callable

from agent3.knowledge.injection import scan_retrieved_evidence
from agent3.metadata.models import TableMetadata, WordEvidence
from agent3.semantic.models import MetricDefinition


class MetadataUnavailable(PermissionError):
    def __init__(self):
        super().__init__("无法确认资料范围或版本，请重新获取授权。")


@dataclass(frozen=True, slots=True)
class RequestBinding:
    principal: str
    tenant: str
    department: str
    session_id: str
    run_id: str
    purpose: str
    authorization_revision: str
    knowledge_revision: str
    expires_at: datetime
    operations: frozenset[str]


@dataclass(frozen=True, slots=True)
class ApprovedCode:
    tenant: str
    field_id: str
    field_role: str
    code_table_no: str
    version: str
    valid_from: date
    valid_until: date  # Exclusive
    value: str
    label: str
    approved: bool = False


@dataclass(frozen=True, slots=True)
class ApprovedRule:
    code: str
    version: str
    title: str
    source: str
    scope: str
    content: str
    dependencies: frozenset[str]
    applicability_confirmed: bool = False
    conflicts_with_definition: bool = False


@dataclass(frozen=True, slots=True)
class ApprovedTemplate:
    code: str
    version: str
    title: str
    purpose: str
    dialect: str
    reviewed_at: str
    sql: str
    sql_sha256: str
    table_ids: frozenset[str]
    field_ids: frozenset[str]
    metric_ids: frozenset[str] = frozenset()
    relationship_ids: frozenset[str] = frozenset()
    sanitized: bool = False
    approved: bool = False


@dataclass(frozen=True, slots=True)
class MetadataProjection:
    """An approved copy only. No raw catalog JSON, observations or profiles.

    Only technical grants may populate tables. The host must pre-filter every
    nested field, alias, document and relationship for this binding/operation.
    """
    binding: RequestBinding
    operation: str
    approved: bool = False
    tables: tuple[TableMetadata, ...] = ()
    metrics: tuple[MetricDefinition, ...] = ()
    words: tuple[WordEvidence, ...] = ()
    codes: tuple[ApprovedCode, ...] = ()
    rules: tuple[ApprovedRule, ...] = ()
    templates: tuple[ApprovedTemplate, ...] = ()
    relationship_ids: frozenset[str] = frozenset()

    def check_structure(self) -> None:
        if self.approved is not True:
            raise MetadataUnavailable()
        seen = set()
        names = set()
        for table in self.tables:
            if (not table.asset_id or not table.full_name or table.asset_id in seen
                    or table.full_name.casefold() in names or table.row_count_estimate is not None
                    or len(table.column_names) != len(table.columns)
                    or any(not table.column(field) for field in table.partition_fields)
                    or scan_retrieved_evidence(str(table))):
                raise MetadataUnavailable()
            seen.add(table.asset_id)
            names.add(table.full_name.casefold())
            for field in table.columns:
                if not field.name or not field.asset_id or field.asset_id in seen:
                    raise MetadataUnavailable()
                seen.add(field.asset_id)
        by_name = {t.full_name: t for t in self.tables}
        ids = {m.id for m in self.metrics}
        if len(ids) != len(self.metrics):
            raise MetadataUnavailable()
        for metric in self.metrics:
            table = by_name.get(metric.source_entity)
            fields = (metric.measure, metric.time_field, *metric.grain, *metric.valid_dimensions,
                      *(f.field for f in metric.mandatory_filters))
            if (not metric.id or not table or any(f and not table.column(f) for f in fields)
                    or any(i and i not in ids for i in (metric.numerator_metric_id, metric.denominator_metric_id))
                    or scan_retrieved_evidence(str(metric))):
                raise MetadataUnavailable()


ReadProjection = Callable[[RequestBinding, str], MetadataProjection]


class ProjectionProvider:
    def __init__(self, read: ReadProjection | None = None):
        self._read = read

    def read(self, binding: RequestBinding, operation: str) -> MetadataProjection:
        try:
            required = (binding.principal, binding.tenant, binding.department, binding.session_id,
                        binding.run_id, binding.purpose, binding.authorization_revision, binding.knowledge_revision)
            if (not isinstance(binding, RequestBinding) or self._read is None
                    or not all(isinstance(s, str) and s.strip() for s in required)
                    or not binding.principal.startswith("user:") or not binding.principal[5:].strip()
                    or operation not in {"context", "schema", "codes", "display", "copy"}
                    or operation not in binding.operations
                    or binding.expires_at <= datetime.now(timezone.utc)):
                raise MetadataUnavailable()
            result = self._read(binding, operation)
            if (not isinstance(result, MetadataProjection) or result.binding != binding
                    or result.operation != operation or binding.expires_at <= datetime.now(timezone.utc)):
                raise MetadataUnavailable()
            result.check_structure()
            return result
        except Exception:
            # Provider errors must not reveal identifiers or caller-specific counts.
            raise MetadataUnavailable() from None

    def confirm(self, projection: MetadataProjection) -> None:
        # An in-flight revocation or subset change also invalidates a pending response.
        if projection != self.read(projection.binding, projection.operation):
            raise MetadataUnavailable()
