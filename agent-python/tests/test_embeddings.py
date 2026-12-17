import math
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.rag.embeddings import (
    DisabledEmbeddingProvider,
    EmbeddingError,
    LocalFastEmbedProvider,
    OpenAiCompatibleEmbeddingProvider,
    create_embedding_provider,
)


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
