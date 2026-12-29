"""Combine exactly two previously verified, non-aggregating field plans.

Only called on server-compiled projections after both grants have been rebuilt.
A path in the lineage graph is never evidence of a join contract.
"""
from sqlglot import exp, parse
from sqlglot.errors import SqlglotError


class Incompatible(ValueError):
    pass


def _require(condition):
    if not condition:
        raise Incompatible("仅支持同日、同岗位、三张不同表且具有共同生效字典的两份字段方案。")


def _projection(text):
    statements = parse(text, read="hive")
    _require(len(statements) == 1 and isinstance(statements[0], exp.Select))
    tree = statements[0]
    _require(len(tree.args.get("joins", [])) == 1 and tree.args["joins"][0].side == "LEFT"
             and not tree.find(exp.Star, exp.AggFunc, exp.Subquery, exp.Or, exp.Into)
             and all(isinstance(item, exp.Alias) and isinstance(item.this, exp.Column) for item in tree.expressions))
    return tree


def _physical(tree, side):
    table, = (item for item in tree.find_all(exp.Table) if item.alias == side)
    return tuple(part.name.casefold() for part in table.parts)


def compose(compiled, states):
    """Preserve the first plan's grain. Only audited one-to-one/many-to-one edges enter."""
    a, b = states
    _require(all(state["request"]["mode"] == "fields" for state in states))
    _require(all(a["request"][key] == b["request"][key] for key in ("profile", "period")))
    # Identity and version, not a matching label, establish the common dictionary.
    primary, neighbor = a["evidence"][:2]
    shared, new = b["evidence"][:2]
    _require(shared in (primary, neighbor) and new not in (primary, neighbor))
    anchor = "l" if shared == primary else "r"
    try:
        first, second = [_projection(item["sql"]) for item in compiled]
        _require(_physical(first, anchor) == _physical(second, "l"))
        _require(len({_physical(first, "l"), _physical(first, "r"), _physical(second, "r")}) == 3)
        # Rewrite only parsed qualifiers. Keep the first WHERE and both ON predicates intact.
        for col in second.find_all(exp.Column):
            col.set("table", exp.to_identifier({"l": anchor, "r": "t"}[col.table]))
        join = second.args["joins"][0]
        join.this.set("alias", exp.TableAlias(this=exp.to_identifier("t")))
        # In a chain, B's same-day predicate already lives in A LEFT JOIN B ON ...
        # Moving it into WHERE would silently drop unmatched left rows.
        bound = (first.args["where"] if anchor == "l" else first.args["joins"][0].args["on"])
        day = second.args["where"].this
        _require(any(node.sql(dialect="hive", identify=True) == day.sql(dialect="hive", identify=True)
                     for node in bound.find_all(exp.EQ)))
        first.append("joins", join.copy())
        selected = {(item.this.table, item.this.name) for item in first.expressions}
        for item in second.expressions:
            col = item.this
            if (col.table, col.name) not in selected:
                first.append("expressions", exp.alias_(col.copy(), f"{col.table}_{col.name}", quoted=True))
                selected.add((col.table, col.name))
        text = first.sql(dialect="hive", pretty=True, identify=True)
        check, = parse(text, read="hive")
        _require(len(list(check.find_all(exp.Select))) == 1 and len(list(check.find_all(exp.Table))) == 3)
        _require(len(check.args["joins"]) == 2 and all(j.side == "LEFT" for j in check.args["joins"]))
        _require(check.sql(dialect="hive", identify=True) == first.sql(dialect="hive", identify=True))
        _require(len(check.expressions) == len(selected)
                 and len({x.alias.casefold() for x in check.expressions}) == len(selected))
    except Incompatible:
        raise
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, SqlglotError, RecursionError):
        raise Incompatible("组合后的字段或关联条件无法静态核验。") from None
    return dict(sql=text, sqlExecuted=False, status="ready", period=a["request"]["period"],
                topology="shared_source" if anchor == "l" else "chain",
                evidence=list(dict.fromkeys(s for item in compiled for s in item["evidence"])),
                summary="保留首份方案的左表粒度。两条关联按同一统计日核对，未读取实际数据，唯一性来自已审字典。")
