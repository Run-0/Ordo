from __future__ import annotations

import json
import logging
from typing import Any, Mapping, TypedDict

from langgraph.graph import END, START, StateGraph

from app.db import get_connection
from app.llm.client import AsyncLlmClient, WorkflowError
from app.rag.evidence_gate import (
    EVIDENCE_SOURCE_TYPES,
    build_evidence_pack,
    build_structured_excerpt,
    extract_focus_signals,
    score_bm25_items,
    summarize_evidence_for_persistence,
)
from app.rag.indexer import ensure_sources_indexed
from app.workflows.context_utils import (
    analyze_planning_context,
    build_compare_profile,
    compute_profile_similarity,
    compute_report_summary,
    json_utf8_bytes,
    pack_active_playbook,
    parse_llm_json,
)

logger = logging.getLogger("ordo.workflows.plan")


class PlanState(TypedDict, total=False):
    user_id: int | None
    sync_db: bool
    state_snapshot: dict[str, Any]
    remaining_minutes: int
    count: int
    focus: str
    allow_weak_evidence: bool
    unused_only: bool
    llm_client: Any
    # Computed fields across graph nodes
    pool: list[dict[str, Any]]
    used_counts: dict[str, int]
    existing_themes: list[str]
    focus_signals: list[str]
    scored_by_focus: list[dict[str, Any]]
    prioritized_pool: list[dict[str, Any]]
    planning_ctx: dict[str, Any]
    materials_summary: list[dict[str, Any]]
    system_prompt: str
    user_payload: str
    llm_raw_result: dict[str, Any]
    llm_meta: dict[str, Any]
    embedding_provider: Any
    output: dict[str, Any]


def _prepare_and_sync_node(state: PlanState) -> PlanState:
    count = state.get("count", 3)
    if not isinstance(count, int) or isinstance(count, bool) or count < 1 or count > 5:
        raise WorkflowError("一次只能生成 1 到 5 条选题建议。", status_code=400)

    raw_focus = state.get("focus", "")
    if raw_focus is not None and not isinstance(raw_focus, str):
        raise WorkflowError("选题方向陈述必须是文字。", status_code=400)
    clean_focus = (raw_focus or "").strip()
    if len(clean_focus) > 200 or "\x00" in clean_focus:
        raise WorkflowError("选题方向陈述最多 200 个字符且不能包含空字符。", status_code=400)

    # Optional read-time index sync catch-up for newly added sources
    user_id = state.get("user_id")
    if state.get("sync_db") and isinstance(user_id, int) and user_id > 0:
        try:
            with get_connection() as conn:
                ensure_sources_indexed(
                    conn,
                    user_id=user_id,
                    provider=state.get("embedding_provider"),
                )
        except Exception as exc:
            logger.warning("plan_graph ensure_sources_indexed skipped: %s", exc)

    snapshot = state["state_snapshot"]
    all_sources = [dict(s) for s in (snapshot.get("sources") or []) if isinstance(s, Mapping)]
    user_sources = [s for s in all_sources if s.get("kind") == "user"]
    raw_pool = user_sources if user_sources else all_sources

    if not raw_pool:
        raise WorkflowError(
            "本地没有可用参考资料，已停止选题规划，避免脱离证据凭空选题。请先在「知识库」添加资料。",
            status_code=422,
            code="needs_materials",
            gap={
                "gapType": "empty_library",
                "focus": clean_focus,
                "searchedCount": 0,
                "matchedCount": 0,
                "reason": "知识库里还没有任何参考资料，无法凭空规划内容选题。",
                "missing": [f"与「{clean_focus}」相关的参考资料" if clean_focus else "至少 1 份参考资料或素材笔记"],
                "closestSources": [],
                "existingThemes": [],
            },
        )

    used_counts: dict[str, int] = {}
    for item in snapshot.get("items") or []:
        if not isinstance(item, Mapping):
            continue
        for sid in item.get("sourceIds") or []:
            sid_s = str(sid)
            used_counts[sid_s] = used_counts.get(sid_s, 0) + 1

    unused_only = bool(state.get("unused_only", False))
    pool = [s for s in raw_pool if used_counts.get(str(s.get("id") or ""), 0) == 0] if unused_only else raw_pool
    if unused_only and not pool:
        raise WorkflowError(
            "当前知识库中的资料均已使用过，已停止出题（未消耗模型额度）。请补充新资料，或关闭「仅用未写过资料」复用旧资料。",
            status_code=422,
            code="needs_materials",
            gap={
                "gapType": "all_sources_used",
                "focus": clean_focus,
                "searchedCount": len(raw_pool),
                "matchedCount": 0,
                "reason": "已开启「仅用未写过资料」，当前库存里的资料均已关联过历史内容。",
                "missing": ["补充新的知识库资料"],
                "closestSources": [],
                "existingThemes": [str(s.get("title") or "") for s in raw_pool[:6]],
            },
        )

    existing_themes = [
        str(s.get("title") or "")
        for s in sorted(pool, key=lambda x: used_counts.get(str(x.get("id") or ""), 0))[:6]
    ]

    return {
        "focus": clean_focus,
        "pool": pool,
        "used_counts": used_counts,
        "existing_themes": existing_themes,
    }


