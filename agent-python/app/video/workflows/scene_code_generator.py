from __future__ import annotations

import asyncio
import re
from typing import Any

from app.llm.client import AsyncLlmClient, WorkflowError
from app.video.workflows.cue_blocks import (
    build_locked_cue_context,
    extract_updated_cue_blocks,
    normalize_generated_cue_document,
    parse_cue_document,
    splice_locked_cue_blocks,
)
from app.video.workflows.scene_code_patch import (
    _SR_MARKER_RE,
    _THINK_BLOCK_RE,
    _apply_search_replace_blocks,
    _extract_html_code_block,
    _resolve_effective_visual_mode,
    _resolve_theme_tone,
    decode_html_unicode_escapes,
)
from app.video.workflows.scene_code_prompts import (
    _fit_scene_messages_to_byte_budget,
    build_locked_cue_system_prompt,
    build_partial_edit_rules,
    build_scene_system_prompt,
    is_layout_fix_instruction,
)
from app.video.workflows.scene_templates import generate_deterministic_cinema_16x9_code
from app.video.workflows.shot_recipes import build_scene_recipe_rule


def _generate_locked_cue_code(
    state: dict[str, Any],
    attempt: int,
    usage_records: list[dict[str, Any]],
) -> dict[str, Any] | None:
    selected_cues = list(state.get("selected_cue_indices") or [])
    if not (bool(state.get("locked_cue_mode")) and selected_cues):
        return None
    base_code = str(state.get("existing_code") or "").strip() if attempt == 1 else str(state.get("code") or "").strip()
    doc = parse_cue_document(base_code)
    if doc is None or not all(idx in doc.cues for idx in selected_cues):
        return None

    scene = state["scene"]
    llm_config = state.get("llm_config")
    world_preset = state.get("world_preset") or "nocturne"
    style_md = state["style_markdown"]
    style_meta = state["style_meta"]
    audio_mode = state.get("audio_mode") or "cinema_sfx"
    instruction = state.get("instruction") or ""
    feedback = state.get("feedback") or ""
    s_idx = int(state.get("scene_index") or 0)
    metaphors = list(state.get("concept_metaphors") or [])
    resolved_vm = _resolve_effective_visual_mode(state.get("visual_mode"), scene, metaphors, s_idx)

    if llm_config is not None:
        total_scenes = int(state.get("total_scenes") or 3)
        _, theme_label = _resolve_theme_tone(style_meta, world_preset)
        editable_blocks_text, backdrop_summary = build_locked_cue_context(doc, selected_cues)
        raw_subs = list(scene.get("subtitles") or [])
        target_subs = [
            {"cueIndex": i, **(raw_subs[i] if i < len(raw_subs) and isinstance(raw_subs[i], dict) else {})}
            for i in selected_cues
        ]
        locked_system_prompt = build_locked_cue_system_prompt(selected_cues, build_scene_recipe_rule(resolved_vm))
        locked_brief = {
            "segmentOrder": scene.get("sceneOrder", s_idx + 1),
            "title": scene.get("keyword", ""),
            "durationSec": scene.get("durationSec", 16.0),
            "visualMode": resolved_vm,
            "lockedCueIndices": selected_cues,
            "targetSubtitles": target_subs,
        }
        readonly_bg = f"【持久底轨只读参考（已锁死禁止修改，仅用于避免构图遮挡）】\n{backdrop_summary}" if backdrop_summary else ""
        try:
            chat_messages = _fit_scene_messages_to_byte_budget(
                locked_system_prompt,
                header=f"当前第 {s_idx + 1} / {total_scenes} 连续段 | 分句硬锁精修（仅解锁分句 {selected_cues}） | 画法={resolved_vm} | 主题明暗={theme_label}\n",
                visual_bible="",
                metaphors=[],
                prev_summary=readonly_bg,
                style_md=style_md,
                brief_label="仅需修改的目标分句信息（其他分句已锁定不可动）：\n",
                brief_obj=locked_brief,
                instruction=instruction,
                feedback=feedback,
                existing_code=editable_blocks_text,
                edit_memory_positive=list(state.get("edit_memory_positive") or []),
                edit_memory_negative=list(state.get("edit_memory_negative") or []),
                scene_index=s_idx,
            )
        except WorkflowError as exc:
            exc.usage_records = [*usage_records, *(exc.usage_records or [])]
            raise
        client = AsyncLlmClient(llm_config)
        try:
            res = asyncio.run(client.chat_stream(chat_messages, task_label=f"video_scene_code_cue_try{attempt}"))
        except WorkflowError as exc:
            exc.usage_records = [*usage_records, *client.usage_records]
            raise
        finally:
            usage_records.extend(client.usage_records)
        cleaned = _THINK_BLOCK_RE.sub("", str(res.content or "")).strip()
        updated_blocks, extract_err = extract_updated_cue_blocks(cleaned, selected_cues)
        if extract_err:
            return {
                "attempt": attempt,
                "code": base_code,
                "patch_error": extract_err,
                "patch_retries": int(state.get("patch_retries") or 0) + 1,
                "force_whole_output": False,
                "feedback": extract_err,
                "usage_records": usage_records,
            }
        spliced, splice_err = splice_locked_cue_blocks(base_code, updated_blocks, selected_cues)
        if splice_err or spliced is None:
            return {
                "attempt": attempt,
                "code": base_code,
                "patch_error": splice_err or "分句硬锁拼装失败",
                "patch_retries": int(state.get("patch_retries") or 0) + 1,
                "force_whole_output": False,
                "feedback": splice_err or "分句硬锁拼装失败",
                "usage_records": usage_records,
            }
        return {"attempt": attempt, "code": spliced, "patch_error": "", "force_whole_output": False, "usage_records": usage_records}

    fresh_doc_code = generate_deterministic_cinema_16x9_code(
        scene=scene,
        style_meta=style_meta,
        world_preset=world_preset,
        audio_mode=audio_mode,
        scene_index=s_idx,
        instruction=f"{instruction} {feedback}".strip(),
        content_track=str(state.get("content_track") or "auto"),
        visual_mode=resolved_vm,
    )
    fresh_doc = parse_cue_document(fresh_doc_code)
    if fresh_doc is not None and all(idx in fresh_doc.cues for idx in selected_cues):
        note_tag = re.sub(r"[\"'<>`\\]", "", instruction.strip())[:48]
        upd = {}
        for idx in selected_cues:
            inner = fresh_doc.cues[idx].inner
            if note_tag:
                inner = re.sub(
                    rf'(<section\b[^>]*data-ordo-cue="{idx}"[^>]*)>',
                    lambda m, _tag=note_tag: f'{m.group(1)} data-ordo-tuned="{_tag}">',
                    inner,
                    count=1,
                )
            upd[idx] = inner
        spliced, splice_err = splice_locked_cue_blocks(base_code, upd, selected_cues)
        if spliced is not None and not splice_err:
            return {"attempt": attempt, "code": spliced, "patch_error": "", "usage_records": usage_records}
    return None


