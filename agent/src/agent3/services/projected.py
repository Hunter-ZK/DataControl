"""Deterministic organization metadata operations, opt-in by a trusted host only."""
from __future__ import annotations

from dataclasses import asdict
from datetime import date
from hashlib import sha256

from agent3.context.builder import ContextBuilder
from agent3.context.linker import select_columns, word_candidates
from agent3.knowledge.injection import scan_retrieved_evidence
from agent3.knowledge.verified_sql import reference_evidence
from agent3.metadata.projection import MetadataProjection, ProjectionProvider, RequestBinding
from agent3.sql.validation.delivery import check_references


def _rank(query: str, entry, terms: set[str]) -> int:
    names = [entry.name, entry.cn_name] if hasattr(entry, "cn_name") else [entry.full_name, *entry.aliases]
    if query == entry.asset_id.casefold():
        return 4
    if query == names[0].casefold():
        return 3
    if any(query == s.casefold() for s in names if s):
        return 2
    if any(s and s.casefold() in query for s in names):
        return 1
    if any(s and s.casefold() in terms for s in names):
        return 0
    return -1


def _references(view: MetadataProjection, question: str, confirmed: frozenset[str]):
    summaries, templates = [], []
    for row in view.templates:
        if (row.approved is not True or row.sanitized is not True or not row.version
                or not row.reviewed_at or not row.code or not row.title or not row.field_ids
                or not row.table_ids or row.purpose != view.binding.purpose
                or not row.relationship_ids.issubset(view.relationship_ids)
                or len(row.sql) > 2400 or row.sql_sha256 != sha256(row.sql.encode()).hexdigest()
                or scan_retrieved_evidence(str(row))):
            continue
        if not (row.table_ids & confirmed or row.metric_ids & confirmed
                or question in row.title.casefold() or row.title.casefold() in question):
            continue
        refs = check_references(view, row.sql, row.dialect, row.metric_ids, template=True)
        if not refs or refs != (row.table_ids | row.field_ids):
            continue
        table_ids = frozenset(t.asset_id for t in view.tables)
        if refs & table_ids != row.table_ids or (len(row.table_ids) > 1 and not row.relationship_ids):
            continue
        dependencies = refs | row.metric_ids | row.relationship_ids
        if not dependencies.issubset(confirmed):
            summaries.append({"sqlCode": row.code, "version": row.version, "title": row.title[:200],
                              "authority": "candidate_only", "currentTaskValidated": False})
        else:
            item = reference_evidence({"sqlCode": row.code, "version": row.version, "title": row.title,
                "sqlText": row.sql, "dialect": row.dialect, "reviewedAt": row.reviewed_at,
                "reviewStatus": "APPROVED", "authority": "reference_only",
                "tables": sorted(t.full_name for t in view.tables if t.asset_id in row.table_ids),
                "metricCodes": sorted(row.metric_ids)}, sql_limit=2400)
            if item:
                templates.append(item)
    return summaries[:3], templates[:3]


