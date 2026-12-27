"""One approved left-preserving association over two metadata dictionaries.

This module deliberately has no connection, driver, warehouse or execution callback.
SQL is produced from IDs, never from user-supplied text. A negative result has no draft.
"""
from calendar import monthrange
from datetime import date
import hashlib
import json
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlglot import exp, parse
from sqlglot.errors import SqlglotError

MAX_FIELDS = 32
Key = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[\w.-]+$")]
NAME = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]{0,127}")
NUMERIC = re.compile(r"(?:BIGINT|INT|DOUBLE|FLOAT|SMALLINT|DECIMAL(?:\(\d+,\s*\d+\))?)", re.I)
MODES = {"fields": "两侧字段核对", "snapshot": "期末快照", "quarter_end": "月末转季末", "distinct": "按登记对象去重"}


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    datasetId: Key
    contractId: Key
    relationId: Key
    period: date
    profile: Literal["business", "report", "developer", "governance", "manager", "auditor"] = "business"
    mode: Literal["fields", "snapshot", "distinct", "quarter_end"] = "fields"
    fieldIds: list[Key] = Field(default_factory=list, max_length=MAX_FIELDS)
    targetFieldIds: list[Key] = Field(default_factory=list, max_length=MAX_FIELDS)
    metricFieldId: Key | None = None

    @field_validator("period", mode="before")
    @classmethod
    def require_calendar_date(cls, value):
        if type(value) is date or isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            return value
        raise ValueError("请使用 YYYY-MM-DD 格式的统计日。")


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _live(contract, day):
    start, end = contract.get("validFrom"), contract.get("validTo")
    return bool(start and str(start) <= day and (not end or day < str(end)))


def _period(day, cycle):
    if cycle == "day":
        return True
    if cycle not in {"month", "quarter"} or day.day != monthrange(day.year, day.month)[1]:
        return False
    return cycle == "month" or day.month % 3 == 0


def _valid_time(contract, fields):
    business_day = contract.get("businessDate")
    if business_day not in fields or fields[business_day]["type"].upper() != "DATE":
        return False
    state = contract.get("partitionState")
    keys = contract.get("partitionKeys", [])
    if state == "none":
        return not keys and contract.get("requiredPartition") is False
    # Other ordered partition components would need their own approved bindings.
    return state == "ordered" and keys == [business_day]


def _verify(sql, tables, expected, pairs, days, literal, mode):
    """Check the compiled artifact structurally. Do not accept additional query blocks."""
    try:
        statements = parse(sql, read="hive")
        if len(statements) != 1 or not isinstance(statements[0], exp.Select):
            return False
        tree = statements[0]
        sources = list(tree.find_all(exp.Table))
        if len(sources) != 2 or len(list(tree.find_all(exp.Select))) != 1 or tree.find(exp.Star, exp.Into):
            return False
        if {t.alias: ".".join(p.name for p in t.parts) for t in sources} != tables:
            return False
        cols = list(tree.find_all(exp.Column))
        if any(c.db or c.catalog for c in cols) or {(c.table, c.name) for c in cols} != expected:
            return False
        joins = tree.args.get("joins", [])
        if len(joins) != 1 or joins[0].side != "LEFT" or not tree.args.get("where"):
            return False
        on = joins[0].args.get("on")
        if on is None or on.find(exp.Or) or tree.args["where"].find(exp.Or):
            return False
        for node, alias in ((on, "r"), (tree.args["where"], "l")):
            conditions = list(node.find_all(exp.EQ))
            if len(conditions) != (len(pairs) + 1 if alias == "r" else 1):
                return False
            filters = [e for e in conditions if isinstance(e.expression, exp.Cast)]
            if len(filters) != 1 or not isinstance(filters[0].this, exp.Column):
                return False
            predicate = filters[0]
            value = predicate.expression.this
            if ((predicate.this.table, predicate.this.name) != (alias, days[alias])
                    or not isinstance(value, exp.Literal) or value.this != literal
                    or not predicate.expression.is_type(exp.DataType.Type.DATE)):
                return False
        seen = {(e.this.table, e.this.name, e.expression.table, e.expression.name)
                for e in on.find_all(exp.EQ) if isinstance(e.this, exp.Column) and isinstance(e.expression, exp.Column)}
        if seen != {("l", a, "r", b) for a, b in pairs}:
            return False
        if mode == "distinct":
            count = tree.find(exp.Count)
            return len(tree.expressions) == 1 and count is not None and isinstance(count.this, exp.Distinct)
        return tree.find(exp.AggFunc) is None
    except (ValueError, TypeError, SqlglotError, RecursionError, AttributeError):
        return False


