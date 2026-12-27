from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from agent3.contracts.authz import AuthzContext, require_standard_context


@dataclass(frozen=True, slots=True)
class VerifiedSQL:
    question: str
    sql_text: str
    tables: tuple[str, ...]
    metrics: tuple[str, ...]
    verified_by: str
    verified_at: str
    invalid_at: str | None = None
    hit_count: int = 0


class InMemoryVerifiedSQLStore:
    def __init__(self) -> None:
        self._items: list[VerifiedSQL] = []

    def register(self, authz: AuthzContext, *, question: str, sql_text: str, tables: tuple[str, ...], metrics: tuple[str, ...] = ()) -> VerifiedSQL:
        require_standard_context(authz)
        item = VerifiedSQL(question, sql_text, tables, metrics, authz.principal, datetime.now(timezone.utc).isoformat())
        self._items.append(item)
        return item

    def search(self, authz: AuthzContext, query: str, *, limit: int = 5) -> tuple[VerifiedSQL, ...]:
        require_standard_context(authz)
        tokens = {token.casefold() for token in query.split() if token.strip()}
        scored: list[tuple[int, int, VerifiedSQL]] = []
        for index, item in enumerate(self._items):
            if item.invalid_at is not None:
                continue
            text = (item.question + " " + " ".join(item.tables) + " " + " ".join(item.metrics)).casefold()
            score = sum(token in text for token in tokens)
            if score:
                scored.append((score, -index, item))
        scored.sort(key=lambda row: (-row[0], row[1]))
        return tuple(row[2] for row in scored[:limit])


def reference_evidence(row: dict, *, sql_limit: int = 6000) -> dict | None:
    from agent3.knowledge.injection import scan_retrieved_evidence

    if not isinstance(row, dict) or row.get("reviewStatus") != "APPROVED" or row.get("authority") != "reference_only":
        return None
    if (row.get("status", "VALID") != "VALID" or row.get("sanitized") is False
            or not isinstance(row.get("tables"), (list, tuple))
            or not isinstance(row.get("metricCodes", []), (list, tuple))
            or not row.get("sqlCode") or not row.get("reviewedAt") or not row.get("version")):
        return None
    sql = str(row.get("sqlText") or "")
    question = str(row.get("question") or "")
    text = "\n".join(str(row.get(key) or "") for key in ("title", "question", "sqlText", "description", "reviewNote"))
    if not sql or scan_retrieved_evidence(text):
        return None
    return {
        "sqlCode": row["sqlCode"], "version": row["version"], "title": str(row.get("title") or "")[:200],
        "question": question[:500], "sql": sql[:sql_limit], "truncated": len(sql) > sql_limit,
        "dialect": row.get("dialect"), "tables": row.get("tables", []), "metrics": row.get("metricCodes", []),
        "verifiedAt": row["reviewedAt"], "verifiedBy": row.get("reviewedBy"),
        "authority": "reference_only", "currentTaskValidated": False,
    }


def reference_summary(row: dict) -> dict | None:
    """Search has no confirmed task scope. Do not return SQL or its dependencies."""
    evidence = reference_evidence(row)
    if (not evidence or row.get("status") != "VALID" or not evidence["tables"]
            or row.get("staticAnalysis") != "source_metadata_checked"
            or row.get("sanitized") is False):
        return None
    return {"sqlCode": evidence["sqlCode"], "version": evidence["version"],
            "title": evidence["title"], "authority": "reference_only",
            "candidateOnly": True, "currentTaskValidated": False}
