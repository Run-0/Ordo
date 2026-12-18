from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.db import get_connection
from app.rag.embeddings import (
    DynamicEmbeddingConfig,
    EmbeddingError,
    EmbeddingProvider,
    resolve_embedding_provider,
)
from app.rag.evidence_gate import (
    SOURCE_TYPE_KNOWLEDGE,
    build_evidence_pack_from_db,
    evaluate_evidence_gate,
)
from app.rag.hybrid_search import hybrid_search
from app.rag.indexer import IndexingFailedError, SourceNotFoundError, index_source

router = APIRouter(prefix="/internal/rag", tags=["rag"])


class EmbeddingConfigPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    mode: str = Field(default="builtin", max_length=32)
    provider_id: str = Field(default="builtin", alias="providerId", max_length=128)
    provider_name: str = Field(default="", alias="providerName", max_length=128)
    base_url: str = Field(default="", alias="baseUrl", max_length=500)
    api_key: str = Field(default="", alias="apiKey", max_length=500)
    model: str = Field(default="", max_length=160)
    dimension: int | None = Field(default=None, ge=1, le=8192)
    requested_dimension: int | None = Field(default=None, alias="requestedDimension", ge=64, le=4096)
    allow_local_http: bool = Field(default=False, alias="allowLocalHttp")
    no_key_needed: bool = Field(default=False, alias="noKeyNeeded")


def resolve_provider_from_payload(
    cfg: EmbeddingConfigPayload | None,
) -> EmbeddingProvider | None:
    if cfg is None:
        return None
    mode = (cfg.mode or "builtin").strip().lower()
    if mode in ("", "builtin", "default", "local_fastembed", "local"):
        return None
    return resolve_embedding_provider(
        DynamicEmbeddingConfig(
            mode=mode,
            provider_id=cfg.provider_id,
            provider_name=cfg.provider_name or cfg.provider_id,
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            model_name=cfg.model,
            dimension=cfg.dimension,
            requested_dimension=cfg.requested_dimension,
            allow_local_http=cfg.allow_local_http,
            no_key_needed=cfg.no_key_needed,
        )
    )


class ProbeEmbeddingRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    embedding_config: EmbeddingConfigPayload = Field(..., alias="embeddingConfig")
    sample_text: str = Field(default="文本向量化连通性测试", alias="sampleText", min_length=1, max_length=200)


class IndexSourceRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: int = Field(..., alias="userId", gt=0)
    source_id: str = Field(..., alias="sourceId", min_length=1, max_length=64)
    embedding_config: EmbeddingConfigPayload | None = Field(default=None, alias="embeddingConfig")


class HybridSearchRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: int = Field(..., alias="userId", gt=0)
    query: str = Field(..., min_length=1, max_length=2000)
    source_ids: list[str] | None = Field(default=None, alias="sourceIds")
    kind: str | None = Field(default=None, max_length=32)
    top_k: int = Field(default=8, alias="topK", ge=1, le=30)
    candidate_k: int = Field(default=20, alias="candidateK", ge=1, le=100)
    ensure_indexed: bool = Field(default=False, alias="ensureIndexed")
    embedding_config: EmbeddingConfigPayload | None = Field(default=None, alias="embeddingConfig")


class EvidencePackRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: int = Field(..., alias="userId", gt=0)
    queries: list[str] = Field(..., min_length=1, max_length=8)
    purpose: str = Field(default="draft", max_length=32)
    bound_source_ids: list[str] | None = Field(default=None, alias="boundSourceIds")
    subject_text: str = Field(default="", alias="subjectText", max_length=500)
    source_type: str = Field(default=SOURCE_TYPE_KNOWLEDGE, alias="sourceType", max_length=32)
    ensure_indexed: bool = Field(default=True, alias="ensureIndexed")
    allow_weak_evidence: bool = Field(default=False, alias="allowWeakEvidence")
    top_k: int = Field(default=8, alias="topK", ge=1, le=30)
    candidate_k: int = Field(default=20, alias="candidateK", ge=1, le=100)
    embedding_config: EmbeddingConfigPayload | None = Field(default=None, alias="embeddingConfig")


@router.post("/probe-embedding")
def probe_embedding_endpoint(payload: ProbeEmbeddingRequest, request: Request):
    try:
        provider = resolve_embedding_provider(
            DynamicEmbeddingConfig(
                mode=payload.embedding_config.mode,
                provider_id=payload.embedding_config.provider_id,
                provider_name=payload.embedding_config.provider_name or payload.embedding_config.provider_id,
                base_url=payload.embedding_config.base_url,
                api_key=payload.embedding_config.api_key,
                model_name=payload.embedding_config.model,
                dimension=None,  # Auto-detect when requested_dimension is None; validate when requested_dimension is set
                requested_dimension=payload.embedding_config.requested_dimension,
                allow_local_http=payload.embedding_config.allow_local_http,
                no_key_needed=payload.embedding_config.no_key_needed,
            )
        )
        usage = provider.probe(payload.sample_text)
    except EmbeddingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"嵌入模型探活失败：{exc}") from exc

    return {
        "ok": True,
        "provider": usage.provider_id,
        "embeddingProvider": provider.provider_name,
        "model": usage.model_name,
        "dimension": usage.dimension,
        "promptTokens": usage.prompt_tokens,
        "totalTokens": usage.total_tokens,
        "estimatedCny": usage.estimated_cny,
        "latencyMs": usage.latency_ms,
        "traceId": getattr(request.state, "trace_id", ""),
    }


