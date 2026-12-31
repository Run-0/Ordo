from __future__ import annotations

import asyncio
from typing import Any

from app.llm.client import AsyncLlmClient, WorkflowError
from app.video.styles.builtins import BUILTIN_STYLES_BY_SLUG, recommend_builtin_style_slug
from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES
from app.video.workflows.storyboard_fallbacks import _build_deterministic_concepts
from app.video.workflows.storyboard_json import (
    MAX_SCENES,
    _fit_messages_to_byte_budget,
    _format_json_parse_error,
    _normalize_content_track,
    _normalize_target_duration,
    _normalize_visual_mode,
    _resolve_target_scene_plan,
    extract_json_object,
)
from app.video.workflows.storyboard_normalize import (
    _infer_world_preset,
    _merge_locked_metaphors,
    _normalize_current_plan,
    _normalize_locked_metaphors,
)
from app.video.workflows.storyboard_prompts import build_concepts_system_prompt


def _run_layer1a_concepts(state: dict[str, Any]) -> dict[str, Any]:
    bundle = state["fact_bundle"]
    facts = bundle.get("facts") or []
    topic = str(state.get("topic") or "未命名选题")
    style_name = str(state.get("style_name") or "").strip()
    explicit_preset = str(state.get("world_preset") or "").strip().lower()
    direction_hint = str(state.get("direction_hint") or "").strip()[:300]
    current_plan = _normalize_current_plan(state.get("current_plan"))
    avoid_metaphors = [str(x).strip()[:160] for x in (state.get("avoid_metaphors") or []) if str(x or "").strip()][:16]
    locked_metaphors = _normalize_locked_metaphors(state.get("locked_metaphors"))
    regenerate_attempt = max(0, int(state.get("regenerate_attempt") or 0))
    is_refining_current = bool(current_plan and direction_hint)
    is_regenerate = regenerate_attempt >= 1 or bool(avoid_metaphors) or bool(direction_hint) or bool(locked_metaphors) or is_refining_current
    llm_config = state.get("llm_config")
    usage_records = list(state.get("usage_records") or [])

    track = _normalize_content_track(state.get("content_track"))
    vmode = _normalize_visual_mode(state.get("visual_mode"))
    target_duration_sec = _normalize_target_duration(state.get("target_duration_sec"))
    min_cnt, _, max_cnt, duration_guidance = _resolve_target_scene_plan(
        target_duration_sec,
        reference_text=str(state.get("reference_text") or ""),
        facts_count=len(facts),
    )
    if llm_config is None:
        det = _build_deterministic_concepts(
            topic=topic,
            facts=facts,
            style_name=style_name,
            explicit_preset=explicit_preset,
            content_track=track,
            visual_mode=vmode,
            regenerate_attempt=regenerate_attempt,
            locked_metaphors=locked_metaphors,
            direction_hint=direction_hint,
            target_duration_sec=target_duration_sec,
            reference_text=str(state.get("reference_text") or ""),
        )
        if vmode in CONCRETE_VISUAL_MODES:
            for item in det.get("conceptMetaphors") or []:
                item["visualMode"] = vmode
        return {
            "world_preset": det["worldPreset"],
            "recommended_style_slug": det.get("recommendedStyleSlug", ""),
            "one_line_thesis": det["oneLineThesis"],
            "aha_moment": det["ahaMoment"],
            "visual_bible": det["visualBible"],
            "concept_metaphors": det["conceptMetaphors"],
            "usage_records": usage_records,
        }

    system_prompt, creative_lens_block = build_concepts_system_prompt(
        vmode=vmode,
        duration_guidance=duration_guidance,
        is_refining_current=is_refining_current,
        is_regenerate=is_regenerate,
        direction_hint=direction_hint,
        regenerate_attempt=regenerate_attempt,
        aspect_ratio=str(state.get("aspect_ratio") or "16:9"),
    )
    user_payload: dict[str, Any] = {
        "topic": topic,
        "preferredStyle": style_name or "无（由导演自动推荐世界观）",
        "facts": facts[:8],
    }
    if explicit_preset in ("nocturne", "fable"):
        user_payload["requiredWorldPreset"] = explicit_preset
    if creative_lens_block:
        user_payload["creativeLens"] = creative_lens_block
    if direction_hint:
        user_payload["directionHint"] = direction_hint
    if current_plan:
        user_payload["currentPlan"] = current_plan
    if avoid_metaphors:
        user_payload["avoidMetaphors"] = avoid_metaphors
    if locked_metaphors:
        user_payload["lockedMetaphors"] = [{k: v for k, v in item.items() if k != "locked"} for item in locked_metaphors]

    concepts_msgs = _fit_messages_to_byte_budget(system_prompt, user_payload, max_bytes=22_000)
    client = AsyncLlmClient(llm_config)
    try:
        res = asyncio.run(
            client.chat(
                concepts_msgs,
                task_label="video_concepts",
                temperature=0.75 if is_refining_current else (0.9 if is_regenerate else None),
            )
        )
    except WorkflowError as exc:
        exc.usage_records = [*usage_records, *client.usage_records]
        raise
    finally:
        usage_records.extend(client.usage_records)
    raw = str(res.content or "").strip()
    try:
        parsed = extract_json_object(raw)
    except Exception as exc:
        raise WorkflowError(
            f"模型返回的概念隐喻 JSON 无法解析，请重试。（{_format_json_parse_error(raw, exc)}）",
            status_code=502,
            code="CONCEPTS_PARSE_ERROR",
            usage_records=usage_records,
        ) from exc
    if not isinstance(parsed, dict):
        raise WorkflowError(
            "概念生成返回格式异常（顶层须为 JSON 对象），请重试。",
            status_code=502,
            code="CONCEPTS_PARSE_ERROR",
            usage_records=usage_records,
        )

    raw_rec_slug = str(parsed.get("recommendedStyleSlug") or "").strip()
    recommended_style_slug = (
        raw_rec_slug if raw_rec_slug in BUILTIN_STYLES_BY_SLUG else recommend_builtin_style_slug(topic, direction_hint)
    )
    raw_preset = str(parsed.get("worldPreset") or "").strip().lower()
    if explicit_preset in ("nocturne", "fable"):
        world_preset = explicit_preset
    elif raw_preset in ("nocturne", "fable"):
        world_preset = raw_preset
    else:
        rec_tone = str((BUILTIN_STYLES_BY_SLUG.get(recommended_style_slug, {}).get("meta") or {}).get("tone") or "dark").lower()
        world_preset = "fable" if rec_tone == "light" else _infer_world_preset(topic, style_name, explicit_preset)
    metaphors_raw = parsed.get("conceptMetaphors")
    metaphors: list[dict[str, Any]] = []
    if isinstance(metaphors_raw, list):
        for idx_m, m in enumerate(metaphors_raw[:MAX_SCENES]):
            if not isinstance(m, dict):
                continue
            raw_seg_vm = str(m.get("visualMode") or "").strip().lower()
            seg_vm = (
                vmode
                if vmode in CONCRETE_VISUAL_MODES
                else (raw_seg_vm if raw_seg_vm in CONCRETE_VISUAL_MODES else CONCRETE_VISUAL_MODES[idx_m % len(CONCRETE_VISUAL_MODES)])
            )
            metaphors.append(
                {
                    "concept": str(m.get("concept") or "")[:40],
                    "visualMode": seg_vm,
                    "everydayMetaphor": str(m.get("everydayMetaphor") or "")[:60],
                    "visualAnchor": str(m.get("visualAnchor") or "")[:100],
                    "whyItClicks": str(m.get("whyItClicks") or "")[:120],
                    "locked": False,
                }
            )
    if not metaphors:
        metaphors = _build_deterministic_concepts(
            topic=topic,
            facts=facts,
            style_name=style_name,
            explicit_preset=explicit_preset,
            content_track=track,
            visual_mode=vmode,
            regenerate_attempt=regenerate_attempt,
            locked_metaphors=locked_metaphors,
            direction_hint=direction_hint,
            target_duration_sec=target_duration_sec,
            reference_text=str(state.get("reference_text") or ""),
        )["conceptMetaphors"]
    else:
        cap = max(max_cnt, len(locked_metaphors), min_cnt)
        metaphors = _merge_locked_metaphors(locked_metaphors, metaphors, limit=min(MAX_SCENES, cap))

    return {
        "world_preset": world_preset,
        "recommended_style_slug": recommended_style_slug,
        "one_line_thesis": str(parsed.get("oneLineThesis") or "")[:60],
        "aha_moment": str(parsed.get("ahaMoment") or "")[:140],
        "visual_bible": str(parsed.get("visualBible") or "")[:300],
        "concept_metaphors": metaphors,
        "usage_records": usage_records,
    }
