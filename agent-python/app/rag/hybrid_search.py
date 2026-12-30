from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Sequence

from psycopg import Connection

from app.config import settings
from app.db import format_pgvector
from app.rag.chunker import build_or_tsquery, tokenize_chinese
from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.indexer import ensure_sources_indexed

logger = logging.getLogger("ordo.rag.hybrid_search")

# Dimensions with dedicated partial HNSW expression indexes in V2__flexible_embedding_vectors.sql
HNSW_INDEXED_DIMS = (512, 1024, 1536)


@dataclass(frozen=True)
class ChildCandidate:
    child_id: str
    parent_id: str
    source_id: str
    source_title: str
    source_kind: str
    source_type: str | None
    section_title: str
    content: str
    score: float


@dataclass(frozen=True)
class FusedChildHit:
    child_id: str
    parent_id: str
    source_id: str
    source_title: str
    source_kind: str
    source_type: str | None
    section_title: str
    content: str
    rrf_score: float
    bm25_rank: int | None
    bm25_score: float | None
    vector_rank: int | None
    vector_score: float | None


@dataclass(frozen=True)
class ParentSearchHit:
    parent_id: str
    child_id: str
    source_id: str
    source_title: str
    source_kind: str
    source_type: str | None
    section_title: str
    parent_content: str
    matched_child_content: str
    rrf_score: float
    bm25_rank: int | None
    bm25_score: float | None
    vector_rank: int | None
    vector_score: float | None


@dataclass(frozen=True)
class HybridSearchResult:
    query: str
    tokenized_query: str
    tsquery: str
    embedding_used: bool
    embedding_provider: str
    embedding_model: str
    bm25_count: int
    vector_count: int
    synced_source_ids: list[str]
    hits: list[ParentSearchHit]
    embedding_dim: int = 0
    embedding_fallback_reason: str = ""
    embedding_usage: dict[str, Any] | None = None


def reciprocal_rank_fusion(
    bm25_hits: Sequence[ChildCandidate],
    vector_hits: Sequence[ChildCandidate],
    *,
    k: int = 60,
) -> list[FusedChildHit]:
    """Combine BM25 (GIN) and dense vector (HNSW) ranked child lists via RRF."""
    by_id: dict[str, dict[str, object]] = {}

    for rank, item in enumerate(bm25_hits, start=1):
        slot = by_id.setdefault(
            item.child_id,
            {
                "item": item,
                "rrf_score": 0.0,
                "bm25_rank": None,
                "bm25_score": None,
                "vector_rank": None,
                "vector_score": None,
            },
        )
        slot["rrf_score"] = float(slot["rrf_score"]) + (1.0 / (k + rank))
        slot["bm25_rank"] = rank
        slot["bm25_score"] = float(item.score)

    for rank, item in enumerate(vector_hits, start=1):
        slot = by_id.setdefault(
            item.child_id,
            {
                "item": item,
                "rrf_score": 0.0,
                "bm25_rank": None,
                "bm25_score": None,
                "vector_rank": None,
                "vector_score": None,
            },
        )
        slot["rrf_score"] = float(slot["rrf_score"]) + (1.0 / (k + rank))
        slot["vector_rank"] = rank
        slot["vector_score"] = float(item.score)

    fused: list[FusedChildHit] = []
    for entry in by_id.values():
        item: ChildCandidate = entry["item"]  # type: ignore[assignment]
        fused.append(
            FusedChildHit(
                child_id=item.child_id,
                parent_id=item.parent_id,
                source_id=item.source_id,
                source_title=item.source_title,
                source_kind=item.source_kind,
                source_type=item.source_type,
                section_title=item.section_title,
                content=item.content,
                rrf_score=round(float(entry["rrf_score"]), 8),
                bm25_rank=entry["bm25_rank"],  # type: ignore[arg-type]
                bm25_score=entry["bm25_score"],  # type: ignore[arg-type]
                vector_rank=entry["vector_rank"],  # type: ignore[arg-type]
                vector_score=entry["vector_score"],  # type: ignore[arg-type]
            )
        )

    fused.sort(
        key=lambda h: (
            -h.rrf_score,
            min(h.bm25_rank or 10**9, h.vector_rank or 10**9),
            h.child_id,
        )
    )
    return fused


