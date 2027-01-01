from __future__ import annotations

import asyncio
import base64
import math
import re
from typing import Any, Callable

import edge_tts

VOICE_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "zh-CN-XiaoxiaoNeural",
        "baseVoice": "zh-CN-XiaoxiaoNeural",
        "label": "晓晓 · 知性自然女声",
        "labelEn": "Xiaoxiao (ZH Natural)",
        "lang": "zh-CN",
        "category": "mandarin",
        "hint": "清亮自然 · 知识讲解百搭首选",
        "defaultRate": 0,
        "pitch": "+0Hz",
    },
    {
        "id": "zh-CN-XiaoxiaoNeural:warm",
        "baseVoice": "zh-CN-XiaoxiaoNeural",
        "label": "晓晓 · 深夜电台女声",
        "labelEn": "Xiaoxiao (ZH Late-Night)",
        "lang": "zh-CN",
        "category": "mandarin",
        "hint": "温润降噪 · 深夜电台与情感治愈",
        "defaultRate": -6,
        "pitch": "-2Hz",
    },
    {
        "id": "zh-CN-YunxiNeural",
        "baseVoice": "zh-CN-YunxiNeural",
        "label": "云希 · 青年质感男声",
        "labelEn": "Yunxi (ZH Expressive)",
        "lang": "zh-CN",
        "category": "mandarin",
        "hint": "清朗生动 · 科技观点与故事解说",
        "defaultRate": 0,
        "pitch": "+0Hz",
    },
    {
        "id": "zh-CN-YunjianNeural",
        "baseVoice": "zh-CN-YunjianNeural",
        "label": "云健 · 沉稳商业男声",
        "labelEn": "Yunjian (ZH Steady)",
        "lang": "zh-CN",
        "category": "mandarin",
        "hint": "低沉稳健 · 商业分析与硬核拆解",
        "defaultRate": -2,
        "pitch": "-1Hz",
    },
    {
        "id": "zh-CN-YunjianNeural:cinema",
        "baseVoice": "zh-CN-YunjianNeural",
        "label": "云健 · 电影纪录片男声",
        "labelEn": "Yunjian (ZH Cinema)",
        "lang": "zh-CN",
        "category": "mandarin",
        "hint": "深沉磁性 · 电影独白与深度纪录",
        "defaultRate": -8,
        "pitch": "-4Hz",
    },
    {
        "id": "zh-TW-HsiaoChenNeural",
        "baseVoice": "zh-TW-HsiaoChenNeural",
        "label": "晓臻 · 台湾温润女声",
        "labelEn": "HsiaoChen (TW Warm)",
        "lang": "zh-TW",
        "category": "taiwan",
        "hint": "温和柔和 · 毫无播音腔的文艺女声",
        "defaultRate": -4,
        "pitch": "-1Hz",
    },
    {
        "id": "zh-TW-YunJheNeural",
        "baseVoice": "zh-TW-YunJheNeural",
        "label": "云哲 · 台湾播客男声",
        "labelEn": "YunJhe (TW Podcast)",
        "lang": "zh-TW",
        "category": "taiwan",
        "hint": "温厚舒缓 · 台湾播客主理人质感",
        "defaultRate": -4,
        "pitch": "-2Hz",
    },
    {
        "id": "en-US-AndrewMultilingualNeural",
        "baseVoice": "en-US-AndrewMultilingualNeural",
        "label": "Andrew · 科技播客男声",
        "labelEn": "Andrew (Bilingual Male)",
        "lang": "zh-CN",
        "category": "bilingual",
        "hint": "中英混排丝滑 · 科技设计播客男声",
        "defaultRate": -2,
        "pitch": "+0Hz",
    },
    {
        "id": "en-US-AvaMultilingualNeural",
        "baseVoice": "en-US-AvaMultilingualNeural",
        "label": "Ava · 故事播客女声",
        "labelEn": "Ava (Bilingual Female)",
        "lang": "zh-CN",
        "category": "bilingual",
        "hint": "中英混排丝滑 · 松弛对话感女声",
        "defaultRate": -2,
        "pitch": "+0Hz",
    },
)

