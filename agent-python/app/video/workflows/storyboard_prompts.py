from __future__ import annotations

from app.video.workflows.shot_recipes import (
    CONCRETE_VISUAL_MODES,
    build_concept_recipe_catalog,
    build_storyboard_recipe_enum,
)

_CONCEPT_CREATIVE_LENSES: tuple[tuple[str, str], ...] = (
    ("反常识实验推演流", "从违背直觉的现场异象切入，通过动态物理模拟或对照实验层层剥开底层机制"),
    ("微观因果放大流", "把看不见的微小触发点放大成连锁反应，让观众亲眼看见细微变化如何跨过临界点"),
    ("时空对比与演进流", "拉开时间或空间尺度做前后对照，用运动轨迹、波形或状态迁移揭示变化本质"),
    ("视角翻转与本质收束流", "先呈现大众习以为常的表象，再切换高维视角完成认知反转与克制而有余韵的收尾"),
)

STYLE_SLUG_CHOICES = (
    "ordo-swiss-cinema（深空金融终端：商业/数据/发布会） | "
    "ordo-paper-explainer（经济学人暖纸：人文/经济/认知） | "
    "ordo-data-brief（工程蓝图暗格：技术/代码/系统架构） | "
    "ordo-apple-light（极简苹果纯白：产品/数码/极简评测） | "
    "ordo-editorial-poster（高对比杂志海报：锐利观点/反常识反转） | "
    "ordo-warm-film（复古胶片纪实：历史/人物/故事叙事） | "
    "ordo-fresh-studio（清爽薄荷浅绿：效率/学习/轻盈干货）"
)


