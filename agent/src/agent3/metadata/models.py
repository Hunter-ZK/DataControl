from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CodeValueMetadata:
    code_table_no: str
    value: str
    name: str
    description: str = ""


@dataclass(frozen=True, slots=True)
class ColumnMetadata:
    name: str
    data_type: str
    description: str = ""
    nullable: bool = True
    sensitive: bool = False
    code_table_no: str = ""
    standard_no: str = ""
    cn_name: str = ""
    asset_id: str = ""


@dataclass(frozen=True, slots=True)
class TableMetadata:
    full_name: str
    description: str = ""
    columns: tuple[ColumnMetadata, ...] = ()
    partition_fields: tuple[str, ...] = ()
    row_count_estimate: int | None = None
    aliases: tuple[str, ...] = ()
    asset_id: str = ""
    grain: str = ""
    status: str = ""
    # Empty fields and unknown metadata are distinct for legacy catalogs.
    partition_metadata_known: bool = True
    partition_filter_required: bool = False
    engine: str = ""

    def column(self, name: str) -> ColumnMetadata | None:
        folded = name.casefold()
        return next((column for column in self.columns if column.name.casefold() == folded), None)

    @property
    def column_names(self) -> frozenset[str]:
        return frozenset(column.name.casefold() for column in self.columns)


@dataclass(frozen=True, slots=True)
class WordEvidence:
    asset_id: str
    root: str
    cn_name: str
    en_full: str
    synonyms: tuple[str, ...]
    version: str

    @property
    def terms(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(t.strip().casefold() for t in
                     (self.root, self.cn_name, self.en_full, *self.synonyms) if t.strip()))
