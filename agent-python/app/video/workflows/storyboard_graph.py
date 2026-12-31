from __future__ import annotations

import asyncio
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.video.audio.bgm_catalog import compute_scene_beats, get_bgm_info
from app.video.audio.narration_align import apply_narration_to_scene, synthesize_and_store_scene_narration
from app.video.facts.factory import create_fact_provider
from app.video.facts.rag_kb_provider import RagRetrieverFn
from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES, VALID_VISUAL_MODES
from app.video.workflows.storyboard_concepts import _run_layer1a_concepts
from app.video.workflows.storyboard_fallbacks import (
    _build_deterministic_cinema_segments,
    _build_deterministic_concepts,
)
from app.video.workflows.storyboard_json import (
    FORBIDDEN_PPT_TERMS,
    MAX_SCENES,
    VALID_AUDIO_MODES,
    VALID_CAMERA_MOVES,
    VALID_CONTENT_TRACKS,
    VALID_DRAW_MODES,
    VALID_SHOT_TYPES,
    VALID_TARGET_DURATIONS,
    _extract_json_object,
    _fit_messages_to_byte_budget,
    _format_json_parse_error,
    _normalize_content_track,
    _normalize_target_duration,
    _normalize_visual_mode,
    _resolve_target_scene_plan,
    _safe_float,
    _sanitize_llm_json,
    _slice_balanced_json,
    _utf8_messages_bytes,
    extract_json_object,
)
from app.video.workflows.storyboard_normalize import (
    _default_camera_move,
    _default_shot_type,
    _extract_keyword,
    _infer_world_preset,
    _merge_locked_metaphors,
    _normalize_cinema_segments,
    _normalize_current_plan,
    _normalize_locked_metaphors,
    compute_cinema_sample_times,
    validate_cinema_storyboard,
)
from app.video.workflows.storyboard_prompts import (
    _CONCEPT_CREATIVE_LENSES,
    build_storyboard_system_prompt,
)

__all__ = [
    "CONCRETE_VISUAL_MODES",
    "FORBIDDEN_PPT_TERMS",
    "MAX_SCENES",
    "StoryboardState",
    "VALID_AUDIO_MODES",
    "VALID_CAMERA_MOVES",
    "VALID_CONTENT_TRACKS",
    "VALID_DRAW_MODES",
    "VALID_SHOT_TYPES",
    "VALID_TARGET_DURATIONS",
    "VALID_VISUAL_MODES",
    "_CONCEPT_CREATIVE_LENSES",
    "_build_deterministic_cinema_segments",
    "_build_deterministic_concepts",
    "_default_camera_move",
    "_default_shot_type",
    "_extract_json_object",
    "_extract_keyword",
    "_fit_messages_to_byte_budget",
    "_format_json_parse_error",
    "_infer_world_preset",
    "_merge_locked_metaphors",
    "_normalize_cinema_segments",
    "_normalize_content_track",
    "_normalize_current_plan",
    "_normalize_locked_metaphors",
    "_normalize_target_duration",
    "_normalize_visual_mode",
    "_resolve_target_scene_plan",
    "_safe_float",
    "_sanitize_llm_json",
    "_slice_balanced_json",
    "_utf8_messages_bytes",
    "compute_cinema_sample_times",
    "extract_json_object",
    "refresh_scene_timing",
    "run_concepts_pipeline",
    "run_storyboard_pipeline",
    "validate_cinema_storyboard",
]


class StoryboardState(TypedDict, total=False):
    topic: str
    knowledge_mode: str
    content_track: str
    visual_mode: str
    audio_mode: str
    aspect_ratio: str
    world_preset: str
    concept_metaphors: list[dict[str, Any]]
    skip_concepts: bool
    direction_hint: str
    current_plan: dict[str, Any] | None
    avoid_metaphors: list[str]
    locked_metaphors: list[dict[str, Any]]
    regenerate_attempt: int
    one_line_thesis: str
    aha_moment: str
    reference_text: str
    user_id: int | None
    project_id: str
    kb_sources: list[dict[str, Any]] | None
    bgm_id: str
    bgm_bpm: int
    bgm_beat_offset_ms: int
    voice_id: str
    scene_count: int
    target_duration_sec: int
    synthesize_tts: bool
    style_name: str
    style_meta: dict[str, Any]
    recommended_style_slug: str
    llm_config: LlmConfig | None
    fact_bundle: dict[str, Any]
    visual_bible: str
    scenes: list[dict[str, Any]]
    validation_warnings: list[str]
    usage_records: list[dict[str, Any]]