class ProjectedMetadata:
    def __init__(self, provider: ProjectionProvider):
        self._provider = provider

    def context(self, binding: RequestBinding, question: str, *,
                confirmed: frozenset[str] = frozenset(), limit: int = 12) -> dict:
        """No user history or raw query echoed. All counts follow visibility checks."""
        query = question.strip().casefold()
        if not query or len(query) > 500 or not 1 <= limit <= 40:
            raise ValueError("Invalid context input")
        view = self._provider.read(binding, "context")
        visible = {t.asset_id for t in view.tables} | {f.asset_id for t in view.tables for f in t.columns}
        visible.update(m.id for m in view.metrics)
        visible.update(view.relationship_ids)
        linked = visible.intersection(confirmed)
        blockers = [] if confirmed.issubset(visible) else ["EVIDENCE_UNAVAILABLE"]
        words = word_candidates(query, view.words)
        terms = {term for word in words for term in word.terms}
        candidates = []
        for table in view.tables:
            for item in (table, *table.columns):
                score = _rank(query, item, terms)
                if score >= 0:
                    candidates.append({"assetId": item.asset_id, "tableId": table.asset_id,
                                       "rank": score, "authority": "candidate_only"})
        candidates.sort(key=lambda item: (-item["rank"], item["assetId"]))
        facts, hints = [], []
        for rule in view.rules:
            if (not rule.code or not rule.version or not rule.source or not rule.content
                    or not rule.dependencies.issubset(visible) or scan_retrieved_evidence(str(rule))):
                continue
            if not (linked.intersection(rule.dependencies) or query in rule.title.casefold()
                    or rule.title.casefold() in query):
                continue
            if rule.conflicts_with_definition:
                blockers.append("RULE_CONFLICT")
            complete = (rule.applicability_confirmed and not rule.conflicts_with_definition
                        and bool(rule.dependencies) and rule.dependencies.issubset(linked))
            (facts if complete else hints).append({"code": rule.code, "version": rule.version,
                "title": rule.title, "scope": rule.scope, "source": rule.source,
                "content": rule.content, "applicabilityConfirmed": complete})
        summaries, examples = _references(view, query, frozenset(linked))
        if not linked and not candidates and not words and not hints and not summaries:
            blockers.append("NO_EVIDENCE")
        self._provider.confirm(view)
        return ContextBuilder.build({
            "knowledgeRevision": binding.knowledge_revision,
            "confirmed": {"assetIds": sorted(linked), "rules": facts},
            "candidates": {"assets": candidates[:limit], "total": len(candidates),
                "rules": hints[:3], "words": [asdict(w) for w in words], "templates": summaries},
            "references": [] if blockers else examples,
            "missing": ["请核对适用范围或补充依据。"] if blockers else [],
            "blockers": sorted(set(blockers)), "executionAllowed": False,
        }).to_dict()

    def fields(self, binding: RequestBinding, table_id: str, *, question: str = "",
               required: frozenset[str] = frozenset(), offset: int = 0, limit: int = 24) -> dict:
        view = self._provider.read(binding, "schema")
        table = next((t for t in view.tables if t.asset_id == table_id), None)
        result = {"fields": [], "nextOffset": None, "blockers": ["EVIDENCE_UNAVAILABLE"]}
        if table:
            by_id = {f.asset_id: f.name for f in table.columns}
            priority = {by_id[key] for key in required if key in by_id} | set(table.partition_fields)
            blockers = []
            if not required.issubset(by_id) or len(priority) > limit:
                blockers.append("FIELD_BUDGET_OR_MISSING")
            if not table.partition_metadata_known:
                blockers.append("PARTITION_METADATA_UNKNOWN")
            page = select_columns(table, question, priority, words=word_candidates(question, view.words),
                                  limit=limit, offset=offset)
            result = {"fields": [asdict(f) for f in page], "blockers": blockers,
                      "nextOffset": offset + len(page) if offset + len(page) < len(table.columns) else None}
        self._provider.confirm(view)
        return result

    def codes(self, binding: RequestBinding, field_id: str, *, role: str, label: str,
              as_of: date, version: str) -> dict:
        view = self._provider.read(binding, "codes")
        column = next((f for t in view.tables for f in t.columns if f.asset_id == field_id), None)
        matches = {c.value for c in view.codes if column and column.code_table_no
                   and c.approved is True and c.tenant == binding.tenant
                   and c.field_id == field_id and c.code_table_no == column.code_table_no
                   and role and c.field_role == role and version and c.version == version
                   and c.valid_from <= as_of < c.valid_until and label and c.label == label
                   and c.value and not scan_retrieved_evidence(str(c))}
        self._provider.confirm(view)
        if len(matches) != 1:
            return {"status": "needs_clarification", "matches": []}
        return {"status": "approved", "matches": sorted(matches), "version": version}
