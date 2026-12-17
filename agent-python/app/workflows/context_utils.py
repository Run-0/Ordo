from __future__ import annotations

from datetime import datetime
import json
import re
from typing import Any, Mapping, Sequence

from app.rag.chunker import _split_fragments
from app.rag.evidence_gate import build_parent_blocks

_COMPARE_BOILERPLATE_RE = re.compile(
    r"\[章节：[^\]]+\]|\[近期已写参考\]|【(?:原题|简单思路|最终答案|LaTeX\s*源码|思路|答案|方法示例|适用边界)】"
)
_COMPARE_NOISE_ZH_RE = re.compile(
    r"每日|一题|考研|专升本|高数|数学|微积分|积分|求|解|计算|必看|秒杀|技巧|解法|思路|步骤|例题|怎么|如何|试|整理|笔记|教程|方法"
)
_FORMULA_RE = re.compile(
    r"(?:[a-z0-9]+(?:\([a-z0-9+\-*/^_=√]+\))?|[()√∫]+)(?:[+\-*/^_=√]+[a-z0-9()√]+)+"
)
_COMPACT_PUNCT_RE = re.compile(r"[\s，。！？、:：;；,.!?|｜()（）【】\[\]「」『』\-—_]+")
_ZH_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_TRIVIAL_FORMULA_RE = re.compile(r"^(?:1/2|\+c|dx|dy|du)$", re.IGNORECASE)
_INTEGRAL_PREFIX_RE = re.compile(r"^[∫]+")
_DIFF_SUFFIX_RE = re.compile(r"(?:dx|dy|dz|du|dt)$")
_SECTION_TAG_RE = re.compile(r"\[章节：[^\]]+\]\s*")


def json_utf8_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def parse_llm_json(raw: str) -> Any:
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def pack_active_playbook(state: Mapping[str, Any], scope_name: str, max_bytes: int = 900) -> list[dict[str, str]]:
    raw_list = state.get("playbook")
    if not isinstance(raw_list, list):
        return []
    packed: list[dict[str, str]] = []
    for entry in raw_list:
        if not isinstance(entry, Mapping) or entry.get("enabled") is not True:
            continue
        scope = entry.get("scope")
        if isinstance(scope, list) and scope_name not in scope:
            continue
        candidate: dict[str, str] = {"rule": str(entry.get("rule") or "")[:120]}
        evidence = entry.get("evidence")
        if evidence:
            candidate["evidence"] = str(evidence)[:120]
        if json_utf8_bytes([*packed, candidate]) > max_bytes:
            break
        packed.append(candidate)
        if len(packed) >= 10:
            break
    return packed


def _normalize_compare_text(text: Any) -> str:
    cleaned = _COMPARE_BOILERPLATE_RE.sub(" ", str(text or ""))
    return re.sub(r"\s+", " ", cleaned.lower()).strip()


def _strip_unbalanced_parens(expr: str) -> str:
    out = re.sub(r"^[\s)]+", "", expr)
    out = re.sub(r"[\s(]+$", "", out)
    while out.startswith("(") and out.endswith(")"):
        depth = 0
        balanced_outer = True
        for ch in out[:-1]:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            if depth == 0:
                balanced_outer = False
                break
        if not balanced_outer:
            break
        out = out[1:-1]
    return out


def _extract_formula_tokens(clean_text: str) -> set[str]:
    formulas: set[str] = set()
    compact = re.sub(r"\s+", "", clean_text)
    for raw in _FORMULA_RE.findall(compact):
        cleaned = _strip_unbalanced_parens(_DIFF_SUFFIX_RE.sub("", _INTEGRAL_PREFIX_RE.sub("", raw)))
        if len(cleaned) >= 4 and not _TRIVIAL_FORMULA_RE.match(cleaned):
            formulas.add(cleaned)
    return formulas


def build_compare_profile(text: Any) -> dict[str, Any]:
    clean = _normalize_compare_text(text)
    formulas = _extract_formula_tokens(clean)
    compact = _COMPACT_PUNCT_RE.sub("", clean)
    ngrams: set[str] = set()
    for i in range(0, max(0, len(compact) - 2)):
        ngrams.add(compact[i : i + 3])
    substantive_zh = _COMPARE_NOISE_ZH_RE.sub(" ", clean)
    tokens: set[str] = set()
    for w in _ZH_RUN_RE.findall(substantive_zh):
        for i in range(0, len(w) - 1):
            tokens.add(w[i : i + 2])
    tokens.update(formulas)
    return {
        "clean": clean,
        "compact": compact,
        "ngrams": ngrams,
        "tokens": tokens,
        "formulas": formulas,
    }


