import math
from types import SimpleNamespace

import pytest

from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.main import app
from app.rag.embeddings import (
    DisabledEmbeddingProvider,
    DynamicEmbeddingConfig,
    EmbeddingError,
    LocalFastEmbedProvider,
    OpenAiCompatibleEmbeddingProvider,
    create_embedding_provider,
    resolve_embedding_provider,
)
from app.rag.hybrid_search import _search_vector_children


def test_factory_creates_disabled_provider():
    cfg = Settings(embedding_provider="disabled")
    provider = create_embedding_provider(cfg)
    assert isinstance(provider, DisabledEmbeddingProvider)
    assert provider.enabled is False
    assert provider.embed_documents(["hello"]) is None
    assert provider.embed_query("hello") is None


def test_factory_creates_local_fastembed_provider():
    cfg = Settings(
        embedding_provider="local_fastembed",
        embedding_model="BAAI/bge-small-zh-v1.5",
        embedding_dim=512,
    )
    provider = create_embedding_provider(cfg)
    assert isinstance(provider, LocalFastEmbedProvider)
    assert provider.enabled is True
    assert provider.dimension == 512


def test_factory_rejects_unknown_provider():
    cfg = Settings(embedding_provider="unknown_backend")
    with pytest.raises(ValueError, match="Unsupported EMBEDDING_PROVIDER"):
        create_embedding_provider(cfg)


def test_local_fastembed_validates_dimension_and_prefixes_bge_zh_query():
    provider = LocalFastEmbedProvider(model_name="BAAI/bge-small-zh-v1.5", dimension=4)
    seen_inputs = []

    class FakeModel:
        def embed(self, texts):
            seen_inputs.extend(texts)
            return [[3.0, 4.0, 0.0, 0.0] for _ in texts]

    provider._model = FakeModel()
    vec = provider.embed_query("分部积分法怎么选u")
    assert vec is not None
    assert len(vec) == 4
    assert math.isclose(vec[0], 0.6, rel_tol=1e-6)
    assert math.isclose(vec[1], 0.8, rel_tol=1e-6)
    assert seen_inputs[0].startswith("为这个句子生成表示以用于检索相关文章：")

    # Wrong dimension raises EmbeddingError
    class BadDimModel:
        def embed(self, texts):
            return [[1.0, 2.0] for _ in texts]

    provider._model = BadDimModel()
    with pytest.raises(EmbeddingError, match="dimension mismatch"):
        provider.embed_documents(["test"])


def test_openai_compatible_provider_orders_and_normalizes(monkeypatch):
    def fake_post(self, url, json, headers):
        assert url == "https://example.test/v1/embeddings"
        assert headers["Authorization"] == "Bearer secret-test-token"
        return SimpleNamespace(
            status_code=200,
            text="",
            json=lambda: {
                "data": [
                    {"index": 1, "embedding": [0.0, 3.0, 4.0]},
                    {"index": 0, "embedding": [3.0, 4.0, 0.0]},
                ]
            },
        )

    monkeypatch.setattr("httpx.Client.post", fake_post)
    provider = OpenAiCompatibleEmbeddingProvider(
        base_url="https://example.test/v1",
        api_key="secret-test-token",
        model_name="text-embedding-test",
        dimension=3,
    )
    vecs = provider.embed_documents(["first", "second"])
    assert vecs is not None
    assert len(vecs) == 2
    assert math.isclose(vecs[0][0], 0.6, rel_tol=1e-6)
    assert math.isclose(vecs[1][2], 0.8, rel_tol=1e-6)


def test_openai_compatible_auto_detects_dimension_batches_and_tracks_usage(monkeypatch):
    seen_batches = []

    def fake_post(self, url, json, headers):
        inputs = json["input"]
        seen_batches.append(len(inputs))
        return SimpleNamespace(
            status_code=200,
            text="",
            json=lambda: {
                "data": [
                    {"index": idx, "embedding": [1.0] * 1024}
                    for idx in range(len(inputs))
                ],
                "usage": {"prompt_tokens": len(inputs) * 5, "total_tokens": len(inputs) * 5},
            },
        )

    monkeypatch.setattr("httpx.Client.post", fake_post)
    provider = OpenAiCompatibleEmbeddingProvider(
        base_url="https://api.example.com/v1",
        api_key="sk-test",
        model_name="BAAI/bge-m3",
        dimension=None,
        provider_id="SiliconFlow",
    )
    vecs = provider.embed_documents([f"chunk-{i}" for i in range(12)])
    assert vecs is not None
    assert len(vecs) == 12
    assert seen_batches == [10, 2]
    assert provider.dimension == 1024
    assert provider.last_usage is not None
    assert provider.last_usage.prompt_tokens == 60
    assert provider.last_usage.total_tokens == 60
    assert provider.last_usage.batch_count == 2
    assert provider.last_usage.estimated_cny > 0.0


def test_resolve_embedding_provider_blocks_private_ip_ssrf():
    cfg = DynamicEmbeddingConfig(
        mode="custom",
        provider_id="Custom",
        base_url="http://169.254.169.254/v1",
        api_key="sk-x",
        model_name="text-embedding-3-small",
        allow_local_http=False,
    )
    with pytest.raises(EmbeddingError):
        resolve_embedding_provider(cfg)


