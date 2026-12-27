from __future__ import annotations

import re
from typing import Any

import httpx

from agent3.contracts.authz import AuthzContext, require_standard_context
from agent3.metadata.service_auth import portal_headers
from agent3.metadata.models import CodeValueMetadata, ColumnMetadata, TableMetadata, WordEvidence


class PortalMetadataError(RuntimeError):
    pass


_TIME_WORDS = re.compile(r"(?:本期|当期|当前|现在|最新(?:一期)?|最近一期|期末|本月|当月|上期|上一期|上月)")
_QUERY_WORDS = re.compile(r"(?:请|帮我|帮忙|查询|查一下|统计|生成|看看|看一下)")


def _search_phrase(value: str) -> str:
    cleaned = _QUERY_WORDS.sub("", value)
    cleaned = _TIME_WORDS.sub("", cleaned)
    return cleaned.strip(" ，,。；;：:") or value.strip()


def _partition_fields(row: dict[str, Any]) -> tuple[str, ...] | None:
    """None means not supplied. Only an explicit declaration proves no partition."""
    fields = row.get("partitionFields")
    columns = row.get("columns") or []
    if fields is None and columns and all(type(c.get("isPartitionKey")) is bool for c in columns):
        keys = [c for c in columns if c["isPartitionKey"]]
        if len(keys) > 1:
            order = [c.get("partitionOrdinal") for c in keys]
            if not all(type(n) is int and n > 0 for n in order) or len(set(order)) != len(order):
                return None
            keys.sort(key=lambda c: c["partitionOrdinal"])
        fields = [c.get("columnName") for c in keys]
    if fields is None:
        return None
    if not isinstance(fields, list) or not all(isinstance(f, str) and f.strip() for f in fields):
        raise PortalMetadataError("Invalid partition metadata")
    names = {str(c.get("columnName") or "").casefold() for c in columns}
    field_names = {f.casefold() for f in fields}
    if len(field_names) != len(fields) or not field_names.issubset(names):
        raise PortalMetadataError("Unresolved partition fields")
    for c in columns:
        flag = c.get("isPartitionKey")
        expected = str(c.get("columnName")).casefold() in field_names
        if flag is not None and flag is not expected:
            raise PortalMetadataError("Inconsistent partition metadata")
    return tuple(fields)


