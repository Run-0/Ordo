from __future__ import annotations

import re
from typing import Any

from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES
from app.video.workflows.storyboard_json import (
    MAX_SCENES,
    VALID_CAMERA_MOVES,
    VALID_DRAW_MODES,
    _normalize_visual_mode,
    _safe_float,
)


def _extract_keyword(text: str, fallback: str = "核心要点") -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return fallback
    first = re.split(r"[。！？；;\n]", clean)[0].strip()
    return first[:22] if first else fallback


def _default_shot_type(idx_zero: int, total: int) -> str:
    if idx_zero == 0:
        return "hook_title"
    if idx_zero == total - 1:
        return "finale_punch"
    cycle = ("hero_demo", "split_compare", "data_reveal")
    return cycle[(idx_zero - 1) % len(cycle)]


def _default_camera_move(idx_zero: int) -> str:
    return VALID_CAMERA_MOVES[idx_zero % len(VALID_CAMERA_MOVES)]


def _infer_world_preset(topic: str, style_name: str = "", explicit: str = "") -> str:
    if explicit in ("nocturne", "fable"):
        return explicit
    if any(k in style_name for k in ("寓言", "暖纸", "纸感", "苹果", "纯白", "薄荷", "浅绿", "清新")):
        return "fable"
    if any(k in style_name for k in ("夜曲", "暗调", "深空", "蓝图", "海报", "胶片", "黑")):
        return "nocturne"
    if any(k in topic for k in ("心理", "偏差", "行为", "实验", "人性", "认知", "社交", "习惯", "寓言", "故事", "历史", "苹果", "极简", "效率")):
        return "fable"
    return "nocturne"


def compute_cinema_sample_times(subtitles: list[dict[str, Any]], duration_sec: float) -> list[float]:
    """Computes up to 6 keyframe timestamps covering non-blank subtitle peaks & >=2.0s silent reveal gaps."""
    dur = max(2.0, _safe_float(duration_sec, 14.0))
    candidates: list[float] = []
    ordered = sorted(
        [s for s in (subtitles or []) if isinstance(s, dict)],
        key=lambda x: _safe_float(x.get("startSec"), 0.0),
    )
    prev_end = 0.0
    for sub in ordered:
        start = max(0.0, _safe_float(sub.get("startSec"), 0.0))
        end = min(dur, _safe_float(sub.get("endSec"), start + 3.0))
        if start - prev_end >= 2.0:
            candidates.append(round(prev_end + (start - prev_end) * 0.5, 2))
        if sub.get("mode") != "center_blank" and sub.get("drawMode") != "blank":
            candidates.append(round(start + (end - start) * 0.65, 2))
        elif not candidates:
            candidates.append(round(start + (end - start) * 0.55, 2))
        prev_end = max(prev_end, end)

    if dur - prev_end >= 2.0:
        candidates.append(round(prev_end + (dur - prev_end) * 0.5, 2))

    dedup: list[float] = []
    for ts in sorted(candidates):
        clamped = round(max(0.15, min(dur - 0.15, ts)), 2)
        if not dedup or abs(clamped - dedup[-1]) >= 0.45:
            dedup.append(clamped)

    if len(dedup) < 6:
        fallback_fracs = (0.12, 0.28, 0.45, 0.62, 0.78, 0.92)
        for frac in fallback_fracs:
            if len(dedup) >= 6:
                break
            cand = round(max(0.15, min(dur - 0.15, dur * frac)), 2)
            if all(abs(cand - x) >= 0.35 for x in dedup):
                dedup.append(cand)
        dedup.sort()

    if len(dedup) > 6:
        step = (len(dedup) - 1) / 5.0
        dedup = [dedup[round(i * step)] for i in range(6)]

    return dedup[:6]


def validate_cinema_storyboard(segments: list[dict[str, Any]]) -> list[str]:
    """Deterministic static gate ensuring continuous motion-graphics segments with enough pacing."""
    errors: list[str] = []
    if not segments:
        return ["未产出任何连续信息动效段落"]
    for idx, seg in enumerate(segments, start=1):
        subs = seg.get("subtitles") or []
        dur = _safe_float(seg.get("durationSec"), 0.0)
        if not isinstance(subs, list) or len(subs) < 2:
            errors.append(f"第 {idx} 段字幕句数不足（须 >= 2 句连续演进）")
        if dur < 10.0:
            errors.append(f"第 {idx} 段时长过短（{dur:.1f}s < 10s），禁止 3-4 秒硬切")
    return errors