VOICE_PRESET_BY_ID: dict[str, dict[str, Any]] = {str(v["id"]): v for v in VOICE_PRESETS}
LEGACY_VOICE_REMAP: dict[str, str] = {
    "zh-CN-XiaoyiNeural": "zh-CN-XiaoxiaoNeural:warm",
    "zh-CN-YunyangNeural": "zh-CN-YunjianNeural",
}
VALID_VOICE_IDS: frozenset[str] = frozenset(VOICE_PRESET_BY_ID.keys())


def resolve_voice_preset(voice: Any) -> dict[str, Any] | None:
    raw = str(voice or "").strip()
    if not raw:
        return VOICE_PRESETS[0]
    mapped = LEGACY_VOICE_REMAP.get(raw, raw)
    return VOICE_PRESET_BY_ID.get(mapped)

VALID_MOTION_TYPES: tuple[str, ...] = (
    "highlight",
    "steps",
    "compare",
    "stat",
    "bars",
    "curve",
    "none",
)


class TtsError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _trim_point(text: str, max_len: int = 28) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max(1, max_len - 1)].rstrip("，,、:：;； ") + "…"


def _pick_keyword_from_text(text: str) -> str:
    clean = str(text or "").strip()
    if not clean:
        return ""
    parts = [s.strip() for s in re.split(r"[｜|：:，,、\s]+", clean) if s.strip()]
    if not parts:
        return ""
    candidate = parts[-1] if len(parts) > 1 else parts[0]
    return candidate[:8]