def _set_intersection_count(a: set[str], b: set[str]) -> int:
    if not a or not b:
        return 0
    smaller, larger = (a, b) if len(a) <= len(b) else (b, a)
    return sum(1 for x in smaller if x in larger)


def compute_profile_similarity(
    a: Mapping[str, Any] | None,
    b: Mapping[str, Any] | None,
    *,
    asymmetric: bool = False,
) -> float:
    if not a or not b:
        return 0.0
    ca = a.get("compact") or ""
    cb = b.get("compact") or ""
    if not ca or not cb:
        return 0.0
    if len(ca) >= 16 and len(cb) >= 16:
        shorter, longer = (ca, cb) if len(ca) <= len(cb) else (cb, ca)
        if shorter in longer:
            return min(0.96, 0.75 + 0.21 * (len(shorter) / len(longer)))

    a_ng = a.get("ngrams") or set()
    b_ng = b.get("ngrams") or set()
    a_tok = a.get("tokens") or set()
    b_tok = b.get("tokens") or set()
    a_fm = a.get("formulas") or set()
    b_fm = b.get("formulas") or set()

    ng_hits = _set_intersection_count(a_ng, b_ng)
    tok_hits = _set_intersection_count(a_tok, b_tok)
    ng_score = (
        (ng_hits / min(len(a_ng), len(b_ng))) if asymmetric else ((2.0 * ng_hits) / (len(a_ng) + len(b_ng)))
    ) if (a_ng and b_ng) else 0.0
    tok_score = (
        (tok_hits / min(len(a_tok), len(b_tok))) if asymmetric else ((2.0 * tok_hits) / (len(a_tok) + len(b_tok)))
    ) if (a_tok and b_tok) else 0.0
    formula_shared = 0.35 if _set_intersection_count(a_fm, b_fm) > 0 else 0.0
    return min(0.95, 0.55 * ng_score + 0.45 * tok_score + formula_shared)


def _plain_block_snippet(text: Any, max_chars: int = 100) -> str:
    cleaned = _SECTION_TAG_RE.sub("", str(text or ""))
    return re.sub(r"\s+", " ", cleaned).strip()[:max_chars]


