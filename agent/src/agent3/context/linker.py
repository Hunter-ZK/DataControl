"""Adapt exact SchemaLinker principles to current metadata DTOs.

Fuzzy matches remain candidates and never become join keys or dimensions.
"""
from __future__ import annotations

from agent3.metadata.models import ColumnMetadata, TableMetadata


def link_field(table: TableMetadata, phrase: str) -> tuple[ColumnMetadata, ...]:
    needle = phrase.strip().casefold()
    if not needle:
        return ()
    physical = tuple(c for c in table.columns if c.name.casefold() == needle)
    if physical:
        return physical
    return tuple(c for c in table.columns if needle in {
        c.cn_name.strip().casefold(), c.description.strip().casefold()
    })


def select_columns(table: TableMetadata, question: str,
                   required: set[str], *, limit: int = 24) -> tuple[ColumnMetadata, ...]:
    """Required fields first, then recorded matches, then schema order."""
    needle = question.casefold()

    def key(column: ColumnMetadata):
        direct = any(term and term.casefold() in needle for term in (
            column.name, column.cn_name, column.description
        ))
        return (column.name.casefold() not in required, not direct)

    return tuple(sorted(table.columns, key=key)[:limit])
