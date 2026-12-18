from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from pathlib import Path
import re
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.tts.edge_tts_service import synthesize_speech
from app.video.audio.bgm_catalog import compute_scene_beats, get_bgm_info
from app.video.facts.factory import create_fact_provider
from app.video.facts.rag_kb_provider import RagRetrieverFn
from app.video.storage import get_video_tmp_dir


class StoryboardState(TypedDict, total=False):
    topic: str
    knowledge_mode: str
    audio_mode: str
    reference_text: str
    user_id: int | None
    kb_sources: list[dict[str, Any]] | None
    bgm_id: str
    bgm_bpm: int
    bgm_beat_offset_ms: int
    voice_id: str
    scene_count: int
    synthesize_tts: bool
    style_name: str
    style_meta: dict[str, Any]
    llm_config: LlmConfig | None
    fact_bundle: dict[str, Any]
    visual_bible: str
    scenes: list[dict[str, Any]]
    usage_records: list[dict[str, Any]]


def _extract_keyword(text: str, fallback: str = "核心要点") -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return fallback
    first = re.split(r"[。！？；;\n]", clean)[0].strip()
    return first[:22] if first else fallback


VALID_SHOT_TYPES = ("hook_title", "hero_demo", "split_compare", "data_reveal", "finale_punch")
VALID_CAMERA_MOVES = ("push_in", "pull_out", "pan_right", "steady_pulse")


def _default_shot_type(idx_zero: int, total: int) -> str:
    if idx_zero == 0:
        return "hook_title"
    if idx_zero == total - 1:
        return "finale_punch"
    cycle = ("hero_demo", "split_compare", "data_reveal")
    return cycle[(idx_zero - 1) % len(cycle)]


def _default_camera_move(idx_zero: int) -> str:
    return VALID_CAMERA_MOVES[idx_zero % len(VALID_CAMERA_MOVES)]


def _build_deterministic_scenes(
    *,
    topic: str,
    facts: list[dict[str, Any]],
    audio_mode: str,
    scene_count: int,
) -> list[dict[str, Any]]:
    scenes: list[dict[str, Any]] = []
    target = max(3, min(8, scene_count or max(3, min(5, len(facts) + 1))))

    # Scene 1: Hook
    scenes.append(
        {
            "sceneOrder": 1,
            "shotType": "hook_title",
            "cameraMove": "push_in",
            "stepTag": "OPENING HOOK",
            "badge": "01 · 开篇钩子",
            "keyword": topic[:22],
            "narration": f"30秒看懂：{topic}，为什么多数人第一步就做错了？",
            "visualIntent": "全屏电影感大字动效开场 + 柔和聚光灯与大比例几何剪影，微推镜头切入",
            "transitionHint": "鼓点硬切 + 幕内向上弹性推入",
            "evidenceIds": facts[0].get("evidenceIds", []) if facts else [],
            "citation": facts[0].get("citation", "") if facts else "",
            "factVerificationTag": facts[0].get("verificationTag", "公开通识/待核实") if facts else "公开通识/待核实",
            "beatCount": 8,
        }
    )

    transitions = (
        "鼓点硬切 + 左右对比卡片弹入",
        "鼓点硬切 + 关键数字计数推进",
        "鼓点硬切 + 增长曲线平滑展开",
        "鼓点硬切 + 核心结论定格收束",
    )

    for idx in range(1, target):
        fact = facts[min(idx - 1, len(facts) - 1)] if facts else {}
        claim = str(fact.get("claim") or f"核心拆解第 {idx} 步").strip()
        detail = str(fact.get("detail") or claim).strip()
        is_last = idx == target - 1
        badge = f"0{idx + 1} · 总结结论" if is_last else f"0{idx + 1} · 关键拆解"
        narration = (
            claim[:36]
            if audio_mode == "beat_sync"
            else (detail[:68] if len(detail) > len(claim) else f"{claim}。记住这个关键判断边界。")
        )
        scenes.append(
            {
                "sceneOrder": idx + 1,
                "shotType": _default_shot_type(idx, target),
                "cameraMove": _default_camera_move(idx),
                "stepTag": f"STEP 0{idx + 1}",
                "badge": badge,
                "keyword": _extract_keyword(claim, f"要点 {idx}"),
                "narration": narration,
                "visualIntent": (
                    "左右分屏强对比误区与正确做法（主体占屏 60%+）" if idx == 1 else
                    ("动态数据柱状图与核心指标增长" if idx == 2 else
                     ("折线趋势图动态绘出与高亮节点" if idx == 3 else "全屏金句定格与核心主体收束"))
                ),
                "transitionHint": transitions[(idx - 1) % len(transitions)],
                "evidenceIds": list(fact.get("evidenceIds") or []),
                "citation": str(fact.get("citation") or ""),
                "factVerificationTag": str(fact.get("verificationTag") or "公开通识/待核实"),
                "beatCount": 8,
            }
        )

    return scenes


