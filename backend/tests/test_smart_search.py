from pathlib import Path

import httpx
import pytest

from backend.app.search.engine import SearchEngine
from backend.app.search.smart import SmartSearch, build_vector_index, tokens
from backend.app.search.vectors import LocalEmbedding


def doc(key, kind, title, tech, body=""):
    return dict(asset_id=key, asset_type=kind, title=title, technical_name=tech, body=body)


@pytest.fixture
def engine(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("DATACONTROL_EMBEDDING_URL", raising=False)
    monkeypatch.delenv("DATACONTROL_EMBEDDING_MODEL", raising=False)
    result = SearchEngine(tmp_path / "search.db")
    result.rebuild([
        doc("T1", "TABLE", "个人客户身份信息", "dw.dim_customer", "个人基础信息"),
        doc("C1", "COLUMN", "证件类型", "dw.dim_customer.id_type", "标识类型"),
        doc("C2", "COLUMN", "证件代码", "dw.dim_customer.id_code", "标识号码"),
        doc("T2", "TABLE", "贷款余额", "dw.loan_balance", "各项贷款余额"),
    ])
    return result


def test_literal_unchanged_and_smart_field_recall(engine):
    query = "证件类型和证件代码"
    assert engine.search(query) == []
    hits, status = SmartSearch(engine).search(query)
    assert status == "not_configured"
    row = next(row for row in hits if row["asset_id"] == "T1")
    assert "field" in row["match_reasons"]
    assert "证件" in row["matched_terms"]


def test_exact_priority_and_chinese_token_boundaries(engine):
    hits, _ = SmartSearch(engine).search("dw.dim_customer")
    assert hits[0]["asset_id"] == "T1"
    assert "exact" in hits[0]["match_reasons"]
    assert "户身" not in tokens("客户 身份")


class FakeEmbedding:
    identity = "test-only"

    def embed(self, texts):
        # Explicit test double, not a semantic model.
        return [[1.0, 0.0] if ("dim_customer" in t or t == "无文字重合") else [0.0, 1.0]
                for t in texts]


def test_vector_path_and_stale_index(engine):
    provider = FakeEmbedding()
    assert build_vector_index(engine, provider) == 4
    hits, status = SmartSearch(engine, provider).search("无文字重合")
    assert status == "ready"
    assert hits[0]["asset_id"] in {"T1", "C1", "C2"}
    assert "vector" in hits[0]["match_reasons"]
    engine.rebuild([doc("T3", "TABLE", "其他表", "dw.other")])
    hits, status = SmartSearch(engine, provider).search("无文字重合")
    assert status == "stale"
    assert not hits


def test_local_embedding_endpoint_and_order():
    with pytest.raises(ValueError):
        LocalEmbedding("https://example.com/v1/embeddings", "test")
    with pytest.raises(ValueError):
        LocalEmbedding("http://127.0.0.1:8081/other", "test")
    def handler(request):
        assert request.url.host == "127.0.0.1"
        return httpx.Response(200, json={"data": [
            {"index": 1, "embedding": [0, 2]}, {"index": 0, "embedding": [2, 0]}
        ]})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = LocalEmbedding("http://127.0.0.1:8081/v1/embeddings", "test", client=client)
        assert provider.embed(["first", "second"]) == [[1, 0], [0, 1]]


def test_invalid_config_does_not_break_lexical(engine, monkeypatch):
    monkeypatch.setenv("DATACONTROL_EMBEDDING_URL", "https://example.com/v1/embeddings")
    monkeypatch.setenv("DATACONTROL_EMBEDDING_MODEL", "test")
    hits, status = SmartSearch(engine).search("证件类型和证件代码")
    assert status == "configuration_error"
    assert any(row["asset_id"] == "T1" for row in hits)


def test_embedding_failure_degrades_without_hiding_state(engine):
    class BrokenEmbedding(FakeEmbedding):
        def embed(self, texts):
            raise ValueError("local model unavailable")

    build_vector_index(engine, FakeEmbedding())
    hits, status = SmartSearch(engine, BrokenEmbedding()).search("证件类型和证件代码")
    assert status == "unavailable"
    assert any(row["asset_id"] == "T1" for row in hits)
    assert all("vector" not in row["match_reasons"] for row in hits)
