"""Review-oriented business diagnostics over SQLGlot scope evidence.

Explicit contracts are checked only for their supported scope. An observed
pattern or missing join contract is not a confirmed business error.
"""
from __future__ import annotations

from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

from agent3.contracts.authz import AuthzContext
from agent3.metadata.provider import MetadataProvider
from agent3.sql.analysis.analyzer import _dialect
from agent3.sql.analysis.complex_sql import _bounded_program, _query, analyze_program


def diagnose_program(metadata: MetadataProvider, authz: AuthzContext, sql: str, *,
                     dialect: str = "maxcompute", expected_grain: tuple[str, ...] | None = None) -> dict:
    report = analyze_program(metadata, authz, sql, dialect=dialect)
    findings = []
    def add(stmt, scope, code, message, *, level="review", evidence=None):
        findings.append({"statement": stmt, "scopeId": scope, "code": code,
                         "level": level, "message": message, "evidence": evidence})
    if report["status"] == "not_verified":
        return {"analysis": report, "findings": [], "status": "not_verified",
                "businessCorrectness": "not_verified", "executionPerformed": False}
    for stmt in report["statements"]:
        if stmt["status"] != "analyzed":
            add(stmt["statement"], None, "ANALYSIS_INCOMPLETE", "解析或元数据证据不完整。")
        for scope in stmt["scopes"]:
            sid = scope["scopeId"]
            if scope["joins"]:
                add(stmt["statement"], sid, "JOIN_CARDINALITY_UNVERIFIED",
                    "关联键唯一性与基数未证明，需核对是否放大金额或客户数。", evidence=scope["joins"])
            for join in scope["joins"]:
                if join["type"] == "CROSS" or not (join["on"] or join["using"]):
                    add(stmt["statement"], sid, "JOIN_WITHOUT_EXPLICIT_KEY",
                        "未见明确 ON/USING 关联键，检查是否为有意笛卡尔积。", evidence=join)
            if scope["distinct"] and scope["groupBy"]:
                add(stmt["statement"], sid, "DISTINCT_AND_GROUP",
                    "DISTINCT 与 GROUP BY 同时出现，核对最终去重粒度是否符合要求。")
            if scope["windows"]:
                add(stmt["statement"], sid, "WINDOW_GRAIN_REVIEW",
                    "窗口计算不自动减少行数；如用于去重，核对后续行筛选与排序确定性。",
                    evidence=scope["windows"])
            if scope["setOperation"]:
                add(stmt["statement"], sid, "SET_OPERATION_REVIEW",
                    "集合运算可能改变重复行语义，需核对 UNION ALL 与去重要求。",
                    evidence=scope["setOperation"])
    try:
        trees = _bounded_program(sql, dialect)
        for i, tree in enumerate(trees, 1):
            query = _query(tree)
            if query is None:
                continue
            for j, scope in enumerate(traverse_scope(query), 1):
                node = scope.expression
                if not isinstance(node, exp.Select):
                    continue
                where = node.args.get("where")
                for join in node.args.get("joins") or []:
                    if join.side == "LEFT" and where:
                        alias = join.this.alias_or_name.casefold()
                        columns = [c.sql(dialect=_dialect(dialect)) for c in where.find_all(exp.Column)
                                   if c.table.casefold() == alias and c.find_ancestor(exp.Select) is node]
                        if columns:
                            add(i, f"S{j}", "LEFT_JOIN_RIGHT_FILTER",
                                "WHERE 引用了 LEFT JOIN 右侧字段，需核验是否意外排除了历史缺失行。",
                                evidence=columns)
                counts = [c for c in node.find_all(exp.Count) if c.find_ancestor(exp.Select) is node]
                if any(isinstance(c.this, exp.Star) for c in counts):
                    add(i, f"S{j}", "ROW_COUNT_NOT_ENTITY_COUNT",
                        "COUNT(*) 统计当前作用域行数；是否等于客户数取决于该作用域粒度。")
        if expected_grain is not None:
            if len(trees) != 1 or not isinstance(_query(trees[0]), exp.Select):
                add(1, None, "GRAIN_CONTRACT_UNSUPPORTED", "粒度契约仅支持单条外层 SELECT。")
            else:
                node = _query(trees[0])
                group = node.args.get("group")
                expressions = group.expressions if group else []
                # A column-name contract cannot represent multiple grouping sets,
                # ordinal/expression grouping, or qualified source identities.
                modifiers = bool(group and any(value for key, value in group.args.items()
                                               if key != "expressions"))
                if (modifiers or any(not isinstance(x, exp.Column) for x in expressions)
                        or len(expected_grain) > 20
                        or any(not x.strip() or "." in x for x in expected_grain)
                        or (not expressions and not expected_grain)):
                    add(1, None, "GRAIN_CONTRACT_UNSUPPORTED",
                        "特殊分组、表达式、来源限定或无显式分组的粒度契约需要人工核对。")
                else:
                    actual = sorted({x.name.casefold() for x in expressions})
                    expected = sorted({x.casefold() for x in expected_grain})
                    if actual != expected:
                        add(1, None, "OUTPUT_GROUP_GRAIN_MISMATCH",
                            "外层 GROUP BY 字段与显式给定的预期分组不一致。", level="contract_mismatch",
                            evidence={"expected": expected, "actual": actual})
                    elif (len({(x.table.casefold(), x.name.casefold()) for x in expressions}) != len(actual)
                          or node.args.get("joins")):
                        add(1, None, "GRAIN_CONTRACT_UNSUPPORTED",
                            "多来源或同名分组字段无法仅凭字段名证明粒度一致，需核对来源和关联。",
                            evidence={"expected": expected,
                                      "actual": [x.sql(dialect=_dialect(dialect)) for x in expressions]})
                    else:
                        add(1, None, "OUTPUT_GROUP_GRAIN_MATCH",
                            "外层 GROUP BY 字段名与显式预期一致；不代表行唯一性已证明。",
                            level="observed", evidence=actual)
    except Exception as exc:
        add(None, None, "DIAGNOSTIC_INCOMPLETE", "诊断范围未完成。", evidence=str(exc)[:200])
    return {"analysis": report, "findings": findings[:80],
            "findingsTruncated": len(findings) > 80,
            "status": "review_required" if any(x["level"] != "observed" for x in findings) or report["status"] != "analyzed" else "static_observations",
            "businessCorrectness": "not_verified", "executionPerformed": False}
