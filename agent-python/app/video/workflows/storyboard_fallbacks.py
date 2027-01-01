from __future__ import annotations

from typing import Any

from app.video.styles.builtins import BUILTIN_STYLES_BY_SLUG, recommend_builtin_style_slug
from app.video.workflows.shot_recipes import CONCRETE_VISUAL_MODES
from app.video.workflows.storyboard_json import (
    MAX_SCENES,
    _normalize_content_track,
    _normalize_visual_mode,
    _resolve_target_scene_plan,
)
from app.video.workflows.storyboard_normalize import (
    _default_shot_type,
    _extract_keyword,
    _infer_world_preset,
    _merge_locked_metaphors,
    _normalize_locked_metaphors,
    compute_cinema_sample_times,
)


def _build_deterministic_concepts(
    *,
    topic: str,
    facts: list[dict[str, Any]],
    style_name: str = "",
    explicit_preset: str = "",
    content_track: str = "auto",
    visual_mode: str = "auto",
    regenerate_attempt: int = 0,
    locked_metaphors: list[dict[str, Any]] | None = None,
    direction_hint: str = "",
    target_duration_sec: int = 0,
    reference_text: str = "",
) -> dict[str, Any]:
    del regenerate_attempt
    track = _normalize_content_track(content_track)
    rec_slug = recommend_builtin_style_slug(topic, direction_hint)
    rec_style = BUILTIN_STYLES_BY_SLUG.get(rec_slug) or {}
    rec_tone = str((rec_style.get("meta") or {}).get("tone") or "dark").lower()
    inferred_from_style = "fable" if rec_tone == "light" else "nocturne"
    preset = (
        explicit_preset
        if explicit_preset in ("nocturne", "fable")
        else (_infer_world_preset(topic, style_name=style_name) if style_name else inferred_from_style)
    )
    locked_norm = _normalize_locked_metaphors(locked_metaphors)
    metaphors: list[dict[str, Any]] = []
    topic_blob = f"{topic} {direction_hint}".lower()
    eff_track = track
    if track == "auto":
        if any(k in topic_blob for k in ("redis", "架构", "算法", "源码", "协议", "数据库", "原理", "并发", "芯片")):
            eff_track = "tech_architecture"
        elif any(k in topic_blob for k in ("咖啡", "9.9", "赚钱", "营收", "成本", "毛利", "商业", "市场", "定价")):
            eff_track = "business_data"
        else:
            eff_track = "auto"

    if eff_track == "tech_architecture":
        sample_objects = (
            ("请求链路与分层架构图", "客户端 → 网关 → 缓存 → 数据库 4 节点动态脉冲流动", "数据包流向与瓶颈位置一眼看清"),
            ("双方案性能对比卡", "传统同步方案 vs 优化并发方案延迟与吞吐指标", "数量级差异比纯文字讲解直观十倍"),
            ("负载与延迟趋势图", "并发 QPS 攀升时 P99 延迟双折线拐点标注", "精准揭示临界阈值与优化收益"),
        )
        thesis = f"{topic[:24]}：看懂核心链路与瓶颈拐点"
        aha = "动态数据包穿过架构节点后，优化曲线在高并发区平稳贴地"
    elif eff_track == "thinking_cards":
        sample_objects = (
            ("核心论点大字开篇", "居中高对比度标题 + 关键问题留白定格", "先抓住注意力，再展开结构化框架"),
            ("三步方法论要点清单", "编号徽章 + 粗体原则 + 一句话行动说明", "信息密度高、记忆成本低，方便截屏收藏"),
            ("常见误区 vs 正确做法", "双栏对照卡片突出关键认知差异", "一眼分清低效习惯与高杠杆动作"),
        )
        thesis = f"{topic[:24]}：拆成 3 个可直接照做的框架"
        aha = "从模糊直觉切换到清晰编号清单，结论简洁有力"
    elif eff_track == "auto":
        sample_objects = (
            ("全屏反常识大字钩子", "巨型标题逐词放大撞击 + 核心关键词高亮定格（零卡片框）", "开场 3 秒制造强烈反差，立刻抓住注意力", "kinetic_typo"),
            ("全屏动态现象仿真舞台", "无边框全屏 SVG/Canvas 演进真实运动、传播或因果机制 + 镜头推拉", "演出来给观众看，而不是写 4 个文字盒子让人读", "simulation_stage"),
            ("系统拓扑与数据流拆解", "分层节点与发光脉冲沿路径流动，高亮关键瓶颈与放大链路", "把看不见的内部流转变成一眼看清的动态链路", "architecture_flow"),
            ("策略象限与轨迹跃迁", "全屏 2×2 精密坐标象限演示旧范式向高杠杆新机制的轨迹跃迁", "精准象限对比与残影轨迹立刻建立高级认知反差", "strategy_matrix"),
            ("时间长河与演进节点", "横向时间轴跟拍关键转折点与阶段跃迁", "按演进顺序把因果连成一条清晰时间线", "timeline_journey"),
            ("刊物跨页机制收束", "Monocle 式 1px 发丝线跨页网格与巨型序号收束底层逻辑", "把复杂规律沉淀成极具收藏感的杂志级结论页", "editorial_spread"),
        )
        thesis = f"{topic[:24]}：从直觉现象演透底层机制"
        aha = "跳过枯燥文字卡片，用连续动态舞台直观演透核心反转"
    else:
        is_coffee = any(k in topic for k in ("咖啡", "9.9", "饮品", "奶茶"))
        if is_coffee:
            sample_objects = (
                ("单杯成本拆解瀑布条", "¥9.9 售价拆分：咖啡豆 ¥1.8 / 牛奶糖浆 ¥2.1 / 杯材 ¥0.9 / 房租人工 ¥3.5 / 营销 ¥1.2 / 净利 ¥0.4（行业测算示意）", "观众一眼看到单杯毛利极薄，悬念立刻拉满"),
                ("传统堂食 vs 快取模型", "双栏 KPI 对比卡：门店面积 120㎡ vs 28㎡、日销 180 杯 vs 560 杯、人效翻倍（行业测算示意）", "把「靠什么赚钱」从玄学变成清晰的效率账"),
                ("规模摊薄与复购曲线", "双折线趋势图：日销从 150 杯爬坡到 600 杯，单杯固定成本从 ¥5.2 骤降至 ¥1.7（行业测算示意）", "在盈亏拐点标注上揭晓真正的赚钱杠杆"),
            )
            thesis = "9.9 元不是靠单杯赚暴利，而是靠周转摊薄固定成本"
            aha = "单杯成本随日销破 350 杯陡然下行，规模杠杆瞬间浮现"
        else:
            sample_objects = (
                ("核心账本与瀑布拆解条", "单笔售价/总盘子拆分关键成本项与留存净利（行业测算示意）", "大数字滚动叠加分段占比条，一眼看清钱花在哪里"),
                ("双模式 KPI 对比卡", "传统高成本路径 vs 新模型高周转路径核心指标对照", "左右并排直接量化效率差距与盈亏逻辑"),
                ("规模与趋势拐点折线图", "关键变量爬坡后的边际成本下降与复购增长曲线", "用可视化拐点揭示真正决定胜负的核心变量"),
            )
            thesis = f"{topic[:24]}：算清成本结构与核心杠杆"
            aha = "成本拆解条与规模趋势曲线同时揭晓盈亏反转点"

    _, default_cnt, _, _ = _resolve_target_scene_plan(
        target_duration_sec,
        reference_text=reference_text,
        facts_count=len(facts),
    )
    desired_cnt = max(1, min(MAX_SCENES, max(default_cnt, len(locked_norm))))

    req_vmode = _normalize_visual_mode(visual_mode)
    if eff_track == "business_data" and any(k in topic for k in ("咖啡", "9.9", "饮品", "奶茶")) and desired_cnt <= 3:
        concepts_seed = ["单杯到底赚多少钱？", "快取模型改写了什么？", "规模拐点与复购护城河"][:desired_cnt]
        coffee_modes = ("editorial_infographic", "strategy_matrix", "editorial_infographic")
        for i, c_title in enumerate(concepts_seed):
            obj_name, anchor, why = sample_objects[i % len(sample_objects)]
            metaphors.append({
                "concept": c_title,
                "everydayMetaphor": obj_name,
                "visualAnchor": anchor,
                "whyItClicks": why,
                "visualMode": req_vmode if req_vmode in CONCRETE_VISUAL_MODES else coffee_modes[i % len(coffee_modes)],
                "locked": False,
            })
    else:
        fallback_titles = [
            topic,
            "核心触发机制",
            "关键变量拆解",
            "真实案例对照",
            "反常识反转点",
            "系统放大效应",
            "边界条件与误区",
            "实战落地路径",
            "长期复利演进",
            "核心结论收束",
        ]
        src_facts: list[dict[str, Any]] = []
        for i in range(desired_cnt):
            if i < len(facts) and isinstance(facts[i], dict) and str(facts[i].get("claim") or "").strip():
                src_facts.append(facts[i])
            else:
                src_facts.append({"claim": fallback_titles[i % len(fallback_titles)]})
        for i, f in enumerate(src_facts):
            tup = sample_objects[i % len(sample_objects)]
            obj_name, anchor, why = tup[0], tup[1], tup[2]
            seg_vmode = (
                req_vmode
                if req_vmode in CONCRETE_VISUAL_MODES
                else (tup[3] if len(tup) > 3 else ("architecture_flow" if eff_track == "tech_architecture" else "editorial_infographic"))
            )
            metaphors.append({
                "concept": _extract_keyword(str(f.get("claim") or f"核心段落 {i + 1}"), f"核心段落 {i + 1}"),
                "everydayMetaphor": obj_name,
                "visualAnchor": anchor,
                "whyItClicks": why,
                "visualMode": seg_vmode,
                "locked": False,
            })

    merged_metaphors = _merge_locked_metaphors(locked_norm, metaphors, limit=desired_cnt)
    hint_tag = f"（方向：{direction_hint.strip()[:28]}）" if direction_hint.strip() else ""
    track_label = {
        "auto": "按段自动配版",
        "business_data": "商业与数据对比",
        "tech_architecture": "技术与原理拆解",
        "thinking_cards": "思维模型与干货",
    }.get(track, "按段自动配版")
    display_style = style_name or str(rec_style.get("name") or ("经济学人暖纸" if preset == "fable" else "深空金融终端"))
    return {
        "worldPreset": preset,
        "recommendedStyleSlug": rec_slug,
        "oneLineThesis": thesis,
        "ahaMoment": aha,
        "visualBible": (
            f"采用{display_style} · {track_label}{hint_tag}。"
            "按每段内容自由匹配最合适的图表、流程图、对比卡或大字排印，单屏聚焦 1 个核心视觉模块，保持大留白呼吸感。"
        ),
        "conceptMetaphors": merged_metaphors,
    }