def _run_layer0_facts(state: StoryboardState, rag_retriever: RagRetrieverFn | None = None) -> dict[str, Any]:
    provider = create_fact_provider(state.get("knowledge_mode"), rag_retriever=rag_retriever)
    ctx: dict[str, Any] = {
        "referenceText": state.get("reference_text") or "",
        "userId": state.get("user_id"),
    }
    if state.get("kb_sources") is not None:
        ctx["kbSources"] = state["kb_sources"]
    bundle = provider.build_facts(state.get("topic") or "", ctx)
    if state.get("knowledge_mode") == "KB" and (not bundle.facts or bundle.evidence_grade == "none"):
        err_msg = (
            str(bundle.warnings[0])
            if bundle.warnings
            else "当前工作区知识库无可用资料或未命中相关证据，请先上传资料或改选「独立创作」模式。"
        )
        raise WorkflowError(
            err_msg,
            status_code=422,
            code="EMPTY_KNOWLEDGE_BASE",
            details={
                "evidenceGrade": "none",
                "warnings": list(bundle.warnings),
                "missingTerms": list((bundle.meta or {}).get("missingTerms") or []),
            },
        )
    return bundle.to_dict()


def _build_storyboard_graph(rag_retriever: RagRetrieverFn | None = None):
    def layer0_facts(state: StoryboardState) -> StoryboardState:
        return {"fact_bundle": _run_layer0_facts(state, rag_retriever=rag_retriever)}

    def layer1a_concepts_and_metaphors(state: StoryboardState) -> StoryboardState:
        if state.get("aspect_ratio") != "16:9":
            return {}
        if state.get("concept_metaphors") or state.get("skip_concepts"):
            return {
                "world_preset": _infer_world_preset(
                    str(state.get("topic") or ""),
                    style_name=str(state.get("style_name") or ""),
                    explicit=str(state.get("world_preset") or ""),
                ),
                "concept_metaphors": list(state.get("concept_metaphors") or []),
            }
        return _run_layer1a_concepts(state)

    def layer1b_storyboard(state: StoryboardState) -> StoryboardState:
        bundle = state["fact_bundle"]
        facts = bundle.get("facts") or []
        raw_scene_count = int(state.get("scene_count") or 0)
        target_duration_sec = _normalize_target_duration(state.get("target_duration_sec"))
        metaphors = list(state.get("concept_metaphors") or [])
        min_cnt, default_cnt, max_cnt, duration_guidance = _resolve_target_scene_plan(
            target_duration_sec,
            reference_text=str(state.get("reference_text") or ""),
            facts_count=len(facts),
        )
        if raw_scene_count > 0:
            resolved_count = max(1, min(MAX_SCENES, raw_scene_count))
            count_instruction = f"严格编写 {resolved_count} 个【连续段落（segments）】"
        elif metaphors:
            resolved_count = max(1, min(MAX_SCENES, len(metaphors)))
            count_instruction = f"严格对照给定的 {resolved_count} 项 conceptMetaphors，一一对应编写 {resolved_count} 个【连续段落（segments）】"
        elif target_duration_sec == 0:
            resolved_count = default_cnt
            count_instruction = f"根据选题复杂度与参考素材信息量，在 {min_cnt}–{max_cnt} 个【连续段落（segments）】之间自主决定最合适的段数"
        else:
            resolved_count = default_cnt
            count_instruction = f"编写 {resolved_count} 个【连续段落（segments）】（{duration_guidance}）"

        llm_config = state.get("llm_config")
        usage_records = list(state.get("usage_records") or [])
        track = _normalize_content_track(state.get("content_track"))
        world_preset = state.get("world_preset") or _infer_world_preset(
            str(state.get("topic") or ""),
            style_name=str(state.get("style_name") or ""),
        )
        visual_bible = str(state.get("visual_bible") or "")
        vmode = _normalize_visual_mode(state.get("visual_mode"))
        if llm_config is None:
            segments = _build_deterministic_cinema_segments(
                topic=str(state.get("topic") or "未命名选题"),
                facts=facts,
                concept_metaphors=metaphors,
                scene_count=resolved_count,
                knowledge_mode=str(state.get("knowledge_mode") or "NONE"),
                content_track=track,
                visual_mode=vmode,
            )
            return {"scenes": segments, "visual_bible": visual_bible, "world_preset": world_preset, "usage_records": usage_records}

        system_prompt = build_storyboard_system_prompt(
            vmode=vmode,
            world_preset=world_preset,
            count_instruction=count_instruction,
            target_duration_sec=target_duration_sec,
            aspect_ratio=str(state.get("aspect_ratio") or "16:9"),
        )
        user_payload: dict[str, Any] = {
            "topic": state.get("topic"),
            "aspectRatio": str(state.get("aspect_ratio") or "16:9"),
            "worldPreset": world_preset,
            "styleName": state.get("style_name") or "",
            "visualBible": visual_bible,
            "conceptMetaphors": metaphors,
            "facts": facts[:8],
        }
        if str(state.get("direction_hint") or "").strip():
            user_payload["directionHint"] = str(state.get("direction_hint") or "").strip()[:300]
        client = AsyncLlmClient(llm_config)
        validation_err_text = ""
        errs: list[str] = []
        normalized: list[dict[str, Any]] = []
        for sb_try in range(2):
            suffix = f"上次输出未通过静态校验，请立即修正：{validation_err_text}" if validation_err_text else ""
            messages = _fit_messages_to_byte_budget(system_prompt, user_payload, max_bytes=22_000, extra_suffix=suffix)
            try:
                res = asyncio.run(client.chat(messages, task_label=f"video_storyboard_try{sb_try + 1}"))
            except WorkflowError as exc:
                exc.usage_records = [*usage_records, *client.usage_records]
                raise
            finally:
                usage_records.extend(client.usage_records)
                client.usage_records.clear()
            raw = str(res.content or "").strip()
            try:
                parsed = extract_json_object(raw)
            except Exception as exc:
                err_detail = _format_json_parse_error(raw, exc)
                if sb_try == 0:
                    validation_err_text = (
                        f"JSON 语法解析失败：{err_detail}。"
                        "请输出严格合法的 JSON，字符串内部引号请统一改用中文「」且不要出现尾逗号或注释。"
                    )
                    continue
                raise WorkflowError(
                    f"模型返回的电影分镜 JSON 无法解析，请重试。（{err_detail}）",
                    status_code=502,
                    code="STORYBOARD_PARSE_ERROR",
                    usage_records=usage_records,
                ) from exc

            raw_segs = parsed.get("segments") if isinstance(parsed, dict) else parsed
            shared_motif_spec = str(parsed.get("sharedMotifSpec") or "").strip()[:300] if isinstance(parsed, dict) else ""
            if shared_motif_spec and shared_motif_spec not in visual_bible:
                visual_bible = f"{visual_bible}\n跨段共享主角规范：{shared_motif_spec}".strip() if visual_bible else f"跨段共享主角规范：{shared_motif_spec}"
            fell_back_to_scenes = False
            if not isinstance(raw_segs, list) or not raw_segs:
                raw_segs = parsed.get("scenes") if isinstance(parsed, dict) else []
                fell_back_to_scenes = True
            if not isinstance(raw_segs, list) or not raw_segs:
                raise WorkflowError("模型未返回有效的电影段落分镜，请重试。", status_code=502, code="STORYBOARD_EMPTY", usage_records=usage_records)
            normalized = _normalize_cinema_segments(
                raw_segs,
                knowledge_mode=str(state.get("knowledge_mode") or "NONE"),
                visual_mode=vmode,
                concept_metaphors=metaphors,
            )
            if not normalized or (fell_back_to_scenes and not any(s.get("subtitles") for s in normalized)):
                raise WorkflowError(
                    "模型返回的分镜缺少连续电影字幕数组（subtitles），请重试。",
                    status_code=502,
                    code="STORYBOARD_EMPTY",
                    usage_records=usage_records,
                )
            errs = validate_cinema_storyboard(normalized)
            if not errs:
                break
            validation_err_text = "；".join(errs)

        out_state: StoryboardState = {
            "scenes": normalized,
            "visual_bible": visual_bible,
            "world_preset": world_preset,
            "usage_records": usage_records,
        }
        if errs:
            out_state["validation_warnings"] = errs
        return out_state

    def layer2_timing(state: StoryboardState) -> StoryboardState:
        audio_mode = state.get("audio_mode") or "cinema_sfx"
        bgm = get_bgm_info(state.get("bgm_id"))
        bpm = int(state.get("bgm_bpm") or bgm["bpm"])
        beat_offset_ms = int(state.get("bgm_beat_offset_ms") if state.get("bgm_beat_offset_ms") is not None else bgm["beatOffsetMs"])
        beat_sec = 60.0 / max(40, min(240, bpm))
        do_tts = audio_mode == "narrated" and bool(state.get("synthesize_tts"))
        warnings = list(state.get("validation_warnings") or [])

        timed_scenes: list[dict[str, Any]] = []
        for idx, s in enumerate(state["scenes"], start=1):
            item = dict(s)
            audio_words: list[dict[str, Any]] = []
            audio_url = ""
            tts_ok = False
            if do_tts:
                tts_ok, dur_sec, audio_words, audio_url, warn = apply_narration_to_scene(
                    item, scene_index=idx, voice_id=str(state.get("voice_id") or "zh-CN-XiaoxiaoNeural"),
                    user_id=state.get("user_id"), project_id=str(state.get("project_id") or ""), beat_sec=beat_sec,
                )
                if warn:
                    warnings.append(f"第 {idx} 段：{warn}")
            subs = item.get("subtitles") or []
            if not tts_ok:
                if audio_mode == "beat_sync" and not (subs and item.get("durationSec")):
                    beat_count = max(4, min(64, int(item.get("beatCount") or 8)))
                    dur_sec = round(beat_count * beat_sec, 3)
                    item["beatCount"] = beat_count
                else:
                    max_end = max((_safe_float(x.get("endSec"), 0.0) for x in subs if isinstance(x, dict)), default=0.0)
                    base_dur = _safe_float(item.get("durationSec"), 0.0)
                    dur_sec = round(max(base_dur, max_end) if base_dur > 0 else max(14.0, max_end + 0.4), 3)
                    item["beatCount"] = max(4, int(round(dur_sec / beat_sec)))
            item["durationSec"] = dur_sec
            item["audioDurationMs"] = int(round(dur_sec * 1000))
            item["beats"] = compute_scene_beats(dur_sec, bpm, beat_offset_ms)
            item["audioWords"] = audio_words
            item["audioUrl"] = audio_url
            item["audioPath"] = ""
            if subs:
                item["sampleTimes"] = compute_cinema_sample_times(subs, dur_sec)
            timed_scenes.append(item)

        return {"scenes": timed_scenes, **({"validation_warnings": warnings} if warnings else {})}

    graph = StateGraph(StoryboardState)
    graph.add_node("layer0_facts", layer0_facts)
    graph.add_node("layer1a_concepts_and_metaphors", layer1a_concepts_and_metaphors)
    graph.add_node("layer1b_storyboard", layer1b_storyboard)
    graph.add_node("layer2_timing", layer2_timing)
    graph.add_edge(START, "layer0_facts")
    graph.add_edge("layer0_facts", "layer1a_concepts_and_metaphors")
    graph.add_edge("layer1a_concepts_and_metaphors", "layer1b_storyboard")
    graph.add_edge("layer1b_storyboard", "layer2_timing")
    graph.add_edge("layer2_timing", END)
    return graph.compile()


