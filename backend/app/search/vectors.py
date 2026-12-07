"""Local embedding adapter and disposable vector index.

The old Agent3.0 EmbeddingProvider / VectorStore separation is retained.
No external model API, model download, or production data access occurs here.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

import httpx


class EmbeddingProvider(Protocol):
    @property
    def identity(self) -> str: ...

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def normalize(vector: list[float]) -> list[float]:
    if not vector or len(vector) > 8192:
        raise ValueError("Invalid embedding dimensions")
    if any(not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x)
           for x in vector):
        raise ValueError("Invalid embedding values")
    norm = math.sqrt(sum(x * x for x in vector))
    if not math.isfinite(norm) or not norm:
        raise ValueError("Invalid embedding norm")
    return [x / norm for x in vector]


class LocalEmbedding:
    """OpenAI-compatible embedding endpoint on an explicitly configured loopback server."""

    def __init__(self, url: str, model: str, *, query_prefix: str = "",
                 client: httpx.Client | None = None):
        parsed = urlsplit(url)
        if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "::1"}
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment or parsed.path.rstrip("/") != "/v1/embeddings"):
            raise ValueError("Embedding endpoint must be HTTP loopback /v1/embeddings")
        if not model.strip():
            raise ValueError("A versioned local embedding model name is required")
        self.url = url
        self.model = model.strip()
        self.query_prefix = query_prefix
        self.client = client

    @property
    def identity(self) -> str:
        return json.dumps([self.model, self.query_prefix], ensure_ascii=False)

    def embed(self, texts: list[str]) -> list[list[float]]:
        client = self.client or httpx.Client(timeout=8.0, trust_env=False, follow_redirects=False)
        try:
            response = client.post(self.url, json={"model": self.model, "input": texts})
            response.raise_for_status()
            data = response.json()["data"]
            if not isinstance(data, list) or len(data) != len(texts):
                raise ValueError("Unexpected embedding response size")
            rows = sorted(data, key=lambda x: x["index"])
            if [x["index"] for x in rows] != list(range(len(texts))):
                raise ValueError("Unexpected embedding indexes")
            vectors = [normalize(row["embedding"]) for row in rows]
            if len({len(v) for v in vectors}) != 1:
                raise ValueError("Inconsistent embedding dimensions")
            return vectors
        finally:
            if self.client is None:
                client.close()


def configured_provider() -> LocalEmbedding | None:
    url = os.getenv("DATACONTROL_EMBEDDING_URL", "").strip()
    model = os.getenv("DATACONTROL_EMBEDDING_MODEL", "").strip()
    if not url and not model:
        return None
    return LocalEmbedding(url, model, query_prefix=os.getenv("DATACONTROL_EMBEDDING_QUERY_PREFIX", ""))


class SQLiteVectorStore:
    """Exact cosine search over a small metadata corpus. Index is never authoritative."""

    def __init__(self, path: Path):
        self.path = path

    def replace(self, generation: str, provider_id: str,
                rows: list[tuple[str, str, list[float]]]) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS vector_manifest (generation TEXT, provider TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS asset_vectors "
                       "(kind TEXT, asset_id TEXT, vector TEXT, PRIMARY KEY(kind, asset_id))")
            db.execute("DELETE FROM vector_manifest")
            db.execute("DELETE FROM asset_vectors")
            db.executemany("INSERT INTO asset_vectors VALUES (?, ?, ?)",
                           [(kind, key, json.dumps(normalize(v))) for kind, key, v in rows])
            db.execute("INSERT INTO vector_manifest VALUES (?, ?)", (generation, provider_id))

    def search(self, generation: str, provider: EmbeddingProvider, query: str,
               *, per_type: int = 30, min_similarity: float = 0.35
               ) -> tuple[list[tuple[tuple[str, str], float]], str]:
        if not self.path.exists():
            return [], "not_indexed"
        try:
            with closing(sqlite3.connect(self.path)) as db:
                db.execute("BEGIN")
                manifest = db.execute("SELECT generation, provider FROM vector_manifest").fetchone()
                if manifest != (generation, provider.identity):
                    return [], "stale"
                rows = db.execute("SELECT kind, asset_id, vector FROM asset_vectors").fetchall()
                if not rows:
                    return [], "not_indexed"
        except sqlite3.Error:
            return [], "unavailable"
        try:
            prefix = getattr(provider, "query_prefix", "")
            q = normalize(provider.embed([prefix + query])[0])
            buckets: dict[str, list[tuple[tuple[str, str], float]]] = {}
            for kind, key, raw in rows:
                vector = normalize(json.loads(raw))
                if len(vector) != len(q):
                    return [], "stale"
                score = sum(a * b for a, b in zip(q, vector))
                if score >= min_similarity:
                    buckets.setdefault(kind, []).append(((kind, key), score))
            ranked = [item for bucket in buckets.values()
                      for item in sorted(bucket, key=lambda x: (-x[1], x[0]))[:per_type]]
            return sorted(ranked, key=lambda x: (-x[1], x[0])), "ready"
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, OverflowError):
            return [], "unavailable"