def analyze_planning_context(
    pool: Sequence[Mapping[str, Any]],
    items: Sequence[Mapping[str, Any]] | None = None,
    prioritized_pool: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    prio = list(prioritized_pool if prioritized_pool is not None else pool)
    block_cache: dict[str, list[dict[str, Any]]] = {}

    def get_blocks(source: Mapping[str, Any]) -> list[dict[str, Any]]:
        sid = str(source.get("id") or "")
        if sid in block_cache:
            return block_cache[sid]
        raw_blocks = build_parent_blocks(source, parent_size=360)
        if not raw_blocks:
            raw_blocks = [{"parentId": f"{sid}#p0", "heading": "", "text": str(source.get("content") or source.get("title") or "")}]
        stitle = str(source.get("title") or "")
        built = [
            {
                **b,
                "sourceId": sid,
                "sourceTitle": stitle,
                "profile": build_compare_profile(f"{stitle} {b.get('text', '')}"),
            }
            for b in raw_blocks
        ]
        block_cache[sid] = built
        return built

    # 1. Cross-source overlap detection
    pair_best: dict[str, dict[str, Any]] = {}
    prioritized_set = {str(s.get("id") or "") for s in prio}
    for s_a in prio:
        id_a = str(s_a.get("id") or "")
        blocks_a = get_blocks(s_a)
        for s_b in pool:
            id_b = str(s_b.get("id") or "")
            if id_a == id_b:
                continue
            if id_b in prioritized_set and id_a > id_b:
                continue
            blocks_b = get_blocks(s_b)
            pair_key = f"{id_a}::{id_b}" if id_a < id_b else f"{id_b}::{id_a}"
            best = pair_best.get(pair_key)
            for b_a in blocks_a:
                if len(b_a["profile"]["compact"]) < 12:
                    continue
                for b_b in blocks_b:
                    if len(b_b["profile"]["compact"]) < 12:
                        continue
                    score = compute_profile_similarity(b_a["profile"], b_b["profile"], asymmetric=False)
                    if score >= 0.45 and (best is None or score > best["rawScore"]):
                        first = (s_a, b_a) if id_a <= id_b else (s_b, b_b)
                        second = (s_b, b_b) if id_a <= id_b else (s_a, b_a)
                        best = {
                            "rawScore": score,
                            "sourceAId": str(first[0].get("id") or ""),
                            "sourceATitle": str(first[0].get("title") or ""),
                            "sourceBId": str(second[0].get("id") or ""),
                            "sourceBTitle": str(second[0].get("title") or ""),
                            "similarity": round(score * 100),
                            "excerpt": _plain_block_snippet(first[1].get("text"), 90),
                            "partnerExcerpt": _plain_block_snippet(second[1].get("text"), 90),
                        }
            if best is not None:
                pair_best[pair_key] = best

    source_overlaps = [
        {k: v for k, v in entry.items() if k != "rawScore"}
        for entry in sorted(pair_best.values(), key=lambda x: -x["rawScore"])[:8]
    ]

    # 2. Active & published items coverage comparison
    active_items = [
        it for it in (items or [])
        if isinstance(it, Mapping) and (not it.get("archived") or it.get("status") == "published")
    ]
    covered_item_entries: list[dict[str, Any]] = []
    for item in active_items:
        ai_obj = item.get("ai") if isinstance(item.get("ai"), Mapping) else {}
        citations = [
            str(c.get("quote") or "")
            for c in (ai_obj.get("citations") if isinstance(ai_obj.get("citations"), list) else [])
            if isinstance(c, Mapping) and c.get("quote")
        ]
        retrieved = [
            str(c.get("text") or "")
            for c in (ai_obj.get("retrievedChunks") if isinstance(ai_obj.get("retrievedChunks"), list) else [])
            if isinstance(c, Mapping) and c.get("text")
        ]
        title = str(item.get("title") or "")
        pub_title = str(item.get("publishedTitle") or "").strip()
        angle = str(item.get("angle") or "")
        body = str(item.get("body") or "")
        summary_text = "\n".join(p for p in [title, pub_title, angle, body[:1200], *citations] if p)

        raw_blocks: list[dict[str, Any]] = [
            build_compare_profile("\n".join(p for p in [title, pub_title, angle] if p)),
        ]
        if pub_title and pub_title != title:
            raw_blocks.append(build_compare_profile(pub_title))
        frag_text = "\n".join(p for p in [body, *citations, *retrieved] if p)
        for f in _split_fragments(frag_text)[:24]:
            raw_blocks.append(build_compare_profile(f))
        search_blocks = [p for p in raw_blocks if len(p["compact"]) >= 8]

        covered_item_entries.append(
            {
                "id": str(item.get("id") or ""),
                "title": title,
                "publishedTitle": pub_title,
                "status": str(item.get("status") or ""),
                "sourceIds": set(item.get("sourceIds") or []),
                "coreExcerpt": _plain_block_snippet(angle or body or title, 90),
                "fullProfile": build_compare_profile(summary_text),
                "subProfiles": search_blocks if search_blocks else [build_compare_profile(title)],
            }
        )

    covered_parent_ids: set[str] = set()
    avoided_by_item: dict[str, dict[str, Any]] = {}
    for source in prio:
        sid = str(source.get("id") or "")
        stitle = str(source.get("title") or "")
        for blk in get_blocks(source):
            if len(blk["profile"]["compact"]) < 12:
                continue
            best_hit: dict[str, Any] | None = None
            for entry in covered_item_entries:
                direct_score = compute_profile_similarity(blk["profile"], entry["fullProfile"], asymmetric=True)
                sub_score = 0.0
                for sp in entry["subProfiles"]:
                    s = compute_profile_similarity(blk["profile"], sp, asymmetric=False)
                    if s > sub_score:
                        sub_score = s
                score = max(direct_score, sub_score)
                if score >= 0.42 and (best_hit is None or score > best_hit["rawScore"]):
                    best_hit = {
                        "rawScore": score,
                        "itemId": entry["id"],
                        "title": entry["title"],
                        "status": entry["status"],
                        "sourceId": sid,
                        "sourceTitle": stitle,
                        "similarity": round(score * 100),
                        "excerpt": _plain_block_snippet(blk.get("text"), 80),
                    }
            if best_hit is not None:
                covered_parent_ids.add(str(blk["parentId"]))
                prev = avoided_by_item.get(best_hit["itemId"])
                if prev is None or best_hit["rawScore"] > prev["rawScore"]:
                    avoided_by_item[best_hit["itemId"]] = best_hit

    covered_avoided = [
        {k: v for k, v in entry.items() if k != "rawScore"}
        for entry in sorted(avoided_by_item.values(), key=lambda x: -x["rawScore"])[:8]
    ]

    return {
        "sourceOverlaps": source_overlaps,
        "coveredAvoided": covered_avoided,
        "coveredParentIds": covered_parent_ids,
        "coveredItemEntries": covered_item_entries,
    }


def _to_int(val: Any) -> int:
    try:
        if val is None or isinstance(val, bool):
            return 0
        return max(0, int(round(float(val))))
    except (TypeError, ValueError):
        return 0


def _to_opt_float(val: Any) -> float | None:
    try:
        if val is None or isinstance(val, bool):
            return None
        return float(val)
    except (TypeError, ValueError):
        return None


def _parse_iso_ms(val: Any) -> float:
    if not val:
        return 0.0
    s = str(val).strip()
    if not s:
        return 0.0
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        return datetime.fromisoformat(s).timestamp() * 1000.0
    except ValueError:
        return 0.0


def compute_report_summary(items: Sequence[Mapping[str, Any]] | None) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    total_views = 0
    total_interactions = 0
    total_impressions = 0
    total_new_followers = 0
    ctr_values: list[float] = []
    watch_values: list[float] = []

    for item in items or []:
        if not isinstance(item, Mapping):
            continue
        if item.get("status") != "published":
            continue
        metrics = item.get("metrics")
        if not isinstance(metrics, Mapping):
            continue
        views = _to_int(metrics.get("views"))
        likes = _to_int(metrics.get("likes"))
        comments = _to_int(metrics.get("comments"))
        saves = _to_int(metrics.get("saves"))
        shares = _to_int(metrics.get("shares"))
        impressions = _to_int(metrics.get("impressions")) if metrics.get("impressions") is not None else None
        new_followers = _to_int(metrics.get("newFollowers")) if metrics.get("newFollowers") is not None else None
        cover_ctr = _to_opt_float(metrics.get("coverCtr"))
        if cover_ctr is None and impressions and impressions > 0:
            cover_ctr = round(views / impressions, 4)
        avg_watch = _to_opt_float(metrics.get("avgWatchSeconds"))

        interactions = likes + comments + saves
        rate = (interactions / views) if views > 0 else None

        total_views += views
        total_interactions += interactions
        if impressions is not None:
            total_impressions += impressions
        if new_followers is not None:
            total_new_followers += new_followers
        if cover_ctr is not None:
            ctr_values.append(cover_ctr)
        if avg_watch is not None:
            watch_values.append(avg_watch)

        rows.append(
            {
                "id": str(item.get("id") or ""),
                "title": str(item.get("title") or ""),
                "publishedTitle": str(item.get("publishedTitle") or "") or None,
                "publishedAt": item.get("publishedAt"),
                "recordedAt": metrics.get("recordedAt"),
                "noteFormat": item.get("noteFormat") or metrics.get("noteFormat"),
                "externalRecord": bool(item.get("externalRecord")),
                "impressions": impressions,
                "views": views,
                "likes": likes,
                "comments": comments,
                "saves": saves,
                "shares": shares,
                "newFollowers": new_followers,
                "coverCtr": cover_ctr,
                "avgWatchSeconds": avg_watch,
                "interactions": interactions,
                "rate": rate,
            }
        )

    best = None
    if rows:
        best = max(rows, key=lambda r: ((r["rate"] if r["rate"] is not None else -1.0), r["views"]))

    overall_rate = (total_interactions / total_views) if total_views > 0 else None
    avg_ctr = round(sum(ctr_values) / len(ctr_values), 4) if ctr_values else None
    avg_watch = round(sum(watch_values) / len(watch_values), 2) if watch_values else None

    return {
        "measuredCount": len(rows),
        "interactionRate": overall_rate,
        "best": best,
        "funnelTotals": {
            "impressions": total_impressions,
            "views": total_views,
            "interactions": total_interactions,
            "newFollowers": total_new_followers,
            "avgCoverCtr": avg_ctr,
            "avgWatchSeconds": avg_watch,
        },
        "rows": rows,
    }


def sort_timestamp(row: Mapping[str, Any]) -> float:
    return _parse_iso_ms(row.get("publishedAt") or row.get("recordedAt"))
