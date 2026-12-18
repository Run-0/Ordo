from __future__ import annotations

from typing import Any

from app.llm.client import WorkflowError
from app.video.facts.base import FactProvider
from app.video.facts.no_kb_provider import NoKbFactProvider
from app.video.facts.rag_kb_provider import RagKbFactProvider, RagRetrieverFn


def _default_rag_adapter(topic: str, context: dict[str, Any]) -> dict[str, Any]:
    """
    Composition-root adapter bridging `app.rag` into `RagKbFactProvider`.
    Supports either pre-supplied `kbSources` (stateless/mock/unit tests) or live PG hybrid search.
    """
    inline_sources = context.get("kbSources")
    if isinstance(inline_sources, list):
        knowledge_only = [
            s for s in inline_sources
            if isinstance(s, dict) and str(s.get("kind") or "knowledge") == "knowledge" and str(s.get("content") or "").strip()
        ]
        if not knowledge_only:
            return {"hits": [], "evidenceGrade": "none", "warnings": ["当前工作区知识库资料为 0，请先上传资料或改选独立创作。"]}
        # Deterministic lexical ranking on inline sources (zero DB/LLM cost)
        q_tokens = {ch for ch in topic if ch.strip()}
        scored: list[tuple[int, dict[str, Any]]] = []
        for src in knowledge_only:
            text = f"{src.get('title', '')} {src.get('content', '')}"
            overlap = sum(1 for ch in q_tokens if ch in text)
            scored.append((overlap, src))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        hits = [
            {
                "sourceId": str(src.get("id") or f"src_{i}"),
                "sourceTitle": str(src.get("title") or "知识库资料"),
                "content": str(src.get("content") or ""),
            }
            for i, (_, src) in enumerate(scored[:5], start=1)
        ]
        return {"hits": hits, "evidenceGrade": "strong" if scored[0][0] >= 2 else "weak", "warnings": []}

    # Live PostgreSQL hybrid_search + evidence_gate path (lazy import only at composition root)
    user_id = context.get("userId")
    if user_id is None:
        return {"hits": [], "evidenceGrade": "none", "warnings": ["缺少 userId，无法检索知识库。"]}

    from app.db import get_connection
    from app.rag.hybrid_search import hybrid_search

    with get_connection() as conn:
        result = hybrid_search(
            conn,
            user_id=int(user_id),
            query=topic,
            kind="knowledge",
            top_k=5,
            ensure_indexed=True,
        )
        if result.synced_source_ids:
            conn.commit()
    hits = [
        {
            "sourceId": h.source_id,
            "sourceTitle": h.source_title,
            "content": h.parent_content or h.matched_child_content,
            "rrfScore": h.rrf_score,
        }
        for h in result.hits
    ]
    return {
        "hits": hits,
        "evidenceGrade": "strong" if len(hits) >= 2 else ("weak" if hits else "none"),
        "warnings": [],
    }


def create_fact_provider(
    knowledge_mode: str | None,
    *,
    rag_retriever: RagRetrieverFn | None = None,
) -> FactProvider:
    mode = str(knowledge_mode or "").strip().upper()
    if mode not in ("NONE", "KB"):
        raise WorkflowError(
            "必须显式选择知识库模式（NONE 独立创作 或 KB 关联我的知识库）。",
            status_code=400,
            code="KNOWLEDGE_MODE_REQUIRED",
        )
    if mode == "NONE":
        return NoKbFactProvider()
    return RagKbFactProvider(rag_retriever or _default_rag_adapter)