def _build_storyboard_graph(rag_retriever: RagRetrieverFn | None = None):
    def layer0_facts(state: StoryboardState) -> StoryboardState:
        provider = create_fact_provider(state.get("knowledge_mode"), rag_retriever=rag_retriever)
        ctx: dict[str, Any] = {
            "referenceText": state.get("reference_text") or "",
            "userId": state.get("user_id"),
        }
        if state.get("kb_sources") is not None:
            ctx["kbSources"] = state["kb_sources"]
        bundle = provider.build_facts(state.get("topic") or "", ctx)
        if state.get("knowledge_mode") == "KB" and not bundle.facts:
            raise WorkflowError(
                "当前工作区知识库无可用资料或未命中相关证据，请先上传资料或改选「独立创作」模式。",
                status_code=422,
                code="EMPTY_KNOWLEDGE_BASE",
                details={"warnings": list(bundle.warnings)},
            )
        return {"fact_bundle": bundle.to_dict()}

    def layer1_storyboard(state: StoryboardState) -> StoryboardState:
        bundle = state["fact_bundle"]
        facts = bundle.get("facts") or []
        audio_mode = state.get("audio_mode") or "beat_sync"
        scene_count = int(state.get("scene_count") or 4)
        llm_config = state.get("llm_config")
        usage_records = list(state.get("usage_records") or [])

        if llm_config is not None:
            style_name = str(state.get("style_name") or "").strip()
            style_meta = state.get("style_meta") or {}
            bg0 = str((style_meta.get("bgStops") or ["#FBF8F1"])[0]).lstrip("#")
            is_light_style = True
            if len(bg0) == 6:
                try:
                    lum = (0.299 * int(bg0[0:2], 16) + 0.587 * int(bg0[2:4], 16) + 0.114 * int(bg0[4:6], 16)) / 255.0
                    is_light_style = lum > 0.52
                except ValueError:
                    is_light_style = True
            if any(k in style_name for k in ("夜曲", "暗调", "蓝图", "黑")):
                is_light_style = False
            elif any(k in style_name for k in ("寓言", "暖纸", "纸感")):
                is_light_style = True

            mother_tone = (
                f"当前所选母版：【寓言 · 暖纸三层视差舞台】（{style_name or '默认暖白纸感'}）——浅暖纸背景 + 远/中/近三层视差舞台 + 色块拼接道具/剪影小剧场。visualBible 与各幕 visualIntent 严禁写成「纯黑空间」或「深空背景」！"
                if is_light_style
                else f"当前所选母版：【夜曲 · 深邃暗调机制空间】（{style_name or '夜曲暗调电影风'}）——午夜深石板蓝空间 + 聚光灯 + 连续推拉运镜 + 极简发光几何/结构推演。"
            )
            system_prompt = (
                "你是抖音 #Vibe知识大赏（深度对标 HeyChengC/vibe-knowledge-film 电影短片文法）的顶级视觉短视频导演。\n"
                f"{mother_tone}\n"
                "核心理念：「观众读底部一行极简电影字幕，同时看屏幕 80% 纯净动画把概念像小电影一样演出来」。严禁做成每幕堆标题框与灰卡片的 PPT！\n"
                "严格输出 JSON 对象：{\"visualBible\":\"...\",\"scenes\":[...]}\n"
                "1. visualBible（60-140字）：严格贴合上述母版色调，定义贯通全片的「核心视觉主角、大比例舞台构图（占屏55%+）与演变主线」。\n"
                "2. scenes 数组每项必须包含：\n"
                "   - sceneOrder (1..N)\n"
                "   - shotType：必须从 [\"hook_title\", \"hero_demo\", \"split_compare\", \"data_reveal\", \"finale_punch\"] 选取，相邻两幕禁止重复（第1幕优先 hook_title，末幕优先 finale_punch）\n"
                "   - cameraMove：从 [\"push_in\", \"pull_out\", \"pan_right\", \"steady_pulse\"] 选取\n"
                "   - stepTag (简短英文大写标签，如 OPENING HOOK / FOLDING PHYSICS / FINAL TRUTH，≤18字符)\n"
                "   - badge (如 01 · 开场钩子)\n"
                "   - keyword (仅用于开场/收尾或分镜列表标识的短标题，4-10个中文字)\n"
                f"   - narration (音频模式={audio_mode}：beat_sync 时为底部单行极简电影字幕 10-18 字，精炼有力；narrated 时为 24-46 字自然口播)\n"
                "   - visualIntent (具体大比例舞台演绎动作，要求主体/道具/剪影占画幅宽度 55%-72%，严禁写“顶部大标题+灰卡片”)\n"
                "   - transitionHint (幕内首尾 0.18s 动效衔接)\n"
                "   - evidenceIds (字符串数组), citation (出处), beatCount (6或8)\n"
                "仅输出合法 JSON，不要任何解释文字。"
            )
            user_prompt = json.dumps(
                {"topic": state.get("topic"), "sceneCount": scene_count, "facts": facts},
                ensure_ascii=False,
            )
            client = AsyncLlmClient(llm_config)
            res = asyncio.run(
                client.chat(
                    [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    task_label="video_storyboard",
                )
            )
            usage_records.append(
                {
                    "requestId": res.request_id,
                    "provider": res.provider,
                    "model": res.model,
                    "status": "success",
                    "promptTokens": res.usage.get("prompt_tokens", 0),
                    "completionTokens": res.usage.get("completion_tokens", 0),
                    "totalTokens": res.usage.get("total_tokens", 0),
                    "estimatedCny": res.estimated_cny,
                    "latencyMs": res.latency_ms,
                    "taskLabel": "video_storyboard",
                }
            )
            raw = re.sub(r"^```(?:json)?\s*", "", res.content.strip()).rstrip("`").strip()
            try:
                parsed = json.loads(raw)
            except Exception as exc:
                raise WorkflowError(
                    f"模型返回的分镜 JSON 无法解析，请重试或切换更强的模型。（原始摘要：{raw[:120]}）",
                    status_code=502,
                    code="STORYBOARD_PARSE_ERROR",
                    usage_records=usage_records,
                ) from exc

            items = parsed.get("scenes") if isinstance(parsed, dict) else parsed
            visual_bible = str(parsed.get("visualBible") or "").strip()[:300] if isinstance(parsed, dict) else ""
            if not isinstance(items, list) or len(items) < 1:
                raise WorkflowError(
                    "模型未返回有效的分镜列表，请重试。",
                    status_code=502,
                    code="STORYBOARD_EMPTY",
                    usage_records=usage_records,
                )
            normalized = []
            total_n = min(8, len(items))
            for i, s in enumerate(items[:8], start=1):
                verify_tag = str(
                    s.get("factVerificationTag")
                    or ("知识库证据已关联" if state.get("knowledge_mode") == "KB" else "公开通识/待核实")
                )
                raw_citation = str(s.get("citation") or "").strip()[:32]
                if raw_citation == verify_tag:
                    raw_citation = ""
                raw_shot = str(s.get("shotType") or "").strip().lower()
                shot_type = raw_shot if raw_shot in VALID_SHOT_TYPES else _default_shot_type(i - 1, total_n)
                raw_cam = str(s.get("cameraMove") or "").strip().lower()
                camera_move = raw_cam if raw_cam in VALID_CAMERA_MOVES else _default_camera_move(i - 1)
                normalized.append(
                    {
                        "sceneOrder": i,
                        "shotType": shot_type,
                        "cameraMove": camera_move,
                        "stepTag": str(s.get("stepTag") or f"STEP {i:02d}")[:20].upper(),
                        "badge": str(s.get("badge") or f"0{i} · 分镜")[:16],
                        "keyword": str(s.get("keyword") or _extract_keyword(s.get("narration", "")))[:24],
                        "narration": str(s.get("narration") or "").strip()[:120],
                        "visualIntent": str(s.get("visualIntent") or "中段大比例动态视觉演示")[:200],
                        "transitionHint": str(s.get("transitionHint") or "鼓点硬切 + 幕内弹性推入")[:60],
                        "evidenceIds": list(s.get("evidenceIds") or []),
                        "citation": raw_citation,
                        "factVerificationTag": verify_tag,
                        "beatCount": max(4, min(16, int(s.get("beatCount") or 6))),
                    }
                )
            return {"scenes": normalized, "visual_bible": visual_bible, "usage_records": usage_records}

        scenes = _build_deterministic_scenes(
            topic=state.get("topic") or "未命名选题",
            facts=facts,
            audio_mode=audio_mode,
            scene_count=scene_count,
        )
        return {"scenes": scenes, "visual_bible": "", "usage_records": usage_records}

    def layer2_timing(state: StoryboardState) -> StoryboardState:
        audio_mode = state.get("audio_mode") or "beat_sync"
        bgm = get_bgm_info(state.get("bgm_id"))
        bpm = int(state.get("bgm_bpm") or bgm["bpm"])
        beat_offset_ms = int(state.get("bgm_beat_offset_ms") if state.get("bgm_beat_offset_ms") is not None else bgm["beatOffsetMs"])
        beat_sec = 60.0 / max(40, min(240, bpm))
        voice_id = state.get("voice_id") or "zh-CN-XiaoxiaoNeural"
        do_tts = bool(state.get("synthesize_tts", False))

        tts_cache_dir = get_video_tmp_dir() / "tts_cache"
        tts_cache_dir.mkdir(parents=True, exist_ok=True)

        timed_scenes: list[dict[str, Any]] = []
        for s in state["scenes"]:
            item = dict(s)
            if audio_mode == "beat_sync":
                beat_count = max(4, min(16, int(item.get("beatCount") or 8)))
                dur_sec = round(beat_count * beat_sec, 3)
                item["beatCount"] = beat_count
                item["durationSec"] = dur_sec
                item["audioDurationMs"] = int(round(dur_sec * 1000))
                item["beats"] = compute_scene_beats(dur_sec, bpm, beat_offset_ms)
                item["audioWords"] = []
                item["audioPath"] = ""
            else:
                narration = str(item.get("narration") or "").strip()
                text_hash = hashlib.sha256(f"{voice_id}|{narration}".encode("utf-8")).hexdigest()[:16]
                cached_mp3 = tts_cache_dir / f"{text_hash}.mp3"
                cached_meta = tts_cache_dir / f"{text_hash}.json"

                if do_tts and narration:
                    if cached_mp3.exists() and cached_meta.exists():
                        meta = json.loads(cached_meta.read_text(encoding="utf-8"))
                        item["audioPath"] = str(cached_mp3)
                        item["audioDurationMs"] = int(meta["durationMs"])
                        item["durationSec"] = round(int(meta["durationMs"]) / 1000.0, 3)
                        item["audioWords"] = meta.get("words") or []
                    else:
                        import asyncio

                        tts_res = None
                        for _attempt in range(2):
                            try:
                                tts_res = asyncio.run(synthesize_speech(text=narration, voice=voice_id))
                                break
                            except Exception:
                                tts_res = None
                        if tts_res:
                            cached_mp3.write_bytes(base64.b64decode(tts_res["audioBase64"]))
                            cached_meta.write_text(
                                json.dumps({"durationMs": tts_res["durationMs"], "words": tts_res["words"]}, ensure_ascii=False),
                                encoding="utf-8",
                            )
                            item["audioPath"] = str(cached_mp3)
                            item["audioDurationMs"] = int(tts_res["durationMs"])
                            item["durationSec"] = round(int(tts_res["durationMs"]) / 1000.0, 3)
                            item["audioWords"] = tts_res["words"]
                        else:
                            # Graceful deterministic timing estimate if offline
                            est_ms = max(2400, int(len(narration) * 230))
                            item["audioPath"] = ""
                            item["audioDurationMs"] = est_ms
                            item["durationSec"] = round(est_ms / 1000.0, 3)
                            item["audioWords"] = _synthetic_words(narration, est_ms)
                else:
                    est_ms = max(2400, int(len(narration) * 230))
                    item["audioPath"] = ""
                    item["audioDurationMs"] = est_ms
                    item["durationSec"] = round(est_ms / 1000.0, 3)
                    item["audioWords"] = _synthetic_words(narration, est_ms)

                item["beats"] = compute_scene_beats(item["durationSec"], bpm, beat_offset_ms)

            timed_scenes.append(item)

        return {"scenes": timed_scenes}

    graph = StateGraph(StoryboardState)
    graph.add_node("layer0_facts", layer0_facts)
    graph.add_node("layer1_storyboard", layer1_storyboard)
    graph.add_node("layer2_timing", layer2_timing)
    graph.add_edge(START, "layer0_facts")
    graph.add_edge("layer0_facts", "layer1_storyboard")
    graph.add_edge("layer1_storyboard", "layer2_timing")
    graph.add_edge("layer2_timing", END)
    return graph.compile()


def _synthetic_words(text: str, total_ms: int) -> list[dict[str, Any]]:
    chunks = [c for c in re.findall(r"[\u4e00-\u9fff]{1,3}|[A-Za-z0-9.%+-]+", text) if c]
    if not chunks:
        return []
    step = max(120, int((total_ms - 200) / len(chunks)))
    words = []
    for i, chunk in enumerate(chunks):
        words.append({"offsetMs": i * step, "durationMs": max(100, step - 20), "text": chunk})
    return words


def refresh_scene_timing(
    *,
    audio_mode: str,
    narration: str,
    beat_count: int = 8,
    bgm_bpm: int = 120,
    bgm_beat_offset_ms: int = 0,
    voice_id: str = "zh-CN-XiaoxiaoNeural",
    synthesize_tts: bool = True,
) -> dict[str, Any]:
    """Recomputes single-scene timing (and re-runs cached edge-tts in narrated mode) after copy/beat edits."""
    bpm = max(40, min(240, int(bgm_bpm or 120)))
    offset_ms = max(0, int(bgm_beat_offset_ms or 0))
    if audio_mode == "beat_sync":
        bc = max(4, min(16, int(beat_count or 8)))
        dur_sec = round(bc * (60.0 / bpm), 3)
        return {
            "beatCount": bc,
            "durationSec": dur_sec,
            "audioDurationMs": int(round(dur_sec * 1000)),
            "beats": compute_scene_beats(dur_sec, bpm, offset_ms),
            "audioWords": [],
            "audioPath": "",
        }

    clean_nar = str(narration or "").strip()
    tts_cache_dir = get_video_tmp_dir() / "tts_cache"
    tts_cache_dir.mkdir(parents=True, exist_ok=True)
    text_hash = hashlib.sha256(f"{voice_id}|{clean_nar}".encode("utf-8")).hexdigest()[:16]
    cached_mp3 = tts_cache_dir / f"{text_hash}.mp3"
    cached_meta = tts_cache_dir / f"{text_hash}.json"

    audio_path = ""
    audio_ms = max(2400, int(len(clean_nar) * 230))
    words: list[dict[str, Any]] = []

    if synthesize_tts and clean_nar:
        if cached_mp3.exists() and cached_meta.exists():
            meta = json.loads(cached_meta.read_text(encoding="utf-8"))
            audio_path = str(cached_mp3)
            audio_ms = int(meta["durationMs"])
            words = meta.get("words") or []
        else:
            tts_res = None
            for _attempt in range(2):
                try:
                    tts_res = asyncio.run(synthesize_speech(text=clean_nar, voice=voice_id))
                    break
                except Exception:
                    tts_res = None
            if tts_res:
                cached_mp3.write_bytes(base64.b64decode(tts_res["audioBase64"]))
                cached_meta.write_text(
                    json.dumps({"durationMs": tts_res["durationMs"], "words": tts_res["words"]}, ensure_ascii=False),
                    encoding="utf-8",
                )
                audio_path = str(cached_mp3)
                audio_ms = int(tts_res["durationMs"])
                words = tts_res["words"]
            else:
                words = _synthetic_words(clean_nar, audio_ms)
    else:
        words = _synthetic_words(clean_nar, audio_ms)

    dur_sec = round(audio_ms / 1000.0, 3)
    return {
        "beatCount": max(4, min(16, int(beat_count or 8))),
        "durationSec": dur_sec,
        "audioDurationMs": audio_ms,
        "beats": compute_scene_beats(dur_sec, bpm, offset_ms),
        "audioWords": words,
        "audioPath": audio_path,
    }


def run_storyboard_pipeline(
    *,
    topic: str,
    knowledge_mode: str,
    audio_mode: str = "beat_sync",
    reference_text: str = "",
    user_id: int | None = None,
    kb_sources: list[dict[str, Any]] | None = None,
    bgm_id: str = "pulse-minimal-120",
    bgm_bpm: int | None = None,
    bgm_beat_offset_ms: int | None = None,
    voice_id: str = "zh-CN-XiaoxiaoNeural",
    scene_count: int = 4,
    synthesize_tts: bool = False,
    style_name: str = "",
    style_meta: dict[str, Any] | None = None,
    llm_config: LlmConfig | None = None,
    rag_retriever: RagRetrieverFn | None = None,
) -> dict[str, Any]:
    if audio_mode not in ("beat_sync", "narrated"):
        raise WorkflowError("audio_mode 必须为 beat_sync 或 narrated。", status_code=400, code="INVALID_AUDIO_MODE")
    bgm = get_bgm_info(bgm_id)
    compiled = _build_storyboard_graph(rag_retriever=rag_retriever)
    final_state = compiled.invoke(
        {
            "topic": topic,
            "knowledge_mode": knowledge_mode,
            "audio_mode": audio_mode,
            "reference_text": reference_text,
            "user_id": user_id,
            "kb_sources": kb_sources,
            "bgm_id": bgm["id"],
            "bgm_bpm": int(bgm_bpm or bgm["bpm"]),
            "bgm_beat_offset_ms": int(bgm_beat_offset_ms if bgm_beat_offset_ms is not None else bgm["beatOffsetMs"]),
            "voice_id": voice_id,
            "scene_count": scene_count,
            "synthesize_tts": synthesize_tts,
            "style_name": style_name,
            "style_meta": style_meta or {},
            "llm_config": llm_config,
            "usage_records": [],
        }
    )
    return {
        "factBundle": final_state["fact_bundle"],
        "visualBible": final_state.get("visual_bible", ""),
        "scenes": final_state["scenes"],
        "bgm": {
            "id": bgm["id"],
            "bpm": int(bgm_bpm or bgm["bpm"]),
            "beatOffsetMs": int(bgm_beat_offset_ms if bgm_beat_offset_ms is not None else bgm["beatOffsetMs"]),
        },
        "usageRecords": final_state.get("usage_records", []),
    }
