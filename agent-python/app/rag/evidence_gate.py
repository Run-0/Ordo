from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from psycopg import Connection

from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.evidence_chunking import build_parent_blocks, chunk_source, score_bm25_items
from app.rag.evidence_packing import (
    _merge_qualified_hybrid_hits,
    build_structured_excerpt,
    pack_draft_context,
    retrieve_chunks,
    select_materials,
)
from app.rag.evidence_text import (
    EVIDENCE_SOURCE_TYPES,
    EVIDENCE_THRESHOLDS,
    SOURCE_TYPE_KNOWLEDGE,
    SOURCE_TYPE_PUBLISHED,
    _FOCUS_FILLER_RE,
    _FOCUS_PARTICLE_RE,
    _GENERIC_MISSING_STOPWORDS,
    _TERM_SPLIT_RE,
    _ZH_CHAR_RE,
    _ZH_RUN_RE,
    _build_grade_reason,
    _count_occurrences,
    _grade_evidence,
    _json_utf8_bytes,
    _prefer_user_sources,
    classify_source_channel,
    extract_focus_signals,
    filter_sources_by_type,
    normalize_queries,
    pick_missing_terms,
    terms_of,
)
from app.rag.hybrid_search import ParentSearchHit, hybrid_search
from app.rag.indexer import ensure_sources_indexed

__all__ = [
    "EVIDENCE_SOURCE_TYPES",
    "EVIDENCE_THRESHOLDS",
    "GateDecision",
    "SOURCE_TYPE_KNOWLEDGE",
    "SOURCE_TYPE_PUBLISHED",
    "build_evidence_pack",
    "build_evidence_pack_from_db",
    "build_parent_blocks",
    "build_structured_excerpt",
    "chunk_source",
    "classify_source_channel",
    "evaluate_evidence_gate",
    "extract_focus_signals",
    "filter_sources_by_type",
    "normalize_queries",
    "pack_draft_context",
    "pick_missing_terms",
    "retrieve_chunks",
    "score_bm25_items",
    "select_materials",
    "summarize_evidence_for_persistence",
    "terms_of",
]


