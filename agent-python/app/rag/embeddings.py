from __future__ import annotations

from abc import ABC, abstractmethod
import logging
import math
import os
import threading

import httpx

from app.config import Settings, settings

logger = logging.getLogger("ordo.rag.embeddings")

_BGE_ZH_QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


class EmbeddingError(RuntimeError):
    """Raised when embedding generation fails or returns an unexpected dimension."""


class EmbeddingProvider(ABC):
    provider_name: str
    model_name: str
    dimension: int
    enabled: bool = True

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]] | None:
        """Return dense vectors for document chunks, or None when disabled."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float] | None:
        """Return dense vector for a search query, or None when disabled."""


class DisabledEmbeddingProvider(EmbeddingProvider):
    provider_name = "disabled"
    model_name = "disabled"
    dimension = 0
    enabled = False

    def embed_documents(self, texts: list[str]) -> list[list[float]] | None:
        return None

    def embed_query(self, text: str) -> list[float] | None:
        return None


class LocalFastEmbedProvider(EmbeddingProvider):
    provider_name = "local_fastembed"
    enabled = True

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-zh-v1.5",
        dimension: int = 512,
        cache_dir: str = "",
    ) -> None:
        self.model_name = model_name
        self.dimension = dimension
        self.cache_dir = cache_dir.strip() or None
        self._lock = threading.Lock()
        self._model = None

    def _get_model(self):
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is None:
                os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
                if os.environ.get("HF_ENDPOINT"):
                    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
                from fastembed import TextEmbedding

                logger.info(
                    "Loading fastembed model=%s cache_dir=%s",
                    self.model_name,
                    self.cache_dir or "default",
                )
                self._model = TextEmbedding(
                    model_name=self.model_name,
                    cache_dir=self.cache_dir,
                )
        return self._model

    def _validate_and_convert(self, raw_vectors) -> list[list[float]]:
        result: list[list[float]] = []
        for vec in raw_vectors:
            floats = [float(x) for x in vec]
            if len(floats) != self.dimension:
                raise EmbeddingError(
                    f"Embedding dimension mismatch for {self.model_name}: "
                    f"expected {self.dimension}, got {len(floats)}"
                )
            result.append(_l2_normalize(floats))
        return result

    def embed_documents(self, texts: list[str]) -> list[list[float]] | None:
        if not texts:
            return []
        try:
            model = self._get_model()
            return self._validate_and_convert(model.embed(texts))
        except EmbeddingError:
            raise
        except Exception as exc:
            raise EmbeddingError(f"local_fastembed failed: {exc}") from exc

    def embed_query(self, text: str) -> list[float] | None:
        clean = (text or "").strip()
        if not clean:
            return None
        prefixed = (
            f"{_BGE_ZH_QUERY_PREFIX}{clean}"
            if ("bge" in self.model_name.lower() and "zh" in self.model_name.lower())
            else clean
        )
        vectors = self.embed_documents([prefixed])
        return vectors[0] if vectors else None


class OpenAiCompatibleEmbeddingProvider(EmbeddingProvider):
    provider_name = "openai_compatible"
    enabled = True

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model_name: str,
        dimension: int = 512,
        timeout_sec: float = 15.0,
    ) -> None:
        self.base_url = (base_url or "").strip().rstrip("/")
        self._api_key = (api_key or "").strip()
        self.model_name = model_name
        self.dimension = dimension
        self.timeout_sec = timeout_sec

    def _endpoint(self) -> str:
        if not self.base_url:
            raise EmbeddingError("EMBEDDING_API_BASE_URL is required for openai_compatible provider")
        if self.base_url.endswith("/embeddings"):
            return self.base_url
        return f"{self.base_url}/embeddings"

    def embed_documents(self, texts: list[str]) -> list[list[float]] | None:
        if not texts:
            return []
        endpoint = self._endpoint()
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        payload = {
            "model": self.model_name,
            "input": texts,
        }
        try:
            # No automatic retry: surface errors cleanly to caller
            with httpx.Client(timeout=self.timeout_sec) as client:
                resp = client.post(endpoint, json=payload, headers=headers)
            if resp.status_code >= 400:
                raise EmbeddingError(
                    f"Embedding API returned HTTP {resp.status_code}: {resp.text[:200]}"
                )
            data = resp.json()
            items = data.get("data")
            if not isinstance(items, list) or len(items) != len(texts):
                raise EmbeddingError("Embedding API returned unexpected item count")
            items_sorted = sorted(items, key=lambda x: x.get("index", 0))
            vectors: list[list[float]] = []
            for item in items_sorted:
                emb = item.get("embedding")
                if not isinstance(emb, list) or len(emb) != self.dimension:
                    got = len(emb) if isinstance(emb, list) else "invalid"
                    raise EmbeddingError(
                        f"Embedding dimension mismatch for {self.model_name}: "
                        f"expected {self.dimension}, got {got}"
                    )
                vectors.append(_l2_normalize([float(x) for x in emb]))
            return vectors
        except EmbeddingError:
            raise
        except Exception as exc:
            raise EmbeddingError(f"openai_compatible embedding request failed: {exc}") from exc

    def embed_query(self, text: str) -> list[float] | None:
        clean = (text or "").strip()
        if not clean:
            return None
        vectors = self.embed_documents([clean])
        return vectors[0] if vectors else None


def create_embedding_provider(cfg: Settings | None = None) -> EmbeddingProvider:
    active = cfg or settings
    mode = (active.embedding_provider or "local_fastembed").strip().lower()
    if mode in ("disabled", "none", "off", "bm25"):
        return DisabledEmbeddingProvider()
    if mode in ("openai_compatible", "openai", "api"):
        return OpenAiCompatibleEmbeddingProvider(
            base_url=active.embedding_api_base_url,
            api_key=active.embedding_api_key,
            model_name=active.embedding_model,
            dimension=active.embedding_dim,
            timeout_sec=active.embedding_timeout_sec,
        )
    if mode in ("local_fastembed", "fastembed", "local"):
        return LocalFastEmbedProvider(
            model_name=active.embedding_model,
            dimension=active.embedding_dim,
            cache_dir=active.embedding_cache_dir,
        )
    raise ValueError(f"Unsupported EMBEDDING_PROVIDER: {active.embedding_provider}")


_provider_lock = threading.Lock()
_provider_singleton: EmbeddingProvider | None = None


def get_embedding_provider() -> EmbeddingProvider:
    global _provider_singleton
    if _provider_singleton is None:
        with _provider_lock:
            if _provider_singleton is None:
                _provider_singleton = create_embedding_provider()
    return _provider_singleton


def reset_embedding_provider() -> None:
    global _provider_singleton
    with _provider_lock:
        _provider_singleton = None
