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

    vmode_lock_rule = (
        f"用户已指定全片统一镜头配方为【{vmode}】，所有段落的 visualMode 必须严格设为 \"{vmode}\"。"
        if vmode in CONCRETE_VISUAL_MODES
        else f"用户选择了「AI 按段自动混搭」：请根据每段内容性质，从下方 {len(CONCRETE_VISUAL_MODES)} 张非卡片镜头配方卡中挑选最贴题、最直观的 visualMode，且相邻段落尽量切换不同配方，绝不整片都做成同一种卡片。"
    )
    recipe_catalog_text = build_concept_recipe_catalog()
    recipe_enum_text = build_storyboard_recipe_enum()

    system_prompt = (
        "你是 16:9 电影感知识短片（对标 3Blue1Brown / Kurzgesagt 极简几何 / Vox / Apple 广告 / lemo-opuscar）的总导演与视觉策划。\n"
        f"{vmode_lock_rule}\n"
        "【反卡片铁律（Show, Don't Tell）】\n"
        "- 严禁把科普、物理、交通、原理或故事拆成「3–4 个并排空心文字卡片盒子」来糊弄观众！\n"
        "- 讲现象和原理必须把真实过程「演出来」（例如幽灵堵车就画一条公路上十几辆运动的俯视小车和向后扩散的红色刹车波；系统拥堵就画密密麻麻奔涌的脉冲数据包撞向瓶颈），而不是放 4 个写满说明字的方框！\n\n"
        f"{recipe_catalog_text}\n\n"
        "请根据选题与事实包，输出严格 JSON：\n"
        "{\n"
        "  \"worldPreset\": \"nocturne\" | \"fable\",\n"
        "  \"recommendedStyleSlug\": \"从下方 7 个风格标识中挑选最贴合本选题的 1 个\",\n"
        "  \"oneLineThesis\": \"一句话核心论点（<=28字）\",\n"
        "  \"ahaMoment\": \"全片最让人恍然大悟的视觉反转或结构结论是什么\",\n"
        "  \"visualBible\": \"全片统一的视觉舞台语言、镜头节奏与数据口径（80-150字）\",\n"
        "  \"conceptMetaphors\": [\n"
        "    {\n"
        "      \"concept\": \"本段核心论点标题\",\n"
        f"      \"visualMode\": {recipe_enum_text},\n"
        "      \"everydayMetaphor\": \"本段具体的画面演法（如：俯视公路 15 辆几何小车依次刹车形成逆向红波 / 分层架构发光数据包流 / 左右对比实验台 / 代码逐行高亮演示）\",\n"
        "      \"visualAnchor\": \"屏上真正要画出来的具体视觉元素、运动状态、关键数字或手绘草图要素\",\n"
        "      \"whyItClicks\": \"观众不看小字光看画面就能秒懂的亮点\"\n"
        "    }\n"
        "  ]\n"
        "}\n\n"
        f"可选视觉风格（recommendedStyleSlug）：{STYLE_SLUG_CHOICES}\n"
        "- 若选浅色风格（ordo-paper-explainer / ordo-apple-light / ordo-fresh-studio），worldPreset 填 fable；其余深色风格填 nocturne。\n"
        "- 若用户输入中指定了 `requiredWorldPreset`，则 `worldPreset` 须遵从该值。\n\n"
        "硬性门槛：\n"
        f"1. {duration_guidance} 每段只聚焦 1 个充满生命力的动态主角，禁止设计 3–4 个并排空心文字卡片。\n"
        "2. 严禁虚构权威财报出处；无用户数据时使用合理估算值并注明「行业测算示意」。\n"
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
) -> str:
    sb_recipe_enum = build_storyboard_recipe_enum()
    vmode_desc = (
        f"全片锁定镜头配方为【{vmode}】"
        if vmode in CONCRETE_VISUAL_MODES
        else f"按每段 conceptMetaphors[i].visualMode 混搭 {len(CONCRETE_VISUAL_MODES)} 种非卡片镜头配方"
    )
    seg_dur_hint = "14-16 秒" if target_duration_sec == 30 else "15-22 秒"
    return (
        "你是 16:9 电影感知识短片导演（对标 3Blue1Brown / Kurzgesagt 极简几何 / Vox / lemo-opuscar）。"
        f"{vmode_desc}。观众读底部单行极简字幕，同时看上方 80% 真正会动、有生命力的视觉舞台演进，**严禁设计 3–4 个并排空心文字卡片**！\n\n"
        f"请基于给定的 worldPreset（{world_preset}）与 conceptMetaphors，{count_instruction}，"
        f"每段时长 {seg_dur_hint}，每段围绕 1 个核心动态舞台演进 3-5 句短字幕，禁止 3-4 秒就硬切。\n\n"
        "严格输出 JSON：{\"segments\": [...]}\n"
        "每个 segment 包含：\n"
        "- segmentOrder (1..N)\n"
        "- title (段落简短标题，如：幽灵刹车波扩散)\n"
        f"- visualMode ({sb_recipe_enum}，严格承接对应 conceptMetaphors 的 visualMode)\n"
        "- durationSec (14.0 - 22.0)\n"
        "- visualStage (详细描述屏上真正要画出来的动态舞台、运动主体/手绘草图/大字编排与镜头推拉，严禁写成多列文字卡片)\n"
        "- subtitles (3-5 项，按时间顺序排列)：\n"
        "  - startSec, endSec (单句停留 2.8-4.8s；每段结尾或中后段留一次 2.0-3.2s 无字幕看图/揭晓空档)\n"
        "  - text (单行极简电影字幕，10-20 个中文字，口语利落)\n"
        "  - mode (\"center_blank\" 仅用于开篇提问或结尾核心结论 | \"bottom\" 底部单行)\n"
        "  - drawMode (\"blank\" | \"metric_hero\" | \"cost_breakdown\" | \"compare_cards\" | \"trend_chart\" | \"bar_rank\" | \"arch_flow\" | \"key_points\")\n"
        "  - subject (屏上可见的核心模块：如大数字卡 / 成本拆解条 / 双栏对比卡 / 折线趋势图 / 架构节点流)\n"
        "  - verb (字幕出现后 0.3s 内发生的具体动效：如数字滚动落定、成本分段展开、对比卡弹性入场、折线拐点显影)\n"
        "  - camera (如：微推进 1.0x→1.03x / 稳态定格)\n"
        "  - sfxHint (事件音效提示：click / riser / reveal / bass_drop / whoosh / silent)\n"
        "- evidenceIds (字符串数组), citation (出处或『行业测算示意』)\n\n"
        "硬性自查：\n"
        "1. 每段只突出 1 个核心图表/对比模块，保留大留白呼吸感，绝不堆满小字。\n"
        "2. 若输入中提供了 directionHint，全片旁白立意、转折铺垫与结尾升华必须严格呼应该方向。\n"
        "3. 禁止规划手绘人物、人脸、手掌或复杂写实物体。\n"
        "4. 仅输出合法 JSON，不要任何解释文字；JSON 字符串值内部严禁使用英文双引号 \"，如需引用请统一用中文「」，严禁尾逗号。"
    )
