from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.db import get_connection
from app.rag.evidence_gate import (
    SOURCE_TYPE_KNOWLEDGE,
    build_evidence_pack_from_db,
    evaluate_evidence_gate,
)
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


@router.post("/evidence-pack")
def evidence_pack_endpoint(payload: EvidencePackRequest, request: Request):
    with get_connection() as conn:
        pack = build_evidence_pack_from_db(
            conn,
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