def refresh_scene_timing(
    *,
    audio_mode: str,
    narration: str = "",
    beat_count: int = 8,
    bgm_bpm: int = 120,
    bgm_beat_offset_ms: int = 0,
    subtitles: list[dict[str, Any]] | None = None,
    duration_sec: float | None = None,
    user_id: int | None = None,
    project_id: str = "",
    scene_id: str = "",
    voice_id: str = "zh-CN-XiaoxiaoNeural",
    synthesize_tts: bool = False,
) -> dict[str, Any]:
    """Recomputes single-scene timing after subtitle/beat/voice edits (with optional edge-tts alignment)."""
    bpm = max(40, min(240, int(bgm_bpm or 120)))
    offset_ms = max(0, int(bgm_beat_offset_ms or 0))
    beat_sec = 60.0 / bpm
    subs = list(subtitles or [])
    if audio_mode == "narrated" and synthesize_tts:
        tts_res = synthesize_and_store_scene_narration(
            subtitles=subs, narration=narration, voice_id=voice_id,
            user_id=user_id, project_id=project_id, scene_tag=scene_id or "scene",
        )
        if tts_res.get("ok"):
            aligned_subs = list(tts_res.get("subtitles") or subs)
            dur = round(float(tts_res["durationSec"]), 3)
            return {
                "beatCount": max(4, int(round(dur / beat_sec))), "durationSec": dur,
                "audioDurationMs": int(round(dur * 1000)), "beats": compute_scene_beats(dur, bpm, offset_ms),
                "subtitles": aligned_subs, "sampleTimes": compute_cinema_sample_times(aligned_subs, dur) if aligned_subs else [],
                "audioWords": list(tts_res.get("audioWords") or []), "audioUrl": str(tts_res.get("audioUrl") or ""), "audioPath": "",
            }
        tts_warn = str(tts_res.get("warning") or "")
    else:
        tts_warn = ""
    if audio_mode == "beat_sync" and not subs:
        bc = max(4, min(64, int(beat_count or 8)))
        dur_sec = round(bc * beat_sec, 3)
        return {
            "beatCount": bc,
            "durationSec": dur_sec,
            "audioDurationMs": int(round(dur_sec * 1000)),
            "beats": compute_scene_beats(dur_sec, bpm, offset_ms),
            "audioWords": [],
            "audioUrl": "",
            "audioPath": "",
        }
    max_end = max((_safe_float(s.get("endSec"), 0.0) for s in subs if isinstance(s, dict)), default=0.0)
    base_dur = _safe_float(duration_sec, 0.0)
    dur = round(base_dur, 3) if (base_dur >= max_end and base_dur >= 4.0) else round(max(4.0, base_dur, max_end + 0.4), 3)
    res: dict[str, Any] = {
        "beatCount": max(4, int(round(dur / beat_sec))),
        "durationSec": dur,
        "audioDurationMs": int(round(dur * 1000)),
        "beats": compute_scene_beats(dur, bpm, offset_ms),
        "sampleTimes": compute_cinema_sample_times(subs, dur) if subs else [],
        "audioWords": [],
        "audioUrl": "",
        "audioPath": "",
    }
    if tts_warn:
        res["ttsWarning"] = tts_warn
    return res