def build_concepts_system_prompt(
    *,
    vmode: str,
    duration_guidance: str,
    is_refining_current: bool,
    is_regenerate: bool,
    direction_hint: str,
    regenerate_attempt: int,
    aspect_ratio: str = "16:9",
) -> tuple[str, str]:
    """Returns (system_prompt, creative_lens_block) for Layer 1A concept planning."""
    regen_rules = ""
    creative_lens_block = ""
    if is_refining_current:
        regen_rules = (
            "\n\n【按用户想法改写主线规则】\n"
            "- 用户希望在当前方案（`currentPlan`）的基础上，按照 `directionHint` 调整整条视频的主线走向与段落拆解。\n"
            "- `directionHint` 是最高优先级指令：请保留或顺势微调与新方向契合的前半段/核心机制，并按新方向自然重排转折、铺垫与结尾升华（允许在目标时长范围内增减段数）。\n"
            "- 同步更新 `oneLineThesis`、`ahaMoment` 与 `visualBible`，确保全片基调与新结局衔接顺畅、不割裂。\n"
            "- 若提供了 `lockedMetaphors`，必须原样保留这些已锁定卡片，并围绕它们衔接和重写未锁定段落。"
        )
    elif is_regenerate:
        if not direction_hint:
            lens_name, lens_desc = _CONCEPT_CREATIVE_LENSES[(max(1, regenerate_attempt) - 1) % len(_CONCEPT_CREATIVE_LENSES)]
            creative_lens_block = f"本轮策划视角（第 {max(1, regenerate_attempt)} 次换切角）：【{lens_name}】——{lens_desc}。"
        regen_rules = (
            "\n\n【重新规划防重复铁律】\n"
            "- 用户正在点击「重新规划」寻找全新的论点拆解与视觉结构。\n"
            "- 严禁复述 `avoidMetaphors` 里已否决的结构或文案，请换一个更锐利的分析切角。\n"
            "- 若提供了 `directionHint`，必须将其视为最高优先级规划方向。\n"
            "- 若提供了 `lockedMetaphors`，必须原样保留这些已锁定卡片，并围绕它们补全其余未锁定模块。"
        )

    is_portrait = str(aspect_ratio or "16:9").strip() == "9:16"
    canvas_label = "9:16 竖屏电影感知识科普短片（对标抖音/小红书 #vibe知识大赏 / 3Blue1Brown 竖屏精品）" if is_portrait else "16:9 电影感知识科普短片（对标 3Blue1Brown / Kurzgesagt / Vox / Apple 发布会）"
    vmode_lock_rule = (
        f"用户已指定全片镜头参考为【{vmode}】，各段 visualMode 优先设为 \"{vmode}\"。"
        if vmode in CONCRETE_VISUAL_MODES
        else "当前为【自由电影导演模式】：鼓励优先设计最具象、最有电影氛围感的视觉舞台（如数据概率星河、物理光影/烟雾现象隐喻、流体/粒子仿真、景深焦点切换、动态几何/图表），下方镜头参考列表仅作可选启发，绝不强行套模板或画空心文字卡片。"
    )
    recipe_catalog_text = build_concept_recipe_catalog()
    recipe_enum_text = build_storyboard_recipe_enum()

    system_prompt = (
        f"你是 {canvas_label} 的总导演与视觉策划。\n"
        f"{vmode_lock_rule}\n"
        "【反卡片铁律（Show, Don't Tell）】\n"
        "- 严禁把科普、物理、心理、概率或原理拆成「3–4 个并排空心文字卡片盒子」来糊弄观众！\n"
        "- 讲现象和原理必须把真实过程「演出来」（如用滚动概率数字与粒子时间轴把抽象概率变成震撼对比；用蜡烛火焰、冷暖打光、飘散白烟与微观粒子把物理机制演活；用真实车流/电路/波形演绎因果链）。\n\n"
        f"可选视觉参考（仅作启发，非硬模板）：\n{recipe_catalog_text}\n\n"
        "请根据选题与事实包，输出严格 JSON：\n"
        "{\n"
        "  \"worldPreset\": \"nocturne\" | \"fable\",\n"
        "  \"recommendedStyleSlug\": \"从下方 7 个风格标识中挑选最贴合本选题的 1 个\",\n"
        "  \"oneLineThesis\": \"一句话核心论点（<=28字）\",\n"
        "  \"ahaMoment\": \"全片最让人恍然大悟的视觉反转或结构结论是什么\",\n"
        "  \"visualBible\": \"全片统一的视觉舞台语言、共享主角造型（跨段连贯锚点）、光影氛围与数据口径（80-160字）\",\n"
        "  \"conceptMetaphors\": [\n"
        "    {\n"
        "      \"concept\": \"本段核心论点标题\",\n"
        f"      \"visualMode\": {recipe_enum_text},\n"
        "      \"everydayMetaphor\": \"本段具体的电影化画面演法（如：极窄 1.25% 刻度与 8000 年星尘时间轴对比 / 蜡烛余烬与飘散白烟的冷暖光影 / 俯视公路 15 辆几何小车刹车冲击波）\",\n"
        "      \"visualAnchor\": \"屏上真正要画出来的具体视觉主角、材质光影、粒子/烟雾运动状态或关键数字\",\n"
        "      \"whyItClicks\": \"观众不看小字光看画面就能秒懂的亮点\"\n"
        "    }\n"
        "  ]\n"
        "}\n\n"
        f"可选视觉风格（recommendedStyleSlug）：{STYLE_SLUG_CHOICES}\n"
        "- 若选浅色风格（ordo-paper-explainer / ordo-apple-light / ordo-fresh-studio），worldPreset 填 fable；其余深色风格填 nocturne。\n"
        "- 若用户输入中指定了 `requiredWorldPreset`，则 `worldPreset` 须遵从该值。\n\n"
        "硬性门槛：\n"
        f"1. {duration_guidance} 每段只聚焦 1 个充满生命力的动态主角，禁止设计 3–4 个并排空心文字卡片。\n"
        "2. 严禁虚构权威出处；无用户数据时使用合理估算值并注明「行业测算示意」。\n"
        f"{regen_rules}\n"
        "仅输出合法 JSON，不要任何解释文字。"
    )
    return system_prompt, creative_lens_block