def _normalize_current_plan(raw_plan: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(raw_plan, dict):
        return None
    raw_cards = raw_plan.get("conceptMetaphors")
    cards: list[dict[str, Any]] = []
    if isinstance(raw_cards, list):
        for item in raw_cards[:MAX_SCENES]:
            if not isinstance(item, dict):
                continue
            concept = str(item.get("concept") or "").strip()[:40]
            everyday = str(item.get("everydayMetaphor") or "").strip()[:60]
            if not concept and not everyday:
                continue
            entry: dict[str, Any] = {
                "concept": concept,
                "everydayMetaphor": everyday,
                "visualAnchor": str(item.get("visualAnchor") or "").strip()[:100],
                "whyItClicks": str(item.get("whyItClicks") or "").strip()[:120],
                "locked": bool(item.get("locked")),
            }
            vmode = str(item.get("visualMode") or "").strip().lower()
            if vmode in CONCRETE_VISUAL_MODES:
                entry["visualMode"] = vmode
            cards.append(entry)
    if not cards:
        return None
    out: dict[str, Any] = {"conceptMetaphors": cards}
    thesis = str(raw_plan.get("oneLineThesis") or "").strip()[:60]
    aha = str(raw_plan.get("ahaMoment") or "").strip()[:140]
    bible = str(raw_plan.get("visualBible") or "").strip()[:300]
    if thesis:
        out["oneLineThesis"] = thesis
    if aha:
        out["ahaMoment"] = aha
    if bible:
        out["visualBible"] = bible
    return out


def _normalize_locked_metaphors(raw_locked: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in (raw_locked or [])[:MAX_SCENES]:
        if not isinstance(item, dict):
            continue
        concept = str(item.get("concept") or "").strip()[:40]
        everyday = str(item.get("everydayMetaphor") or "").strip()[:60]
        anchor = str(item.get("visualAnchor") or "").strip()[:100]
        why = str(item.get("whyItClicks") or "").strip()[:120]
        vmode = str(item.get("visualMode") or "").strip().lower()
        if not concept and not everyday:
            continue
        entry: dict[str, Any] = {
            "concept": concept,
            "everydayMetaphor": everyday,
            "visualAnchor": anchor,
            "whyItClicks": why,
            "locked": True,
        }
        if vmode in CONCRETE_VISUAL_MODES:
            entry["visualMode"] = vmode
        out.append(entry)
    return out


def _merge_locked_metaphors(
    locked: list[dict[str, Any]],
    generated: list[dict[str, Any]],
    *,
    limit: int = MAX_SCENES,
) -> list[dict[str, Any]]:
    if not locked:
        return generated[:limit]
    merged: list[dict[str, Any]] = [dict(x) for x in locked[:limit]]
    seen_keys = {
        (str(x.get("concept") or "").strip().lower(), str(x.get("everydayMetaphor") or "").strip().lower())
        for x in merged
    }
    seen_concepts = {str(x.get("concept") or "").strip().lower() for x in merged if str(x.get("concept") or "").strip()}
    for item in generated:
        if len(merged) >= limit:
            break
        c_key = str(item.get("concept") or "").strip().lower()
        m_key = str(item.get("everydayMetaphor") or "").strip().lower()
        if (c_key, m_key) in seen_keys or (c_key and c_key in seen_concepts):
            continue
        merged.append({**item, "locked": False})
        seen_keys.add((c_key, m_key))
        if c_key:
            seen_concepts.add(c_key)
    return merged


def _normalize_cinema_segments(
    raw_segments: list[Any],
    *,
    knowledge_mode: str,
    visual_mode: str = "auto",
    concept_metaphors: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    verify_tag = "知识库证据已关联" if knowledge_mode == "KB" else "公开通识/待核实"
    locked_vmode = _normalize_visual_mode(visual_mode)
    metaphors_list = list(concept_metaphors or [])
    normalized: list[dict[str, Any]] = []
    total_n = min(MAX_SCENES, max(1, len(raw_segments)))

    def _seg_sort_key(pair: tuple[int, Any]) -> tuple[int, int]:
        idx0, seg = pair
        if isinstance(seg, dict) and seg.get("segmentOrder") is not None:
            try:
                return (0, int(seg["segmentOrder"]))
            except (TypeError, ValueError):
                pass
        return (1, idx0)

    ordered_segs = [seg for _, seg in sorted(enumerate(raw_segments), key=_seg_sort_key)]
    for idx, seg in enumerate(ordered_segs[:MAX_SCENES], start=1):
        if not isinstance(seg, dict):
            continue
        raw_subs = seg.get("subtitles") or []
        subs: list[dict[str, Any]] = []
        cursor = 0.2
        if isinstance(raw_subs, list):
            for s in raw_subs[:8]:
                if not isinstance(s, dict):
                    continue
                text = str(s.get("text") or "").strip()[:48]
                if not text:
                    continue
                start_sec = round(max(0.0, _safe_float(s.get("startSec"), cursor)), 2)
                end_sec = round(_safe_float(s.get("endSec"), start_sec + 3.4), 2)
                if end_sec <= start_sec + 0.6:
                    end_sec = round(start_sec + 3.0, 2)
                raw_draw = str(s.get("drawMode") or "concrete_action").strip().lower()
                draw_mode = raw_draw if raw_draw in VALID_DRAW_MODES else "concrete_action"
                raw_mode = str(s.get("mode") or ("center_blank" if draw_mode == "blank" else "bottom")).strip().lower()
                mode = "center_blank" if raw_mode == "center_blank" else "bottom"
                raw_cam_preset = str(s.get("cameraPreset") or "auto").strip().lower()
                cam_preset = raw_cam_preset if raw_cam_preset in (
                    "auto", "slow_push", "slow_pull", "drift_left", "drift_right",
                    "focus_pull", "beat_pulse", "handheld_calm", "static",
                ) else "auto"
                raw_cue_trans = str(s.get("cueTransition") or "blur_dissolve").strip().lower()
                cue_trans = raw_cue_trans if raw_cue_trans in (
                    "blur_dissolve", "soft_slide", "zoom_through", "cut",
                ) else "blur_dissolve"
                subs.append(
                    {
                        "index": len(subs) + 1,
                        "startSec": start_sec,
                        "endSec": end_sec,
                        "text": text,
                        "mode": mode,
                        "drawMode": draw_mode,
                        "subject": str(s.get("subject") or "")[:64],
                        "verb": str(s.get("verb") or "")[:120],
                        "camera": str(s.get("camera") or "稳态推进")[:64],
                        "cameraPreset": cam_preset,
                        "cueTransition": cue_trans,
                        "sfxHint": str(s.get("sfxHint") or "click")[:40],
                    }
                )
                cursor = round(end_sec + 0.4, 2)

        last_end = max((s["endSec"] for s in subs), default=12.0)
        dur = round(max(10.0, min(32.0, _safe_float(seg.get("durationSec"), last_end + 0.8))), 2)
        if dur < last_end + 0.4:
            dur = round(min(34.0, last_end + 0.6), 2)
        if subs:
            subs.sort(key=lambda item: float(item.get("startSec") or 0.0))
            max_end = max(float(item.get("endSec") or 0.0) for item in subs)
            if max_end > dur and max_end > 0:
                scale = dur / max_end
                prev_end = 0.0
                for item in subs:
                    s_val = round(max(prev_end, min(dur, float(item.get("startSec") or 0.0) * scale)), 2)
                    e_val = round(max(s_val, min(dur, float(item.get("endSec") or 0.0) * scale)), 2)
                    item["startSec"] = s_val
                    item["endSec"] = e_val
                    prev_end = e_val
            for idx_s in range(len(subs)):
                subs[idx_s]["index"] = idx_s + 1
                if idx_s < len(subs) - 1:
                    next_start = float(subs[idx_s + 1].get("startSec") or 0.0)
                    if next_start > float(subs[idx_s].get("endSec") or 0.0):
                        subs[idx_s]["endSec"] = round(next_start, 2)
                else:
                    if dur > float(subs[idx_s].get("endSec") or 0.0):
                        subs[idx_s]["endSec"] = round(dur, 2)

        sample_times = compute_cinema_sample_times(subs, dur)
        raw_seg_vmode = str(seg.get("visualMode") or "").strip().lower()
        meta_vm = (
            str(metaphors_list[idx - 1].get("visualMode") or "").strip().lower()
            if 0 <= idx - 1 < len(metaphors_list) and isinstance(metaphors_list[idx - 1], dict)
            else ""
        )
        eff_vmode = (
            locked_vmode if locked_vmode in CONCRETE_VISUAL_MODES
            else (
                raw_seg_vmode if raw_seg_vmode in CONCRETE_VISUAL_MODES
                else (meta_vm if meta_vm in CONCRETE_VISUAL_MODES else "")
            )
        )
        dominant_draw = (
            eff_vmode
            if eff_vmode in CONCRETE_VISUAL_MODES
            else next((s["drawMode"] for s in subs if s["drawMode"] != "blank"), "concrete_action")
        )
        raw_cite = str(seg.get("citation") or "").strip()[:32]
        if raw_cite == verify_tag:
            raw_cite = ""

        normalized.append(
            {
                "sceneOrder": idx,
                "shotType": _default_shot_type(idx - 1, total_n),
                "cameraMove": "pull_out" if idx == 1 else "push_in",
                "drawMode": dominant_draw,
                "visualMode": eff_vmode,
                "stepTag": f"PART {idx:02d}",
                "badge": f"第 {idx} 段 · 连续镜头",
                "keyword": str(seg.get("title") or seg.get("keyword") or f"第 {idx} 段")[:24],
                "narration": " ".join(s["text"] for s in subs)[:120],
                "visualIntent": str(seg.get("visualStage") or seg.get("visualIntent") or "统一连续舞台")[:220],
                "transitionHint": "段首尾 0.35s 柔和黑场淡入淡出",
                "durationSec": dur,
                "subtitles": subs,
                "sampleTimes": sample_times,
                "evidenceIds": list(seg.get("evidenceIds") or []),
                "citation": raw_cite,
                "factVerificationTag": verify_tag,
                "beatCount": max(8, int(round(dur * 2))),
            }
        )
    return normalized