def normalize_motion(raw: Any, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return normalize_motion(fallback, None) if fallback else {"type": "none"}
    mtype = raw.get("type") if raw.get("type") in VALID_MOTION_TYPES else "none"
    if mtype == "none":
        return {"type": "none"}

    if mtype == "highlight":
        text = str(raw.get("text") or "").strip()[:44]
        if not text:
            return normalize_motion(fallback, None) if fallback else {"type": "none"}
        keyword = str(raw.get("keyword") or "").strip()[:14]
        return {"type": "highlight", "text": text, "keyword": keyword}

    if mtype == "steps":
        raw_items = raw.get("items") if isinstance(raw.get("items"), list) else []
        items = [str(s or "").strip()[:34] for s in raw_items if str(s or "").strip()][:4]
        if len(items) < 1:
            return normalize_motion(fallback, None) if fallback else {"type": "none"}
        return {"type": "steps", "items": items}

    if mtype == "compare":
        left_text = str(raw.get("leftText") or "").strip()[:34]
        right_text = str(raw.get("rightText") or "").strip()[:34]
        if not left_text and not right_text:
            return normalize_motion(fallback, None) if fallback else {"type": "none"}
        return {
            "type": "compare",
            "leftLabel": str(raw.get("leftLabel") or "常见误区").strip()[:10] or "常见误区",
            "leftText": left_text or "凭感觉硬做",
            "rightLabel": str(raw.get("rightLabel") or "正确做法").strip()[:10] or "正确做法",
            "rightText": right_text or "按方法一步到位",
        }

    if mtype == "stat":
        value = str(raw.get("value") if raw.get("value") is not None else "").strip()[:14]
        if not value:
            return normalize_motion(fallback, None) if fallback else {"type": "none"}
        label = str(raw.get("label") or "").strip()[:26]
        percent = 82
        try:
            num_pct = float(raw.get("percent"))
            if math.isfinite(num_pct):
                percent = max(10, min(100, round(num_pct)))
        except (TypeError, ValueError):
            pass
        return {"type": "stat", "value": value, "label": label, "percent": percent}

    if mtype == "bars":
        raw_items = raw.get("items") if isinstance(raw.get("items"), list) else []
        items: list[dict[str, Any]] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            label = str(entry.get("label") or "").strip()[:10]
            try:
                val = float(entry.get("value"))
            except (TypeError, ValueError):
                continue
            if not label or not math.isfinite(val) or val < 0:
                continue
            display_raw = entry.get("display")
            display = str(display_raw if display_raw not in (None, "") else val).strip()[:10]
            items.append({"label": label, "value": min(1_000_000.0, round(val, 2)), "display": display})
            if len(items) >= 4:
                break
        if len(items) < 2:
            return normalize_motion(fallback, None) if fallback else {"type": "none"}
        return {"type": "bars", "items": items}

    if mtype == "curve":
        raw_pts = raw.get("points") if isinstance(raw.get("points"), list) else []
        points: list[int] = []
        for n in raw_pts:
            try:
                fn = float(n)
            except (TypeError, ValueError):
                continue
            if math.isfinite(fn):
                points.append(max(0, min(100, round(fn))))
            if len(points) >= 16:
                break
        safe_pts = points if len(points) >= 4 else [12, 22, 38, 58, 76, 89, 96]
        return {
            "type": "curve",
            "title": str(raw.get("title") or "").strip()[:22],
            "xLabel": str(raw.get("xLabel") or "").strip()[:10],
            "yLabel": str(raw.get("yLabel") or "").strip()[:10],
            "points": safe_pts,
            "fill": raw.get("fill") is not False,
        }

    return {"type": "none"}


def infer_motion_for_scene(
    *,
    badge: str = "",
    visual_text: str = "",
    raw_text: str = "",
    narration: str = "",
    index: int = 0,
) -> dict[str, Any]:
    badge_str = str(badge or "").strip()
    display = str(visual_text or "").strip()
    source = str(raw_text or display or narration or "").strip()
    if not source:
        return {"type": "none"}

    # 1. Opening hook -> highlight
    if index == 0:
        text = _trim_point(display or source, 26)
        return normalize_motion({"type": "highlight", "text": text, "keyword": _pick_keyword_from_text(text)})

    # 2. Conclusion/answer/big stat
    metric_match = re.search(r"(\d+(?:\.\d+)?\s*(?:%|倍|万|天|小时|分钟|元|步|个))", source)
    is_short_answer = bool(re.search(r"答案|结论|结果", badge_str)) or (
        len(source) <= 14 and bool(re.search(r"[0-9π²√]", source))
    )
    if is_short_answer:
        val = _trim_point(display or source, 12)
        return normalize_motion({"type": "stat", "value": val, "label": badge_str or "核心结论", "percent": 94})
    if metric_match and not re.search(r"思路|步骤", badge_str):
        val_str = metric_match.group(1)
        pct_num = 84
        if "%" in val_str:
            try:
                parsed = float(re.sub(r"[^0-9.]", "", val_str))
                if math.isfinite(parsed):
                    pct_num = max(18, min(100, round(parsed)))
            except ValueError:
                pct_num = 84
        return normalize_motion(
            {
                "type": "stat",
                "value": re.sub(r"\s+", "", val_str),
                "label": _trim_point(display or badge_str or source, 20),
                "percent": pct_num,
            }
        )

    # 3. Steps / derivation
    step_clauses = [s.strip() for s in re.split(r"[。！？；;→\n]+", source) if len(s.strip()) >= 3]
    if re.search(r"思路|步骤|推导|流程|方法", badge_str) and len(step_clauses) >= 2:
        return normalize_motion({"type": "steps", "items": [_trim_point(s, 26) for s in step_clauses[:4]]})

    # 4. Curve / trend / integral area
    if re.search(r"∫|积分|sin|cos|曲线|趋势|增长|复利|遗忘|走势|变化", source):
        points = [12, 20, 32, 48, 66, 82, 92, 97]
        x_label = "进程"
        if re.search(r"sin", source, re.IGNORECASE):
            points = [0, 31, 59, 81, 95, 100, 95, 81, 59, 31, 0]
            x_label = "0 → π"
        elif re.search(r"cos", source, re.IGNORECASE):
            points = [100, 92, 71, 42, 16, 4, 16, 42, 71, 92, 100]
            x_label = "0 → 2π"
        elif re.search(r"遗忘|下降|衰减", source):
            points = [100, 74, 56, 44, 36, 31, 28, 26]
            x_label = "时间"
        return normalize_motion(
            {
                "type": "curve",
                "title": _trim_point(display or badge_str or "趋势变化", 20),
                "xLabel": x_label,
                "yLabel": "",
                "points": points,
                "fill": True,
            }
        )

    # 5. Misconception / comparison
    if re.search(r"误区|不要|千万别|而不是|相比|对比|负号|容易错|踩坑|注意", source):
        clauses = [s.strip() for s in re.split(r"[，。！？；;]+", source) if s.strip()]
        left_text = _trim_point(clauses[0] if clauses else source, 24)
        right_text = _trim_point(clauses[1] if len(clauses) > 1 else "先拆解关键条件再执行", 24)
        return normalize_motion(
            {
                "type": "compare",
                "leftLabel": "容易忽略",
                "leftText": left_text,
                "rightLabel": "正确做法",
                "rightText": right_text,
            }
        )

    # 6. Multi-step derivation fallback
    if len(step_clauses) >= 2 or re.search(r"思路|步骤|方法|公式|先.*再", f"{badge_str} {source}"):
        parts = step_clauses if len(step_clauses) >= 2 else [s.strip() for s in re.split(r"[，,：:]+", source) if s.strip()]
        items = [_trim_point(s, 26) for s in parts[:4]]
        if len(items) >= 2:
            return normalize_motion({"type": "steps", "items": items})

    # 7. Default fallback -> highlight
    text = _trim_point(display or source, 26)
    return normalize_motion({"type": "highlight", "text": text, "keyword": _pick_keyword_from_text(text)})


def normalize_speech_text(raw: Any) -> str:
    s = re.sub(r"\r\n?", "\n", str(raw or ""))
    # Strip code blocks and convert common LaTeX expressions to spoken Chinese
    s = re.sub(r"```[\s\S]*?```", " ", s)
    s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"\2 分之 \1", s)
    s = re.sub(r"\\int_\{?([^{}\s^]+)\}?\^\{?([^{}\s]+)\}?", r"从 \1 到 \2 的定积分 ", s)
    s = re.sub(r"\\int", "积分 ", s)
    s = re.sub(r"\\mathrm\{d\}", "d ", s)
    s = re.sub(r"\\pi", "派", s)
    s = re.sub(r"\\infty", "无穷大", s)
    s = re.sub(r"\\sqrt\{([^{}]+)\}", r"根号下 \1", s)
    s = re.sub(r"\\cdot", " 乘以 ", s)
    s = re.sub(r"\\times", " 乘以 ", s)
    s = re.sub(r"\\sin", "sin ", s)
    s = re.sub(r"\\cos", "cos ", s)
    s = re.sub(r"\\tan", "tan ", s)
    s = re.sub(r"\\ln", "自然对数 ", s)
    s = re.sub(r"[$\\{}]", " ", s)

    # Unicode integrals, superscripts, fractions, operators
    s = re.sub(r"∫\s*[₀0]\s*\^\s*π", "从 0 到派的定积分 ", s)
    s = re.sub(r"∫\s*[₀0]\s*\^\s*([a-zA-Z0-9]+)", r"从 0 到 \1 的定积分 ", s)
    s = s.replace("∫", "积分 ")
    s = re.sub(r"π\s*[²2]\s*/\s*(\d+)", r"\1 分之派的平方", s)
    s = re.sub(r"π\s*/\s*(\d+)", r"\1 分之派", s)
    s = s.replace("π", "派")
    s = re.sub(
        r"(sin|cos|tan)\s*(?:²|\^2)\s*([a-zA-Z])?",
        lambda m: re.sub(r"\s+", " ", f"{m.group(1)} {m.group(2) or ''} 的平方"),
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"([a-zA-Z])\s*[·*×]\s*", r"\1 乘以 ", s)
    s = re.sub(r"([a-zA-Z0-9])\s*(?:²|\^2)", r"\1 的平方", s)
    s = re.sub(r"([a-zA-Z0-9])\s*(?:³|\^3)", r"\1 的立方", s)
    s = re.sub(r"\^([a-zA-Z0-9]+)", r" 的 \1 次方", s)
    s = s.replace("∞", "无穷大")
    s = s.replace("√", "根号 ")
    s = s.replace("≤", " 小于等于 ")
    s = s.replace("≥", " 大于等于 ")
    s = s.replace("≠", " 不等于 ")
    s = s.replace("≈", " 约等于 ")
    s = s.replace("±", " 正负 ")
    s = re.sub(r"\bd([xyzut])\b", r"d \1", s)
    s = re.sub(r"\b2I\b", "2 倍的 I", s)

    # Section brackets to spoken transitions
    s = re.sub(r"【\s*原题\s*】\s*", "先看原题，", s)
    s = re.sub(r"【\s*(?:简单)?思路\s*】\s*", "解题思路很简单，", s)
    s = re.sub(r"【\s*(?:最终)?答案\s*】\s*", "最终答案就是，", s)
    s = re.sub(r"【([^】]{1,14})】\s*", r"\1，", s)

    s = re.sub(r"[#*_`~<>|]", " ", s)
    s = re.sub(r"\[\d+\]", "", s)
    s = re.sub(r"([a-zA-Z])\s*/\s*\(([^)]+)\)", r"\1 除以 \2", s)
    s = re.sub(r"(\d+)\s*/\s*(\d+)", r"\2 分之 \1", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def clean_narration_for_speech(raw: Any) -> str:
    return normalize_speech_text(raw)


def _default_communicator_factory(text: str, voice: str, rate_str: str, pitch_str: str = "+0Hz") -> Any:
    return edge_tts.Communicate(text=text, voice=voice, rate=rate_str, pitch=pitch_str, boundary="WordBoundary")


async def synthesize_speech(
    *,
    text: Any = "",
    voice: str = VOICE_PRESETS[0]["id"],
    rate: Any = 0,
    timeout_sec: float = 15.0,
    communicator_factory: Callable[[str, str, str], Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(text, str):
        raise TtsError("配音文案必须是文字。", 400)
    cleaned = clean_narration_for_speech(text)
    if not cleaned:
        raise TtsError("配音文案不能为空。", 400)
    if len(cleaned) > 600:
        raise TtsError("单段配音文案最多 600 字。", 400)

    resolved_voice_raw = voice or VOICE_PRESETS[0]["id"]
    if not isinstance(resolved_voice_raw, str):
        raise TtsError("不支持的语音声线。", 400)
    preset = resolve_voice_preset(resolved_voice_raw)
    if preset is None:
        raise TtsError("不支持的语音声线。", 400)
    resolved_voice = str(preset["id"])
    base_voice = str(preset.get("baseVoice") or resolved_voice)
    pitch_str = str(preset.get("pitch") or "+0Hz")
    base_rate = int(preset.get("defaultRate") or 0)

    try:
        numeric_rate_f = float(rate if rate is not None else 0)
        if not math.isfinite(numeric_rate_f):
            numeric_rate = 0
        else:
            numeric_rate = round(numeric_rate_f)
    except (TypeError, ValueError):
        numeric_rate = 0

    if numeric_rate < -30 or numeric_rate > 40:
        raise TtsError("语速调整须在 -30% 到 +40% 之间。", 400)

    effective_rate = max(-35, min(40, numeric_rate + base_rate))
    rate_str = f"{'+' if effective_rate >= 0 else ''}{effective_rate}%"
    if communicator_factory is not None:
        communicator = communicator_factory(cleaned, base_voice, rate_str)
    else:
        communicator = _default_communicator_factory(cleaned, base_voice, rate_str, pitch_str)

    audio_chunks: list[bytes] = []
    words: list[dict[str, Any]] = []

    async def _collect() -> None:
        async for chunk in communicator.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                data = chunk.get("data")
                if data:
                    audio_chunks.append(bytes(data))
            elif ctype == "WordBoundary":
                offset_raw = chunk.get("offset", 0) or 0
                duration_raw = chunk.get("duration", 0) or 0
                word_text = str(chunk.get("text") or "").strip()
                if word_text:
                    offset_ms = max(0, round(float(offset_raw) / 10000.0))
                    duration_ms = max(20, round(float(duration_raw) / 10000.0))
                    words.append({"offsetMs": offset_ms, "durationMs": duration_ms, "text": word_text})

    try:
        await asyncio.wait_for(_collect(), timeout=timeout_sec)
    except asyncio.TimeoutError as exc:
        raise TtsError("免费在线配音服务响应超时，可稍后重试或改用静音/上传本地配音。", 503) from exc
    except TtsError:
        raise
    except Exception as exc:
        raise TtsError(f"免费在线配音合成失败：{exc or '网络异常'}，可改用静音或上传配音。", 503) from exc

    audio_bytes = b"".join(audio_chunks)
    if not audio_bytes:
        raise TtsError("配音服务未返回有效音频数据，请稍后重试。", 503)

    last_word_end = (words[-1]["offsetMs"] + words[-1]["durationMs"] + 180) if words else 0
    byte_estimated_ms = round(len(audio_bytes) / 6.0)
    duration_ms = max(800, last_word_end, byte_estimated_ms)

    return {
        "audioBase64": base64.b64encode(audio_bytes).decode("ascii"),
        "mimeType": "audio/mpeg",
        "durationMs": duration_ms,
        "words": words,
        "voice": resolved_voice,
        "rate": numeric_rate,
    }
