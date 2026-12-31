from __future__ import annotations

import asyncio
import base64
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.video.renderer_client import RenderWorkerError, SkiaRenderClient
from app.video.storage import get_video_tmp_dir
from app.video.styles.builtins import get_builtin_style
from app.video.workflows.cue_blocks import normalize_cue_indices, resolve_cue_sample_times
from app.video.workflows.scene_code_patch import _resolve_dimensions, _resolve_focus_sample_times
from app.video.workflows.scene_code_prompts import _trim_sub_brief_to_budget
from app.video.workflows.storyboard_graph import _safe_float, extract_json_object

VlmReviewFn = Callable[[Path, str, dict[str, Any]], dict[str, Any]]


def _encode_vlm_sheet_data_url(contact_sheet_path: Path) -> str:
    """Encodes VLM contact sheet as a data URL, transcoding legacy >900KB PNGs via ffmpeg to JPEG."""
    raw = contact_sheet_path.read_bytes()
    suffix = contact_sheet_path.suffix.lower()
    mime = "image/jpeg" if suffix in (".jpg", ".jpeg") else "image/png"

    if mime != "image/jpeg" and len(raw) > 900_000:
        from app.video.audio.mux import resolve_ffmpeg_bin

        ffmpeg_bin = resolve_ffmpeg_bin()
        if ffmpeg_bin:
            try:
                proc = subprocess.run(
                    [
                        ffmpeg_bin,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-y",
                        "-i",
                        str(contact_sheet_path),
                        "-frames:v",
                        "1",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "mjpeg",
                        "-q:v",
                        "4",
                        "pipe:1",
                    ],
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
                if proc.returncode == 0 and len(proc.stdout) > 1000 and len(proc.stdout) < len(raw):
                    raw = proc.stdout
                    mime = "image/jpeg"
            except Exception:
                pass

    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _default_vlm_review(
    contact_sheet_path: Path,
    style_markdown: str,
    scene: dict[str, Any],
    vlm_config: LlmConfig | None,
    *,
    is_blind_16x9: bool = True,
    aspect_ratio: str = "16:9",
) -> dict[str, Any]:
    """
    Level 2 VLM review: 6-frame cinema contact sheet audit for both 16:9 and 9:16.
    Zero-cost pass-through when `vlm_config` is not configured.
    """
    if vlm_config is None or not contact_sheet_path.exists():
        return {
            "enabled": False,
            "passed": True,
            "severity": "none",
            "defects": [],
            "notes": ["未配置视觉审片模型，建议人工抽查 6 帧关键帧拼图后决定是否重写"],
        }

    data_url = _encode_vlm_sheet_data_url(contact_sheet_path)
    is_portrait = str(aspect_ratio or "16:9").strip() == "9:16"
    use_six_frame = is_blind_16x9 or is_portrait
    try:
        client = AsyncLlmClient(vlm_config)
        if use_six_frame:
            anchor_desc = (
                "蓝虚线为 x=72/540/1008 与 y=760 中心线，红虚线为 y=1536 底部字幕与手机安全警戒线"
                if is_portrait
                else "蓝虚线为 x=220/960/1700 与 y=420 中心线，红虚线为 y=840 底部字幕警戒线"
            )
            sub_y_limit = "y <= 1536" if is_portrait else "y <= 840"
            dim_title = "9:16 竖屏" if is_portrait else "16:9 横屏"
            sys_prompt = (
                f"你是 {dim_title} 电影感知识科普短片视觉总监（对标 3Blue1Brown / Vox / #vibe知识大赏），正在做“6 帧拼图审美与可读性审计”。\n"
                f"图中已叠加仅用于审片的极淡坐标锚点参考线（{anchor_desc}），"
                "切勿把参考线误判为画面缺陷，而是借助它们给出精确的坐标与间距修正指令。\n"
                "请看这 6 帧拼图，对照分镜意图严格排查五个核心问题：\n"
                "1. 【审美层级与大留白】构图是否干净有呼吸感、具象图形/数据/光影是否精致？有无拥挤、裁切或廉价空心文字盒子？\n"
                "2. 【可读性与对比度】深浅底上文字与数字对比度是否足够清晰？有无文字互相重叠或超出安全区？\n"
                f"3. 【字幕带隔离】内容主体底边是否控制在 {sub_y_limit} 红虚线以上，不压底部电影字幕？\n"
                "4. 【动效推进】相邻帧之间，图形演进、数值变化、光影粒子或镜头推拉是否清晰可见（非静止画面）？\n"
                "5. 【数据口径角标】若为测算数据，角落是否安静标明口径说明而不喧宾夺主？\n\n"
                "严重度分级与聚焦铁律：\n"
                "- `critical`：仅用于硬伤（文字重叠/裁切/低对比度看不清、严重侵入字幕带、全程完全静止、主体空屏）；存在 `critical` 才设 `passed: false`。\n"
                "- `warn`：仅剩轻微间距或配色润色建议时，直接设 `passed: true` 放行。\n"
                "- `defects` 最多只列 **Top 3 最优先核心问题**。\n\n"
                "严格输出 JSON：\n"
                "{\"passed\": true|false, \"severity\": \"none\"|\"warn\"|\"critical\", "
                "\"defects\": [{\"frame\": \"02\", \"issue\": \"具体排版/审美/可读性问题（<=40字）\", \"fixInstruction\": \"精确坐标/字号/间距/光影修改指令\"}], "
                "\"feedback\": \"汇总给下一轮代码生成的精简修改清单（<=200字）\"}"
            )
            sub_brief = [
                {
                    "t": f"{s.get('startSec', 0)}-{s.get('endSec', 0)}s",
                    "drawMode": s.get("drawMode", ""),
                    "subject": s.get("subject", ""),
                    "verb": s.get("verb", ""),
                }
                for s in (scene.get("subtitles") or [])[:6]
                if isinstance(s, dict)
            ]
            user_text = (
                f"段落舞台：{scene.get('visualIntent', '')}\n"
                f"逐句画面预期：{_trim_sub_brief_to_budget(sub_brief, 1400)}\n"
                f"<style_spec>\n{style_markdown[:1000]}\n</style_spec>"
            )
        else:
            sys_prompt = (
                "你是短视频画面质检员。请审查这张由 20%/50%/80% 时刻拼成的三联图，仅检查严重视觉缺陷："
                "1) 实心图形是否遮挡文字；2) 文字与背景对比度是否过低；3) 是否严重偏离 <style_spec>。"
                "仅返回 JSON：{\"passed\":true/false,\"severity\":\"none|warn|critical\",\"feedback\":\"...\"}"
            )
            user_text = f"分镜意图：{scene.get('visualIntent', '')}\n<style_spec>\n{style_markdown[:1500]}\n</style_spec>"

        res = asyncio.run(
            client.chat(
                [
                    {"role": "system", "content": sys_prompt},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_text},
                            {"type": "image_url", "image_url": {"url": data_url}},
                        ],
                    },
                ],
                task_label="video_vlm_qc",
            )
        )
        parsed = extract_json_object(res.content)
        defects = parsed.get("defects") if isinstance(parsed.get("defects"), list) else []
        usage_record = {
            "requestId": res.request_id,
            "provider": res.provider,
            "model": res.model,
            "status": "success",
            "promptTokens": res.usage.get("prompt_tokens", 0),
            "completionTokens": res.usage.get("completion_tokens", 0),
            "totalTokens": res.usage.get("total_tokens", 0),
            "estimatedCny": res.estimated_cny,
            "latencyMs": res.latency_ms,
            "taskLabel": "video_vlm_qc",
        }
        raw_passed = bool(parsed.get("passed", True))
        severity = str(parsed.get("severity") or ("none" if raw_passed else "critical")).strip().lower()
        if severity not in ("none", "warn", "critical"):
            severity = "none" if raw_passed else "critical"
        # Code2Video/TheoremExplainAgent severity gating: minor 'warn' polish suggestions pass cleanly;
        # only 'critical' defects trigger auto-fix loops or QC_WARN banners.
        effective_passed = True if severity in ("none", "warn") else raw_passed
        return {
            "enabled": True,
            "passed": effective_passed,
            "severity": severity,
            "defects": defects[:3],
            "feedback": str(parsed.get("feedback") or ""),
            "usage": {"provider": res.provider, "model": res.model, "estimatedCny": res.estimated_cny},
            "usageRecord": usage_record,
        }
    except Exception as exc:
        return {
            "enabled": True,
            "degraded": True,
            "passed": True,
            "severity": "warn",
            "defects": [],
            "feedback": f"VLM 终审调用异常已降级放行（本轮未完成视觉校验）：{exc}",
        }