def generate_scene_code_step(state: dict[str, Any]) -> dict[str, Any]:
    attempt = int(state.get("attempt") or 0) + 1
    usage_records = list(state.get("usage_records") or [])
    locked_result = _generate_locked_cue_code(state, attempt, usage_records)
    if locked_result is not None:
        return locked_result

    scene = state["scene"]
    llm_config = state.get("llm_config")
    world_preset = state.get("world_preset") or "nocturne"
    style_md = state["style_markdown"]
    style_meta = state["style_meta"]
    audio_mode = state.get("audio_mode") or "cinema_sfx"
    instruction = state.get("instruction") or ""
    feedback = state.get("feedback") or ""
    selected_cues = list(state.get("selected_cue_indices") or [])
    legacy_cue_lock = bool(state.get("legacy_cue_lock"))
    s_idx = int(state.get("scene_index") or 0)
    metaphors = list(state.get("concept_metaphors") or [])
    resolved_vm = _resolve_effective_visual_mode(state.get("visual_mode"), scene, metaphors, s_idx)

    if llm_config is not None:
        total_scenes = int(state.get("total_scenes") or 3)
        base_code = str(state.get("existing_code") or "").strip() if attempt == 1 else str(state.get("code") or "").strip()
        force_whole = bool(state.get("force_whole_output"))
        is_partial_intent = bool(base_code and (instruction.strip() or feedback.strip()))
        is_layout_fix = bool(is_partial_intent and not legacy_cue_lock and is_layout_fix_instruction(instruction, feedback))
        partial_rules = build_partial_edit_rules(
            is_partial_intent=is_partial_intent,
            legacy_cue_lock=legacy_cue_lock,
            is_layout_fix_intent=is_layout_fix,
            force_whole=force_whole,
            scene=scene,
            selected_cues=selected_cues,
        )
        _, theme_label = _resolve_theme_tone(style_meta, world_preset)
        base_system_prompt = build_scene_system_prompt(build_scene_recipe_rule(resolved_vm))
        segment_brief = {
            "segmentOrder": scene.get("sceneOrder", s_idx + 1),
            "title": scene.get("keyword", ""),
            "durationSec": scene.get("durationSec", 16.0),
            "visualMode": resolved_vm,
            "visualStage": scene.get("visualIntent", ""),
            "subtitles": list(scene.get("subtitles") or [])[:8],
        }
        try:
            chat_messages = _fit_scene_messages_to_byte_budget(
                base_system_prompt + partial_rules,
                header=f"当前第 {s_idx + 1} / {total_scenes} 连续段 | 画法={resolved_vm} | 主题明暗={theme_label}（严禁空心卡片与写死底色） | 音频={audio_mode}\n",
                visual_bible=str(state.get("visual_bible") or "").strip(),
                metaphors=metaphors,
                prev_summary=str(state.get("prev_scene_summary") or "").strip(),
                style_md=style_md,
                brief_label="本段导演分镜（底部字幕已由引擎托管，请围绕 subtitles 时间轴用指定画法全力演活上方 80% 舞台）：\n",
                brief_obj=segment_brief,
                instruction=instruction,
                feedback=feedback,
                existing_code=base_code if is_partial_intent else "",
                edit_memory_positive=list(state.get("edit_memory_positive") or []),
                edit_memory_negative=list(state.get("edit_memory_negative") or []),
                scene_index=s_idx,
            )
        except WorkflowError as exc:
            exc.usage_records = [*usage_records, *(exc.usage_records or [])]
            raise
        used_existing = is_partial_intent and ("<existing_code>" in chat_messages[1]["content"])
        if is_partial_intent and not used_existing:
            chat_messages[0]["content"] = base_system_prompt

        client = AsyncLlmClient(llm_config)
        try:
            res = asyncio.run(client.chat_stream(chat_messages, task_label=f"video_scene_code_try{attempt}"))
        except WorkflowError as exc:
            exc.usage_records = [*usage_records, *client.usage_records]
            raise
        finally:
            usage_records.extend(client.usage_records)
        cleaned = _THINK_BLOCK_RE.sub("", str(res.content or "")).strip()
        if used_existing and not force_whole and _SR_MARKER_RE.search(cleaned):
            patched, patch_err = _apply_search_replace_blocks(base_code, cleaned)
            if patched is not None:
                return {"attempt": attempt, "code": decode_html_unicode_escapes(patched), "patch_error": "", "force_whole_output": False, "usage_records": usage_records}
            return {
                "attempt": attempt,
                "code": base_code,
                "patch_error": patch_err,
                "patch_retries": int(state.get("patch_retries") or 0) + 1,
                "force_whole_output": True,
                "feedback": patch_err,
                "usage_records": usage_records,
            }
        if used_existing and legacy_cue_lock and not force_whole:
            lock_err = "旧片段锁区模式必须输出 SEARCH/REPLACE 精确补丁块，已拦截整段重写。"
            return {
                "attempt": attempt,
                "code": base_code,
                "patch_error": lock_err,
                "patch_retries": int(state.get("patch_retries") or 0) + 1,
                "force_whole_output": True,
                "feedback": lock_err,
                "usage_records": usage_records,
            }
        code = decode_html_unicode_escapes(normalize_generated_cue_document(_extract_html_code_block(cleaned)))
        return {"attempt": attempt, "code": code, "patch_error": "", "force_whole_output": force_whole, "usage_records": usage_records}

    code = generate_deterministic_cinema_16x9_code(
        scene=scene,
        style_meta=style_meta,
        world_preset=world_preset,
        audio_mode=audio_mode,
        scene_index=s_idx,
        instruction=f"{instruction} {feedback}".strip(),
        content_track=str(state.get("content_track") or "auto"),
        visual_mode=resolved_vm,
    )
    return {"attempt": attempt, "code": code, "usage_records": usage_records}
