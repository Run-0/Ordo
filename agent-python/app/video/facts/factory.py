from __future__ import annotations

from typing import Any

from app.llm.client import WorkflowError
from app.video.facts.base import FactProvider
from app.video.facts.no_kb_provider import NoKbFactProvider
from app.video.facts.rag_kb_provider import RagKbFactProvider, RagRetrieverFn


_KNOWLEDGE_SOURCE_KINDS = ("user", "knowledge")
_ZERO_LEXICAL_VECTOR_FLOOR = 0.72


def _is_user_knowledge_source(src: Any) -> bool:
    if not isinstance(src, dict) or not str(src.get("content") or "").strip():
        return False
    kind_val = str(src.get("kind") or "knowledge").strip().lower()
    if kind_val not in _KNOWLEDGE_SOURCE_KINDS:
        return False
    src_type = str(src.get("sourceType") or src.get("source_type") or "").strip().lower()
    return src_type != "published"


def _grade_and_pack_hits(
    topic: str,
    candidate_sources: list[dict[str, Any]],
    *,
    hybrid_hits: list[Any] | None = None,
) -> dict[str, Any]:
    from app.rag.evidence_gate import build_evidence_pack

    pack = build_evidence_pack(
        candidate_sources,
        [topic],
        purpose="draft",
        subject_text=topic,
        source_type="knowledge",
        hybrid_hits=hybrid_hits,
    )
    grade = str(pack.get("grade") or "none").strip().lower()
    matched_terms = list(pack.get("matchedTerms") or [])
    top_score = float(pack.get("topScore") or 0.0)
    missing_terms = list(pack.get("missingTerms") or [])
    reason = str(pack.get("reason") or "").strip()

    # Block low-similarity HNSW tails that have zero lexical overlap with the topic
    if grade != "none" and top_score <= 0.0 and not matched_terms:
        max_vec = max(
            (
                float(getattr(h, "vector_score", 0.0) or 0.0)
                for h in (hybrid_hits or [])
            ),
            default=0.0,
        )
        if max_vec < _ZERO_LEXICAL_VECTOR_FLOOR:
            grade = "none"

    if grade == "none":
        missing_hint = f"（缺少「{'、'.join(missing_terms[:4])}」相关内容）" if missing_terms else ""
        warn_msg = (
            f"知识库未命中与「{topic[:36]}」相关的参考资料{missing_hint}，"
            "请先去知识库补充资料，或改选「独立创作」模式。"
        )
        return {
            "hits": [],
            "evidenceGrade": "none",
            "warnings": [warn_msg],
            "missingTerms": missing_terms[:6],
            "reason": reason or warn_msg,
        }

    items = list(pack.get("items") or [])
    hits: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for it in items[:5]:
        sid = str(it.get("sourceId") or "")
        if sid and sid in seen_ids:
            continue
        if sid:
            seen_ids.add(sid)
        hyb = it.get("hybrid") if isinstance(it.get("hybrid"), dict) else {}
        hits.append(
            {
                "sourceId": sid,
                "sourceTitle": str(it.get("sourceTitle") or "知识库资料"),
                "content": str(it.get("text") or it.get("snippet") or ""),
                "rrfScore": hyb.get("rrfScore"),
                "score": it.get("score"),
            }
        )

    warnings: list[str] = []
    if grade == "weak":
        warnings.append(
            reason or "知识库仅弱命中相关片段，部分细节将结合通用知识补充，建议核对后再导出。"
        )
    return {
        "hits": hits,
        "evidenceGrade": grade,
        "warnings": warnings,
        "missingTerms": missing_terms[:6],
        "reason": reason,
    }


def _default_rag_adapter(topic: str, context: dict[str, Any]) -> dict[str, Any]:
    """
    Composition-root adapter bridging `app.rag` into `RagKbFactProvider`.
    Supports either pre-supplied `kbSources` (stateless/mock/unit tests) or live PG hybrid search.
    """
    inline_sources = context.get("kbSources")
    if isinstance(inline_sources, list):
        knowledge_only = [s for s in inline_sources if _is_user_knowledge_source(s)]
        if not knowledge_only:
            return {"hits": [], "evidenceGrade": "none", "warnings": ["当前工作区知识库资料为 0，请先上传资料或改选独立创作。"]}
        return _grade_and_pack_hits(topic, knowledge_only)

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
            kind=_KNOWLEDGE_SOURCE_KINDS,
            top_k=5,
            ensure_indexed=True,
        )
        if result.synced_source_ids:
            conn.commit()
    safe_hits = [
        h for h in result.hits
        if str(h.source_type or "").strip().lower() != "published"
    ]
    if not safe_hits:
        return {
            "hits": [],
            "evidenceGrade": "none",
            "warnings": [f"知识库未命中与「{topic[:36]}」相关的参考资料，请先补充资料或改选「独立创作」模式。"],
            "missingTerms": [],
        }

    candidate_sources: list[dict[str, Any]] = []
    seen_sids: set[str] = set()
    for h in safe_hits:
        if h.source_id in seen_sids:
            continue
        seen_sids.add(h.source_id)
        candidate_sources.append(
            {
                "id": h.source_id,
                "title": h.source_title,
                "content": h.parent_content or h.matched_child_content,
                "kind": h.source_kind or "user",
                "sourceType": h.source_type or "text",
            }
        )
    return _grade_and_pack_hits(topic, candidate_sources, hybrid_hits=safe_hits)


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