def build_evidence_pack(
    sources: Sequence[Mapping[str, Any]],
    queries: str | Sequence[str],
    *,
    purpose: str = "draft",
    bound_sources: Sequence[Mapping[str, Any]] | None = None,
    subject_text: str = "",
    source_type: str = SOURCE_TYPE_KNOWLEDGE,
    thresholds: Mapping[str, float | int] | None = None,
    hybrid_hits: Sequence[ParentSearchHit] | None = None,
    synced_source_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """
    Unified Evidence Gate builder (zero LLM calls).
    Returns E1..En numbered evidence items, strict knowledge/published source isolation,
    calibrated BM25 score + term/signal coverage, missing keyword extraction, and strong/weak/none grading.
    """
    t: dict[str, float | int] = dict(EVIDENCE_THRESHOLDS)
    if thresholds:
        t.update(thresholds)

    safe_sources, isolated_sources_out = filter_sources_by_type(sources or [], source_type)
    safe_bound, isolated_bound_out = filter_sources_by_type(bound_sources or [], source_type)
    isolated_out_count = isolated_sources_out + isolated_bound_out

    normalized_queries = normalize_queries(queries)
    eval_parts = [p for p in [subject_text, *normalized_queries] if p]
    eval_text = " ".join(eval_parts).strip()
    all_terms = terms_of(eval_text)
    focus_signals = extract_focus_signals(eval_text)
    has_bound_sources = len(safe_bound) > 0
    synced_list = list(synced_source_ids or [])

    if not safe_sources or (not normalized_queries and not safe_bound):
        missing_terms = pick_missing_terms(focus_signals, "", 6)
        return {
            "purpose": purpose,
            "sourceType": source_type,
            "grade": "none",
            "topScore": 0,
            "termCoverage": 0,
            "signalCoverage": 0,
            "matchedTerms": [],
            "missingTerms": missing_terms,
            "totalTerms": len(all_terms),
            "hasBoundSources": has_bound_sources,
            "isolatedOutCount": isolated_out_count,
            "syncedSourceIds": synced_list,
            "reason": _build_grade_reason(
                grade="none",
                purpose=purpose,
                matched_count=0,
                total_terms=len(all_terms),
                term_coverage=0.0,
                top_score=0.0,
                missing_terms=missing_terms,
                has_bound_sources=has_bound_sources,
            ),
            "items": [],
            "selected": [],
            "selectedChunks": [],
        }

    selected, selected_chunks = pack_draft_context(safe_sources, safe_bound, normalized_queries)

    hybrid_by_source: dict[str, ParentSearchHit] = {}
    if hybrid_hits:
        selected, selected_chunks, hybrid_by_source = _merge_qualified_hybrid_hits(
            safe_sources=safe_sources,
            selected=selected,
            selected_chunks=selected_chunks,
            hybrid_hits=hybrid_hits,
            min_vector_score=float(t["minVectorCandidateScore"]),
        )

    selected_ids = {s["id"] for s in selected}
    # Compute BM25 across the full eligible corpus so IDF scale stays stable, then filter to selected sources
    lexical_chunks = (
        [
            c
            for c in retrieve_chunks(
                safe_sources,
                normalized_queries,
                top_k=max(8, len(selected_chunks) * 2),
                parent_size=550,
                expand_parent=True,
            )
            if c["sourceId"] in selected_ids
        ]
        if normalized_queries
        else []
    )

    lexical_score_by_chunk_id: dict[str, float] = {}
    lexical_score_by_source_id: dict[str, float] = {}
    for chunk in lexical_chunks:
        score = float(chunk.get("score") or 0.0)
        cid = str(chunk["chunkId"])
        sid = str(chunk["sourceId"])
        lexical_score_by_chunk_id[cid] = max(lexical_score_by_chunk_id.get(cid, 0.0), score)
        lexical_score_by_source_id[sid] = max(lexical_score_by_source_id.get(sid, 0.0), score)

    source_map = {str(s.get("id") or ""): s for s in safe_sources}
    items: list[dict[str, Any]] = []
    for idx, chunk in enumerate(selected_chunks):
        sid = str(chunk["sourceId"])
        cid = str(chunk["chunkId"])
        source = source_map.get(sid, {})
        score = lexical_score_by_chunk_id.get(cid, 0.0)
        entry_lower = f"{chunk.get('sourceTitle') or ''} {chunk.get('text') or ''}".lower()
        entry_matched = [term for term in all_terms if term in entry_lower]
        entry_cov = (len(entry_matched) / len(all_terms)) if all_terms else 0.0
        snippet = re.sub(r"\s+", " ", str(chunk.get("text") or "")).strip()[:260]

        item_dict: dict[str, Any] = {
            "id": f"E{idx + 1}",
            "chunkId": cid,
            "sourceId": sid,
            "sourceTitle": str(chunk.get("sourceTitle") or ""),
            "sourceType": source_type,
            "sourceKind": str(source.get("kind") or "user"),
            "score": round(score, 2),
            "termCoverage": round(entry_cov, 3),
            "matchedTerms": entry_matched[:8],
            "snippet": snippet,
            "text": str(chunk.get("text") or ""),
        }
        hyb = hybrid_by_source.get(sid)
        if hyb is not None:
            item_dict["hybrid"] = {
                "rrfScore": hyb.rrf_score,
                "bm25Rank": hyb.bm25_rank,
                "bm25Score": hyb.bm25_score,
                "vectorRank": hyb.vector_rank,
                "vectorScore": round(hyb.vector_score, 4) if hyb.vector_score is not None else None,
            }
        items.append(item_dict)

    combined_parts = [
        *[f"{s.get('title') or ''} {s.get('excerpt') or ''}" for s in selected],
        *[f"{it.get('sourceTitle') or ''} {it.get('text') or ''}" for it in items],
    ]
    combined_lower = "\n".join(combined_parts).lower()

    matched_terms = [term for term in all_terms if term in combined_lower]
    term_coverage = (len(matched_terms) / len(all_terms)) if all_terms else 0.0

    title_seed = str(subject_text or (normalized_queries[0] if normalized_queries else "")).strip()
    title_terms = terms_of(title_seed)
    matched_title_terms = [term for term in title_terms if term in combined_lower]
    title_term_coverage = (len(matched_title_terms) / len(title_terms)) if title_terms else 0.0

    matched_signals = [sig for sig in focus_signals if sig.lower() in combined_lower]
    signal_coverage = (len(matched_signals) / len(focus_signals)) if focus_signals else 0.0
    missing_terms = pick_missing_terms(focus_signals, combined_lower, 6)

    top_chunk_score = max((it["score"] for it in items), default=0.0)
    top_lexical_source_score = max(lexical_score_by_source_id.values(), default=0.0)
    top_score = round(max(top_chunk_score, top_lexical_source_score), 2)

    grade = _grade_evidence(
        has_evidence=bool(selected and items),
        all_terms=all_terms,
        matched_terms=matched_terms,
        term_coverage=term_coverage,
        title_terms=title_terms,
        matched_title_terms=matched_title_terms,
        title_term_coverage=title_term_coverage,
        signal_coverage=signal_coverage,
        top_score=top_score,
        purpose=purpose,
        has_bound_sources=has_bound_sources,
        thresholds=t,
    )

    return {
        "purpose": purpose,
        "sourceType": source_type,
        "grade": grade,
        "topScore": top_score,
        "termCoverage": round(term_coverage, 3),
        "signalCoverage": round(signal_coverage, 3),
        "matchedTerms": matched_terms[:16],
        "missingTerms": missing_terms,
        "totalTerms": len(all_terms),
        "hasBoundSources": has_bound_sources,
        "isolatedOutCount": isolated_out_count,
        "syncedSourceIds": synced_list,
        "reason": _build_grade_reason(
            grade=grade,
            purpose=purpose,
            matched_count=len(matched_terms),
            total_terms=len(all_terms),
            term_coverage=term_coverage,
            top_score=top_score,
            missing_terms=missing_terms,
            has_bound_sources=has_bound_sources,
        ),
        "items": items,
        "selected": selected,
        "selectedChunks": selected_chunks,
    }


def summarize_evidence_for_persistence(
    pack: Mapping[str, Any] | None,
    *,
    groundedness: str | None = None,
) -> dict[str, Any] | None:
    """Compact evidence summary for persisting into item.ai.evidence or returning to frontend."""
    if not pack or not isinstance(pack, Mapping):
        return None
    grade = str(pack.get("grade") or "none")
    resolved_groundedness = groundedness or (
        "grounded" if grade == "strong" else ("weak" if grade == "weak" else "ungrounded")
    )
    raw_items = pack.get("items")
    compact_items = (
        [
            {
                "id": it["id"],
                "chunkId": it["chunkId"],
                "sourceId": it["sourceId"],
                "sourceTitle": it["sourceTitle"],
                "sourceType": it.get("sourceType") or SOURCE_TYPE_KNOWLEDGE,
                "score": it["score"],
                "termCoverage": it["termCoverage"],
                "snippet": it["snippet"],
            }
            for it in list(raw_items)[:6]
        ]
        if isinstance(raw_items, list)
        else []
    )
    raw_missing = pack.get("missingTerms")
    return {
        "grade": grade,
        "groundedness": resolved_groundedness,
        "sourceType": pack.get("sourceType") or SOURCE_TYPE_KNOWLEDGE,
        "topScore": float(pack.get("topScore") or 0),
        "termCoverage": float(pack.get("termCoverage") or 0),
        "reason": str(pack.get("reason") or ""),
        "missingTerms": list(raw_missing)[:6] if isinstance(raw_missing, list) else [],
        "items": compact_items,
    }


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    action: str  # "proceed" | "stop_none" | "stop_weak"
    http_status: int  # 200 | 422
    code: str | None  # None | "needs_materials" | "weak_evidence"
    groundedness: str  # "grounded" | "weak" | "ungrounded"
    can_proceed_with_weak_evidence: bool
    message: str
    details: dict[str, Any]


def evaluate_evidence_gate(
    pack: Mapping[str, Any],
    *,
    item_title: str = "",
    allow_weak_evidence: bool = False,
) -> GateDecision:
    """Apply hard Evidence Gate blocking policy (422 needs_materials / weak_evidence)."""
    selected = pack.get("selected") or []
    grade = str(pack.get("grade") or "none")
    missing_terms = list(pack.get("missingTerms") or [])

    if not selected or grade == "none":
        missing_hint = (
            f"建议补充包含「{'、'.join(missing_terms[:4])}」的资料后再试。"
            if missing_terms
            else "请先在「知识库」补充资料或在创作空间更换绑定资料后再试。"
        )
        title_part = f"「{item_title}」" if item_title else ""
        msg = f"现有资料中没有与本选题{title_part}相关的片段，已停止起草，没有生成通用内容。{missing_hint}"
        return GateDecision(
            allowed=False,
            action="stop_none",
            http_status=422,
            code="needs_materials",
            groundedness="ungrounded",
            can_proceed_with_weak_evidence=False,
            message=msg,
            details={
                "grade": "none",
                "missingTerms": missing_terms,
                "evidence": summarize_evidence_for_persistence(pack, groundedness="ungrounded"),
                "canProceedWithWeakEvidence": False,
            },
        )

    if grade == "weak" and not allow_weak_evidence:
        reason = str(pack.get("reason") or "知识库只找到弱相关片段。")
        msg = (
            f"{reason} 为避免脱离事实硬编，已暂停起草；"
            "你可以补充或更换绑定资料，或确认「仍然生成（标弱依据）」。"
        )
        return GateDecision(
            allowed=False,
            action="stop_weak",
            http_status=422,
            code="weak_evidence",
            groundedness="weak",
            can_proceed_with_weak_evidence=True,
            message=msg,
            details={
                "grade": "weak",
                "missingTerms": missing_terms,
                "evidence": summarize_evidence_for_persistence(pack, groundedness="weak"),
                "canProceedWithWeakEvidence": True,
            },
        )

    groundedness = "weak" if grade == "weak" else "grounded"
    return GateDecision(
        allowed=True,
        action="proceed",
        http_status=200,
        code=None,
        groundedness=groundedness,
        can_proceed_with_weak_evidence=(grade == "weak"),
        message=str(pack.get("reason") or ""),
        details={
            "grade": grade,
            "missingTerms": missing_terms,
            "evidence": summarize_evidence_for_persistence(pack, groundedness=groundedness),
            "canProceedWithWeakEvidence": (grade == "weak"),
        },
    )


def _fetch_tenant_sources(conn: Connection, user_id: int) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, title, content, url, source_type, kind, index_status
            FROM sources
            WHERE user_id = %s
            ORDER BY created_at ASC, id ASC
            """,
            (user_id,),
        )
        rows = cur.fetchall()
    return [
        {
            "id": str(r[0]),
            "title": str(r[1] or ""),
            "content": str(r[2] or ""),
            "url": str(r[3] or ""),
            "sourceType": str(r[4]) if r[4] is not None else None,
            "kind": str(r[5] or "user"),
            "indexStatus": str(r[6] or "pending"),
        }
        for r in rows
    ]


def build_evidence_pack_from_db(
    conn: Connection,
    user_id: int,
    queries: str | Sequence[str],
    *,
    purpose: str = "draft",
    bound_source_ids: Sequence[str] | None = None,
    subject_text: str = "",
    source_type: str = SOURCE_TYPE_KNOWLEDGE,
    thresholds: Mapping[str, float | int] | None = None,
    ensure_indexed: bool = True,
    top_k: int = 8,
    candidate_k: int = 20,
    provider: EmbeddingProvider | None = None,
) -> dict[str, Any]:
    """
    Runtime PostgreSQL Evidence Gate:
    1. Synchronously catches up any sources with index_status != 'indexed' (0.1s after save -> 100% hit).
    2. Runs PG hybrid search (GIN BM25 + pgvector HNSW + RRF + parent expansion).
    3. Applies strict knowledge/published isolation and CRAG Evidence Gate grading.
    """
    active_provider = provider or get_embedding_provider()
    normalized_queries = normalize_queries(queries)
    synced_ids: list[str] = []

    if ensure_indexed and source_type == SOURCE_TYPE_KNOWLEDGE:
        synced_ids = ensure_sources_indexed(
            conn,
            user_id=user_id,
            provider=active_provider,
        )

    all_sources = _fetch_tenant_sources(conn, user_id)
    source_by_id = {s["id"]: s for s in all_sources}
    bound_ids_clean = [str(sid).strip() for sid in (bound_source_ids or []) if str(sid).strip()]
    bound_sources = [source_by_id[sid] for sid in bound_ids_clean if sid in source_by_id]

    hybrid_hits: list[ParentSearchHit] = []
    hybrid_meta: dict[str, Any] = {
        "embeddingUsed": False,
        "embeddingProvider": active_provider.provider_name,
        "embeddingModel": active_provider.model_name if active_provider.enabled else "disabled",
        "bm25Count": 0,
        "vectorCount": 0,
        "hitCount": 0,
        "syncedSourceIds": synced_ids,
    }

    merged_query = " ".join(normalized_queries).strip()
    if merged_query and source_type == SOURCE_TYPE_KNOWLEDGE and all_sources:
        eligible_for_search, _ = filter_sources_by_type(all_sources, SOURCE_TYPE_KNOWLEDGE)
        preferred = _prefer_user_sources(eligible_for_search)
        search_source_ids = [s["id"] for s in preferred]
        if search_source_ids:
            hs = hybrid_search(
                conn,
                user_id=user_id,
                query=merged_query,
                source_ids=search_source_ids,
                top_k=top_k,
                candidate_k=candidate_k,
                ensure_indexed=False,
                provider=active_provider,
            )
            hybrid_hits = hs.hits
            hybrid_meta = {
                "embeddingUsed": hs.embedding_used,
                "embeddingProvider": hs.embedding_provider,
                "embeddingModel": hs.embedding_model,
                "embeddingDim": hs.embedding_dim,
                "embeddingFallbackReason": hs.embedding_fallback_reason,
                "embeddingUsage": hs.embedding_usage,
                "bm25Count": hs.bm25_count,
                "vectorCount": hs.vector_count,
                "hitCount": len(hs.hits),
                "syncedSourceIds": synced_ids,
            }

    pack = build_evidence_pack(
        all_sources,
        normalized_queries,
        purpose=purpose,
        bound_sources=bound_sources,
        subject_text=subject_text,
        source_type=source_type,
        thresholds=thresholds,
        hybrid_hits=hybrid_hits,
        synced_source_ids=synced_ids,
    )
    pack["hybridSearch"] = hybrid_meta
    return pack