def test_probe_embedding_endpoint_auto_detects_dimension(monkeypatch):
    def fake_post(self, url, json, headers):
        assert url == "http://127.0.0.1:11434/v1/embeddings"
        return SimpleNamespace(
            status_code=200,
            text="",
            json=lambda: {
                "data": [{"index": 0, "embedding": [0.5] * 768}],
                "usage": {"prompt_tokens": 8, "total_tokens": 8},
            },
        )

    monkeypatch.setattr("httpx.Client.post", fake_post)
    client = TestClient(app)
    resp = client.post(
        "/internal/rag/probe-embedding",
        json={
            "embeddingConfig": {
                "mode": "custom",
                "providerId": "Ollama",
                "baseUrl": "http://127.0.0.1:11434/v1",
                "apiKey": "",
                "model": "bge-m3",
                "allowLocalHttp": True,
                "noKeyNeeded": True,
            }
        },
        headers={"X-Internal-Token": settings.internal_token},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert body["dimension"] == 768
    assert body["estimatedCny"] == 0.0
    assert body["model"] == "bge-m3"


def test_vector_search_uses_hnsw_cast_for_common_dims_and_filters_model_dim():
    executed = []

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            executed.append((sql, params))

        def fetchall(self):
            return []

    class FakeConn:
        def cursor(self):
            return FakeCursor()

    _search_vector_children(
        FakeConn(),
        user_id=7,
        query_vector=[0.1] * 1024,
        source_ids=None,
        kind=None,
        limit=10,
        embedding_model="BAAI/bge-m3",
        embedding_dim=1024,
    )
    sql_1024, params_1024 = executed[-1]
    assert "c.embedding::vector(1024)" in sql_1024
    assert "c.embedding_dim = %s" in sql_1024
    assert "c.embedding_model = %s" in sql_1024
    assert 1024 in params_1024
    assert "BAAI/bge-m3" in params_1024

    _search_vector_children(
        FakeConn(),
        user_id=7,
        query_vector=[0.1] * 768,
        source_ids=None,
        kind=None,
        limit=10,
        embedding_model="nomic-embed-text",
        embedding_dim=768,
    )
    sql_768, params_768 = executed[-1]
    assert "c.embedding <=> %s::vector" in sql_768
    assert "c.embedding::vector(768)" not in sql_768
    assert 768 in params_768
    assert "nomic-embed-text" in params_768


def test_probe_embedding_passes_requested_dimension_and_validates_match(monkeypatch):
    seen_payloads = []

    def fake_post(self, url, json, headers):
        seen_payloads.append(dict(json))
        dim = json.get("dimensions", 2048)
        return SimpleNamespace(
            status_code=200,
            text="",
            json=lambda: {
                "data": [{"index": 0, "embedding": [0.25] * dim}],
                "usage": {"prompt_tokens": 6, "total_tokens": 6},
            },
        )

    monkeypatch.setattr("httpx.Client.post", fake_post)
    client = TestClient(app)

    # 1. With requestedDimension=1024 -> sends dimensions=1024 and succeeds
    resp = client.post(
        "/internal/rag/probe-embedding",
        json={
            "embeddingConfig": {
                "mode": "custom",
                "providerId": "Zhipu",
                "baseUrl": "http://127.0.0.1:11434/v1",
                "apiKey": "sk-test",
                "model": "embedding-3",
                "requestedDimension": 1024,
                "allowLocalHttp": True,
            }
        },
        headers={"X-Internal-Token": settings.internal_token},
    )
    assert resp.status_code == 200
    assert resp.json()["dimension"] == 1024
    assert seen_payloads[-1]["dimensions"] == 1024

    # 2. Without requestedDimension -> omits dimensions from JSON body
    resp_auto = client.post(
        "/internal/rag/probe-embedding",
        json={
            "embeddingConfig": {
                "mode": "custom",
                "providerId": "Zhipu",
                "baseUrl": "http://127.0.0.1:11434/v1",
                "apiKey": "sk-test",
                "model": "embedding-3",
                "allowLocalHttp": True,
            }
        },
        headers={"X-Internal-Token": settings.internal_token},
    )
    assert resp_auto.status_code == 200
    assert resp_auto.json()["dimension"] == 2048
    assert "dimensions" not in seen_payloads[-1]

    # 3. If remote ignores dimensions and returns mismatching length -> clean 400 error
    def fake_ignore_dim(self, url, json, headers):
        return SimpleNamespace(
            status_code=200,
            text="",
            json=lambda: {"data": [{"index": 0, "embedding": [0.5] * 2048}]},
        )

    monkeypatch.setattr("httpx.Client.post", fake_ignore_dim)
    resp_bad = client.post(
        "/internal/rag/probe-embedding",
        json={
            "embeddingConfig": {
                "mode": "custom",
                "providerId": "Zhipu",
                "baseUrl": "http://127.0.0.1:11434/v1",
                "apiKey": "sk-test",
                "model": "embedding-3",
                "requestedDimension": 512,
                "allowLocalHttp": True,
            }
        },
        headers={"X-Internal-Token": settings.internal_token},
    )
    assert resp_bad.status_code == 400
    err_body = resp_bad.json()
    assert "不支持自定义维度" in str(err_body.get("error") or err_body.get("detail") or "")
