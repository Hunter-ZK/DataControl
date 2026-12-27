"""Bounded metadata context for the existing Harness and MCP tool.

Portal remains authoritative. Search hits are candidate hints, not schema
or metric truth. No SQL execution, invented joins, or full intent validation.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any

from agent3.context.builder import ContextBuilder
from agent3.context.linker import link_field, select_columns, word_candidates
from agent3.contracts.authz import AuthzContext
from agent3.knowledge.injection import scan_retrieved_evidence
from agent3.knowledge.verified_sql import InMemoryVerifiedSQLStore, reference_evidence, reference_summary
from agent3.metadata.models import TableMetadata
from agent3.metadata.provider import MetadataProvider
from agent3.semantic.compiler import SemanticCompiler, SemanticCompileError
from agent3.semantic.models import ComparisonKind, MetricDefinition, QueryIR
from agent3.semantic.registry import SemanticRegistry
from agent3.semantic.validator import SemanticPlanValidator


class ContextService:
    def __init__(self, metadata: MetadataProvider, semantics: SemanticRegistry,
                 verified_sql: InMemoryVerifiedSQLStore):
        self.metadata = metadata
        self.semantics = semantics
        self.verified_sql = verified_sql
        self.validator = SemanticPlanValidator(semantics, metadata)
        self.compiler = SemanticCompiler(semantics, metadata)

    def build(self, authz: AuthzContext, question: str, *,
              task_type: str = "discovery", metric_phrases: tuple[str, ...] = (),
              metric_ids: tuple[str, ...] = (), table_names: tuple[str, ...] = (),
              dimensions: tuple[str, ...] = (), time_values: tuple[str, ...] = (),
              comparison: str = "none") -> dict[str, Any]:
        question = question.strip()
        if not question or len(question) > 500:
            raise ValueError("Context question must contain 1–500 characters")
        if task_type not in {"discovery", "metric_query", "sql_analysis"}:
            raise ValueError("Unsupported context task_type")
        if (len(metric_ids) + len(metric_phrases) > 5 or len(table_names) > 5
                or len(dimensions) > 12 or len(time_values) > 12):
            raise ValueError("Context selection exceeds its bounded input limits")
        if any(not isinstance(x, str) or not x.strip() or len(x) > 200
               for x in (*metric_ids, *metric_phrases, *table_names, *dimensions, *time_values)):
            raise ValueError("Context selections must be nonempty strings up to 200 characters")
        comparison_kind = ComparisonKind(comparison.casefold())
        gaps: list[dict[str, str]] = []
        warnings: list[str] = []

        def gap(code: str, subject: str, message: str):
            record = {"code": code, "subject": subject, "message": message}
            if record not in gaps:
                gaps.append(record)

        def text(value: str, *, limit: int = 400) -> str:
            if scan_retrieved_evidence(value):
                if "instruction_like_retrieved_text" not in warnings:
                    warnings.append("instruction_like_retrieved_text")
                return "[疑似指令内容已省略；请核验原元数据]"
            return value[:limit]

        selected: dict[str, MetricDefinition] = {}
        metric_candidates: dict[str, dict] = {}
        for metric_id in metric_ids:
            metric = self.semantics.get(authz, metric_id)
            if metric is None:
                gap("UNKNOWN_METRIC", metric_id, "指标未登记，不能自行推断。")
            else:
                selected[metric.id] = metric
        for phrase in metric_phrases:
            rows = self.semantics.candidates(authz, phrase, limit=5)
            for score, metric in rows:
                metric_candidates[metric.id] = {"id": metric.id, "name": text(metric.name),
                                                "sourceEntity": metric.source_entity, "rankScore": score}
            exact = [metric for score, metric in rows if score >= 10000 and score == rows[0][0]]
            if len(exact) == 1:
                selected[exact[0].id] = exact[0]
            else:
                gap("METRIC_UNCONFIRMED", phrase, "缺少唯一精确指标，请确认口径。")
        for score, metric in self.semantics.candidates(authz, question, limit=5):
            metric_candidates.setdefault(metric.id, {"id": metric.id, "name": text(metric.name),
                "sourceEntity": metric.source_entity, "rankScore": score})
        if task_type == "metric_query" and not selected:
            gap("METRIC_REQUIRED", "", "请确认指标ID或精确口径后再编译SQL。")

        dependencies: dict[str, MetricDefinition] = {}
        dependency_links: list[dict[str, str]] = []

        def collect_dependencies(metric: MetricDefinition, path: tuple[str, ...]):
            try:
                children = self.compiler.dependencies(authz, metric)
            except SemanticCompileError:
                gap("METRIC_DEPENDENCY_UNRESOLVED", metric.id, "指标依赖或派生公式未治理。")
                return
            for child in children:
                if child.id in path:
                    gap("METRIC_DEPENDENCY_CYCLE", child.id, "指标依赖存在循环。")
                    continue
                if child.source_entity != metric.source_entity:
                    gap("METRIC_DEPENDENCY_SOURCE_MISMATCH", child.id, "指标依赖来源不一致，不能自动关联。")
                    continue
                if child.id not in dependencies and len(dependencies) >= 15:
                    gap("DEPENDENCY_BUDGET", child.id, "指标依赖超过上下文预算，请拆分任务。")
                    continue
                link = {"metricId": metric.id, "dependencyId": child.id}
                if link not in dependency_links:
                    dependency_links.append(link)
                if child.id not in dependencies:
                    dependencies[child.id] = child
                    collect_dependencies(child, (*path, child.id))

        for metric in selected.values():
            collect_dependencies(metric, (metric.id,))

        tables: dict[str, TableMetadata] = {}
        roles: dict[str, set[str]] = {}

        def add_table(name: str, role: str):
            existing = next((t for t in tables.values()
                             if name.casefold() in {t.full_name.casefold(), t.asset_id.casefold()}), None)
            if existing:
                roles[existing.full_name].add(role)
                return
            if len(tables) >= 5:
                if role != "candidate":
                    gap("TABLE_BUDGET", name, "本次上下文最多包含5张表，请拆分任务。")
                return
            try:
                table = self.metadata.get_table(authz, name)
            except (RuntimeError, ValueError):
                table = None
            if table is None or not table.full_name:
                if role != "candidate":
                    gap("TABLE_UNRESOLVED", name, "来源表不存在、名称不唯一或元数据暂不可用。")
                return
            tables[table.full_name] = table
            roles.setdefault(table.full_name, set()).add(role)

        for metric in selected.values():
            add_table(metric.source_entity, "metric_source")
        for name in table_names:
            add_table(name, "requested")

        candidates: list[dict] = []
        retrieval_state = "not_requested"
        discovery = getattr(self.metadata, "search_assets", None)
        try:
            if discovery:
                result = discovery(authz, question, limit=12)
                retrieval_state = str(result.get("vectorStatus", "unknown"))
                for item in result.get("assets", [])[:12]:
                    if not isinstance(item, dict) or not item.get("assetId") or not item.get("assetType"):
                        continue
                    candidates.append({"assetId": item["assetId"], "assetType": item["assetType"],
                        "title": text(str(item.get("title") or "")),
                        "technicalName": item.get("technicalName"), "matchReasons": item.get("matchReasons") or []})
                    key = item.get("assetId") if item["assetType"] == "TABLE" else item.get("parentAssetId")
                    if key and (task_type != "metric_query" or not selected):
                        add_table(str(key), "candidate")
            if not tables:
                for item in self.metadata.search_tables(authz, question, limit=5):
                    add_table(item.full_name, "candidate")
        except (RuntimeError, ValueError):
            retrieval_state = "unavailable"
            warnings.append("metadata_retrieval_unavailable")
        if not tables and (task_type != "discovery" or table_names or dimensions or selected or not candidates):
            gap("NO_TABLE_EVIDENCE", "", "未定位可回查的表结构；不能据此生成字段或关联。")

        metrics = list(selected.values())
        required: dict[str, set[str]] = {name: set() for name in tables}
        governed = {**dependencies, **selected}
        for metric in governed.values():
            names = {metric.measure, metric.time_field, *metric.grain,
                     *(item.field for item in metric.mandatory_filters)}
            table = tables.get(metric.source_entity)
            if table:
                required[table.full_name].update(x.casefold() for x in names if x)
                for name in sorted(names):
                    if name and table.column(name) is None:
                        gap("MISSING_GOVERNED_FIELD", f"{table.full_name}.{name}", "指标登记字段在当前表结构中不存在。")
            if scan_retrieved_evidence(str(asdict(metric))):
                gap("UNTRUSTED_RULE_TEXT", metric.id, "指标定义含疑似指令，须核验后再使用。")

        links: list[dict] = []
        resolved_dimensions: list[str] = []
        targets = [t for t in tables.values() if "metric_source" in roles[t.full_name]]
        if not targets:
            targets = [t for t in tables.values() if "requested" in roles[t.full_name]] or list(tables.values())
        for phrase in dimensions:
            matches = [(t, col) for t in targets for col in link_field(t, phrase)]
            if len(matches) != 1:
                gap("DIMENSION_UNRESOLVED", phrase, "维度未唯一匹配；请指定表及字段。")
                continue
            table, column = matches[0]
            if any(metric.source_entity == table.full_name and metric.valid_dimensions
                   and column.name not in metric.valid_dimensions for metric in metrics):
                gap("DIMENSION_NOT_ALLOWED", phrase, "指标未治理此维度。")
                continue
            required[table.full_name].add(column.name.casefold())
            resolved_dimensions.append(column.name)
            links.append({"phrase": phrase, "table": table.full_name, "field": column.name,
                          "assetId": column.asset_id, "basis": "exact_metadata"})

        preflight = None
        if task_type == "metric_query" and metrics and not gaps:
            try:
                result = self.validator.validate(authz, QueryIR(
                    metric_id=metrics[0].id, metric_ids=tuple(x.id for x in metrics[1:]),
                    dimensions=tuple(resolved_dimensions), time_values=time_values,
                    comparison=comparison_kind))
                preflight = {"valid": result.valid, "issueCodes": [i.code for i in result.issues]}
                for issue in result.issues:
                    gap(issue.code, "", issue.message)
            except (RuntimeError, ValueError):
                gap("SEMANTIC_PREFLIGHT_UNAVAILABLE", "", "语义预检无法完成。")

        words = ()
        word_lookup = getattr(self.metadata, "word_evidence", None)
        if word_lookup and (not candidates or len(links) != len(dimensions)
                            or any(len(t.columns) > 24 for t in tables.values())):
            try:
                words = word_candidates(" ".join((question, *dimensions)), word_lookup(authz))
            except (RuntimeError, ValueError):
                warnings.append("vocabulary_unavailable")

        table_payload = []
        for name, table in tables.items():
            required[name].update(key.casefold() for key in table.partition_fields)
            if not table.partition_metadata_known and "partition_metadata_unknown" not in warnings:
                warnings.append("partition_metadata_unknown")
            if table.partition_filter_required and (not table.partition_metadata_known or not table.partition_fields):
                gap("PARTITION_METADATA_UNKNOWN", name, "要求分区过滤但缺少完整分区定义。")
            fields = select_columns(table, question, required[name], words=words)
            if not required[name].issubset({x.name.casefold() for x in fields}):
                gap("FIELD_BUDGET_OR_MISSING", name, "必要字段缺失或超过上下文预算，请核验。")
            table_payload.append({"assetId": table.asset_id, "tableName": name,
                "title": text(table.aliases[0] if table.aliases else name), "description": text(table.description),
                "grain": text(table.grain) if table.grain else None, "status": table.status,
                "engine": text(table.engine) if table.engine else None,
                "partitionFields": list(table.partition_fields) if table.partition_metadata_known else None,
                "partitionFilterRequired": table.partition_filter_required,
                "roles": sorted(roles[name]), "columnCount": len(table.columns),
                "columnsTruncated": len(fields) < len(table.columns),
                "columns": [{"name": x.name, "dataType": x.data_type, "cnName": text(x.cn_name),
                    "description": text(x.description, limit=120), "assetId": x.asset_id,
                    "codeTableNo": x.code_table_no, "standardNo": x.standard_no,
                    "required": x.name.casefold() in required[name]} for x in fields]})

        lineage = []
        lookup = getattr(self.metadata, "get_lineage_summary", None)
        if lookup:
            for table in list(tables.values())[:4]:
                if not table.asset_id or len(lineage) >= 12:
                    continue
                try:
                    record = lookup(authz, "TABLE", table.asset_id, depth=1)
                    for edge in record.get("edges", [])[:12]:
                        if not isinstance(edge, dict) or not edge.get("srcAssetId") or not edge.get("dstAssetId"):
                            continue
                        item = {"sourceAssetId": edge["srcAssetId"], "targetAssetId": edge["dstAssetId"],
                                "evidence": text(str(edge.get("evidence") or "")),
                                "kind": "recorded_lineage", "joinAuthorized": False}
                        if item not in lineage and len(lineage) < 12:
                            lineage.append(item)
                except (RuntimeError, ValueError):
                    if "lineage_unavailable" not in warnings:
                        warnings.append("lineage_unavailable")

        def metric_definition(metric: MetricDefinition) -> dict:
            definition = asdict(metric)
            definition["name"] = text(metric.name)
            definition["caveats"] = text(metric.caveats)
            if scan_retrieved_evidence(str(asdict(metric))):
                definition = {"id": metric.id, "source_entity": metric.source_entity,
                              "status": "requires_review"}
            return definition

        definitions = [metric_definition(metric) for metric in metrics]
        dependency_definitions = [metric_definition(metric) for metric in dependencies.values()]
        business_rules = []
        candidate_rules = []
        rule_state = "not_supported"
        rule_lookup = getattr(self.metadata, "get_business_rules", None)
        if rule_lookup:
            refs = set()
            code_nos = set()
            standard_nos = set()
            for table in tables.values():
                # Search-only candidates are not confirmed task scope.
                if not roles[table.full_name].intersection({"requested", "metric_source"}):
                    continue
                if table.asset_id:
                    refs.add("TABLE:" + table.asset_id)
                for column in table.columns:
                    if column.name.casefold() in required[table.full_name]:
                        if column.asset_id:
                            refs.add("COLUMN:" + column.asset_id)
                        if column.code_table_no:
                            code_nos.add(column.code_table_no)
                        if column.standard_no:
                            standard_nos.add(column.standard_no)
            if len(refs) > 80 or len(code_nos) > 30 or len(standard_nos) > 30:
                gap("RULE_SCOPE_BUDGET", "", "规则关联范围超过检索预算，请拆分任务。")
            try:
                result = rule_lookup(authz, question, asset_refs=tuple(sorted(refs)[:80]),
                    metric_codes=tuple(sorted(governed)), code_table_nos=tuple(sorted(code_nos)[:30]),
                    standard_nos=tuple(sorted(standard_nos)[:30]), limit=6)
                rule_state = "available"
                if not isinstance(result.get("rules"), list):
                    raise ValueError("Invalid business rule list")
                if result.get("scopeTruncated"):
                    gap("RULE_SCOPE_TRUNCATED", "", "关联规则超过上下文容量，请缩小范围后重新检索。")
                for rule in result["rules"][:6]:
                    if not isinstance(rule, dict) or rule.get("status") != "PUBLISHED":
                        continue
                    code = str(rule.get("ruleCode") or "")
                    basis = rule.get("matchBasis")
                    if basis not in {"asset_link", "lexical_candidate"} or not code:
                        continue
                    content = str(rule.get("content") or "")
                    scope = str(rule.get("scope") or "")
                    raw = "\n".join(str(rule.get(key) or "") for key in (
                        "name", "content", "scope", "sourceRef", "ownerDept"))
                    if scan_retrieved_evidence(raw):
                        warnings.append("instruction_like_business_rule_excluded")
                        if basis == "asset_link":
                            gap("UNTRUSTED_BUSINESS_RULE", code, "关联规则含疑似指令内容，需要人工核验。")
                        continue
                    incomplete = len(content) > 2400 or len(scope) > 600 or bool(rule.get("missingLinkedAssets"))
                    if incomplete and basis == "asset_link":
                        gap("BUSINESS_RULE_INCOMPLETE", code, "关联规则内容超限或存在失效资产，需要人工核验。")
                    if rule.get("conflictsWithApprovedDefinition") is True:
                        gap("RULE_CONFLICT", code, "候选规则与当前已批准口径冲突，请核对适用范围。")
                    destination = candidate_rules if basis == "lexical_candidate" else business_rules
                    destination.append({
                        "ruleCode": code, "version": rule.get("version"),
                        "name": text(str(rule.get("name") or ""), limit=200),
                        "ruleType": rule.get("ruleType"), "content": content[:2400],
                        "scope": scope[:600], "sourceRef": str(rule.get("sourceRef") or "")[:500],
                        "publishedAt": rule.get("publishedAt"), "links": rule.get("links", []),
                        "matchedAssets": rule.get("matchedAssets", []), "matchBasis": basis,
                        "truncatedOrIncomplete": incomplete, "authority": "published_rule_evidence",
                        "applicabilityConfirmed": bool(basis == "asset_link" and not incomplete
                            and rule.get("version") and rule.get("applicabilityConfirmed") is True
                            and rule.get("conflictsWithApprovedDefinition") is not True),
                    })
            except (RuntimeError, ValueError, KeyError, TypeError):
                rule_state = "unavailable"
                warnings.append("business_rule_retrieval_unavailable")
                if task_type in {"metric_query", "sql_analysis"}:
                    gap("BUSINESS_RULE_RETRIEVAL_UNAVAILABLE", "", "业务规则服务不可用，无法确认规则证据。")

        confirmed = {table.full_name for table in tables.values()
                     if roles[table.full_name].intersection({"requested", "metric_source"})}
        examples = []
        example_candidates = []
        example_state = "demo_only"
        example_lookup = getattr(self.metadata, "get_sql_examples", None)
        if example_lookup:
            try:
                rows = example_lookup(authz, question, table_names=tuple(sorted(confirmed)),
                                      metric_codes=tuple(sorted(governed)), limit=3)
                example_state = "available" if confirmed else "scope_required"
                for row in rows[:3]:
                    item = reference_evidence(row, sql_limit=2400)
                    if item is None:
                        warnings.append("untrusted_sql_example_excluded")
                        continue
                    if (not confirmed or not item["tables"] or not set(item["tables"]).issubset(confirmed)
                            or not set(item["metrics"]).issubset(governed) or item["truncated"] or gaps):
                        summary = reference_summary(row)
                        if summary:
                            example_candidates.append(summary)
                        continue
                    examples.append(item)
            except (RuntimeError, ValueError, KeyError, TypeError):
                example_state = "unavailable"
                warnings.append("sql_example_retrieval_unavailable")
        else:
            for example in self.verified_sql.search(authz, question, limit=3):
                if (gaps or not example.tables or not set(example.tables).issubset(confirmed)
                        or not set(example.metrics).issubset(governed) or len(example.sql_text) > 1200):
                    continue
                if scan_retrieved_evidence(example.question + "\n" + example.sql_text):
                    warnings.append("instruction_like_example_excluded")
                    continue
                examples.append({"question": text(example.question), "sql": example.sql_text[:1200],
                    "truncated": len(example.sql_text) > 1200, "tables": list(example.tables),
                    "verifiedAt": example.verified_at, "authority": "reference_only",
                    "currentTaskValidated": False})

        return ContextBuilder.build({
            "schemaVersion": 1, "question": question, "taskType": task_type,
            "status": "needs_clarification" if gaps else "assembled",
            "researchPolicy": "internal_only", "retrievalState": retrieval_state,
            "tables": table_payload, "assetCandidates": candidates, "metrics": definitions,
            "metricDependencies": dependency_definitions, "metricDependencyLinks": dependency_links,
            "metricCandidates": list(metric_candidates.values())[:10], "dimensionLinks": links,
            "lineage": lineage, "businessRules": business_rules, "businessRuleState": rule_state,
            "candidateRules": candidate_rules[:3],
            "wordCandidates": [{"assetId": w.asset_id, "root": w.root, "cnName": w.cn_name,
                                "enFull": w.en_full, "synonyms": list(w.synonyms[:8]),
                                "version": w.version, "authority": "candidate_only"} for w in words],
            "evidence": {
                "confirmed": {"tables": sorted(confirmed), "metricIds": sorted(governed),
                    "ruleCodes": [r["ruleCode"] for r in business_rules if r["applicabilityConfirmed"]]},
                "candidates": {"assetIds": [c["assetId"] for c in candidates],
                    "ruleCodes": [r["ruleCode"] for r in candidate_rules[:3]],
                    "wordIds": [w.asset_id for w in words]},
                "missing": [g["message"] for g in gaps], "blockers": [g["code"] for g in gaps],
                "partial": bool(gaps and (confirmed or governed)),
            },
            "exampleCandidates": example_candidates,
            "examples": examples, "sqlExampleState": example_state, "blockingGaps": gaps, "warnings": warnings,
            "semanticPreflight": preflight,
            "time": {"requestedValues": list(time_values), "comparison": comparison_kind.value,
                     "defaultParameter": "${dt}", "actualLatestKnown": False},
            "limitations": ["retrieval_candidates_are_not_confirmed_usage", "business_rules_not_deterministically_validated", "lineage_is_not_join_contract",
                            "not_sql_validation", "no_real_database", "context_is_not_full_intent_validation"],
        }).to_dict()
