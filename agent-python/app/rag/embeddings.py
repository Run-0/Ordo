from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import logging
import math
import os
import threading
import time

import httpx

from app.config import Settings, settings
from app.llm.client import LlmError, normalize_and_validate_base_url

logger = logging.getLogger("ordo.rag.embeddings")

_BGE_ZH_QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："
MAX_EMBEDDING_DIMENSION = 8192
MAX_API_BATCH_ITEMS = 10
MAX_API_BATCH_CHARS = 16_000


@dataclass(frozen=True)
class EmbeddingUsage:
    provider_id: str
    model_name: str
    dimension: int
    prompt_tokens: int
    total_tokens: int
    estimated_cny: float
    latency_ms: int
    batch_count: int = 1

    def to_dict(self) -> dict[str, object]:
        return {
            "provider": self.provider_id,
            "model": self.model_name,
            "dimension": self.dimension,
            "promptTokens": self.prompt_tokens,
            "totalTokens": self.total_tokens,
            "estimatedCny": self.estimated_cny,
            "latencyMs": self.latency_ms,
            "batchCount": self.batch_count,
        }


@dataclass(frozen=True)
class DynamicEmbeddingConfig:
    mode: str = "builtin"  # builtin | custom | openai_compatible | disabled
    provider_id: str = "builtin"
    provider_name: str = "内置模型"
    base_url: str = ""
    api_key: str = ""
    model_name: str = ""
    dimension: int | None = None
    requested_dimension: int | None = None
    allow_local_http: bool = False
    no_key_needed: bool = False


def estimate_embedding_cny(provider_id: str, no_key_needed: bool, total_tokens: int) -> float:
    if no_key_needed or total_tokens <= 0:
        return 0.0
    pid = (provider_id or "").strip().lower()
    if pid in ("", "builtin", "local_fastembed", "disabled", "ollama"):
        return 0.0
    # Conservative reference rate for commercial embedding APIs (~¥0.0005 / 1k tokens)
    return round((total_tokens * 0.5) / 1_000_000.0, 6)