def run_concepts_pipeline(
    *,
    topic: str,
    knowledge_mode: str,
    content_track: str = "auto",
    visual_mode: str = "auto",
    aspect_ratio: str = "16:9",
    reference_text: str = "",
    user_id: int | None = None,
    kb_sources: list[dict[str, Any]] | None = None,
    style_name: str = "",
    world_preset: str = "",
    direction_hint: str = "",
    current_plan: dict[str, Any] | None = None,
    avoid_metaphors: list[str] | None = None,
    locked_metaphors: list[dict[str, Any]] | None = None,
    regenerate_attempt: int = 0,
    target_duration_sec: int = 0,
    llm_config: LlmConfig | None = None,
    rag_retriever: RagRetrieverFn | None = None,
) -> dict[str, Any]:
    """Node 0 + Node 1A standalone pipeline for user review/editing of thesis and visual module plan."""
    base_state: StoryboardState = {
        "topic": topic,
        "knowledge_mode": knowledge_mode,
        "content_track": _normalize_content_track(content_track),
        "visual_mode": _normalize_visual_mode(visual_mode),
        "aspect_ratio": "9:16" if str(aspect_ratio or "").strip() == "9:16" else "16:9",
        "reference_text": reference_text,
        "user_id": user_id,
        "kb_sources": kb_sources,
        "style_name": style_name,
        "world_preset": world_preset,
        "direction_hint": direction_hint,
        "current_plan": current_plan,
        "avoid_metaphors": list(avoid_metaphors or []),
        "locked_metaphors": list(locked_metaphors or []),
        "regenerate_attempt": max(0, int(regenerate_attempt or 0)),
        "target_duration_sec": _normalize_target_duration(target_duration_sec),
        "llm_config": llm_config,
        "usage_records": [],
    }
    fact_bundle = _run_layer0_facts(base_state, rag_retriever=rag_retriever)
    base_state["fact_bundle"] = fact_bundle
    concepts = _run_layer1a_concepts(base_state)
    return {
        "factBundle": fact_bundle,
        "worldPreset": concepts.get("world_preset", "nocturne"),
        "recommendedStyleSlug": concepts.get("recommended_style_slug", ""),
        "oneLineThesis": concepts.get("one_line_thesis", ""),
        "ahaMoment": concepts.get("aha_moment", ""),
        "visualBible": concepts.get("visual_bible", ""),
        "conceptMetaphors": concepts.get("concept_metaphors", []),
        "usageRecords": concepts.get("usage_records", []),
    }


