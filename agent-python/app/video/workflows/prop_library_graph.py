from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
from typing import Any

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.video.renderer_client import RenderWorkerError, SkiaRenderClient
from app.video.storage import get_video_tmp_dir
from app.video.styles.builtins import get_builtin_style

_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_PROP_DOC_RE = re.compile(r"//\s*@prop\s+([A-Za-z_][A-Za-z0-9_]*)\s*\|\s*([^|\n]+?)(?:\s*\|\s*([^\n]+))?$")


def _extract_prop_annotations(code: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for line in str(code or "").splitlines():
        m = _PROP_DOC_RE.search(line.strip())
        if not m:
            continue
        fn_name = m.group(1).strip()
        label = m.group(2).strip()[:40]
        params_hint = (m.group(3) or "progress, active").strip()[:100]
        out[fn_name] = {"label": label, "params": params_hint}
    return out


def _build_deterministic_prop_library(
    *,
    topic: str,
    concept_metaphors: list[dict[str, Any]] | None = None,
    world_preset: str = "nocturne",
) -> tuple[str, dict[str, dict[str, str]]]:
    """Zero-cost deterministic SVG Path2D prop library for offline/mock tests."""
    metaphors = [m for m in (concept_metaphors or []) if isinstance(m, dict)]
    label1 = str((metaphors[0].get("everydayMetaphor") if len(metaphors) > 0 else "") or f"{topic[:10]}主容器")[:24]
    label2 = str((metaphors[1].get("everydayMetaphor") if len(metaphors) > 1 else "") or "核心动力单元")[:24]
    label3 = str((metaphors[2].get("everydayMetaphor") if len(metaphors) > 2 else "") or "状态指示器")[:24]

    is_fable = str(world_preset or "").lower() == "fable"
    surface_tint = "#FFFDF8" if is_fable else "#1E293B"
    shade_tint = "#E7DEC9" if is_fable else "#0F172A"

    code = f"""// @prop drawPrimaryVessel | {label1} | state: {{ open, split, heat, progress }}
// @prop drawActiveUnit | {label2} | state: {{ phase, spin, active }}
// @prop drawStatusGauge | {label3} | state: {{ progress, heat }}
export default {{
  drawPrimaryVessel(ctx, x, y, size = 320, state = {{}}, style = lib.style) {{
    const s = Math.max(40, Number(size) || 320);
    const heat = clamp01(state.heat ?? state.progress ?? 0.4);
    const split = clamp01(state.split ?? 0);
    const fillMain = style.surface || '{surface_tint}';
    const fillShade = style.surfaceShade || '{shade_tint}';
    const ink = style.ink || '#1C1917';
    const accent = style.accent || '#DC2626';

    ctx.save();
    // Ground ambient shadow
    ctx.fillStyle = style.isLight ? 'rgba(28, 25, 23, 0.12)' : 'rgba(0, 0, 0, 0.35)';
    ctx.beginPath();
    ctx.ellipse(x, y + s * 0.34, s * 0.36, s * 0.07, 0, 0, Math.PI * 2);
    ctx.fill();

    const spread = split * s * 0.08;
    lib.drawSvgLayers(ctx, [0, 0, 200, 160], [
      {{ d: 'M 26 56 C 26 124 62 142 100 142 C 138 142 174 124 174 56 Z', fill: fillMain, stroke: ink, lineWidth: 5 }},
      {{ d: 'M 100 56 L 174 56 C 174 124 138 142 100 142 Z', fill: fillShade, alpha: 0.48 }},
      {{ d: 'M 22 56 C 22 36 178 36 178 56 C 178 72 22 72 22 56 Z', fill: fillMain, stroke: ink, lineWidth: 4.5 }},
      {{ d: 'M 42 54 C 66 44 134 44 158 54', stroke: accent, lineWidth: 4, alpha: 0.35 + heat * 0.65 }},
      {{ d: 'M 46 84 C 52 108 66 122 86 128', stroke: style.isLight ? '#FFFFFF' : 'rgba(255,255,255,0.45)', lineWidth: 4.5, alpha: 0.8 }},
    ], x - spread * 0.2, y, s, s * 0.8);
    ctx.restore();
  }},

  drawActiveUnit(ctx, x, y, size = 140, state = {{}}, style = lib.style) {{
    const s = Math.max(24, Number(size) || 140);
    const angle = Number(state.angle ?? ((state.phase ?? 0.25) * Math.PI * 2));
    const accent = style.accent || '#DC2626';
    const ink = style.ink || '#1C1917';
    const cool = style.crease || '#2563EB';
    lib.drawSvgLayers(ctx, [0, 0, 140, 140], [
      {{ d: 'M 70 16 L 94 70 L 70 70 L 46 70 Z', fill: accent, stroke: ink, lineWidth: 4 }},
      {{ d: 'M 70 124 L 94 70 L 70 70 L 46 70 Z', fill: cool, stroke: ink, lineWidth: 4 }},
      {{ circle: [70, 70, 11], fill: style.surface || '#FFFDF8', stroke: ink, lineWidth: 4 }},
      {{ circle: [70, 70, 4], fill: ink }},
    ], x, y, s, s, {{ rotation: angle }});
  }},

  drawStatusGauge(ctx, x, y, size = 220, state = {{}}, style = lib.style) {{
    const s = Math.max(36, Number(size) || 220);
    const p = clamp01(state.progress ?? state.heat ?? 0.6);
    const ink = style.ink || '#1C1917';
    const accent = style.accent || '#DC2626';
    const fillTop = Math.round(138 - p * 92);
    lib.drawSvgLayers(ctx, [0, 0, 140, 200], [
      {{ d: 'M 54 24 C 54 14 86 14 86 24 L 86 126 C 98 134 104 148 98 164 C 92 178 78 186 70 186 C 62 186 48 178 42 164 C 36 148 42 134 54 126 Z', fill: style.surface || '{surface_tint}', stroke: ink, lineWidth: 5 }},
      {{ d: `M 62 ${{fillTop}} L 78 ${{fillTop}} L 78 134 C 86 140 88 154 82 164 C 78 172 62 172 58 164 C 52 154 54 140 62 134 Z`, fill: accent }},
      {{ d: 'M 94 46 L 108 46 M 94 74 L 104 74 M 94 102 L 108 102', stroke: style.muted || ink, lineWidth: 4 }},
    ], x, y, s * 0.7, s);
  }},
}};
"""
    annotations = {
        "drawPrimaryVessel": {"label": label1, "params": "open, split, heat, progress"},
        "drawActiveUnit": {"label": label2, "params": "phase, angle, active"},
        "drawStatusGauge": {"label": label3, "params": "progress, heat"},
    }
    return code.strip(), annotations


def generate_prop_library(
    *,
    topic: str,
    visual_bible: str = "",
    concept_metaphors: list[dict[str, Any]] | None = None,
    scenes: list[dict[str, Any]] | None = None,
    world_preset: str = "nocturne",
    style_slug: str = "ordo-swiss-cinema",
    style_markdown: str | None = None,
    style_meta: dict[str, Any] | None = None,
    instruction: str = "",
    existing_code: str = "",
    max_retries: int = 2,
    work_dir: Path | None = None,
    llm_config: LlmConfig | None = None,
    render_client: SkiaRenderClient | None = None,
) -> dict[str, Any]:
    """
    Generate a project-shared parameterized vector prop library (Remotion-style dynamic components)
    using SVG Path2D / `lib.drawSvgLayers`, validated in the Skia sandbox with a 2x2 showcase sheet.
    """
    default_slug = "ordo-paper-explainer" if world_preset == "fable" else "ordo-swiss-cinema"
    builtin = get_builtin_style(style_slug or default_slug)
    resolved_md = style_markdown if style_markdown is not None else builtin["compiledStyleMarkdown"]
    resolved_meta = style_meta if (isinstance(style_meta, dict) and style_meta) else builtin["meta"]
    resolved_work = (work_dir or (get_video_tmp_dir() / "prop_library")).resolve()
    resolved_work.mkdir(parents=True, exist_ok=True)
    client = render_client or SkiaRenderClient()
    usage_records: list[dict[str, Any]] = []

    if llm_config is None:
        code, annotations = _build_deterministic_prop_library(
            topic=topic,
            concept_metaphors=concept_metaphors,
            world_preset=world_preset,
        )
        sheet_path = resolved_work / "prop_sheet.png"
        label_map = {k: v["label"] for k, v in annotations.items()}
        render_res = client.render_prop_sheet(
            prop_library_code=code,
            output_path=sheet_path,
            prop_labels=label_map,
            style_meta=resolved_meta,
        )
        manifest = []
        for item in render_res.get("propResults") or []:
            fn = str(item.get("name") or "")
            meta_doc = annotations.get(fn) or {}
            manifest.append(
                {
                    "name": fn,
                    "label": meta_doc.get("label") or str(item.get("label") or fn),
                    "params": meta_doc.get("params") or "progress, active",
                    "drawMs": item.get("drawMs", 0),
                    "coverageRatio": item.get("coverageRatio", 0),
                }
            )
        return {
            "code": code,
            "manifest": manifest,
            "sheetPath": str(sheet_path) if sheet_path.exists() else "",
            "attempts": 1,
            "usageRecords": usage_records,
        }

    system_prompt = (
        "你是顶级矢量插画师与 Canvas 2D 参数化道具工程师，为 16:9 科普短片设计【本片专属可动道具组件库】。\n"
        "只输出一个可直接运行的 ES Module 代码块（严禁代码外解释文字）：\n"
        "```js\n"
        "// @prop drawPropOne | 中文道具名 | state: { open, progress, heat }\n"
        "// @prop drawPropTwo | 中文道具名 | state: { phase, active }\n"
        "export default {\n"
        "  drawPropOne(ctx, x, y, size = 320, state = {}, style = lib.style) { ... },\n"
        "  drawPropTwo(ctx, x, y, size = 240, state = {}, style = lib.style) { ... },\n"
        "};\n"
        "```\n\n"
        "【高精度矢量道具铁律】\n"
        "1. 结合本片视觉圣经与各段分镜，提炼 **2–4 个全片反复出现或最难画好的核心具象道具**（例如微波炉、白瓷米饭碗、红蓝双色磁针、互搓的双手剪影），导出 `drawXxx(ctx, x, y, size, state = {}, style = lib.style)` 函数，并在文件顶部用 `// @prop 函数名 | 中文名 | state 参数` 注明。\n"
        "2. **必须用 SVG Path2D 分层精绘**：优先调用 `lib.drawSvgLayers(ctx, [0, 0, 200, 200], layers, x, y, size, size, opts)` 或 `lib.drawSvgPath(ctx, d, opts)`，每个道具必须包含 **4 层美术工艺**：\n"
        "   - ① 柔和落地/环境投影（低透明度深色椭圆或偏移层）\n"
        "   - ② 精准轮廓与主材质底色（使用贝塞尔曲线 `M/C/Q/Z`，严禁用粗糙单矩形或单椭圆糊弄家电/手部/器皿！画手必须有清晰手掌+五指轮廓；画微波炉必须有腔体透视、转盘、门框厚度与旋钮面板；画碗必须有碗口椭圆、碗腹弧度与碗底圈足）\n"
        "   - ③ 内部明暗体块与结构细节（受光面与背光面分区、纹理刻度、剖面层次）\n"
        "   - ④ 清晰统一墨线描边（`style.ink`）与克制高光带\n"
        "3. **居中锚点与比例约束**：所有绘制必须以 `(x, y)` 为几何中心、完整落在 `size × size` 盒内，严禁向一侧漂移或画到框外。\n"
        "4. **可动参数驱动**：每个函数必须支持 `state` 对象里 1–3 个 0..1 动画参数（如 `open` 开门、`split` 剖开、`heat` 升温泛红、`phase` 周期动作、`progress` 显影），且默认值下就能呈现完整美观的造型。\n"
        "5. **配色与性能安全**：消费 `style.ink / style.surface / style.surfaceShade / style.accent / style.muted` 适配当前画风；严禁 `import/require/window/document/fetch/Math.random()`；禁止每帧循环高频 `shadowBlur`，单道具绘制耗时 < 15ms。\n"
        "6. **增量精修兼容**：若输入包含 `<existing_prop_library>`，**必须保持既有导出函数名与参数签名向后兼容**（除非用户明确要求删改某个道具名），让已生成段落可直接 0-Token 重渲染同步新道具造型。\n"
    )

    scene_subjects = []
    for idx, sc in enumerate((scenes or [])[:5]):
        if not isinstance(sc, dict):
            continue
        subs = [
            {"subject": str(s.get("subject") or "")[:40], "verb": str(s.get("verb") or "")[:50]}
            for s in (sc.get("subtitles") or [])[:6]
            if isinstance(s, dict) and str(s.get("subject") or "").strip()
        ]
        scene_subjects.append(
            {
                "segment": idx + 1,
                "title": str(sc.get("keyword") or sc.get("title") or "")[:30],
                "visualStage": str(sc.get("visualIntent") or sc.get("visualStage") or "")[:120],
                "subjects": subs,
            }
        )

    payload_obj = {
        "topic": str(topic or "")[:100],
        "worldPreset": world_preset,
        "visualBible": str(visual_bible or "")[:400],
        "conceptMetaphors": [
            {
                "concept": str(m.get("concept") or "")[:36],
                "everydayMetaphor": str(m.get("everydayMetaphor") or "")[:50],
                "visualAnchor": str(m.get("visualAnchor") or "")[:90],
            }
            for m in (concept_metaphors or [])[:6]
            if isinstance(m, dict)
        ],
        "sceneSubjects": scene_subjects,
    }

    last_error = ""
    current_code = str(existing_code or "").strip()
    effective_retries = max(1, min(2, int(max_retries or 2)))

    for attempt in range(1, effective_retries + 1):
        user_parts = [
            f"选题与道具规划：\n{json.dumps(payload_obj, ensure_ascii=False)}\n",
            f"<style_spec>\n{resolved_md[:1400]}\n</style_spec>\n",
        ]
        if current_code:
            user_parts.append(f"<existing_prop_library>\n{current_code[:24000]}\n</existing_prop_library>\n")
        if str(instruction or "").strip():
            user_parts.append(f"用户对道具造型的精修要求：{str(instruction).strip()[:1200]}\n")
        if last_error:
            user_parts.append(f"上一轮编译/渲染试拍失败，请立即修复：{last_error[:600]}\n")

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": "".join(user_parts)},
        ]
        llm_client = AsyncLlmClient(llm_config)
        try:
            res = asyncio.run(
                llm_client.chat_stream(
                    messages,
                    task_label=f"video_prop_library_try{attempt}",
                )
            )
        except WorkflowError as exc:
            exc.usage_records = [*usage_records, *llm_client.usage_records]
            raise
        finally:
            usage_records.extend(llm_client.usage_records)

        cleaned = _THINK_BLOCK_RE.sub("", str(res.content or "")).strip()
        fence = re.search(r"```(?:js|javascript|mjs)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
        code = fence.group(1).strip() if fence else cleaned
        current_code = code

        annotations = _extract_prop_annotations(code)
        label_map = {k: v["label"] for k, v in annotations.items()}
        sheet_path = resolved_work / f"prop_sheet_try{attempt}.png"
        try:
            render_res = client.render_prop_sheet(
                prop_library_code=code,
                output_path=sheet_path,
                prop_labels=label_map,
                style_meta=resolved_meta,
            )
            empty_props = list(render_res.get("emptyProps") or [])
            if empty_props and attempt < effective_retries:
                last_error = f"以下道具在定妆渲染中几乎为空白：{', '.join(empty_props)}，请确保绘制在以 (x, y) 为中心的 size 区域内且线条与填色清晰可见。"
                continue

            manifest = []
            for item in render_res.get("propResults") or []:
                fn = str(item.get("name") or "")
                meta_doc = annotations.get(fn) or {}
                manifest.append(
                    {
                        "name": fn,
                        "label": meta_doc.get("label") or str(item.get("label") or fn),
                        "params": meta_doc.get("params") or "progress, active",
                        "drawMs": item.get("drawMs", 0),
                        "coverageRatio": item.get("coverageRatio", 0),
                    }
                )
            return {
                "code": code,
                "manifest": manifest,
                "sheetPath": str(sheet_path) if sheet_path.exists() else "",
                "attempts": attempt,
                "usageRecords": usage_records,
            }
        except RenderWorkerError as exc:
            if exc.is_infra_error:
                raise WorkflowError(
                    f"道具库渲染服务暂时不可用或超时：{exc}",
                    status_code=503,
                    code="RENDER_WORKER_UNAVAILABLE",
                    usage_records=usage_records,
                ) from exc
            last_error = str(exc)
            if attempt >= effective_retries:
                raise WorkflowError(
                    f"本片专属道具库编译校验失败：{last_error}",
                    status_code=422,
                    code="PROP_LIBRARY_COMPILE_ERROR",
                    usage_records=usage_records,
                ) from exc

    raise WorkflowError("道具库生成失败，请重试。", status_code=422, code="PROP_LIBRARY_COMPILE_ERROR", usage_records=usage_records)