def _build_deterministic_cinema_segments(
    *,
    topic: str,
    facts: list[dict[str, Any]],
    concept_metaphors: list[dict[str, Any]],
    scene_count: int = 3,
    knowledge_mode: str = "NONE",
    content_track: str = "business_data",
    visual_mode: str = "auto",
) -> list[dict[str, Any]]:
    track = _normalize_content_track(content_track)
    req_vmode = _normalize_visual_mode(visual_mode)
    target = max(1, min(MAX_SCENES, scene_count or 3))
    verify_tag = "知识库证据已关联" if knowledge_mode == "KB" else "行业测算示意"
    is_coffee = any(k in topic for k in ("咖啡", "9.9", "饮品", "奶茶"))

    if track == "business_data" and is_coffee:
        presets = [
            (
                "单杯成本拆解",
                "editorial_infographic",
                "大数字滚动展示 ¥9.9 售价与 ¥0.4 净利，下方横向瀑布条依次展开各项成本",
                [
                    {"index": 1, "startSec": 0.2, "endSec": 3.0, "text": "一杯卖 9.9 元的咖啡，到底能不能赚钱？", "mode": "center_blank", "drawMode": "blank", "subject": "极简大字开篇", "verb": "居中标题轻柔浮现并留出停顿", "camera": "微呼吸", "sfxHint": "silent"},
                    {"index": 2, "startSec": 3.4, "endSec": 7.6, "text": "先看单杯账本，光原料和杯材就接近五元。", "mode": "bottom", "drawMode": "metric_hero", "subject": "大数字卡与成本拆解条", "verb": "¥9.9 与 ¥0.4 大数字滚动落定，原料成本段依次展开", "camera": "平滑微推进 1.0x→1.03x", "sfxHint": "click"},
                    {"index": 3, "startSec": 8.0, "endSec": 12.2, "text": "再摊上房租人工和营销，单杯净利薄如纸片。", "mode": "bottom", "drawMode": "cost_breakdown", "subject": "横向成本拆解瀑布条", "verb": "房租人工与营销占比柱条高亮展开，净利段以琥珀金标出", "camera": "稳态定格", "sfxHint": "whoosh"},
                    {"index": 4, "startSec": 14.4, "endSec": 17.6, "text": "只算这一杯，几乎是在贴着成本线奔跑。", "mode": "bottom", "drawMode": "cost_breakdown", "subject": "单杯账本收束", "verb": "经过 2.2s 无字幕看图空档，关键数字与角标定格", "camera": "稳态收束", "sfxHint": "reveal"},
                ],
                18.2,
            ),
            (
                "传统店 vs 快取模型",
                "strategy_matrix",
                "2×2 策略象限展示传统堂食店向 9.9 快取模型的高周转跃迁轨迹",
                [
                    {"index": 1, "startSec": 0.3, "endSec": 4.1, "text": "既然单杯这么薄，它靠什么活下来？", "mode": "bottom", "drawMode": "compare_cards", "subject": "传统堂食店卡片", "verb": "左侧传统店卡片滑入并展示大面积高房租指标", "camera": "微推进", "sfxHint": "whoosh"},
                    {"index": 2, "startSec": 4.5, "endSec": 8.8, "text": "答案是砍掉座位面积，把出杯效率翻三倍。", "mode": "bottom", "drawMode": "compare_cards", "subject": "9.9 快取模型卡片", "verb": "右侧高亮对比卡与中央 VS 徽章弹性入场", "camera": "稳态对焦", "sfxHint": "click"},
                    {"index": 3, "startSec": 11.2, "endSec": 14.8, "text": "同一块商圈，卖的不是空间，而是周转速度。", "mode": "bottom", "drawMode": "compare_cards", "subject": "双栏效率差值", "verb": "两侧核心指标完成对照并定格留白", "camera": "稳态收束", "sfxHint": "reveal"},
                ],
                15.4,
            ),
            (
                "规模拐点与复购曲线",
                "editorial_infographic",
                "双折线趋势图展示日销杯数爬坡时单杯固定成本骤降并标注盈亏拐点",
                [
                    {"index": 1, "startSec": 0.3, "endSec": 4.2, "text": "真正的反转，发生在单店日销冲破 350 杯之后。", "mode": "bottom", "drawMode": "trend_chart", "subject": "单杯固定成本折线图", "verb": "折线随日销 150→600 杯平滑向下显影", "camera": "微推进", "sfxHint": "riser"},
                    {"index": 2, "startSec": 4.6, "endSec": 8.8, "text": "房租和人工不变，多卖的每一杯都在摊薄成本。", "mode": "bottom", "drawMode": "trend_chart", "subject": "盈亏平衡拐点气泡", "verb": "拐点标注气泡弹出并高亮末端成本值", "camera": "稳态", "sfxHint": "reveal"},
                    {"index": 3, "startSec": 11.2, "endSec": 14.4, "text": "低价引流是入口，高频复购和规模才是利润引擎。", "mode": "center_blank", "drawMode": "blank", "subject": "收尾核心结论", "verb": "图表柔和隐去，居中结论句定格", "camera": "静止收束", "sfxHint": "bass_drop"},
                ],
                15.0,
            ),
        ]
        segments: list[dict[str, Any]] = []
        for idx in range(target):
            title, dmode, intent, subs, dur = presets[idx % len(presets)]
            m_vmode = (
                str(concept_metaphors[idx].get("visualMode") or "").strip().lower()
                if idx < len(concept_metaphors) and isinstance(concept_metaphors[idx], dict)
                else ""
            )
            eff_mode = (
                req_vmode if req_vmode in CONCRETE_VISUAL_MODES
                else (m_vmode if m_vmode in CONCRETE_VISUAL_MODES else dmode)
            )
            segments.append({
                "sceneOrder": idx + 1,
                "shotType": _default_shot_type(idx, target),
                "cameraMove": "steady_pulse",
                "drawMode": eff_mode,
                "visualMode": eff_mode,
                "stepTag": f"PART {idx + 1:02d}",
                "badge": f"第 {idx + 1} 段 · 数据拆解",
                "keyword": title,
                "narration": " ".join(s["text"] for s in subs if s.get("text"))[:120],
                "visualIntent": intent,
                "transitionHint": "段首尾 0.35s 柔和淡入淡出",
                "durationSec": dur,
                "subtitles": subs,
                "sampleTimes": compute_cinema_sample_times(subs, dur),
                "evidenceIds": [],
                "citation": "",
                "factVerificationTag": verify_tag,
                "beatCount": max(8, int(round(dur * 2))),
            })
        return segments

    segments = []
    for idx in range(target):
        fact = facts[min(idx, len(facts) - 1)] if facts else {}
        metaphor = concept_metaphors[min(idx, len(concept_metaphors) - 1)] if concept_metaphors else {
            "concept": topic[:16],
            "everydayMetaphor": "核心数据拆解模块",
            "visualAnchor": "大数字滚动与趋势折线",
        }
        claim = str(fact.get("claim") or f"{topic}的核心拆解").strip()
        obj = str(metaphor.get("everydayMetaphor") or "信息动效模块")
        anchor = str(metaphor.get("visualAnchor") or obj)

        if idx == 0:
            default_mode = "cost_breakdown" if track == "business_data" else ("arch_flow" if track == "tech_architecture" else "key_points")
            subs = [
                {"index": 1, "startSec": 0.2, "endSec": 3.0, "text": f"看懂{topic[:14]}，先拆开最关键的那笔账。", "mode": "center_blank", "drawMode": "blank", "subject": "大字开篇", "verb": "居中标题轻柔浮现并留出停顿", "camera": "微呼吸", "sfxHint": "silent"},
                {"index": 2, "startSec": 3.5, "endSec": 7.5, "text": f"先用{obj[:12]}看清整体盘面。", "mode": "bottom", "drawMode": "metric_hero", "subject": obj, "verb": f"{anchor}以大数字和主模块展开", "camera": "微推进", "sfxHint": "click"},
                {"index": 3, "startSec": 7.9, "endSec": 11.8, "text": claim[:20] if len(claim) >= 8 else "关键占比决定最终结果走向。", "mode": "bottom", "drawMode": default_mode, "subject": obj, "verb": "子项依次展开并高亮核心项", "camera": "稳态", "sfxHint": "whoosh"},
                {"index": 4, "startSec": 14.2, "endSec": 17.4, "text": "表象数字之下，结构才是关键。", "mode": "bottom", "drawMode": default_mode, "subject": obj, "verb": "经过无字幕留白后定格收束", "camera": "稳态收束", "sfxHint": "reveal"},
            ]
            dur = 18.0
        elif idx == target - 1:
            subs = [
                {"index": 1, "startSec": 0.3, "endSec": 4.2, "text": f"把{obj[:10]}拉长时间维度看变化。", "mode": "bottom", "drawMode": "trend_chart", "subject": "趋势折线图", "verb": "双曲线平滑显影展开", "camera": "微推进", "sfxHint": "riser"},
                {"index": 2, "startSec": 4.6, "endSec": 8.6, "text": claim[:20] if len(claim) >= 8 else "越过临界点后效率加速释放。", "mode": "bottom", "drawMode": "trend_chart", "subject": "关键拐点标注", "verb": "拐点气泡高亮弹出", "camera": "稳态", "sfxHint": "reveal"},
                {"index": 3, "startSec": 11.2, "endSec": 14.4, "text": f"记住{topic[:12]}背后这一个核心杠杆。", "mode": "center_blank", "drawMode": "blank", "subject": "收尾结论", "verb": "图表淡出，居中结论句定格", "camera": "静止收束", "sfxHint": "bass_drop"},
            ]
            dur = 15.0
        else:
            subs = [
                {"index": 1, "startSec": 0.3, "endSec": 4.2, "text": "把两种常见做法摆在一起直接比。", "mode": "bottom", "drawMode": "compare_cards", "subject": "双栏对比卡片", "verb": "左侧基准卡滑入", "camera": "居中稳态", "sfxHint": "whoosh"},
                {"index": 2, "startSec": 4.6, "endSec": 8.8, "text": claim[:20] if len(claim) >= 8 else "效率差往往不在努力，而在结构设计。", "mode": "bottom", "drawMode": "compare_cards", "subject": "对比差值高亮", "verb": "右侧高亮卡与 VS 徽章弹出", "camera": "微推进", "sfxHint": "click"},
                {"index": 3, "startSec": 11.4, "endSec": 14.8, "text": "关键指标差出一个量级。", "mode": "bottom", "drawMode": "compare_cards", "subject": "KPI 指标收束", "verb": "数值与角标清晰定格", "camera": "稳态", "sfxHint": "reveal"},
            ]
            dur = 15.4

        sample_times = compute_cinema_sample_times(subs, dur)
        raw_cite = str(fact.get("citation") or "").strip()[:32]
        if raw_cite == verify_tag:
            raw_cite = ""
        m_vmode = str(metaphor.get("visualMode") or "").strip().lower()
        fallback_recipe = "architecture_flow" if track == "tech_architecture" else "editorial_infographic"
        seg_recipe = (
            req_vmode if req_vmode in CONCRETE_VISUAL_MODES
            else (m_vmode if m_vmode in CONCRETE_VISUAL_MODES else fallback_recipe)
        )
        segments.append({
            "sceneOrder": idx + 1,
            "shotType": _default_shot_type(idx, target),
            "cameraMove": "steady_pulse",
            "drawMode": seg_recipe,
            "visualMode": seg_recipe,
            "stepTag": f"PART {idx + 1:02d}",
            "badge": f"第 {idx + 1} 段 · 信息动效",
            "keyword": str(metaphor.get("concept") or f"段落 {idx + 1}")[:24],
            "narration": " ".join(s["text"] for s in subs if s.get("text"))[:120],
            "visualIntent": f"信息模块：{obj}（{anchor}），连续动效演绎 {len(subs)} 句字幕",
            "transitionHint": "段首尾 0.35s 柔和淡入淡出",
            "durationSec": dur,
            "subtitles": subs,
            "sampleTimes": sample_times,
            "evidenceIds": list(fact.get("evidenceIds") or []),
            "citation": raw_cite,
            "factVerificationTag": verify_tag,
            "beatCount": max(8, int(round(dur * 2))),
        })
    return segments
