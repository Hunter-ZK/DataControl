"""Shared metadata retrieval: exact/literal + lexical + optional local vectors.

Scores rank candidates, not factual certainty. No business records are indexed.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from contextlib import closing

from backend.app.search.engine import SearchEngine
from backend.app.search.vectors import EmbeddingProvider, SQLiteVectorStore, configured_provider

_TOKEN = re.compile(r"[A-Za-z0-9_]+|[\u3400-\u9fff]+")
_STOP = {"请问", "请帮", "帮我", "如何", "怎么", "哪些", "什么", "可以", "用于", "一下", "统计"}
_LIMIT = 50  # lexical candidates per asset type; literal matches remain complete


def tokens(text: str) -> set[str]:
    result: set[str] = set()
    for word in _TOKEN.findall(text.casefold()):
        if word.isascii():
            result.add(word)
            result.update(x for x in word.split("_") if len(x) > 1)
        elif len(word) == 1:
            result.add(word)
        else:
            result.update(word[i:i + 2] for i in range(len(word) - 1))
    return result - _STOP


def snapshot(engine: SearchEngine) -> tuple[list[dict], str]:
    """Project indexed metadata; add field names to the parent table for smart search only."""
    if not engine.path.exists():
        return [], ""
    with closing(engine.connect()) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='asset_fts'").fetchone()
        if not exists:
            return [], ""
        rows = db.execute("SELECT asset_id,asset_type,title,technical_name,body "
                          "FROM asset_fts ORDER BY asset_type,asset_id").fetchall()
    docs = [dict(zip(("asset_id", "asset_type", "title", "technical_name", "body"),
                     (str(value or "") for value in row))) for row in rows]
    fields: dict[str, list[str]] = defaultdict(list)
    for doc in docs:
        if doc["asset_type"] == "COLUMN" and "." in doc["technical_name"]:
            parent = doc["technical_name"].rsplit(".", 1)[0]
            fields[parent.casefold()].append(doc["title"] + " " + doc["technical_name"].rsplit(".", 1)[1])
    for doc in docs:
        doc["fields"] = " ".join(fields.get(doc["technical_name"].casefold(), [])) if doc["asset_type"] == "TABLE" else ""
    generation = hashlib.sha256(json.dumps(docs, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return docs, generation


def document_text(doc: dict) -> str:
    # Bounded input for small local models. Lexical path still sees all metadata.
    return (" ".join(doc[k] for k in ("title", "technical_name", "body", "fields")))[:1600]


def vector_store(engine: SearchEngine) -> SQLiteVectorStore:
    return SQLiteVectorStore(engine.path.with_suffix(".vectors.db"))


def build_vector_index(engine: SearchEngine, provider: EmbeddingProvider) -> int:
    docs, generation = snapshot(engine)
    if not docs:
        raise ValueError("Build the Portal metadata search index first")
    rows = []
    dimension = None
    for start in range(0, len(docs), 8):
        batch = docs[start:start + 8]
        vectors = provider.embed([document_text(doc) for doc in batch])
        if len(vectors) != len(batch):
            raise ValueError("Incomplete embedding batch")
        for doc, vector in zip(batch, vectors):
            if dimension is None:
                dimension = len(vector)
            if len(vector) != dimension:
                raise ValueError("Inconsistent embedding dimensions")
            rows.append((doc["asset_type"], doc["asset_id"], vector))
    if snapshot(engine)[1] != generation:
        raise ValueError("Metadata index changed during embedding; rebuild again")
    vector_store(engine).replace(generation, provider.identity, rows)
    return len(rows)


def _key(doc: dict) -> tuple[str, str]:
    return doc["asset_type"], doc["asset_id"]


def _lexical(query: str, docs: list[dict]) -> list[tuple[tuple[str, str], list[str], bool]]:
    wanted = tokens(query)
    if not wanted:
        return []
    candidates = []
    freq: Counter[str] = Counter()
    for doc in docs:
        title = tokens(doc["title"] + " " + doc["technical_name"])
        body = tokens(doc["body"])
        field = tokens(doc["fields"])
        matched = wanted & (title | body | field)
        freq.update(matched)
        if len(matched) >= min(2, len(wanted)):
            candidates.append((doc, matched, title, body, field))
    ranked = []
    for doc, matched, title, body, field in candidates:
        score = sum(math.log(1 + (len(docs) + 1) / (freq[t] + 1)) *
                    (3 if t in title else 1.4 if t in body else 1) for t in matched)
        ranked.append((_key(doc), sorted(matched), bool(matched & field), score))
    ranked.sort(key=lambda x: (-x[3], x[0]))
    counts: Counter[str] = Counter()
    result = []
    for key, matched, field, _ in ranked:
        if counts[key[0]] < _LIMIT:
            counts[key[0]] += 1
            result.append((key, matched, field))
    return result


class SmartSearch:
    def __init__(self, engine: SearchEngine, provider: EmbeddingProvider | None = None,
                 *, use_configured_provider: bool = True):
        self.engine = engine
        self.provider = provider
        self.use_configured_provider = use_configured_provider

    def search(self, query: str) -> tuple[list[dict], str]:
        docs, generation = snapshot(self.engine)
        if not docs:
            return [], "not_indexed"
        by_key = {_key(doc): doc for doc in docs}
        literal = self.engine.search(query, limit=None)
        lexical = _lexical(query, docs)
        vectors = []
        try:
            provider = self.provider or (configured_provider() if self.use_configured_provider else None)
            if provider is None:
                status = "not_configured"
            else:
                vectors, status = vector_store(self.engine).search(generation, provider, query)
        except ValueError:
            status = "configuration_error"
        # Reciprocal rank fusion; keep literal exact matches ahead of all expansions.
        scores: dict[tuple[str, str], float] = defaultdict(float)
        reasons: dict[tuple[str, str], list[str]] = defaultdict(list)
        terms: dict[tuple[str, str], list[str]] = {}
        exact = set()
        literal_map = {_key(row): row for row in literal if _key(row) in by_key}
        for rank, (key, row) in enumerate(literal_map.items(), 1):
            scores[key] += 2 / (60 + rank)
            reasons[key].append("literal")
            if float(row["score"]) <= 0.1:
                exact.add(key)
                reasons[key].insert(0, "exact")
        for rank, (key, matched, field) in enumerate(lexical, 1):
            scores[key] += 1 / (60 + rank)
            reasons[key].append("lexical")
            if field:
                reasons[key].append("field")
            terms[key] = matched
        for rank, (key, _) in enumerate(vectors, 1):
            if key in by_key:
                scores[key] += 1 / (60 + rank)
                reasons[key].append("vector")
        ordered = sorted(scores, key=lambda k: (k not in exact, -scores[k], k))
        results = []
        for rank, key in enumerate(ordered, 1):
            doc = by_key[key]
            row = dict(literal_map.get(key, {}))
            row.update(asset_id=key[1], asset_type=key[0], title=doc["title"],
                       technical_name=doc["technical_name"], score=rank,
                       match_reasons=reasons[key], matched_terms=terms.get(key, []))
            if "snippet" not in row:
                row["snippet"] = self.engine._highlight(
                    (doc["body"] + ("；字段：" + doc["fields"] if doc["fields"] else ""))[:260],
                    tuple(terms.get(key, [])))
            results.append(row)
        return results, status
