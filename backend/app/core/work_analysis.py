"""Static, single-asset authoring. This module takes no connection or execution callback."""
from __future__ import annotations

from datetime import date
import re

from sqlglot import exp, parse
from sqlglot.errors import SqlglotError


class PlanError(ValueError):
    """Public validation messages never quote user input or parser diagnostics."""


# The Portal can be installed without the Agent tree. Use the same SQLGlot Hive
# dialect as the MaxCompute adapter and a smaller, explicitly accepted grammar.
_NODES = frozenset("""
    select from table tablealias column identifier alias literal paren
    distinct where group having order ordered limit
    sum avg min max count
    and or not between is null boolean eq neq gt gte lt lte
    add sub mul div mod neg
""".split())


def _parts(sql, source):
    if not isinstance(sql, str) or not sql.strip() or len(sql) > 4000:
        raise PlanError("请提供两段各不超过 4000 字符的 SQL。")
    if any(marker in sql for marker in ("--", "/*", "*/", "#", "\x00")):
        raise PlanError("仅接受无注释的查询。")
    statements = parse(sql, read="hive")
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise PlanError("仅支持单条 SELECT。")
    tree = statements[0]
    nodes = list(tree.walk())
    if len(nodes) > 500 or any(n.key not in _NODES or n.comments for n in nodes):
        raise PlanError("仅支持明确列名的单表查询、常见聚合及过滤条件。")
    tables = list(tree.find_all(exp.Table))
    if len(tables) != 1 or len(list(tree.find_all(exp.Select))) != 1:
        raise PlanError("请限定一张已授权表。")
    table = tables[0]
    if ".".join(x.name for x in table.parts).casefold() != source["table"].casefold():
        raise PlanError("请使用所选资产的完整表名。")
    if any("." in x.name for x in table.parts) or table.args.get("alias") and table.args["alias"].columns:
        raise PlanError("不支持重命名源字段或合并限定符。")
    for literal in tree.find_all(exp.Literal):
        if literal.is_string:
            try:
                if date.fromisoformat(literal.this).isoformat() != literal.this:
                    raise ValueError
            except ValueError:
                raise PlanError("字符串仅可使用 YYYY-MM-DD 日期。请勿提交样本值或业务明细。") from None
        elif not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,8})?", literal.this):
            raise PlanError("数值只能为人工设定的有限阈值。")
    names = {c["field"].casefold(): c["field"] for c in source["columns"]}
    if len(names) != len(source["columns"]):
        raise PlanError("所选表存在大小写歧义，请先确认字段。")
    refs = []
    for col in tree.find_all(exp.Column):
        if (col.db or col.catalog or
                (col.table and col.table.casefold() != table.alias_or_name.casefold())
                or col.name.casefold() not in names):
            raise PlanError("字段或限定名与授权字典不一致。请使用物理字段名。")
        refs.append(names[col.name.casefold()])
    if not refs:
        raise PlanError("至少需要一个已登记的物理字段。")
    stages = {}
    for key, label in (("where", "行过滤"), ("group", "分组粒度"), ("having", "聚合后过滤"),
                       ("distinct", "投影去重"), ("expressions", "输出字段与聚合"),
                       ("order", "排序"), ("limit", "条数限制")):
        value = tree.args.get(key)
        if key == "expressions":
            rendered = ", ".join(item.sql(dialect="hive") for item in value)
        else:
            rendered = value.sql(dialect="hive") if value is not None else "未设置"
        stages[label] = rendered
    return tree, stages, refs


def _review(sql, source):
    try:
        return _parts(sql, source)
    except (SqlglotError, RecursionError, OverflowError, IndexError, UnicodeError):
        raise PlanError("无法在限定的 Hive 方言内解析查询，请检查语法与复杂度。") from None


def _threshold_example(row_query, grouped_query):
    # Supply a concrete synthetic counterexample only for the matching predicate.
    where, having = row_query.args.get("where"), grouped_query.args.get("having")
    if (not where or not having or grouped_query.args.get("where") or row_query.args.get("having")
            or not row_query.args.get("group") or row_query.args.get("group") != grouped_query.args.get("group")):
        return None
    first, second = where.this, having.this
    if (isinstance(first, exp.GTE) and isinstance(second, exp.GTE)
            and first.expression == second.expression == exp.Literal.number(10)
            and isinstance(first.this, exp.Column) and isinstance(second.this, exp.Sum)
            and second.this.this == first.this and first.this not in row_query.args["group"].expressions):
        return ("人工反例仅用于说明门槛位置。在同一分组内，6 和 8 两行各自小于 10，先筛行为 0 组。"
                "先求和得 14，再按不小于 10 筛选可保留 1 组。不能据此推断实际户数。")
    return None