def compile_plan(request, bundle, relation, *, repair=None):
    left, right = bundle["asset"], relation["target"]
    a, b = bundle["contract"], relation["targetContract"]
    fields = [{f["id"]: f for f in asset["fields"]} for asset in (left, right)]
    first, second = fields
    day = request.period.isoformat()
    checks = []

    def check(label, passed, detail, failure):
        checks.append(dict(label=label, status="passed" if passed else "blocked",
                           detail=detail if passed else failure))

    def stop():
        return dict(status="blocked", summary="依据不足，已暂停生成。请先处理未通过的核对项。",
                    checks=checks, sqlExecuted=False, evidence=[])

    same = (a["id"] == request.contractId and relation["id"] == request.relationId
            and left["datasetId"] == request.datasetId == a["datasetId"] == relation["datasetId"]
            and right["datasetId"] == b["datasetId"] == relation["targetId"]
            and left["departmentId"] == right["departmentId"] and left["datasetId"] != right["datasetId"]
            and all(c.get("status") == "approved" and _live(c, day) and c.get("source") and c.get("version")
                    for c in (a, b, relation)))
    check("适用版本", same, "两侧粒度和关联均在有效期内。", "版本或有效期不适用。")
    pairs = relation.get("pairs", [])
    keys = [p["left"] for p in pairs], [p["right"] for p in pairs]
    cardinality = relation.get("cardinality")

    # Approved extra predicates (for example a business date) may narrow the match.
    # They never replace any part of a declared unique key.
    def covered(contract, ids):
        declared = contract.get("keys") or []
        return (contract.get("unique") is True and bool(declared)
                and len(set(declared)) == len(declared) and set(declared) <= set(ids))

    key_ok = (0 < len(pairs) <= MAX_FIELDS and all(len(k) == len(set(k)) for k in keys)
              and cardinality in {"one_to_one", "many_to_one"} and covered(b, keys[1])
              and (cardinality != "one_to_one" or covered(a, keys[0]))
              and all(p["left"] in first and p["right"] in second and p.get("role")
                      and a["roles"].get(p["left"]) == b["roles"].get(p["right"]) == p["role"]
                      and first[p["left"]]["type"].upper() == second[p["right"]]["type"].upper() for p in pairs))
    check("完整键与唯一性", key_ok, f"已核对 {len(pairs)} 对键。唯一性来自经审核的声明，未扫描数据。",
          "请复核键的完整性、数据类型、业务角色和右侧唯一性。")
    side = (relation.get("preserve") == relation.get("aggregateSide") == "left"
            and relation.get("direction") == "left_to_right" and relation.get("nullPolicy") == "no_match")
    check("保留侧与空值", side, "保留左表，右侧不匹配时留空，仅允许从左侧取度量。",
          "当前方向或空值约定不支持生成。")
    # An explicitly dated dimension can participate only on the right. It must meet
    # the same DATE, partition and paired-day requirements as a snapshot.
    right_period = (b.get("tableType") == "snapshot" and _period(request.period, b.get("snapshotCycle"))
                    or b.get("tableType") == "dimension" and b.get("snapshotCycle") == "none")
    temporal = (relation.get("timeAlignment") == "same_day" and right_period
                and a.get("tableType") == "snapshot" and _period(request.period, a.get("snapshotCycle"))
                and _valid_time(a, first) and _valid_time(b, second)
                and (a.get("businessDate"), b.get("businessDate")) in {(p["left"], p["right"]) for p in pairs})
    check("统计日与分区", temporal, f"两侧按 {day} 对齐。右侧日期条件保留在关联条件中。",
          "需明确业务日期、物理分区和快照周期，并选择匹配的统计日。")
    metric = request.metricFieldId
    if request.mode == "fields":
        ok = (bool(request.fieldIds and request.targetFieldIds) and not metric
              and all(set(ids) <= f.keys() and len(ids) == len(set(ids))
                      for ids, f in zip((request.fieldIds, request.targetFieldIds), fields)))
        detail = "只展示已选定的两侧授权字段。"
    elif request.mode == "distinct":
        ok = metric in first and metric in a.get("distinctKeys", []) and not request.fieldIds and not request.targetFieldIds
        detail = "按左表登记的业务对象去重，空值不计，不合计其他时点的去重数。"
    else:
        ok = (metric in first and metric in a.get("snapshotMeasures", []) and a.get("tableType") == "snapshot"
              and NUMERIC.fullmatch(first[metric]["type"]) and set(a["keys"]) <= first.keys()
              and not request.fieldIds and not request.targetFieldIds)
        if request.mode == "quarter_end":
            ok = ok and a.get("snapshotCycle") == "month" and _period(request.period, "quarter")
        detail = "只取指定期末的登记快照，按原粒度展示，禁止跨期累加。"
    check("指标口径", ok, detail, "请核对度量、去重对象、统计日和已批准的转换规则。")
    tables = {"l": left["tableName"], "r": right["tableName"]}
    supported = (all(1 <= len(t.split(".")) <= 3 and all(NAME.fullmatch(p) for p in t.split(".")) for t in tables.values())
                 and len({n.casefold() for n in tables.values()}) == 2
                 and all(len({v["name"].casefold() for v in f.values()}) == len(f) for f in fields))
    check("字典一致性", supported, "已核对物理标识和字段归属。", "字典存在重名或当前方言不支持的名称。")
    if any(c["status"] != "passed" for c in checks):
        return stop()

    expected = set()

    def col(side, key):
        name = (first if side == "l" else second)[key]["name"]
        if not NAME.fullmatch(name):
            raise ValueError
        expected.add((side, name))
        return f"{side}.\x60{name}\x60"

    def table(side):
        return ".".join(f"\x60{p}\x60" for p in tables[side].split("."))

    try:
        if request.mode == "distinct":
            selection = [f"COUNT(DISTINCT {col('l', metric)}) AS \x60distinct_objects\x60"]
        else:
            selectors = (request.fieldIds, request.targetFieldIds) if request.mode == "fields" else (
                list(dict.fromkeys([*a["keys"], metric])), [])
            selection = [f"{col(side, k)} AS \x60{side}_{f[k]['name']}\x60"
                         for side, ids, f in zip(("l", "r"), selectors, fields) for k in ids]
        conditions = [f"{col('l', pair['left'])} = {col('r', pair['right'])}" for pair in pairs]
        value = f"CAST('{day}' AS DATE)"
        conditions.append(f"{col('r', b['businessDate'])} = {value}")
        sql = ("SELECT " + ",\n       ".join(selection) + f"\nFROM {table('l')} AS l"
               + f"\nLEFT JOIN {table('r')} AS r ON " + "\n  AND ".join(conditions)
               + f"\nWHERE {col('l', a['businessDate'])} = {value}")
        if repair:
            # At most one host-controlled formatting correction. No free-form input.
            tree, = parse(sql, read="hive")
            sql = tree.sql(dialect="hive", pretty=True, identify=True)
        checked = _verify(sql, tables, expected, [(first[p["left"]]["name"], second[p["right"]]["name"])
                                                 for p in pairs], {"l": first[a["businessDate"]]["name"],
                                                                   "r": second[b["businessDate"]]["name"]},
                          day, request.mode)
    except (KeyError, ValueError, SqlglotError, RecursionError):
        checked = False
    check("最终静态核验", checked, "Hive 方言、全部引用和双侧日期已复核。未执行，不证明实际分区裁剪。",
          "无法验证最终草案，请复核字段登记或方言。")
    if not checked:
        return stop()
    return dict(status="ready", sql=sql, sqlExecuted=False, checks=checks,
                summary=f"{MODES[request.mode]} · 静态校验通过，未执行。仅用于独立字典核对。",
                evidence=[f"左表 · {left['bizName']} · {a['grain']} · v{a['version']}",
                          f"右表 · {right['bizName']} · {b['grain']} · v{b['version']}",
                          f"关联 · {relation['source']} · v{relation['version']}"])
