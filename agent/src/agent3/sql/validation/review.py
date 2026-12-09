"""Static review orchestration and a deliberately narrow syntax repair.

Never change filters, grain, joins, metric semantics or business definitions.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Callable

from sqlglot import exp
from agent3.sql.analysis.analyzer import SQLAnalyzer

_OVERWRITE = re.compile(r"^(\s*INSERT\s+OVERWRITE)(?!\s+TABLE\b)(?=\s+[a-zA-Z_\x60])", re.I)
_MAXCOMPUTE = {"maxcompute", "odps", "dataworks"}


def fingerprint(sql: str) -> str:
    return hashlib.sha256(sql.encode("utf-8")).hexdigest()


def review_sql(sql: str, *, dialect: str, diagnostic: dict[str, Any],
               validate: Callable[[str], dict[str, Any]], propose_repair: bool = False) -> dict[str, Any]:
    result = {"sqlFingerprint": fingerprint(sql), "dialect": dialect,
              "grade": "not_verified", "businessCorrectness": "not_verified",
              "executionPerformed": False, "executionAllowed": False,
              "diagnostic": diagnostic, "validation": None, "repair": None}
    analysis = diagnostic["analysis"]
    # Do not retry the parser on an input already rejected by the analysis budget.
    if analysis["status"] == "not_verified":
        return result
    try:
        validation = validate(sql)
    except (ValueError, TypeError, RecursionError):
        return result
    result["validation"] = validation
    if not validation["valid"]:
        result["grade"] = "blocked"
    elif analysis["status"] != "analyzed":
        result["grade"] = "not_verified"
    elif (diagnostic["status"] == "review_required" or validation["issues"]
          or validation["operation"] != "query"):
        result["grade"] = "review_required"
    else:
        result["grade"] = "static_checked"
    if not propose_repair or dialect.casefold() not in _MAXCOMPUTE:
        return result
    blockers = {x["code"] for x in validation["issues"] if x["blocking"]}
    if blockers != {"MAXCOMPUTE_INSERT_OVERWRITE_TABLE_REQUIRED"}:
        return result
    match = _OVERWRITE.match(sql)
    if not match:
        return result
    candidate = sql[:match.end()] + " TABLE" + sql[match.end():]
    try:
        analyzer = SQLAnalyzer()
        before = analyzer.parse_program(sql, dialect=dialect)
        after = analyzer.parse_program(candidate, dialect=dialect)
        if len(before) != 1 or len(after) != 1 or not isinstance(before[0], exp.Insert) or before != after:
            return result
        recheck = validate(candidate)
    except (ValueError, TypeError, RecursionError):
        return result
    if recheck["valid"]:
        result["repair"] = {"kind": "insert_overwrite_table_keyword", "sql": candidate,
                            "sqlFingerprint": fingerprint(candidate), "validation": recheck,
                            "status": "candidate_requires_confirmation", "executionAllowed": False}
    # Original report remains blocked; the candidate has a separate fingerprint.
    return result
