from __future__ import annotations

import json
import re
from typing import Any, Mapping, Sequence

SOURCE_TYPE_KNOWLEDGE = "knowledge"
SOURCE_TYPE_PUBLISHED = "published"

EVIDENCE_SOURCE_TYPES: dict[str, str] = {
    "KNOWLEDGE": SOURCE_TYPE_KNOWLEDGE,
    "PUBLISHED": SOURCE_TYPE_PUBLISHED,
}

# Calibrated CRAG-style local retrieval grading thresholds
# (aligned with evaluation/thesis-benchmark-cases.json and evaluation/fixtures/content-cases.json)
EVIDENCE_THRESHOLDS: dict[str, float | int] = {
    # Long query / large corpus high-score channel
    "strongMinScore": 7.0,
    "strongMinCoverage": 0.15,
    "strongMinMatchedTerms": 10,
    # Scale-invariant high-coverage channel (prevents BM25 IDF collapse on small 1-3 doc sets)
    "highCoverageStrong": 0.20,
    "highCoverageMinMatched": 3,
    "boundHighCoverageStrong": 0.18,
    "shortQueryMaxTerms": 4,
    "shortQueryMinCoverage": 0.5,
    "shortTitleMaxTerms": 3,
    "shortTitleMinCoverage": 0.66,
    "boundStrongMinScore": 4.5,
    "boundStrongMinCoverage": 0.12,
    "boundStrongMinMatchedTerms": 4,
    "planFocusStrongMinScore": 4.5,
    "planFocusStrongMinCoverage": 0.16,
    "planFocusStrongMinMatchedTerms": 6,
    "diagnoseTopicStrongMinScore": 4.5,
    "diagnoseTopicStrongMinCoverage": 0.14,
    "diagnoseTopicStrongMinMatchedTerms": 5,
    # Minimum cosine similarity for vector-only PG hybrid candidates (blocks irrelevant HNSW tails)
    "minVectorCandidateScore": 0.60,
}

_GENERIC_MISSING_STOPWORDS: frozenset[str] = frozenset(
    {
        "怎么", "如何", "什么", "是否", "可以", "为什么", "哪里", "多少", "一个", "几个",
        "这个", "那个", "我们", "自己", "内容", "资料", "选题", "文章", "笔记", "问题",
        "建议", "对比", "实测", "要点", "方法", "步骤", "指南", "合集", "整理", "解析",
        "值得", "需要", "适合", "帮助", "读者", "围绕", "结合", "说明", "给出", "分享",
    }
)

_TERM_SPLIT_RE = re.compile(r"[\s，。！？、:：;；,.!?()（）]+")
_ZH_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_ZH_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")

_FOCUS_FILLER_RE = re.compile(
    r"我想出?|想要|帮我|只出|围绕|结合|关于|有关|相关|方面|领域|话题|主题|方向|范围|内容|资料|"
    r"题目|例题|练习|文章|笔记|教程|指南|方法|技巧|总结|整理|汇总|推荐|建议|生成|挑选|适合|"
    r"针对|一下|一些|几道|几篇|几个|什么|怎么|如何|为什么"
)
_FOCUS_PARTICLE_RE = re.compile(r"[的了和与或在从对把被给让用做讲写出看偏类型中里上下]+")


def _json_utf8_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _count_occurrences(haystack: str, needle: str) -> int:
    if not needle:
        return 0
    return haystack.count(needle)


def normalize_queries(queries: str | Sequence[str] | None) -> list[str]:
    if queries is None:
        return []
    raw_list = [queries] if isinstance(queries, str) else list(queries)
    deduped: list[str] = []
    for q in raw_list:
        clean = str(q or "").strip()
        if clean and clean not in deduped:
            deduped.append(clean)
    return deduped


def terms_of(query_input: str | Sequence[str] | None) -> list[str]:
    """Extract normalized tokens + Chinese 2-char bigrams (length >= 2), preserving order."""
    if query_input is None:
        combined = ""
    elif isinstance(query_input, str):
        combined = query_input
    else:
        combined = " ".join(str(x) for x in query_input if x)

    terms: list[str] = []
    seen: set[str] = set()

    for part in _TERM_SPLIT_RE.split(combined.lower()):
        if not part:
            continue
        if (len(part) > 1 or _ZH_CHAR_RE.search(part)) and part not in seen:
            seen.add(part)
            terms.append(part)

    for word in _ZH_RUN_RE.findall(combined):
        w_low = word.lower()
        for i in range(len(w_low) - 1):
            bg = w_low[i : i + 2]
            if bg not in seen:
                seen.add(bg)
                terms.append(bg)

    return [t for t in terms if len(t) >= 2]


def extract_focus_signals(focus: str | None) -> list[str]:
    """Filter conversational fillers to extract high-signal topical keywords."""
    raw = str(focus or "").strip().lower()
    if not raw:
        return []
    cleaned = _FOCUS_FILLER_RE.sub(" ", raw)
    cleaned = _FOCUS_PARTICLE_RE.sub(" ", cleaned)
    tokens = terms_of(cleaned)
    return tokens if tokens else terms_of(raw)


def pick_missing_terms(
    focus_signals: Sequence[str],
    combined_lower: str,
    limit: int = 6,
) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for signal in focus_signals:
        clean = str(signal or "").strip()
        low = clean.lower()
        if not clean or len(clean) < 2 or low in seen or clean in _GENERIC_MISSING_STOPWORDS:
            continue
        if low in combined_lower:
            continue
        seen.add(low)
        out.append(clean)
        if len(out) >= limit:
            break
    return out