def _build_filter_clauses(
    user_id: int,
    source_ids: Sequence[str] | None,
    kind: str | Sequence[str] | None,
) -> tuple[list[str], list[object]]:
    clauses = ["c.user_id = %s", "c.chunk_type = 'child'"]
    params: list[object] = [user_id]
    if source_ids:
        clauses.append("c.source_id = ANY(%s)")
        params.append(list(source_ids))
    if isinstance(kind, str):
        if kind.strip():
            clauses.append("s.kind = %s")
            params.append(kind.strip())
    elif kind is not None:
        kinds = [str(k).strip() for k in kind if str(k).strip()]
        if kinds:
            clauses.append("s.kind = ANY(%s)")
            params.append(kinds)
    return clauses, params


def _search_bm25_children(
    conn: Connection,
    user_id: int,
    tsquery_expr: str,
    *,
    source_ids: Sequence[str] | None,
    kind: str | Sequence[str] | None,
    limit: int,
) -> list[ChildCandidate]:
    if not tsquery_expr:
        return []
    clauses, filter_params = _build_filter_clauses(user_id, source_ids, kind)
    clauses.append("c.tsv @@ to_tsquery('simple', %s)")
    sql = f"""
        SELECT
            c.id,
            COALESCE(c.parent_id, c.id) AS parent_id,
            c.source_id,
            s.title,
            s.kind,
            s.source_type,
            c.section_title,
            c.content,
            ts_rank_cd(c.tsv, to_tsquery('simple', %s)) AS bm25_score
        FROM source_chunks c
        JOIN sources s ON s.user_id = c.user_id AND s.id = c.source_id
        WHERE {' AND '.join(clauses)}
        ORDER BY bm25_score DESC, c.id ASC
        LIMIT %s
    """
    params = [tsquery_expr, *filter_params, tsquery_expr, limit]
    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    return [
        ChildCandidate(
            child_id=str(r[0]),
            parent_id=str(r[1]),
            source_id=str(r[2]),
            source_title=str(r[3] or ""),
            source_kind=str(r[4] or ""),
            source_type=str(r[5]) if r[5] is not None else None,
            section_title=str(r[6] or ""),
            content=str(r[7] or ""),
            score=float(r[8] or 0.0),
        )
        for r in rows
    ]


def _search_vector_children(
    conn: Connection,
    user_id: int,
    query_vector: Sequence[float],
    *,
    source_ids: Sequence[str] | None,
    kind: str | Sequence[str] | None,
    limit: int,
    embedding_model: str | None = None,
    embedding_dim: int | None = None,
) -> list[ChildCandidate]:
    vec_dim = int(embedding_dim) if (embedding_dim and embedding_dim > 0) else len(query_vector)
    if vec_dim <= 0:
        return []
    vec_literal = format_pgvector(query_vector)
    clauses, filter_params = _build_filter_clauses(user_id, source_ids, kind)
    clauses.append("c.embedding IS NOT NULL")
    clauses.append("c.embedding_dim = %s")
    filter_params.append(vec_dim)
    if embedding_model:
        clauses.append("c.embedding_model = %s")
        filter_params.append(embedding_model)

    # Match the partial HNSW expression index definition for common dimensions.
    if vec_dim in HNSW_INDEXED_DIMS:
        dist_expr = f"(c.embedding::vector({vec_dim})) <=> %s::vector({vec_dim})"
    else:
        dist_expr = "c.embedding <=> %s::vector"

    sql = f"""
        SELECT
            c.id,
            COALESCE(c.parent_id, c.id) AS parent_id,
            c.source_id,
            s.title,
            s.kind,
            s.source_type,
            c.section_title,
            c.content,
            1.0 - ({dist_expr}) AS vec_score
        FROM source_chunks c
        JOIN sources s ON s.user_id = c.user_id AND s.id = c.source_id
        WHERE {' AND '.join(clauses)}
        ORDER BY {dist_expr} ASC, c.id ASC
        LIMIT %s
    """
    params = [vec_literal, *filter_params, vec_literal, limit]
    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    return [
        ChildCandidate(
            child_id=str(r[0]),
            parent_id=str(r[1]),
            source_id=str(r[2]),
            source_title=str(r[3] or ""),
            source_kind=str(r[4] or ""),
            source_type=str(r[5]) if r[5] is not None else None,
            section_title=str(r[6] or ""),
            content=str(r[7] or ""),
            score=float(r[8] or 0.0),
        )
        for r in rows
    ]