def run_storyboard_pipeline(
    *,
    topic: str,
    knowledge_mode: str,
    content_track: str = "auto",
    visual_mode: str = "auto",
    audio_mode: str = "cinema_sfx",
    aspect_ratio: str = "16:9",
    world_preset: str = "",
    concept_metaphors: list[dict[str, Any]] | None = None,
    skip_concepts: bool = False,
    visual_bible: str = "",
    direction_hint: str = "",
    reference_text: str = "",
    user_id: int | None = None,
    project_id: str = "",
    kb_sources: list[dict[str, Any]] | None = None,
    bgm_id: str = "",
    bgm_bpm: int | None = None,
    bgm_beat_offset_ms: int | None = None,
    voice_id: str = "zh-CN-XiaoxiaoNeural",
    scene_count: int = 0,
    target_duration_sec: int = 0,
    synthesize_tts: bool = False,
    style_name: str = "",
    style_meta: dict[str, Any] | None = None,
    llm_config: LlmConfig | None = None,
    rag_retriever: RagRetrieverFn | None = None,
) -> dict[str, Any]:
    norm_audio = str(audio_mode or "cinema_sfx").strip().lower()
    if norm_audio not in VALID_AUDIO_MODES:
        raise WorkflowError("audio_mode 必须为 cinema_sfx、beat_sync、narrated 或 silent。", status_code=400, code="INVALID_AUDIO_MODE")
    bgm = get_bgm_info(bgm_id)
    compiled = _build_storyboard_graph(rag_retriever=rag_retriever)
    final_state = compiled.invoke(
        {
            "topic": topic,
            "knowledge_mode": knowledge_mode,
            "content_track": _normalize_content_track(content_track),
            "visual_mode": _normalize_visual_mode(visual_mode),
            "audio_mode": norm_audio,
            "aspect_ratio": aspect_ratio or "16:9",
            "world_preset": world_preset,
            "concept_metaphors": list(concept_metaphors or []),
            "skip_concepts": bool(skip_concepts),
            "visual_bible": visual_bible,
            "direction_hint": direction_hint,
            "reference_text": reference_text,
            "user_id": user_id,
            "project_id": project_id,
            "kb_sources": kb_sources,
            "bgm_id": bgm["id"],
            "bgm_bpm": int(bgm_bpm or bgm["bpm"]),
            "bgm_beat_offset_ms": int(bgm_beat_offset_ms if bgm_beat_offset_ms is not None else bgm["beatOffsetMs"]),
            "voice_id": voice_id,
            "scene_count": max(0, min(MAX_SCENES, int(scene_count or 0))),
            "target_duration_sec": _normalize_target_duration(target_duration_sec),
            "synthesize_tts": synthesize_tts,
            "style_name": style_name,
            "style_meta": style_meta or {},
            "llm_config": llm_config,
            "usage_records": [],
        }
    )
    return {
        "factBundle": final_state["fact_bundle"],
        "worldPreset": final_state.get("world_preset", world_preset or "nocturne"),
        "recommendedStyleSlug": final_state.get("recommended_style_slug", ""),
        "oneLineThesis": final_state.get("one_line_thesis", ""),
        "ahaMoment": final_state.get("aha_moment", ""),
        "visualBible": final_state.get("visual_bible", ""),
        "conceptMetaphors": final_state.get("concept_metaphors", []),
        "scenes": final_state["scenes"],
        "validationWarnings": final_state.get("validation_warnings", []),
        "bgm": {
            "id": bgm["id"],
            "bpm": int(bgm_bpm or bgm["bpm"]),
            "beatOffsetMs": int(bgm_beat_offset_ms if bgm_beat_offset_ms is not None else bgm["beatOffsetMs"]),
        },
        "usageRecords": final_state.get("usage_records", []),
    }