def run_vlm_refine_flow(
    *,
    generate_scene_fn: Callable[..., dict[str, Any]],
    scene: dict[str, Any],
    existing_code: str,
    scene_index: int = 0,
    total_scenes: int = 3,
    aspect_ratio: str = "16:9",
    shared_visual_code: str = "",
    content_track: str = "auto",
    visual_mode: str = "auto",
    world_preset: str = "nocturne",
    concept_metaphors: list[dict[str, Any]] | None = None,
    visual_bible: str = "",
    prev_scene_summary: str = "",
    style_slug: str = "ordo-swiss-cinema",
    style_markdown: str | None = None,
    style_meta: dict[str, Any] | None = None,
    audio_mode: str = "cinema_sfx",
    burn_subtitles: bool = True,
    user_focus: str = "",
    selected_cue_indices: list[int] | None = None,
    edit_memory_positive: list[str] | None = None,
    edit_memory_negative: list[str] | None = None,
    existing_blind_sheet_path: Path | None = None,
    work_dir: Path | None = None,
    llm_config: LlmConfig | None = None,
    vlm_config: LlmConfig | None = None,
    render_client: SkiaRenderClient | None = None,
    vlm_review_fn: VlmReviewFn | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """
    On-demand ManimAgent RITL refinement:
    1. Inspects the scene's 6-frame blind contact sheet with VLM (re-rendering the sheet at 0 Token if absent).
    2. Feeds VLM's concrete visual/geometry defects straight into targeted code refinement.
    """
    if not str(existing_code or "").strip():
        raise WorkflowError("当前段落还没有可审片的代码，请先生成预览。", status_code=400, code="SCENE_CODE_REQUIRED")
    if vlm_config is None and vlm_review_fn is None:
        raise WorkflowError("请先在右侧「生成设置」中选择一个多模态视觉模型（VLM），再点击「VLM 看图精修」。", status_code=400, code="VLM_NOT_CONFIGURED")

    effective_aspect = aspect_ratio or "16:9"
    default_slug = "ordo-paper-explainer" if world_preset == "fable" else "ordo-swiss-cinema"
    builtin = get_builtin_style(style_slug or default_slug)
    resolved_md = style_markdown if style_markdown is not None else builtin["compiledStyleMarkdown"]
    resolved_meta = style_meta if (isinstance(style_meta, dict) and style_meta) else builtin["meta"]
    resolved_work = (work_dir or (get_video_tmp_dir() / f"vlm_refine_{scene_index + 1}")).resolve()
    resolved_work.mkdir(parents=True, exist_ok=True)
    client = render_client or SkiaRenderClient()

    raw_subs = list(scene.get("subtitles") or [])
    norm_selected_cues = normalize_cue_indices(selected_cue_indices, len(raw_subs) if raw_subs else None)

    sheet_path = (
        None
        if norm_selected_cues
        else (existing_blind_sheet_path if (existing_blind_sheet_path and existing_blind_sheet_path.exists()) else None)
    )
    audit_sheet_path: Path | None = None
    if sheet_path is None:
        if progress_cb is not None:
            progress_cb(20, "正在渲染本段 6 帧审片抽查图…")
        width, height = _resolve_dimensions(effective_aspect)
        audit_samples = (
            resolve_cue_sample_times(scene, norm_selected_cues)
            if norm_selected_cues
            else _resolve_focus_sample_times(scene, user_focus)
        )
        try:
            qc_res = client.run_qc(
                code=existing_code,
                duration=_safe_float(scene.get("durationSec"), 14.0),
                beats=list(scene.get("beats") or []),
                width=width,
                height=height,
                style_meta=resolved_meta,
                sample_times=audit_samples,
                subtitles=list(scene.get("subtitles") or []) or None,
                output_dir=resolved_work / "audit_kf",
                shared_visual_code=shared_visual_code,
            )
        except RenderWorkerError as exc:
            raise WorkflowError(
                f"渲染服务未能生成视觉审片抽查图：{exc}",
                status_code=503 if exc.is_infra_error else 422,
                code="RENDER_WORKER_UNAVAILABLE" if exc.is_infra_error else "CONTACT_SHEET_FAILED",
            ) from exc
        raw_cand = str(qc_res.get("blindContactSheetPath") or qc_res.get("contactSheetPath") or "").strip()
        if raw_cand and Path(raw_cand).is_file():
            sheet_path = Path(raw_cand)
        raw_anchor = str(qc_res.get("vlmAnchorSheetPath") or "").strip()
        if raw_anchor and Path(raw_anchor).is_file():
            audit_sheet_path = Path(raw_anchor)

    if sheet_path is None or not sheet_path.is_file():
        raise WorkflowError("未能生成本段 6 帧抽查图，无法执行 VLM 视觉审片。", status_code=422, code="CONTACT_SHEET_MISSING")

    if audit_sheet_path is None:
        audit_sheet_path = sheet_path
        if hasattr(client, "annotate_vlm_sheet"):
            try:
                tmp_src = resolved_work / "audit_src_blind.png"
                tmp_out = resolved_work / "audit_vlm_anchor.jpg"
                shutil.copy2(sheet_path, tmp_src)
                annotated = client.annotate_vlm_sheet(input_path=tmp_src, output_path=tmp_out)
                if annotated and annotated.exists():
                    audit_sheet_path = annotated
            except Exception:
                audit_sheet_path = sheet_path

    audit_scene = scene
    if norm_selected_cues:
        scoped_subs = [raw_subs[i] for i in norm_selected_cues if 0 <= i < len(raw_subs)]
        cue_labels = "、".join(f"第{i + 1}句" for i in norm_selected_cues)
        audit_scene = dict(scene)
        audit_scene["subtitles"] = scoped_subs
        audit_scene["visualIntent"] = f"【仅审片已选 {cue_labels}，严禁对未选分句或持久底轨提改动要求】{scene.get('visualIntent', '')}"

    if progress_cb is not None:
        progress_cb(34, "正在调用视觉模型审阅 6 帧抽查图并定位问题…")
    if vlm_review_fn is not None:
        audit = vlm_review_fn(audit_sheet_path, resolved_md, audit_scene)
    else:
        audit = _default_vlm_review(
            audit_sheet_path,
            resolved_md,
            audit_scene,
            vlm_config,
            aspect_ratio=effective_aspect,
        )

    audit_usage: list[dict[str, Any]] = []
    if isinstance(audit, dict) and isinstance(audit.get("usageRecord"), dict):
        audit_usage.append(audit["usageRecord"])
        audit = {k: v for k, v in audit.items() if k != "usageRecord"}

    defects = [d for d in (audit.get("defects") or []) if isinstance(d, dict)]
    audit_feedback = str(audit.get("feedback") or "").strip()
    defect_lines = [
        f"[帧{d.get('frame', '?')}] {d.get('issue', '')} -> {d.get('fixInstruction', '')}"
        for d in defects[:5]
    ]
    focus_clean = str(user_focus or "").strip()

    audit_degraded = bool(audit.get("degraded"))
    if (audit.get("passed", True) and not defect_lines and not focus_clean) or (audit_degraded and not focus_clean):
        return {
            "refined": False,
            "vlmAudit": audit,
            "code": existing_code,
            "status": "CODE_READY",
            "attempts": 0,
            "qcReport": {"level2Vlm": audit},
            "sfxEvents": [],
            "keyframes": [],
            "contactSheetPath": "",
            "blindContactSheetPath": str(sheet_path),
            "previewClipPath": "",
            "previewWarning": "",
            "appliedInstruction": "",
            "usageRecords": audit_usage,
        }

    parts = ["【VLM 视觉导演看图精修指令（仅针对以下造型/构图毛病精准修正，保留原有正常镜头）】"]
    if focus_clean:
        parts.append(f"用户重点关注：{focus_clean}")
    if audit_feedback and not audit_degraded:
        parts.append(f"视觉审片结论：{audit_feedback}")
    if defect_lines:
        parts.extend(defect_lines)
    combined_instruction = "\n".join(parts)[:1800]

    def _mapped_inner_progress(inner_pct: int, msg: str) -> None:
        if progress_cb is not None:
            mapped = 46 + int(round((max(0, min(100, inner_pct)) / 100.0) * 42.0))
            progress_cb(mapped, msg)

    if progress_cb is not None:
        progress_cb(46, "审片完成，正在根据视觉缺陷定点精修代码…")
    try:
        refined_out = generate_scene_fn(
            scene=scene,
            scene_index=scene_index,
            total_scenes=total_scenes,
            aspect_ratio=effective_aspect,
            shared_visual_code=shared_visual_code,
            content_track=content_track,
            visual_mode=visual_mode,
            world_preset=world_preset,
            concept_metaphors=concept_metaphors,
            visual_bible=visual_bible,
            prev_scene_summary=prev_scene_summary,
            style_slug=style_slug,
            style_markdown=resolved_md,
            style_meta=resolved_meta,
            audio_mode=audio_mode,
            burn_subtitles=burn_subtitles,
            instruction=combined_instruction,
            existing_code=existing_code,
            selected_cue_indices=norm_selected_cues,
            edit_memory_positive=edit_memory_positive,
            edit_memory_negative=edit_memory_negative,
            max_retries=2,
            work_dir=resolved_work / "refined",
            llm_config=llm_config,
            vlm_config=vlm_config,
            render_client=client,
            vlm_review_fn=vlm_review_fn,
            progress_cb=_mapped_inner_progress if progress_cb is not None else None,
        )
    except WorkflowError as exc:
        exc.usage_records = [*audit_usage, *(exc.usage_records or [])]
        raise
    refined_out["refined"] = True
    refined_out["vlmAudit"] = audit
    refined_out["appliedInstruction"] = combined_instruction[:240]
    refined_out["usageRecords"] = [*audit_usage, *(refined_out.get("usageRecords") or [])]
    return refined_out