def expand_fused_to_parents(
    fused_children: Sequence[FusedChildHit],
    parent_map: dict[str, tuple[str, str]],
    *,
    top_k: int = 8,
) -> list[ParentSearchHit]:
    """Deduplicate child hits by parent_id in RRF rank order and attach full parent text."""
    results: list[ParentSearchHit] = []
    seen_parents: set[str] = set()
    for hit in fused_children:
        if hit.parent_id in seen_parents:
            continue
        seen_parents.add(hit.parent_id)
        parent_section, parent_content = parent_map.get(
            hit.parent_id, (hit.section_title, hit.content)
        )
        results.append(
            ParentSearchHit(
                parent_id=hit.parent_id,
                child_id=hit.child_id,
                source_id=hit.source_id,
                source_title=hit.source_title,
                source_kind=hit.source_kind,
                source_type=hit.source_type,
                section_title=parent_section or hit.section_title,
                parent_content=parent_content,
                matched_child_content=hit.content,
                rrf_score=hit.rrf_score,
                bm25_rank=hit.bm25_rank,
                bm25_score=hit.bm25_score,
                vector_rank=hit.vector_rank,
                vector_score=hit.vector_score,
            )
        )
        if len(results) >= top_k:
            break
    return results


def hybrid_search(
    conn: Connection,
    user_id: int,
    query: str,
    *,
    source_ids: list[str] | None = None,
    kind: str | Sequence[str] | None = None,
    top_k: int = 8,
    candidate_k: int = 20,
    ensure_indexed: bool = False,
    provider: EmbeddingProvider | None = None,
) -> HybridSearchResult:
    active_provider = provider or get_embedding_provider()
    clean_query = (query or "").strip()

    synced_ids: list[str] = []
    if ensure_indexed:
        synced_ids = ensure_sources_indexed(
            conn,
            user_id=user_id,
            source_ids=source_ids,
            kind=kind,
            provider=active_provider,
        )

    tokenized = tokenize_chinese(clean_query)
    tsquery_expr = build_or_tsquery(clean_query)

    bm25_hits = _search_bm25_children(
        conn,
        user_id=user_id,
        tsquery_expr=tsquery_expr,
        source_ids=source_ids,
        kind=kind,
        limit=candidate_k,
    )

    vector_hits: list[ChildCandidate] = []
    embedding_used = False
    embedding_dim = active_provider.dimension if active_provider.enabled else 0
    fallback_reason = ""
    embedding_usage: dict[str, Any] | None = None
    if active_provider.enabled and clean_query:
        try:
            active_provider.last_usage = None
            q_vec = active_provider.embed_query(clean_query)
            if active_provider.provider_name == "openai_compatible" and active_provider.last_usage is not None:
                embedding_usage = active_provider.last_usage.to_dict()
            if q_vec is not None:
                embedding_used = True
                embedding_dim = len(q_vec)
                vector_hits = _search_vector_children(
                    conn,
                    user_id=user_id,
                    query_vector=q_vec,
                    source_ids=source_ids,
                    kind=kind,
                    limit=candidate_k,
                    embedding_model=active_provider.model_name,
                    embedding_dim=embedding_dim,
                )
        except Exception as exc:
            fallback_reason = str(exc)[:300]
            logger.warning("Vector search degraded to BM25-only: %s", exc)

    fused = reciprocal_rank_fusion(bm25_hits, vector_hits, k=settings.rag_rrf_k)

    # Collect top unique parent IDs to batch fetch full parent chunks
    parent_ids_to_fetch: list[str] = []
    seen_pids: set[str] = set()
    for hit in fused:
        if hit.parent_id not in seen_pids:
            seen_pids.add(hit.parent_id)
            parent_ids_to_fetch.append(hit.parent_id)
            if len(parent_ids_to_fetch) >= top_k:
                break

    parent_map: dict[str, tuple[str, str]] = {}
    if parent_ids_to_fetch:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, section_title, content
                FROM source_chunks
                WHERE user_id = %s AND id = ANY(%s)
                """,
                (user_id, parent_ids_to_fetch),
            )
            for row in cur.fetchall():
                parent_map[str(row[0])] = (str(row[1] or ""), str(row[2] or ""))

    parent_hits = expand_fused_to_parents(fused, parent_map, top_k=top_k)

    return HybridSearchResult(
        query=clean_query,
        tokenized_query=tokenized,
        tsquery=tsquery_expr,
        embedding_used=embedding_used,
        embedding_provider=active_provider.provider_name,
        embedding_model=active_provider.model_name if active_provider.enabled else "disabled",
        bm25_count=len(bm25_hits),
        vector_count=len(vector_hits),
        synced_source_ids=synced_ids,
        hits=parent_hits,
        embedding_dim=embedding_dim,
        embedding_fallback_reason=fallback_reason,
        embedding_usage=embedding_usage,
    )
