from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.db import get_connection
from app.rag.hybrid_search import hybrid_search
from app.rag.indexer import IndexingFailedError, SourceNotFoundError, index_source

router = APIRouter(prefix="/internal/rag", tags=["rag"])


class IndexSourceRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: int = Field(..., alias="userId", gt=0)
    source_id: str = Field(..., alias="sourceId", min_length=1, max_length=64)


class HybridSearchRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: int = Field(..., alias="userId", gt=0)
    query: str = Field(..., min_length=1, max_length=2000)
    source_ids: list[str] | None = Field(default=None, alias="sourceIds")
    kind: str | None = Field(default=None, max_length=32)
    top_k: int = Field(default=8, alias="topK", ge=1, le=30)
    candidate_k: int = Field(default=20, alias="candidateK", ge=1, le=100)
    ensure_indexed: bool = Field(default=False, alias="ensureIndexed")


@router.post("/index-source")
def index_source_endpoint(payload: IndexSourceRequest, request: Request):
    try:
        with get_connection() as conn:
            result = index_source(conn, user_id=payload.user_id, source_id=payload.source_id)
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
        "embeddingProvider": result.embedding_provider,
        "embeddingModel": result.embedding_model,
        "embeddingDim": result.embedding_dim,
        "elapsedMs": result.elapsed_ms,
        "traceId": getattr(request.state, "trace_id", ""),
    }


@router.post("/search")
def hybrid_search_endpoint(payload: HybridSearchRequest, request: Request):
    with get_connection() as conn:
        result = hybrid_search(
            conn,
            user_id=payload.user_id,
            query=payload.query,
            source_ids=payload.source_ids,
            kind=payload.kind,
            top_k=payload.top_k,
            candidate_k=payload.candidate_k,
            ensure_indexed=payload.ensure_indexed,
        )

    return {
        "ok": True,
        "query": result.query,
        "tokenizedQuery": result.tokenized_query,
        "tsquery": result.tsquery,
        "embeddingUsed": result.embedding_used,
        "embeddingProvider": result.embedding_provider,
        "embeddingModel": result.embedding_model,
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