def classify_source_channel(source: Mapping[str, Any]) -> str:
    """Strictly classify a source into 'knowledge' or 'published' for isolation."""
    for key in ("evidenceSourceType", "evidence_source_type", "sourceType", "source_type", "kind"):
        val = str(source.get(key) or "").strip().lower()
        if val == SOURCE_TYPE_PUBLISHED:
            return SOURCE_TYPE_PUBLISHED
    return SOURCE_TYPE_KNOWLEDGE


def filter_sources_by_type(
    sources: Sequence[Mapping[str, Any]],
    source_type: str = SOURCE_TYPE_KNOWLEDGE,
) -> tuple[list[dict[str, Any]], int]:
    """Enforce knowledge/published isolation and return (kept_sources, isolated_out_count)."""
    target = str(source_type or SOURCE_TYPE_KNOWLEDGE).strip().lower()
    kept: list[dict[str, Any]] = []
    isolated_out = 0
    for src in sources:
        if not isinstance(src, Mapping):
            continue
        channel = classify_source_channel(src)
        if channel == target:
            kept.append(dict(src))
        else:
            isolated_out += 1
    return kept, isolated_out


def _prefer_user_sources(sources: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    user_sources = [s for s in sources if str(s.get("kind") or "").lower() in ("user", "knowledge")]
    return user_sources if user_sources else list(sources)


def _grade_evidence(
    *,
    has_evidence: bool,
    all_terms: Sequence[str],
    matched_terms: Sequence[str],
    term_coverage: float,
    title_terms: Sequence[str],
    matched_title_terms: Sequence[str],
    title_term_coverage: float,
    signal_coverage: float,
    top_score: float,
    purpose: str,
    has_bound_sources: bool,
    thresholds: Mapping[str, float | int],
) -> str:
    if not has_evidence:
        return "none"

    is_short_query_hit = (
        len(all_terms) > 0
        and len(all_terms) <= int(thresholds["shortQueryMaxTerms"])
        and term_coverage >= float(thresholds["shortQueryMinCoverage"])
        and (top_score > 0 or len(matched_terms) >= 1)
    )
    is_short_title_hit = (
        len(title_terms) > 0
        and len(title_terms) <= int(thresholds["shortTitleMaxTerms"])
        and title_term_coverage >= float(thresholds["shortTitleMinCoverage"])
        and (top_score > 0 or len(matched_title_terms) >= 1)
    )
    high_cov_threshold = (
        float(thresholds["boundHighCoverageStrong"])
        if (has_bound_sources or purpose == "diagnose")
        else float(thresholds["highCoverageStrong"])
    )
    is_high_coverage_hit = (
        term_coverage >= high_cov_threshold
        and len(matched_terms) >= int(thresholds["highCoverageMinMatched"])
        and (top_score > 0 or has_bound_sources)
    )

    if is_short_query_hit or is_short_title_hit or is_high_coverage_hit:
        return "strong"
    if purpose == "plan":
        effective_plan_cov = max(term_coverage, signal_coverage)
        return (
            "strong"
            if (
                (effective_plan_cov >= float(thresholds["planFocusStrongMinCoverage"]) and len(matched_terms) >= 2)
                or (
                    top_score >= float(thresholds["planFocusStrongMinScore"])
                    and len(matched_terms) >= int(thresholds["planFocusStrongMinMatchedTerms"])
                )
            )
            else "weak"
        )
    if purpose == "diagnose":
        return (
            "strong"
            if (
                top_score >= float(thresholds["diagnoseTopicStrongMinScore"])
                and (
                    term_coverage >= float(thresholds["diagnoseTopicStrongMinCoverage"])
                    or len(matched_terms) >= int(thresholds["diagnoseTopicStrongMinMatchedTerms"])
                )
            )
            else "weak"
        )
    if has_bound_sources:
        return (
            "strong"
            if (
                top_score >= float(thresholds["boundStrongMinScore"])
                and (
                    term_coverage >= float(thresholds["boundStrongMinCoverage"])
                    or len(matched_terms) >= int(thresholds["boundStrongMinMatchedTerms"])
                )
            )
            else "weak"
        )
    return (
        "strong"
        if (
            top_score >= float(thresholds["strongMinScore"])
            and (
                term_coverage >= float(thresholds["strongMinCoverage"])
                or len(matched_terms) >= int(thresholds["strongMinMatchedTerms"])
            )
        )
        else "weak"
    )


def _build_grade_reason(
    *,
    grade: str,
    purpose: str,
    matched_count: int,
    total_terms: int,
    term_coverage: float,
    top_score: float,
    missing_terms: Sequence[str],
    has_bound_sources: bool,
) -> str:
    pct = round(term_coverage * 100)
    score_str = f"{top_score:.1f}"
    if grade == "none":
        if purpose == "plan":
            return "当前知识库中未检索到与该选题方向相关的参考资料。"
        if purpose == "diagnose":
            return "当前知识库中暂无与该新选题直接对应的参考资料。"
        return "当前知识库中未找到与本选题相关的参考片段。"
    if grade == "strong":
        prefix = "已绑定资料与选题匹配良好" if has_bound_sources else "知识库依据充分"
        return f"{prefix}（命中 {matched_count}/{max(1, total_terms)} 个词，覆盖率 {pct}%，最高相关度 {score_str}）。"
    missing_hint = (
        f"；可能缺少与「{'、'.join(missing_terms[:4])}」直接相关的具体依据"
        if missing_terms
        else ""
    )
    prefix = "已绑定资料与当前选题关键词重合偏弱" if has_bound_sources else "知识库只找到弱相关片段"
    return f"{prefix}（命中 {matched_count}/{max(1, total_terms)} 个词，覆盖率 {pct}%，最高相关度 {score_str}）{missing_hint}。"
