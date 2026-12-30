from __future__ import annotations

import re
from typing import Any, Callable

from app.video.facts.base import FactBundle, FactItem

RagRetrieverFn = Callable[[str, dict[str, Any]], dict[str, Any]]


class RagKbFactProvider:
    """
    Knowledge-base FactProvider (knowledgeMode = KB).
    Strictly receives retrieval capability via dependency injection (`retriever_fn`)
    so `app/video/facts/` never hardcodes imports from `app/rag/`.
    """

    def __init__(self, retriever_fn: RagRetrieverFn):
        self._retriever_fn = retriever_fn

    def build_facts(self, topic: str, context: dict[str, Any] | None = None) -> FactBundle:
        ctx = context or {}
        clean_topic = str(topic or "").strip()
        if not clean_topic:
            raise ValueError("关联知识库模式必须提供选题或检索主题。")

        rag_result = self._retriever_fn(clean_topic, ctx)
        hits = rag_result.get("hits") or []
        grade = str(rag_result.get("evidenceGrade") or ("strong" if hits else "none"))
        warnings: list[str] = list(rag_result.get("warnings") or [])

        facts: list[FactItem] = []
        for idx, hit in enumerate(hits[:6], start=1):
            source_id = str(hit.get("sourceId") or hit.get("source_id") or "")
            source_title = str(hit.get("sourceTitle") or hit.get("source_title") or "知识库资料")
            content = str(hit.get("content") or hit.get("parentContent") or "").strip()
            sentences = [
                re.sub(r"\s+", " ", s).strip()
                for s in re.split(r"[\n。！？；;]+", content)
                if len(s.strip()) >= 6
            ]
            claim = (sentences[0] if sentences else content)[:64] or f"{source_title} 核心观点"
            detail = "；".join(sentences[:3])[:240] if sentences else content[:240]
            facts.append(
                FactItem(
                    id=f"fact_kb_{idx}",
                    claim=claim,
                    detail=detail,
                    evidence_ids=(source_id,) if source_id else (),
                    citation=source_title,
                    verification_tag="知识库证据已关联",
                )
            )

        if not facts:
            warnings.append("知识库未命中强相关资料，建议补充资料后再生成，或切换为「独立创作」模式。")

        return FactBundle(
            knowledge_mode="KB",
            topic=clean_topic,
            facts=tuple(facts),
            warnings=tuple(warnings),
            evidence_grade=grade,
            meta={
                "hitCount": len(hits),
                "missingTerms": list(rag_result.get("missingTerms") or [])[:6],
                "reason": str(rag_result.get("reason") or ""),
            },
        )