def validate(plan, source):
    fields = plan.get("fields", [])
    if plan["kind"] == "sql_diff":
        if fields:
            raise PlanError("SQL 对比的字段由查询语句提取。")
        for key in ("sqlBefore", "sqlAfter"):
            _, _, refs = _review(plan.get(key), source)
            if source.get("report") and source["report"]["columnName"] not in refs:
                raise PlanError("两段 SQL 均须包含表项的实现字段。")
    else:
        if plan.get("sqlBefore") or plan.get("sqlAfter"):
            raise PlanError("字段定位只接受字段选择。")
        allowed = {c["field"] for c in source["columns"]}
        if len(set(fields)) != len(fields) or not set(fields).issubset(allowed):
            raise PlanError("字段重复或与授权字典不一致。")
        if fields and source.get("report") and source["report"]["columnName"] not in fields:
            raise PlanError("字段列表必须包含所选表项的实现字段。")


def _quoted(name):
    if not re.fullmatch(r"[\w$]+", name):
        raise PlanError("字段名或表名格式超出本阶段支持范围。")
    return exp.to_identifier(name, quoted=True).sql(dialect="hive")


def review_scope(source):
    """A field projection never binds the business conditions of an extraction.

    Compute after checking the live source, including for pre-upgrade artifacts.
    Report hints describe the published contract, not a verified implementation.
    """
    report = source.get("report", {})
    items = (
        ("度量", "尚未绑定度量表达式", ""),
        ("日期", "未设置统计日筛选", report.get("period")),
        ("单位", "未核对换算规则", report.get("unit")),
        ("过滤", "未应用筛选条件", report.get("filters")),
        ("去重", "未指定业务主键与去重顺序", ""),
        ("汇总", "未设置分组和聚合", report.get("aggregation")),
        ("空值", "未设置缺报与空值规则", report.get("nullPolicy")),
    )
    return [{"label": label, "gap": gap, "reference": reference or ""} for label, gap, reference in items]


def analyze(plan, source):
    """Return a review draft. No query execution or import of the Agent runtime."""
    validate(plan, source)
    evidence = [f"元数据表 {source['table']} · {source['name']}",
                "登记粒度 " + (source["grain"] or "未登记，须人工确认")]
    for rule in source["rules"]:
        evidence.append(f"已发布规则 {rule['code']} · v{rule['version']} · {rule['name']}")
    if source.get("report"):
        r = source["report"]
        evidence.append(r["citation"])
        evidence.append(f"口径 {r['definition']} · 按{r['geography']}归属 · 单位 {r['unit']}")
    result = {"sqlExecuted": False, "differences": [], "evidence": evidence}
    if plan["kind"] == "sql_diff":
        left, old, refs_old = _review(plan["sqlBefore"], source)
        right, new, refs_new = _review(plan["sqlAfter"], source)
        fields = list(dict.fromkeys(refs_old + refs_new))
        diffs = [{"stage": key, "before": old[key], "after": new[key]} for key in old if old[key] != new[key]]
        result["differences"] = diffs
        summary = (f"首个结构差异为「{diffs[0]['stage']}」，共 {len(diffs)} 个分段不同。"
                   if diffs else "在已核对的分段内未发现结构差异。")
        result["summary"] = summary + "静态比较无法证明语义等价或判定实际数据差额。"
        steps = ["已按 Hive 方言解析两段单表 SELECT 并核对授权字典。", "按过滤、分组、聚合后过滤、投影和排序顺序逐项核对。"]
        example = _threshold_example(left, right) or _threshold_example(right, left)
        if example:
            steps.append(example)
        result["steps"] = steps
    else:
        fields = plan["fields"]
        if not fields:
            raise PlanError("请先选择字段。")
        sql = ("SELECT " + ", ".join(_quoted(f) for f in fields)
               + " FROM " + ".".join(_quoted(p) for p in source["table"].split(".")))
        _review(sql, source)
        result["summary"] = f"已定位 {len(fields)} 个字段。单表投影仅用于字段核对，尚不具备取数条件。"
        result["sql"] = sql
        result["steps"] = [
            "确认本期使用的表、制度依据和统计粒度。",
            "逐项核对字段映射、类型、单位、空值及代码含义。",
            "时间范围、关联条件和去重规则尚未应用，需另行确定。",
            "如需变更字段，选择修订并重新生成。仅记录本人对字段定位的复核，不发布或执行。",
        ]
    if source.get("report"):
        result["steps"] += [
            f"按 {r['period']} 对应的口径核对 {r['columnName']}，粒度为 {r['grain']}。",
            f"筛选与汇总要求为 {r['filters']}，{r['aggregation']}。",
            f"核对空值与关联规则。{r['nullPolicy']}。{r['joinContract']}。",
            f"勾稽检查要求为 {r['reconciliation']}。以上约束须人工核对，未自动写入或执行。",
        ]
    mapping = {item["field"]: item for item in source["columns"]}
    result["mappings"] = [mapping[name] for name in fields]
    return result


def verify_delivery(plan, source, result):
    """Rebuild from the approved snapshot; never accept an independently substituted draft."""
    expected = analyze(plan, source)
    if result != expected:
        raise PlanError("最终稿与核准依据不一致，已停止交付。")
    if "sql" in expected:
        _, _, refs = _review(result["sql"], source)
        if refs != plan["fields"]:
            raise PlanError("字段绑定已变化。")