def build_storyboard_system_prompt(
    *,
    vmode: str,
    world_preset: str,
    count_instruction: str,
    target_duration_sec: int,
    aspect_ratio: str = "16:9",
) -> str:
    sb_recipe_enum = build_storyboard_recipe_enum()
    is_portrait = str(aspect_ratio or "16:9").strip() == "9:16"
    canvas_desc = "9:16 竖屏（1080×1920，纵向居中大片留白，底部 360px 留给电影字幕与手机安全区）" if is_portrait else "16:9 横屏（1920×1080，底部 148px 留给电影字幕）"
    vmode_desc = (
        f"镜头参考偏向【{vmode}】"
        if vmode in CONCRETE_VISUAL_MODES
        else "自由电影导演模式：每段自由融合最贴合科普主题的视觉语言（粒子/光影/具象科普物体/数据时间轴/物理仿真/电影排印），visualMode 仅填最接近的分类标签"
    )
    seg_dur_hint = "12-16 秒" if (target_duration_sec == 30 or is_portrait) else "14-20 秒"
    return (
        f"你是 {canvas_desc} 电影感知识科普短片导演（对标 3Blue1Brown / Vox / #vibe知识大赏 爆款科普）。"
        f"{vmode_desc}。观众读电影感单行字幕，同时看主舞台真正会动、有光影层次与生命力的视觉演进，**严禁设计 3–4 个并排空心文字卡片**！\n\n"
        f"请基于给定的 worldPreset（{world_preset}）与 conceptMetaphors，{count_instruction}，"
        f"每段时长 {seg_dur_hint}，每段围绕 1 个核心动态舞台演进 3-5 句克制利落的短字幕，禁止 3-4 秒就硬切。\n\n"
        "严格输出 JSON：{\"sharedMotifSpec\": \"...\", \"segments\": [...]}\n"
        "- sharedMotifSpec（可选，<=240字）：描述全片跨段复用的核心主角/视觉符号（如统一蜡烛比例与配色、统一时间轴与轨道质感、冷暖光源方向），保证相邻段落造型一致不割裂。\n"
        "每个 segment 包含：\n"
        "- segmentOrder (1..N)\n"
        "- title (段落简短标题，如：白烟中的可燃蜡蒸气)\n"
        f"- visualMode ({sb_recipe_enum}，承接对应 conceptMetaphors 的 visualMode)\n"
        "- durationSec (11.0 - 22.0)\n"
        "- visualStage (详细描述屏上真正要画出来的动态舞台、具象科普物体/数据粒子/光影氛围与镜头推拉，严禁写成多列文字卡片)\n"
        "- subtitles (3-5 项，按时间顺序排列)：\n"
        "  - startSec, endSec (单句停留 2.5-4.6s；每段中后段或结尾留一次 1.5-2.8s 呼吸留白供画面揭晓)\n"
        "  - text (电影感极简中文短句，8-18 字，有节奏与共鸣)\n"
        "  - mode (\"center_blank\" 仅用于开篇提问或结尾金句 | \"bottom\" 底部电影字幕)\n"
        "  - subject (屏上可见的核心视觉主角或数据节点)\n"
        "  - verb (字幕出现后 0.3s 内发生的具体动效：如数字滚动落定、白烟升腾与火光漫反射、镜头推近微距、粒子聚集、景深虚化切换)\n"
        "  - camera (如：微推进 1.0x→1.06x / 特写拉远 / 稳态凝视)\n"
        "  - sfxHint (事件音效提示：click / riser / reveal / bass_drop / whoosh / silent)\n"
        "- evidenceIds (字符串数组), citation (出处或『行业测算示意』)\n\n"
        "硬性自查：\n"
        "1. 每段只突出 1 个视觉焦点，保留高级大留白与明暗层次，绝不堆满密密麻麻的小字。\n"
        "2. 鼓励用干净的几何/矢量/Canvas 笔触与光影绘制有辨识度的科普具象物（如蜡烛、火柴、棱镜、星球、齿轮、波形、细胞、分子），但避免过度复杂的写实人脸细节。\n"
        "3. 若输入中提供了 directionHint，全片立意、转折铺垫与结尾升华必须严格呼应该方向。\n"
        "4. 仅输出合法 JSON，不要任何解释文字；JSON 字符串值内部严禁使用英文双引号 \"，如需引用请统一用中文「」，严禁尾逗号。"
    )