@router.post("/index-source")
def index_source_endpoint(payload: IndexSourceRequest, request: Request):
    try:
        provider = resolve_provider_from_payload(payload.embedding_config)
        with get_connection() as conn:
            if provider is not None:
                result = index_source(
                    conn,
                    user_id=payload.user_id,
                    source_id=payload.source_id,
                    provider=provider,
                )
            else:
                result = index_source(conn, user_id=payload.user_id, source_id=payload.source_id)
    except EmbeddingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SourceNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except IndexingFailedError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return {
        "ok": True,
        "userId": result.user_id,
        "sourceId": result.source_id,
        "indexStatus": result.index_status,
        "parentCount": result.parent_count,
        "childCount": result.child_count,
        "providerId": result.provider_id,
        "embeddingProvider": result.embedding_provider,
        "embeddingModel": result.embedding_model,
        "embeddingDim": result.embedding_dim,
        "promptTokens": result.prompt_tokens,
        "totalTokens": result.total_tokens,
        "estimatedCny": result.estimated_cny,
        "embedLatencyMs": result.embed_latency_ms,
        "elapsedMs": result.elapsed_ms,
        "traceId": getattr(request.state, "trace_id", ""),
    }


@router.post("/search")
def hybrid_search_endpoint(payload: HybridSearchRequest, request: Request):
    try:
        provider = resolve_provider_from_payload(payload.embedding_config)
    except EmbeddingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    with get_connection() as conn:
        search_kwargs = dict(
            user_id=payload.user_id,
            query=payload.query,
            source_ids=payload.source_ids,
            kind=payload.kind,
            top_k=payload.top_k,
            candidate_k=payload.candidate_k,
            ensure_indexed=payload.ensure_indexed,
        )
        if provider is not None:
            search_kwargs["provider"] = provider
        result = hybrid_search(conn, **search_kwargs)

    return {
        "ok": True,
        "query": result.query,
        "tokenizedQuery": result.tokenized_query,
        "tsquery": result.tsquery,
        "embeddingUsed": result.embedding_used,
        "embeddingProvider": result.embedding_provider,
        "embeddingModel": result.embedding_model,
        "embeddingDim": result.embedding_dim,
        "embeddingFallbackReason": result.embedding_fallback_reason,
        "embeddingUsage": result.embedding_usage,
        "bm25Count": result.bm25_count,
        "vectorCount": result.vector_count,
        "syncedSourceIds": result.synced_source_ids,
        "hits": [
            {
                "parentId": h.parent_id,
                "childId": h.child_id,
                "sourceId": h.source_id,
                "sourceTitle": h.source_title,
                "sourceKind": h.source_kind,
                "sourceType": h.source_type,
                "sectionTitle": h.section_title,
                "parentContent": h.parent_content,
                "matchedChildContent": h.matched_child_content,
                "rrfScore": h.rrf_score,
                "bm25Rank": h.bm25_rank,
                "bm25Score": h.bm25_score,
                "vectorRank": h.vector_rank,
                "vectorScore": h.vector_score,
            }
            for h in result.hits
        ],
        "traceId": getattr(request.state, "trace_id", ""),
    }


@router.post("/evidence-pack")
def evidence_pack_endpoint(payload: EvidencePackRequest, request: Request):
    try:
        provider = resolve_provider_from_payload(payload.embedding_config)
    except EmbeddingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    with get_connection() as conn:
        pack_kwargs = dict(
            user_id=payload.user_id,
            queries=payload.queries,
            purpose=payload.purpose,
            bound_source_ids=payload.bound_source_ids,
            subject_text=payload.subject_text,
            source_type=payload.source_type,
            ensure_indexed=payload.ensure_indexed,
            top_k=payload.top_k,
            candidate_k=payload.candidate_k,
        )
        if provider is not None:
            pack_kwargs["provider"] = provider
        pack = build_evidence_pack_from_db(conn, **pack_kwargs)

    decision = evaluate_evidence_gate(
        pack,
        item_title=payload.subject_text,
        allow_weak_evidence=payload.allow_weak_evidence,
    )
    return {
        "ok": True,
        "pack": pack,
        "decision": {
            "allowed": decision.allowed,
            "action": decision.action,
            "httpStatus": decision.http_status,
            "code": decision.code,
            "groundedness": decision.groundedness,
            "canProceedWithWeakEvidence": decision.can_proceed_with_weak_evidence,
            "message": decision.message,
            "details": decision.details,
        },
        "traceId": getattr(request.state, "trace_id", ""),
    }