def _check_focus_evidence_gate_node(state: PlanState) -> PlanState:
    clean_focus = state["focus"]
    pool = state["pool"]
    used_counts = state["used_counts"]
    existing_themes = state["existing_themes"]
    allow_weak = bool(state.get("allow_weak_evidence", False))

    has_focus = bool(clean_focus)
    focus_signals = extract_focus_signals(clean_focus) if has_focus else []
    scored_by_focus: list[dict[str, Any]] = []

    if has_focus and focus_signals:
        scored_raw = score_bm25_items(
            pool,
            focus_signals,
            get_text=lambda s: str(s.get("content") or ""),
            get_title=lambda s: str(s.get("title") or ""),
        )
        scored_by_focus = sorted(
            scored_raw,
            key=lambda x: (-float(x.get("score", 0.0)), used_counts.get(str(x.get("id") or ""), 0)),
        )
        focus_pack = build_evidence_pack(
            pool,
            [clean_focus],
            purpose="plan",
            source_type=EVIDENCE_SOURCE_TYPES["KNOWLEDGE"],
        )
        if not scored_by_focus or focus_pack["grade"] == "none":
            missing_terms = focus_pack.get("missingTerms") or []
            raise WorkflowError(
                f"已在知识库检索全部 {len(pool)} 份资料，未找到与「{clean_focus}」直接匹配的依据，已提前停止（未消耗模型额度）。",
                status_code=422,
                code="needs_materials",
                gap={
                    "gapType": "no_local_match",
                    "focus": clean_focus,
                    "searchedCount": len(pool),
                    "matchedCount": 0,
                    "reason": f"知识库中暂未收录与「{clean_focus}」直接相关的内容。请先去知识库补充对应资料，或清空方向后按现有库存选题。",
                    "missing": [f"与「{t}」相关的资料" for t in missing_terms[:4]]
                    if missing_terms
                    else [f"与「{clean_focus}」相关的核心资料或素材"],
                    "closestSources": [],
                    "existingThemes": existing_themes,
                },
                details={
                    "grade": "none",
                    "focus": clean_focus,
                    "missingTerms": missing_terms,
                    "evidence": summarize_evidence_for_persistence(focus_pack, groundedness="ungrounded"),
                    "canProceedWithWeakEvidence": False,
                },
            )
        if focus_pack["grade"] == "weak" and not allow_weak:
            missing_terms = focus_pack.get("missingTerms") or []
            raise WorkflowError(
                f"{focus_pack['reason']} 已暂停出题（未消耗模型额度）；建议先补充资料，或确认「按弱依据继续规划」。",
                status_code=422,
                code="weak_evidence",
                gap={
                    "gapType": "weak_evidence",
                    "focus": clean_focus,
                    "searchedCount": len(pool),
                    "matchedCount": len(scored_by_focus),
                    "reason": focus_pack["reason"],
                    "missing": [f"补充「{t}」相关事实或细节" for t in missing_terms[:4]]
                    if missing_terms
                    else [f"补充与「{clean_focus}」直接相关的资料"],
                    "closestSources": [{"id": s["id"], "title": s["title"]} for s in scored_by_focus[:3]],
                    "existingThemes": existing_themes,
                },
                details={
                    "grade": "weak",
                    "focus": clean_focus,
                    "missingTerms": missing_terms,
                    "evidence": summarize_evidence_for_persistence(focus_pack, groundedness="weak"),
                    "canProceedWithWeakEvidence": True,
                },
            )

    return {
        "focus_signals": focus_signals,
        "scored_by_focus": scored_by_focus,
    }