class PortalMetadataProvider:
    """Read-only MetadataProvider backed by the local DataControl Portal API.

    The Portal endpoint is a loopback-only product boundary. Local HTTP calls must
    never inherit HTTP(S)_PROXY/ALL_PROXY from the developer shell, otherwise a
    desktop proxy can turn a healthy 127.0.0.1 request into a misleading 502.
    """

    def __init__(self, base_url: str, *, client: httpx.Client | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=10.0, trust_env=False, headers=portal_headers(self.base_url))

    def _get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        try:
            response = self._client.get(f"{self.base_url}{path}", params=params)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise PortalMetadataError(f"Portal metadata request failed: {path}: {exc}") from exc
        if not isinstance(payload, dict) or "data" not in payload:
            raise PortalMetadataError(f"Portal metadata response is invalid: {path}")
        return payload["data"]

    @staticmethod
    def _brief(row: dict[str, Any]) -> TableMetadata:
        return TableMetadata(
            partition_metadata_known=False,
            full_name=str(row.get("tableName") or row.get("technicalName") or row.get("assetId") or ""),
            description=str(row.get("bizDefinition") or row.get("snippet") or ""),
            aliases=tuple(value for value in (row.get("bizName"), row.get("title")) if value),
            asset_id=str(row.get("assetId") or ""),
            status=str(row.get("status") or ""),
        )

    @staticmethod
    def _detail(row: dict[str, Any]) -> TableMetadata:
        partitions = _partition_fields(row)
        required = row.get("partitionFilterRequired", False)
        if type(required) is not bool:
            raise PortalMetadataError("Invalid partition filter policy")
        columns = tuple(
            ColumnMetadata(
                name=str(item.get("columnName") or ""),
                data_type=str(item.get("dataType") or "unknown"),
                description=str(item.get("bizDefinition") or item.get("cnName") or ""),
                code_table_no=str(item.get("codeTableNo") or ""),
                standard_no=str(item.get("standardNo") or ""),
                cn_name=str(item.get("cnName") or ""),
                asset_id=str(item.get("assetId") or ""),
            )
            for item in row.get("columns", [])
            if item.get("columnName")
        )
        description = "；".join(
            value
            for value in (
                str(row.get("bizDefinition") or "").strip(),
                str(row.get("statCaliber") or "").strip(),
                str(row.get("usageNotes") or "").strip(),
            )
            if value
        )
        return TableMetadata(
            full_name=str(row.get("tableName") or row.get("assetId") or ""),
            description=description,
            columns=columns,
            partition_fields=partitions or (),
            partition_metadata_known=partitions is not None,
            partition_filter_required=required,
            engine=str(row.get("engine") or ""),
            aliases=tuple(value for value in (row.get("bizName"),) if value),
            asset_id=str(row.get("assetId") or ""),
            grain=str(row.get("grain") or ""),
            status=str(row.get("status") or ""),
        )

    def word_roots(self, authz: AuthzContext) -> set[str]:
        require_standard_context(authz)
        rows = self._get("/word-roots")
        return {str(item.get("root") or "").casefold()
                for item in rows if isinstance(item, dict) and item.get("root")}

    def word_evidence(self, authz: AuthzContext) -> tuple[WordEvidence, ...]:
        """Legacy unversioned roots remain available only for naming checks."""
        require_standard_context(authz)
        rows = self._get("/word-roots")
        if not isinstance(rows, list):
            raise PortalMetadataError("Invalid vocabulary response")
        evidence = []
        for row in rows:
            if not isinstance(row, dict) or row.get("status") not in {"ACTIVE", "PUBLISHED", "APPROVED", "EFFECTIVE"}:
                continue
            version = row.get("version") or row.get("knowledgeRevision")
            if not (row.get("assetId") and row.get("root") and version):
                continue
            aliases = row.get("synonyms") or []
            if isinstance(aliases, str):
                aliases = re.split(r"[,，;；|、]+", aliases)
            if not isinstance(aliases, list):
                continue
            evidence.append(WordEvidence(str(row["assetId"]), str(row["root"]),
                str(row.get("cnName") or ""), str(row.get("enFull") or ""),
                tuple(x.strip() for x in aliases if isinstance(x, str) and x.strip()), str(version)))
        return tuple(evidence)

    def search_assets(self, authz: AuthzContext, query: str, *, limit: int = 12) -> dict[str, Any]:
        require_standard_context(authz)
        data = self._get("/search", params={"q": _search_phrase(query), "mode": "smart", "limit": max(1, min(limit, 40))})
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise PortalMetadataError("Invalid smart search response")
        items = data["items"]
        return {"assets": [
            {key: row.get(key) for key in ("assetId", "assetType", "title",
             "technicalName", "snippet", "parentAssetId", "score", "matchReasons", "matchedTerms")}
            for row in items if isinstance(row, dict) and row.get("assetId") and row.get("assetType")
        ], "total": data.get("total", 0) if isinstance(data, dict) else 0,
            "retrievalMode": data.get("retrievalMode", "unknown") if isinstance(data, dict) else "unknown",
            "vectorStatus": data.get("vectorStatus", "unknown") if isinstance(data, dict) else "unknown",
            "researchPolicy": "internal_only"}

    def get_asset(self, authz: AuthzContext, asset_type: str, asset_id: str) -> dict[str, Any]:
        require_standard_context(authz)
        if asset_type not in {"TABLE", "COLUMN", "METRIC", "CODE_TABLE", "STANDARD", "WORD_ROOT", "STAT_SYSTEM"}:
            raise ValueError("Unsupported asset type")
        if not re.fullmatch(r"[A-Za-z0-9_-]{2,40}", asset_id):
            raise ValueError("Invalid asset ID")
        return self._get(f"/agent-assets/{asset_type}/{asset_id}")

    def find_references(self, authz: AuthzContext, asset_type: str, asset_id: str) -> dict[str, Any]:
        require_standard_context(authz)
        if not re.fullmatch(r"[A-Za-z0-9_-]{2,40}", asset_id):
            raise ValueError("Invalid asset ID")
        return self._get("/agent-assets/references", params={"asset_type": asset_type,
                                                              "asset_id": asset_id})

    def get_lineage_summary(self, authz: AuthzContext, asset_type: str, asset_id: str,
                            *, depth: int = 1) -> dict[str, Any]:
        require_standard_context(authz)
        if asset_type not in ("TABLE", "COLUMN") or not re.fullmatch(r"[A-Za-z0-9_-]{2,40}", asset_id):
            raise ValueError("Invalid lineage asset")
        return self._get(f"/agent-assets/lineage/{asset_type}/{asset_id}",
                         params={"depth": max(1, min(depth, 3))})

    def get_business_rules(self, authz: AuthzContext, question: str, *,
                           asset_refs: tuple[str, ...] = (), metric_codes: tuple[str, ...] = (),
                           code_table_nos: tuple[str, ...] = (), standard_nos: tuple[str, ...] = (),
                           limit: int = 6) -> dict[str, Any]:
        require_standard_context(authz)
        result = self._get("/agent-assets/business-rules", params={
            "q": question[:500], "asset_ref": list(asset_refs), "metric_code": list(metric_codes),
            "code_table_no": list(code_table_nos), "standard_no": list(standard_nos), "limit": limit,
        })
        if not isinstance(result, dict) or not isinstance(result.get("rules"), list):
            raise PortalMetadataError("Invalid business rule response")
        return result

    def get_sql_examples(self, authz: AuthzContext, question: str, *,
                         table_names: tuple[str, ...] = (), metric_codes: tuple[str, ...] = (),
                         limit: int = 5) -> list[dict[str, Any]]:
        require_standard_context(authz)
        result = self._get("/agent-assets/sql-examples", params={
            "q": question[:500], "table_name": list(table_names), "metric_code": list(metric_codes),
            "limit": max(1, min(limit, 12)),
        })
        if not isinstance(result, dict) or not isinstance(result.get("items"), list):
            raise PortalMetadataError("Invalid SQL reference response")
        return result["items"]

    def all_tables(self, authz: AuthzContext) -> tuple[TableMetadata, ...]:
        require_standard_context(authz)
        tables: list[TableMetadata] = []
        offset = 0
        while True:
            page = self._get("/tables/page", params={"offset": offset, "limit": 100})
            if not isinstance(page, dict) or not isinstance(page.get("items"), list):
                raise PortalMetadataError("Invalid paged table response")
            rows = page["items"]
            total = int(page.get("total", 0))
            tables.extend(self._brief(row) for row in rows)
            offset += len(rows)
            if offset >= total:
                return tuple(tables)
            if not rows:
                raise PortalMetadataError("Incomplete paged table response")

    def search_tables(
        self,
        authz: AuthzContext,
        query: str,
        *,
        limit: int = 8,
    ) -> tuple[TableMetadata, ...]:
        require_standard_context(authz)
        phrase = _search_phrase(query)
        result = self._get(
            "/search",
            params={"q": phrase, "mode": "smart", "asset_type": "TABLE", "limit": min(max(limit * 3, 20), 100)},
        )
        if not isinstance(result, dict) or not isinstance(result.get("items"), list):
            raise PortalMetadataError("Invalid smart search response")
        rows = [item for item in result["items"] if item.get("assetType") == "TABLE"]
        if not rows:
            rows = self._get(
                "/tables",
                params={"keyword": phrase, "limit": min(max(limit * 3, 20), 200)},
            )
        return tuple(self._brief(row) for row in rows[:limit])

    def get_table(self, authz: AuthzContext, full_name: str) -> TableMetadata | None:
        require_standard_context(authz)
        if re.fullmatch(r"DS[0-9]+", full_name, re.I):
            asset_id = full_name.upper()
            expected_name = None
        else:
            candidates = self._get("/tables", params={"keyword": full_name, "limit": 200})
            folded = full_name.casefold()
            exact = [row for row in candidates
                     if str(row.get("tableName") or "").casefold() == folded]
            short = [row for row in candidates
                     if "." not in folded and str(row.get("tableName") or "").rsplit(".", 1)[-1].casefold() == folded]
            matches = exact if exact else short
            if len(matches) != 1:
                return None
            asset_id = matches[0].get("assetId")
            expected_name = str(matches[0].get("tableName") or "")
        if not isinstance(asset_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{2,40}", asset_id):
            return None
        try:
            detail = self._get(f"/tables/{asset_id}")
        except PortalMetadataError as exc:
            if "404" in str(exc):
                return None
            raise
        if not isinstance(detail, dict) or detail.get("assetId") != asset_id:
            return None
        if expected_name and str(detail.get("tableName") or "").casefold() != expected_name.casefold():
            return None
        return self._detail(detail)

    def resolve_code_values(
        self,
        authz: AuthzContext,
        code_table_no: str,
        query: str,
        *,
        limit: int = 8,
    ) -> tuple[CodeValueMetadata, ...]:
        require_standard_context(authz)
        detail = self._get(f"/code-tables/{code_table_no}")
        values = detail.get("values", []) if isinstance(detail, dict) else []
        needle = query.strip().casefold()
        ranked: list[tuple[int, CodeValueMetadata]] = []
        for row in values if isinstance(values, list) else []:
            value = str(row.get("value") or "")
            name = str(row.get("name") or "")
            description = str(row.get("description") or "")
            if not value:
                continue
            if not needle:
                score = 1
            elif value.casefold() == needle or name.casefold() == needle:
                score = 100
            elif needle in name.casefold() or needle in description.casefold():
                score = 10
            else:
                continue
            ranked.append(
                (
                    score,
                    CodeValueMetadata(
                        code_table_no=code_table_no,
                        value=value,
                        name=name or value,
                        description=description,
                    ),
                )
            )
        ranked.sort(key=lambda item: (-item[0], item[1].value))
        return tuple(item for _, item in ranked[: max(1, limit)])
