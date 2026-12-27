"""Adapt exact SchemaLinker principles to current metadata DTOs.

Fuzzy matches remain candidates and never become join keys or dimensions.
"""
from __future__ import annotations

import re

from agent3.knowledge.injection import scan_retrieved_evidence
from agent3.metadata.models import ColumnMetadata, TableMetadata, WordEvidence


def link_field(table: TableMetadata, phrase: str) -> tuple[ColumnMetadata, ...]:
    needle = phrase.strip().casefold()
    if not needle:
        return ()
    physical = tuple(c for c in table.columns if c.name.casefold() == needle)
    if physical:
        return physical
    canonical = tuple(c for c in table.columns if c.cn_name.strip().casefold() == needle)
    if canonical:
        return canonical
    return tuple(c for c in table.columns if not c.cn_name and c.description.strip().casefold() == needle)


def word_candidates(question: str, words: tuple[WordEvidence, ...], *, limit: int = 8):
    """Vocabulary evidence only influences ranking; it cannot bind a field."""
    needle = question.casefold()
    results = []
    for word in words:
        if not word.version or not word.asset_id or scan_retrieved_evidence(str(word)):
            continue
        hits = [t for t in word.terms if t in needle and (
            not t.isascii() or re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", needle))]
        if hits:
            results.append((max(len(t) for t in hits), word))
    results.sort(key=lambda x: (-x[0], x[1].asset_id))
    return tuple(word for _, word in results[:limit])


def select_columns(table: TableMetadata, question: str,
                   required: set[str], *, limit: int = 24, offset: int = 0,
                   words: tuple[WordEvidence, ...] = ()) -> tuple[ColumnMetadata, ...]:
    """Required fields first, then recorded matches, then schema order."""
    needle = question.casefold()

    if not 1 <= limit <= 100 or offset < 0:
        raise ValueError("Invalid field page")
    terms = {term for word in words for term in word.terms}
    required = {name.casefold() for name in required}

    def key(column: ColumnMetadata):
        direct = any(term and term.casefold() in needle for term in (
            column.name, column.cn_name, column.description
        ))
        lexical = bool(terms.intersection({column.cn_name.casefold(), column.name.casefold(),
                                             *column.name.casefold().split("_")}))
        return (column.name.casefold() not in required, not direct, not lexical)

    return tuple(sorted(table.columns, key=key)[offset:offset + limit])