def _analyze_and_pack_node(state: PlanState) -> PlanState:
    snapshot = state["state_snapshot"]
    pool = state["pool"]
    used_counts = state["used_counts"]
    clean_focus = state["focus"]
    focus_signals = state["focus_signals"]
    scored_by_focus = state["scored_by_focus"]
    target_count = state["count"]
    has_focus = bool(clean_focus)

    prioritized_pool = (
        scored_by_focus[:10]
        if (has_focus and scored_by_focus)
        else sorted(pool, key=lambda x: used_counts.get(str(x.get("id") or ""), 0))[:20]
    )

    planning_ctx = analyze_planning_context(pool, snapshot.get("items") or [], prioritized_pool)
    source_overlaps = planning_ctx["sourceOverlaps"]
    covered_avoided = planning_ctx["coveredAvoided"]
    covered_parent_ids = planning_ctx["coveredParentIds"]
    covered_item_entries = planning_ctx["coveredItemEntries"]

    materials_summary: list[dict[str, Any]] = []
    total_budget_bytes = 6400
    summary_bytes = 0
    total_items = len(prioritized_pool)
    for i, s in enumerate(prioritized_pool):
        remaining_count = total_items - i
        min_reserved = max(0, (remaining_count - 1) * 140)
        available_bytes = max(240, total_budget_bytes - summary_bytes - min_reserved)
        max_excerpt_chars = (
            min(2400, max(220, available_bytes // 3))
            if has_focus
            else min(900, max(120, int(available_bytes / min(remaining_count, 4) / 2.6)))
        )
        excerpt = build_structured_excerpt(s, focus_signals, max_excerpt_chars, covered_parent_ids)
        entry = {
            "id": str(s.get("id") or ""),
            "title": str(s.get("title") or "")[:80],
            "excerpt": excerpt,
        }
        entry_bytes = json_utf8_bytes(entry)
        if len(materials_summary) >= 1 and summary_bytes + entry_bytes > total_budget_bytes:
            break
        materials_summary.append(entry)
        summary_bytes += entry_bytes

    covered_history = [
        {
            "title": entry["title"][:60],
            "status": entry["status"],
            "coveredSummary": entry["coreExcerpt"][:80],
        }
        for entry in covered_item_entries[:15]
    ]

    overlap_hints = (
        {
            "overlappingSources": [
                {
                    "pair": f"{o['sourceATitle']} ↔ {o['sourceBTitle']}",
                    "similarityPct": o["similarity"],
                    "snippet": str(o.get("excerpt") or "")[:70],
                }
                for o in source_overlaps[:5]
            ],
            "coveredMaterialsToAvoid": [
                {
                    "existingTitle": str(a.get("title") or "")[:60],
                    "status": a.get("status"),
                    "sourceTitle": str(a.get("sourceTitle") or "")[:50],
                    "snippet": str(a.get("excerpt") or "")[:70],
                }
                for a in covered_avoided[:5]
            ],
        }
        if (source_overlaps or covered_avoided)
        else None
    )

    report_summary = compute_report_summary(snapshot.get("items") or [])
    recent_performance = None
    if report_summary["measuredCount"] > 0:
        top_rows = sorted(
            report_summary["rows"],
            key=lambda r: (-(r["rate"] if r["rate"] is not None else -1.0), -r["views"]),
        )[:3]
        recent_performance = {
            "measuredCount": report_summary["measuredCount"],
            "overallInteractionRate": round(report_summary["interactionRate"], 4)
            if report_summary["interactionRate"] is not None
            else None,
            "avgCoverCtr": report_summary["funnelTotals"]["avgCoverCtr"],
            "totalNewFollowers": report_summary["funnelTotals"]["newFollowers"],
            "avgWatchSeconds": report_summary["funnelTotals"]["avgWatchSeconds"],
            "bestTitle": report_summary["best"]["title"] if report_summary["best"] else None,
            "topRows": [
                {
                    "title": r["title"],
                    "impressions": r["impressions"],
                    "views": r["views"],
                    "coverCtr": r["coverCtr"],
                    "interactions": r["interactions"],
                    "shares": r["shares"],
                    "newFollowers": r["newFollowers"],
                    "avgWatchSeconds": r["avgWatchSeconds"],
                    "rate": round(r["rate"], 4) if r["rate"] is not None else None,
                }
                for r in top_rows
            ],
        }

    plan_playbook = pack_active_playbook(snapshot, "planning", 850)
    plan_prompt_parts = [
        "只返回一个JSON对象，字段严格为：",
        '{"status":"plan"或"needs_materials","reason":"规划思路或资料不足说明，不超过200字","missing":["资料不足时列出最需要补充的1到4类资料名称"],"candidates":[{"title":"中文标题，不超过30字","angle":"切入角度，写明具体选用哪条真实资料或原题及讲法，不超过150字","reason":"为什么适合账号目标与受众，不超过150字","sourceIds":["引用的资料id"]}]}。',
        f"请严格生成 {target_count} 个候选选题（candidates 数组长度必须等于 {target_count}，不要固定返回3条）。",
        "严格依据正文出题：所选每个选题的标题和 angle 必须直接对应你在 availableMaterials 正文中实际看到的真实原题、原案例或原知识点，严禁凭空编造、举例、虚构未出现在正文中的例题或错用与资料不一致的编号（如自创 #06 等序号）；sourceIds 只能来自且必须匹配所选内容的真实资料 id。",
        "防重与重叠处理原则：务必避开 coveredHistory 中已写过或已发布的同类原题与主题，不要把不同资料中重叠收录的同一题当作新题反复推荐；优先选择 availableMaterials 里未标[近期已写参考]的新鲜内容；若新素材确实不足凑满条数，才可从“合集复盘/易错总结/换视角延伸”切入补足并在 angle 中明确注明关联哪篇旧作。",
    ]
    if clean_focus:
        plan_prompt_parts.append(
            "用户额外指定了本轮选题要求 userRequirement，请务必严格围绕该范围/方向从 availableMaterials 实际存在的正文里挑选出题；若仅有少量擦边提及、缺乏完整可写的实体内容或核心依据，必须返回 status=\"needs_materials\"，在 reason 和 missing 中写清具体还缺什么资料。"
        )
    if recent_performance:
        plan_prompt_parts.append(
            "若提供了 recentPerformance（已发布内容的历史互动反馈），请将其作为选题方向延展参考并在 reason 中说明，但不得因果断言或承诺涨粉。"
        )
    if plan_playbook:
        plan_prompt_parts.append(
            "若提供了 accountPlaybook（创作者确认过的运营经验卡），请优先结合这些经验筛选切入角度与标题风格，但不得违背资料正文事实。"
        )
    plan_prompt_parts.append("若资料与受众定位完全无关，返回 status=\"needs_materials\" 并说明缺什么。不要Markdown代码块。")
    plan_prompt = "".join(plan_prompt_parts)

    profile = snapshot.get("profile") if isinstance(snapshot.get("profile"), Mapping) else {}
    plan_writing_rules = str(profile.get("writingRules") or "").strip()[:240]

    def build_user_payload(history_slice: list[Any], hints_obj: Any, with_playbook: bool) -> str:
        obj: dict[str, Any] = {
            "platform": str(profile.get("platform") or "")[:60],
            "audience": str(profile.get("audience") or "")[:160],
            "positioning": str(profile.get("positioning") or "")[:220],
            "tone": str(profile.get("tone") or "")[:120],
            "requestedCount": target_count,
            "coveredHistory": history_slice,
            "availableMaterials": materials_summary,
            "output": plan_prompt,
        }
        if with_playbook and plan_writing_rules:
            obj["writingRules"] = plan_writing_rules
        if clean_focus:
            obj["userRequirement"] = clean_focus
        if hints_obj:
            obj["overlapHints"] = hints_obj
        if with_playbook and plan_playbook:
            obj["accountPlaybook"] = plan_playbook
        if recent_performance:
            obj["recentPerformance"] = recent_performance
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

    history_for_prompt = covered_history
    hints_for_prompt = overlap_hints
    user_payload = build_user_payload(history_for_prompt, hints_for_prompt, True)
    if len(user_payload.encode("utf-8")) > 10600 and hints_for_prompt:
        hints_for_prompt = {
            "overlappingSources": hints_for_prompt["overlappingSources"][:2],
            "coveredMaterialsToAvoid": hints_for_prompt["coveredMaterialsToAvoid"][:2],
        }
        user_payload = build_user_payload(history_for_prompt, hints_for_prompt, True)
    if len(user_payload.encode("utf-8")) > 10600:
        user_payload = build_user_payload(history_for_prompt, hints_for_prompt, False)
    if len(user_payload.encode("utf-8")) > 10600:
        history_for_prompt = [{"title": h["title"], "status": h["status"]} for h in history_for_prompt[:8]]
        user_payload = build_user_payload(history_for_prompt, None, False)

    system_prompt = (
        f"你是一人公司内容运营的选题规划智能体。负责根据创作者定位、受众痛点、用户本轮需求、历史反馈、账号经验卡与本地已有资料，"
        f"精准规划 {target_count} 个高质量图文选题建议。只返回规定的JSON。"
    )

    return {
        "prioritized_pool": prioritized_pool,
        "planning_ctx": planning_ctx,
        "materials_summary": materials_summary,
        "system_prompt": system_prompt,
        "user_payload": user_payload,
    }


async def _call_llm_plan_node(state: PlanState) -> PlanState:
    client: AsyncLlmClient = state["llm_client"]
    resp = await client.chat(
        [
            {"role": "system", "content": state["system_prompt"]},
            {"role": "user", "content": state["user_payload"]},
        ],
        response_format={"type": "json_object"},
        task_label="选题规划",
    )
    try:
        parsed = parse_llm_json(resp.content)
    except Exception as exc:
        raise WorkflowError("模型规划格式不是有效 JSON。", status_code=400, usage_records=client.usage_records) from exc
    if not isinstance(parsed, dict):
        raise WorkflowError("模型规划结构无效。", status_code=400, usage_records=client.usage_records)
    return {
        "llm_raw_result": parsed,
        "llm_meta": {"usage": resp.usage, "requestId": resp.request_id, "model": resp.model, "provider": resp.provider},
    }


def _validate_plan_candidates_node(state: PlanState) -> PlanState:
    client: AsyncLlmClient = state["llm_client"]
    result = state["llm_raw_result"]
    pool = state["pool"]
    prioritized_pool = state["prioritized_pool"]
    materials_summary = state["materials_summary"]
    existing_themes = state["existing_themes"]
    clean_focus = state["focus"]
    target_count = state["count"]
    planning_ctx = state["planning_ctx"]
    source_overlaps = planning_ctx["sourceOverlaps"]
    covered_avoided = planning_ctx["coveredAvoided"]
    covered_item_entries = planning_ctx["coveredItemEntries"]

    if result.get("status") == "needs_materials":
        reason = str(result.get("reason") or "").strip() or "现有资料不足以规划新选题。"
        raw_missing = result.get("missing")
        missing = (
            [str(v).strip() for v in raw_missing if isinstance(v, str) and v.strip()][:4]
            if isinstance(raw_missing, list)
            else []
        )
        raise WorkflowError(
            f"AI 规划智能体认为资料不足：{reason}\n这是受控停止，未创建新选题；请先补充资料后再尝试。",
            status_code=422,
            code="needs_materials",
            gap={
                "gapType": "model_insufficient",
                "focus": clean_focus,
                "searchedCount": len(pool),
                "matchedCount": len(prioritized_pool),
                "reason": reason,
                "missing": missing,
                "closestSources": [{"id": s["id"], "title": s["title"]} for s in prioritized_pool[:3]],
                "existingThemes": existing_themes,
            },
            usage_records=client.usage_records,
        )

    raw_cands = result.get("candidates")
    if result.get("status") != "plan" or not isinstance(raw_cands, list) or not raw_cands or len(raw_cands) > 5:
        raise WorkflowError("模型未给出有效的候选选题列表。", status_code=400, usage_records=client.usage_records)

    sent_set = {m["id"] for m in materials_summary}
    sources_set = {str(s.get("id") or "") for s in pool}
    pool_by_id = {str(s.get("id") or ""): s for s in pool}
    fallback_source_id = (
        materials_summary[0]["id"]
        if materials_summary
        else (str(prioritized_pool[0]["id"]) if prioritized_pool else str(pool[0]["id"]))
    )

    validated_candidates: list[dict[str, Any]] = []
    for c in raw_cands:
        if not isinstance(c, dict):
            raise WorkflowError("候选选题格式无效。", status_code=400, usage_records=client.usage_records)
        title = c.get("title").strip() if isinstance(c.get("title"), str) else ""
        angle = c.get("angle").strip() if isinstance(c.get("angle"), str) else ""
        reason = c.get("reason").strip() if isinstance(c.get("reason"), str) else ""
        est_raw = c.get("estimatedMinutes")
        est_mins = est_raw if isinstance(est_raw, int) and not isinstance(est_raw, bool) and 20 <= est_raw <= 180 else 40
        raw_ids = [sid for sid in (c.get("sourceIds") or []) if isinstance(sid, str) and sid in sources_set]
        strict_ids = [sid for sid in raw_ids if sid in sent_set]
        source_ids = list(dict.fromkeys(strict_ids or raw_ids or [fallback_source_id]))

        if not title or len(title) > 100 or not angle or not reason:
            raise WorkflowError("候选选题缺少必要字段或超出长度限制。", status_code=400, usage_records=client.usage_records)

        cand_profile = build_compare_profile(f"{title}\n{angle}")
        cand_title_profile = build_compare_profile(title)
        similar_items: list[dict[str, Any]] = []
        for entry in covered_item_entries:
            full_score = compute_profile_similarity(cand_profile, entry["fullProfile"], asymmetric=True)
            sub_score = max(
                (compute_profile_similarity(cand_profile, sp, asymmetric=False) for sp in entry["subProfiles"]),
                default=0.0,
            )
            exact_title = (
                1.0
                if cand_title_profile["compact"]
                and cand_title_profile["compact"] == build_compare_profile(entry["title"])["compact"]
                else 0.0
            )
            best_score = max(full_score, sub_score, exact_title)
            if best_score >= 0.42:
                similar_items.append(
                    {
                        "id": entry["id"],
                        "title": entry["title"],
                        "status": entry["status"],
                        "similarity": round(best_score * 100),
                    }
                )
        similar_items.sort(key=lambda x: -x["similarity"])

        cand_source_set = set(source_ids)
        overlapping_sources = [
            ov for ov in source_overlaps if ov["sourceAId"] in cand_source_set or ov["sourceBId"] in cand_source_set
        ][:3]
        cand_bound_sources = [pool_by_id[sid] for sid in source_ids if sid in pool_by_id]
        cand_evidence_pack = build_evidence_pack(
            pool,
            [title, angle],
            purpose="plan",
            bound_sources=cand_bound_sources,
            source_type=EVIDENCE_SOURCE_TYPES["KNOWLEDGE"],
        )

        validated_candidates.append(
            {
                "title": title,
                "angle": angle,
                "reason": reason,
                "estimatedMinutes": est_mins,
                "sourceIds": source_ids,
                "evidenceGrade": cand_evidence_pack["grade"],
                "evidenceSummary": summarize_evidence_for_persistence(cand_evidence_pack),
                "overlapInfo": {
                    "duplicateRisk": len(similar_items) > 0,
                    "similarItems": similar_items[:2],
                    "overlappingSources": overlapping_sources,
                },
            }
        )
        if len(validated_candidates) >= target_count:
            break

    total_minutes = sum(c["estimatedMinutes"] for c in validated_candidates)
    llm_meta = state["llm_meta"]

    return {
        "output": {
            "candidates": validated_candidates,
            "totalMinutes": total_minutes,
            "remainingMinutes": state["remaining_minutes"],
            "reason": str(result.get("reason") or "").strip(),
            "overlapReport": {
                "sourceOverlaps": source_overlaps,
                "coveredAvoided": covered_avoided,
                "hasDuplicateCandidates": any(c["overlapInfo"]["duplicateRisk"] for c in validated_candidates),
            },
            "usage": llm_meta["usage"],
            "requestId": llm_meta["requestId"],
            "usageRecords": list(client.usage_records),
        }
    }


def _build_plan_graph():
    graph = StateGraph(PlanState)
    graph.add_node("prepare_and_sync", _prepare_and_sync_node)
    graph.add_node("check_focus_evidence_gate", _check_focus_evidence_gate_node)
    graph.add_node("analyze_and_pack", _analyze_and_pack_node)
    graph.add_node("call_llm_plan", _call_llm_plan_node)
    graph.add_node("validate_plan_candidates", _validate_plan_candidates_node)

    graph.add_edge(START, "prepare_and_sync")
    graph.add_edge("prepare_and_sync", "check_focus_evidence_gate")
    graph.add_edge("check_focus_evidence_gate", "analyze_and_pack")
    graph.add_edge("analyze_and_pack", "call_llm_plan")
    graph.add_edge("call_llm_plan", "validate_plan_candidates")
    graph.add_edge("validate_plan_candidates", END)
    return graph.compile()


PLAN_GRAPH = _build_plan_graph()


async def run_plan_workflow(
    llm_client: AsyncLlmClient,
    state_snapshot: dict[str, Any],
    *,
    remaining_minutes: int = 120,
    count: int = 3,
    focus: str = "",
    allow_weak_evidence: bool = False,
    unused_only: bool = False,
    user_id: int | None = None,
    sync_db: bool = False,
    embedding_provider: Any = None,
) -> dict[str, Any]:
    final_state = await PLAN_GRAPH.ainvoke(
        {
            "user_id": user_id,
            "sync_db": sync_db,
            "state_snapshot": state_snapshot,
            "remaining_minutes": remaining_minutes,
            "count": count,
            "focus": focus,
            "allow_weak_evidence": allow_weak_evidence,
            "unused_only": unused_only,
            "llm_client": llm_client,
            "embedding_provider": embedding_provider,
        }
    )
    return final_state["output"]


# ==================== Evaluate Idea LangGraph ====================


class EvaluateIdeaState(TypedDict, total=False):
    state_snapshot: dict[str, Any]
    idea: Any
    llm_client: Any
    clean_idea: str
    sources_set: set[str]
    system_prompt: str
    user_payload: str
    llm_raw_result: dict[str, Any]
    llm_meta: dict[str, Any]
    output: dict[str, Any]


def _pack_idea_node(state: EvaluateIdeaState) -> EvaluateIdeaState:
    raw_idea = state.get("idea")
    if not isinstance(raw_idea, str) or not raw_idea.strip() or len(raw_idea.strip()) < 3 or len(raw_idea.strip()) > 300:
        raise WorkflowError("请输入 3 到 300 字的灵感观点内容。", status_code=400)
    clean_idea = raw_idea.strip()

    snapshot = state["state_snapshot"]
    pool = [s for s in (snapshot.get("sources") or []) if isinstance(s, Mapping)]
    sources_set = {str(s.get("id") or "") for s in pool}
    materials_summary = [
        {
            "id": str(s.get("id") or ""),
            "title": str(s.get("title") or ""),
            "snippet": str(s.get("content") or "")[:120],
        }
        for s in pool
    ]

    system_prompt = (
        "你是一人公司内容运营的灵感诊断智能体。负责对创作者突发奇想的观点或粗选题进行可行性诊断，"
        "评估其与创作者定位的契合度、本地资料支持度，并给出优化标题、切入角度与耗时建议。只返回规定的JSON。"
    )
    evaluate_prompt = "".join(
        [
            "只返回一个JSON对象，字段严格为：",
            '{"status":"evaluated",',
            '"fit":"recommended"（契合且值得做）或"needs_materials"（观点好但严重缺乏资料证据）或"off_topic"（偏离定位或受众不符）,',
            '"fitReason":"对该灵感契合度与读者痛点的具体分析，100字内",',
            '"evidenceEvaluation":"分析本地资料是否有证据支持、缺哪些关键事实，100字内",',
            '"recommendedTitle":"优化后的选题标题，吸引读者且诚恳，30字内",',
            '"recommendedAngle":"具体切入角度、展开步骤与边界，100字内",',
            '"estimatedMinutes":建议耗费时间（分钟数整数，20到120之间）,',
            '"matchedSourceIds":["本地匹配到的资料id，可为空数组"]}',
        ]
    )

    idea_playbook = pack_active_playbook(snapshot, "idea", 700)
    profile = snapshot.get("profile") if isinstance(snapshot.get("profile"), Mapping) else {}
    idea_writing_rules = str(profile.get("writingRules") or "").strip()[:240]

    def build_payload(with_playbook: bool) -> str:
        obj: dict[str, Any] = {
            "platform": str(profile.get("platform") or "")[:60],
            "audience": str(profile.get("audience") or "")[:160],
            "positioning": str(profile.get("positioning") or "")[:220],
            "tone": str(profile.get("tone") or "")[:120],
            "creatorIdea": clean_idea,
            "availableMaterials": materials_summary,
            "output": evaluate_prompt,
        }
        if with_playbook and idea_writing_rules:
            obj["writingRules"] = idea_writing_rules
        if with_playbook and idea_playbook:
            obj["accountPlaybook"] = idea_playbook
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

    user_payload = build_payload(True)
    if len(user_payload.encode("utf-8")) > 10600:
        user_payload = build_payload(False)

    return {
        "clean_idea": clean_idea,
        "sources_set": sources_set,
        "system_prompt": system_prompt,
        "user_payload": user_payload,
    }


async def _call_llm_idea_node(state: EvaluateIdeaState) -> EvaluateIdeaState:
    client: AsyncLlmClient = state["llm_client"]
    resp = await client.chat(
        [
            {"role": "system", "content": state["system_prompt"]},
            {"role": "user", "content": state["user_payload"]},
        ],
        response_format={"type": "json_object"},
        task_label="评估新想法",
    )
    try:
        parsed = parse_llm_json(resp.content)
    except Exception as exc:
        raise WorkflowError("模型诊断结果格式不是有效 JSON。", status_code=400, usage_records=client.usage_records) from exc
    if not isinstance(parsed, dict):
        raise WorkflowError("模型诊断结构无效。", status_code=400, usage_records=client.usage_records)
    return {
        "llm_raw_result": parsed,
        "llm_meta": {"usage": resp.usage, "requestId": resp.request_id},
    }


def _validate_idea_node(state: EvaluateIdeaState) -> EvaluateIdeaState:
    client: AsyncLlmClient = state["llm_client"]
    result = state["llm_raw_result"]
    clean_idea = state["clean_idea"]
    sources_set = state["sources_set"]
    llm_meta = state["llm_meta"]

    fit = result.get("fit") if result.get("fit") in ("recommended", "needs_materials", "off_topic") else "recommended"
    fit_reason = result.get("fitReason").strip() if isinstance(result.get("fitReason"), str) and result.get("fitReason").strip() else "已完成契合度分析。"
    ev_eval = result.get("evidenceEvaluation").strip() if isinstance(result.get("evidenceEvaluation"), str) and result.get("evidenceEvaluation").strip() else "已评估资料支撑度。"
    rec_title = (
        result.get("recommendedTitle").strip()[:50]
        if isinstance(result.get("recommendedTitle"), str) and result.get("recommendedTitle").strip()
        else clean_idea[:30]
    )
    rec_angle = (
        result.get("recommendedAngle").strip()
        if isinstance(result.get("recommendedAngle"), str) and result.get("recommendedAngle").strip()
        else "建议从实际操作和读者痛点切入。"
    )
    est_raw = result.get("estimatedMinutes")
    est_mins = est_raw if isinstance(est_raw, int) and not isinstance(est_raw, bool) and 20 <= est_raw <= 120 else 40
    matched_ids = (
        [sid for sid in result.get("matchedSourceIds") if isinstance(sid, str) and sid in sources_set]
        if isinstance(result.get("matchedSourceIds"), list)
        else []
    )

    return {
        "output": {
            "rawIdea": clean_idea,
            "fit": fit,
            "fitReason": fit_reason,
            "evidenceEvaluation": ev_eval,
            "recommendedTitle": rec_title,
            "recommendedAngle": rec_angle,
            "estimatedMinutes": est_mins,
            "matchedSourceIds": matched_ids,
            "usage": llm_meta["usage"],
            "requestId": llm_meta["requestId"],
            "usageRecords": list(client.usage_records),
        }
    }


def _build_evaluate_idea_graph():
    graph = StateGraph(EvaluateIdeaState)
    graph.add_node("pack_idea", _pack_idea_node)
    graph.add_node("call_llm_idea", _call_llm_idea_node)
    graph.add_node("validate_idea", _validate_idea_node)

    graph.add_edge(START, "pack_idea")
    graph.add_edge("pack_idea", "call_llm_idea")
    graph.add_edge("call_llm_idea", "validate_idea")
    graph.add_edge("validate_idea", END)
    return graph.compile()


EVALUATE_IDEA_GRAPH = _build_evaluate_idea_graph()


async def run_evaluate_idea_workflow(
    llm_client: AsyncLlmClient,
    state_snapshot: dict[str, Any],
    *,
    idea: Any,
) -> dict[str, Any]:
    final_state = await EVALUATE_IDEA_GRAPH.ainvoke(
        {
            "state_snapshot": state_snapshot,
            "idea": idea,
            "llm_client": llm_client,
        }
    )
    return final_state["output"]