def _approx_tokens(texts: list[str]) -> int:
    total_chars = sum(len(t or "") for t in texts)
    return max(1, (total_chars + 1) // 2) if total_chars > 0 else 0


def _split_api_batches(texts: list[str]) -> list[list[str]]:
    batches: list[list[str]] = []
    current: list[str] = []
    current_chars = 0
    for text in texts:
        text_len = len(text)
        if current and (
            len(current) >= MAX_API_BATCH_ITEMS
            or current_chars + text_len > MAX_API_BATCH_CHARS
        ):
            batches.append(current)
            current = []
            current_chars = 0
        current.append(text)
        current_chars += text_len
    if current:
        batches.append(current)
    return batches


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


class EmbeddingError(RuntimeError):
    """Raised when embedding generation fails or returns an unexpected dimension."""


class EmbeddingProvider(ABC):
    provider_name: str
    provider_id: str = "builtin"
    model_name: str
    dimension: int
    enabled: bool = True
    last_usage: EmbeddingUsage | None = None

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]] | None:
        """Return dense vectors for document chunks, or None when disabled."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float] | None:
        """Return dense vector for a search query, or None when disabled."""

    def probe(self, sample_text: str = "文本向量化连通性测试") -> EmbeddingUsage:
        started = time.perf_counter()
        vec = self.embed_query(sample_text)
        latency_ms = max(1, int(round((time.perf_counter() - started) * 1000)))
        if vec is None or not vec:
            raise EmbeddingError("当前嵌入提供方未启用或未返回有效向量。")
        if self.last_usage is not None:
            return self.last_usage
        return EmbeddingUsage(
            provider_id=self.provider_id,
            model_name=self.model_name,
            dimension=len(vec),
            prompt_tokens=0,
            total_tokens=0,
            estimated_cny=0.0,
            latency_ms=latency_ms,
            batch_count=1,
        )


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
        dimension: int | None = 512,
        timeout_sec: float = 15.0,
        *,
        provider_id: str = "openai_compatible",
        requested_dimension: int | None = None,
        allow_local_http: bool = False,
        no_key_needed: bool = False,
        validate_url: bool = False,
        resolve_dns: bool = False,
    ) -> None:
        raw_base = (base_url or "").strip().rstrip("/")
        if validate_url:
            try:
                raw_base = normalize_and_validate_base_url(
                    raw_base,
                    allow_local_http=allow_local_http,
                    resolve_dns=resolve_dns,
                )
            except LlmError as exc:
                raise EmbeddingError(exc.message) from exc
        self.base_url = raw_base
        self._api_key = (api_key or "").strip()
        self.provider_id = (provider_id or "openai_compatible").strip()
        self.model_name = (model_name or "").strip()
        self.requested_dimension = (
            int(requested_dimension)
            if isinstance(requested_dimension, int) and requested_dimension > 0
            else None
        )
        effective_dim = self.requested_dimension if self.requested_dimension else (
            int(dimension) if isinstance(dimension, int) and dimension > 0 else 0
        )
        self.dimension = effective_dim
        self.timeout_sec = timeout_sec
        self.allow_local_http = allow_local_http
        self.no_key_needed = no_key_needed
        self.last_usage = None

    def _endpoint(self) -> str:
        if not self.base_url:
            raise EmbeddingError("EMBEDDING_API_BASE_URL is required for openai_compatible provider")
        if self.base_url.endswith("/embeddings"):
            return self.base_url
        return f"{self.base_url}/embeddings"

    def _validate_vector(self, emb: object, expected_dim: int | None) -> list[float]:
        if not isinstance(emb, list) or not emb:
            raise EmbeddingError(
                f"模型 {self.model_name} 未返回有效的向量数组，请确认所选为文本嵌入模型而非聊天模型。"
            )
        dim = len(emb)
        if dim > MAX_EMBEDDING_DIMENSION:
            raise EmbeddingError(
                f"模型 {self.model_name} 返回维度过大（{dim} 维，上限 {MAX_EMBEDDING_DIMENSION} 维）。"
            )
        if expected_dim and dim != expected_dim:
            if self.requested_dimension and expected_dim == self.requested_dimension:
                raise EmbeddingError(
                    f"模型 {self.model_name} 实际返回了 {dim} 维，与指定的 {expected_dim} 维不一致（该模型可能不支持自定义维度），请改选「默认（自动探测）」或调整维度。"
                )
            raise EmbeddingError(
                f"Embedding dimension mismatch for {self.model_name}: "
                f"expected {expected_dim}, got {dim}"
            )
        floats: list[float] = []
        for x in emb:
            if isinstance(x, bool) or not isinstance(x, (int, float)):
                raise EmbeddingError(f"模型 {self.model_name} 返回了非数字向量元素。")
            fx = float(x)
            if not math.isfinite(fx):
                raise EmbeddingError(f"模型 {self.model_name} 返回了无效数值（NaN/Inf）。")
            floats.append(fx)
        return _l2_normalize(floats)

    def _friendly_http_error(self, status_code: int, body_preview: str) -> str:
        if status_code in (401, 403):
            return f"嵌入接口鉴权失败（HTTP {status_code}），请检查该渠道的 API Key 是否有效。"
        if status_code == 404:
            return f"嵌入接口返回 404，可能是当前渠道不支持 /embeddings 或模型名（{self.model_name}）不存在。"
        if status_code == 400:
            if self.requested_dimension:
                return f"嵌入请求被拒绝（HTTP 400），请确认「{self.model_name}」支持自定义 {self.requested_dimension} 维，或改选「默认（自动探测）」：{body_preview}"
            return f"嵌入请求被拒绝（HTTP 400），请确认「{self.model_name}」是文本嵌入模型而非聊天模型：{body_preview}"
        if status_code == 429:
            return "嵌入接口触发频率或额度限制（HTTP 429），已停止且不会自动重试。"
        return f"Embedding API returned HTTP {status_code}: {body_preview}"

    def embed_documents(self, texts: list[str]) -> list[list[float]] | None:
        if not texts:
            self.last_usage = None
            return []
        if not self.model_name:
            raise EmbeddingError("请填写有效的文本嵌入模型名称。")
        endpoint = self._endpoint()
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        batches = _split_api_batches(texts)
        started = time.perf_counter()
        all_vectors: list[list[float]] = []
        expected_dim: int | None = self.dimension if self.dimension > 0 else None
        prompt_tokens_total = 0
        total_tokens_total = 0

        try:
            # No automatic retry: surface errors cleanly to caller
            with httpx.Client(timeout=self.timeout_sec) as client:
                for batch in batches:
                    payload: dict[str, object] = {
                        "model": self.model_name,
                        "input": batch,
                    }
                    if self.requested_dimension and self.requested_dimension > 0:
                        payload["dimensions"] = self.requested_dimension
                    resp = client.post(endpoint, json=payload, headers=headers)
                    if resp.status_code >= 400:
                        raise EmbeddingError(
                            self._friendly_http_error(resp.status_code, (resp.text or "")[:200])
                        )
                    try:
                        data = resp.json()
                    except Exception as json_exc:
                        raise EmbeddingError("嵌入接口未返回合法 JSON 响应。") from json_exc
                    items = data.get("data") if isinstance(data, dict) else None
                    if not isinstance(items, list) or len(items) != len(batch):
                        raise EmbeddingError("Embedding API returned unexpected item count")
                    items_sorted = sorted(
                        items,
                        key=lambda x: x.get("index", 0) if isinstance(x, dict) else 0,
                    )
                    for item in items_sorted:
                        emb = item.get("embedding") if isinstance(item, dict) else None
                        vec = self._validate_vector(emb, expected_dim)
                        if expected_dim is None:
                            expected_dim = len(vec)
                        all_vectors.append(vec)

                    usage_raw = data.get("usage") if isinstance(data, dict) else None
                    p_tok = 0
                    t_tok = 0
                    if isinstance(usage_raw, dict):
                        raw_p = usage_raw.get("prompt_tokens")
                        raw_t = usage_raw.get("total_tokens")
                        if isinstance(raw_p, int) and not isinstance(raw_p, bool) and raw_p >= 0:
                            p_tok = raw_p
                        if isinstance(raw_t, int) and not isinstance(raw_t, bool) and raw_t >= 0:
                            t_tok = raw_t
                    if t_tok <= 0 and p_tok > 0:
                        t_tok = p_tok
                    if p_tok <= 0 and t_tok > 0:
                        p_tok = t_tok
                    if t_tok <= 0:
                        approx = _approx_tokens(batch)
                        p_tok = approx
                        t_tok = approx
                    prompt_tokens_total += p_tok
                    total_tokens_total += t_tok

            if expected_dim and expected_dim > 0:
                self.dimension = expected_dim
            latency_ms = max(1, int(round((time.perf_counter() - started) * 1000)))
            self.last_usage = EmbeddingUsage(
                provider_id=self.provider_id,
                model_name=self.model_name,
                dimension=self.dimension,
                prompt_tokens=prompt_tokens_total,
                total_tokens=total_tokens_total,
                estimated_cny=estimate_embedding_cny(
                    self.provider_id,
                    self.no_key_needed,
                    total_tokens_total,
                ),
                latency_ms=latency_ms,
                batch_count=len(batches),
            )
            return all_vectors
        except EmbeddingError:
            raise
        except httpx.TimeoutException as exc:
            raise EmbeddingError("嵌入接口请求超时，已停止且不会自动重试。") from exc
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


def resolve_embedding_provider(config: DynamicEmbeddingConfig | None = None) -> EmbeddingProvider:
    if config is None:
        return get_embedding_provider()
    mode = (config.mode or "builtin").strip().lower()
    if mode in ("", "builtin", "default", "local_fastembed", "local"):
        return get_embedding_provider()
    if mode in ("disabled", "none", "off", "bm25"):
        return DisabledEmbeddingProvider()
    if mode in ("custom", "openai_compatible", "openai", "api"):
        return OpenAiCompatibleEmbeddingProvider(
            base_url=config.base_url,
            api_key=config.api_key,
            model_name=config.model_name,
            dimension=config.dimension,
            requested_dimension=config.requested_dimension,
            timeout_sec=settings.embedding_timeout_sec,
            provider_id=config.provider_id or "custom",
            allow_local_http=bool(config.allow_local_http),
            no_key_needed=bool(config.no_key_needed),
            validate_url=True,
            resolve_dns=not bool(config.allow_local_http),
        )
    raise EmbeddingError(f"不支持的向量化模式：{config.mode}")


def reset_embedding_provider() -> None:
    global _provider_singleton
    with _provider_lock:
        _provider_singleton = None
