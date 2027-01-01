from __future__ import annotations

import base64
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from typing import Any

from app.video.audio.bgm_synth import render_bgm_wav

BUILTIN_BGM_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "boombap-vinyl-88",
        "name": "复古黑胶 Boom Bap · 爵士松弛",
        "bpm": 88,
        "beatOffsetMs": 0,
        "dropSec": 5.45,
        "mood": "boombap_vinyl",
        "category": "hiphop_classic",
        "hint": "MPC 摇摆鼓点 + 暖色电钢七和弦 + 轻黑胶",
        "recommendedStyle": "ordo-monocle-press",
    },
    {
        "id": "boombap-midnight-92",
        "name": "深夜电台 Boom Bap · 忧郁独白",
        "bpm": 92,
        "beatOffsetMs": 0,
        "dropSec": 5.22,
        "mood": "boombap_midnight",
        "category": "hiphop_classic",
        "hint": "柔和低通鼓组 + 深情电钢 · 情感与哲思",
        "recommendedStyle": "ordo-leica-noir",
    },
    {
        "id": "jazzhop-nujabes-84",
        "name": "Nujabes 爵士嘻哈 · 暖阳钢琴",
        "bpm": 84,
        "beatOffsetMs": 0,
        "dropSec": 5.71,
        "mood": "jazzhop_nujabes",
        "category": "hiphop_classic",
        "hint": "原声钢琴切分 + 行走贝斯 + 柔和沙锤 · 文艺情感",
        "recommendedStyle": "ordo-monocle-press",
    },
    {
        "id": "boombap-ny90s-90",
        "name": "纽约 90s 硬核 Boom Bap · 街头锐评",
        "bpm": 90,
        "beatOffsetMs": 0,
        "dropSec": 5.33,
        "mood": "boombap_ny90s",
        "category": "hiphop_classic",
        "hint": "脆响军鼓 + 黑胶切片 + 干脆底鼓 · 观点锐评",
        "recommendedStyle": "ordo-editorial-poster",
    },
    {
        "id": "trap-dark-136",
        "name": "暗黑极简 Trap · 808 压迫感",
        "bpm": 136,
        "beatOffsetMs": 0,
        "dropSec": 3.53,
        "mood": "trap_dark",
        "category": "hiphop_modern",
        "hint": "半拍律动 + 滑音 808 + 三连音踩镲滚奏",
        "recommendedStyle": "ordo-obsidian-gold",
    },
    {
        "id": "trap-velvet-140",
        "name": "丝绒节奏 Trap · 高级律动",
        "bpm": 140,
        "beatOffsetMs": 0,
        "dropSec": 3.43,
        "mood": "trap_velvet",
        "category": "hiphop_modern",
        "hint": "丝滑 808 + 轻电钢点缀 · 观点与卡点",
        "recommendedStyle": "ordo-a24-cinema",
    },
    {
        "id": "drill-uk-142",
        "name": "UK Drill · 暗黑滑音 808",
        "bpm": 142,
        "beatOffsetMs": 0,
        "dropSec": 3.38,
        "mood": "drill_uk",
        "category": "hiphop_modern",
        "hint": "标志切分踩镲 + 猛烈滑音 808 + 阴郁钢琴 · 悬疑反转",
        "recommendedStyle": "ordo-obsidian-gold",
    },
    {
        "id": "gfunk-westcoast-95",
        "name": "西海岸 G-Funk · 午后松弛",
        "bpm": 95,
        "beatOffsetMs": 0,
        "dropSec": 5.05,
        "mood": "gfunk_westcoast",
        "category": "hiphop_modern",
        "hint": "弹跳合成贝斯 + 柔滑高音滑音 + 拍手军鼓 · 商业故事",
        "recommendedStyle": "ordo-bauhaus-museum",
    },
    {
        "id": "trap-cloud-130",
        "name": "空灵云端 Trap · 深夜治愈",
        "bpm": 130,
        "beatOffsetMs": 0,
        "dropSec": 3.69,
        "mood": "trap_cloud",
        "category": "hiphop_modern",
        "hint": "宽广混响合成铺底 + 轻柔 808 + 呼吸感节奏 · 深夜独白",
        "recommendedStyle": "ordo-a24-cinema",
    },
    {
        "id": "cinema-cello-76",
        "name": "电影大提琴脉冲 · 深度纪录",
        "bpm": 76,
        "beatOffsetMs": 0,
        "dropSec": 6.32,
        "mood": "cinema_cello",
        "category": "cinema",
        "hint": "温暖低音弦乐 + 极简钢琴 · 深度叙事",
        "recommendedStyle": "ordo-abyss-minimal",
    },
    {
        "id": "zen-felt-piano-72",
        "name": "京都毛毡钢琴 · 留白禅意",
        "bpm": 72,
        "beatOffsetMs": 0,
        "dropSec": 6.67,
        "mood": "zen_felt_piano",
        "category": "cinema",
        "hint": "零鼓点闷音钢琴分解 · 极致不抢人声",
        "recommendedStyle": "ordo-kyoto-zen",
    },
    {
        "id": "editorial-plucks-104",
        "name": "刊物极简拨弦 · Vox 质感",
        "bpm": 104,
        "beatOffsetMs": 0,
        "dropSec": 4.62,
        "mood": "editorial_plucks",
        "category": "cinema",
        "hint": "清脆木质拨弦 + 轻打击 · 科普与商业拆解",
        "recommendedStyle": "ordo-bauhaus-museum",
    },
    {
        "id": "warm-study-96",
        "name": "轻盈 Lo-Fi 鼓点 · 沉静解说",
        "bpm": 96,
        "beatOffsetMs": 0,
        "dropSec": 5.0,
        "mood": "warm_explainer",
        "category": "classic",
        "hint": "温暖电钢铺底 + 柔顺 Lo-Fi 鼓点",
        "recommendedStyle": "ordo-paper-explainer",
    },
    {
        "id": "pulse-minimal-120",
        "name": "极简鼓点 · 科技律动",
        "bpm": 120,
        "beatOffsetMs": 0,
        "dropSec": 4.0,
        "mood": "tech_minimal",
        "category": "classic",
        "hint": "极简科技脉冲 + 清爽节拍",
        "recommendedStyle": "ordo-swiss-cinema",
    },
    {
        "id": "data-drive-128",
        "name": "利落卡点 · 动感节拍",
        "bpm": 128,
        "beatOffsetMs": 0,
        "dropSec": 3.75,
        "mood": "data_brief",
        "category": "classic",
        "hint": "紧凑推进节拍 · 数据快节奏",
        "recommendedStyle": "ordo-data-brief",
    },
)

BGM_BY_ID: dict[str, dict[str, Any]] = {b["id"]: b for b in BUILTIN_BGM_CATALOG}


def get_bgm_info(bgm_id: str | None) -> dict[str, Any]:
    return BGM_BY_ID.get(str(bgm_id or "").strip(), BUILTIN_BGM_CATALOG[0])


def build_builtin_bgm_preview(bgm_id: str, duration_sec: float = 10.0) -> dict[str, Any] | None:
    """Synthesizes a stereo base64 WAV audition clip for a built-in BGM track (cached at the Java gateway)."""
    clean_id = str(bgm_id or "").strip()
    info = BGM_BY_ID.get(clean_id)
    if not info:
        return None
    clamped_dur = max(4.0, min(12.0, float(duration_sec)))
    with tempfile.TemporaryDirectory(prefix="ordo_bgm_prev_") as tmp_dir:
        wav_path = Path(tmp_dir) / f"{clean_id}.wav"
        synthesize_procedural_bgm_wav(
            wav_path,
            duration_sec=clamped_dur,
            bpm=int(info.get("bpm") or 120),
            mood=str(info.get("mood") or "tech_minimal"),
            sample_rate=22050,
        )
        raw_bytes = wav_path.read_bytes()
    return {
        "ok": True,
        "id": clean_id,
        "name": info["name"],
        "bpm": int(info.get("bpm") or 120),
        "mimeType": "audio/wav",
        "durationMs": int(round(clamped_dur * 1000)),
        "audioBase64": base64.b64encode(raw_bytes).decode("ascii"),
    }


def compute_scene_beats(duration_sec: float, bpm: int = 120, beat_offset_ms: int = 0) -> list[float]:
    safe_bpm = max(40, min(240, int(bpm or 120)))
    step = 60.0 / safe_bpm
    offset_sec = (int(beat_offset_ms or 0)) / 1000.0
    first = offset_sec % step
    if first < 0:
        first += step
    beats: list[float] = []
    t = first
    while t <= duration_sec + 1e-6:
        beats.append(round(t, 4))
        t += step
    return beats or [0.0]


def synthesize_procedural_bgm_wav(
    out_path: Path,
    *,
    duration_sec: float,
    bpm: int = 120,
    mood: str = "tech_minimal",
    sample_rate: int = 44100,
    max_loop_bars: int | None = None,
) -> Path:
    """
    Generates a clean, royalty-free multi-instrument groove WAV (zero external audio files needed;
    beat 0 starts at exactly 0.000s). Checks `audio/assets/bgm_{mood}.wav` first for optional CC0 loops.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    safe_mood = str(mood or "tech_minimal").strip().lower()
    asset_override = Path(__file__).resolve().parent / "assets" / f"bgm_{safe_mood}.wav"
    if asset_override.is_file() and asset_override.stat().st_size > 100:
        shutil.copy2(asset_override, out_path)
        return out_path
    return render_bgm_wav(
        out_path,
        duration_sec=duration_sec,
        bpm=bpm,
        mood=safe_mood,
        sample_rate=sample_rate,
        max_loop_bars=max_loop_bars,
    )


def analyze_bgm_beats(audio_path: Path, ffmpeg_bin: str = "ffmpeg") -> dict[str, Any]:
    """
    Auto-detects BPM and downbeat offset (beat_offset_ms) for user-uploaded BGM.
    Uses librosa if installed; otherwise runs lightweight FFmpeg PCM onset autocorrelation.
    """
    try:
        import librosa  # type: ignore

        y, sr = librosa.load(str(audio_path), sr=22050, mono=True, duration=45.0)
        tempo, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
        bpm_val = int(round(float(tempo[0] if hasattr(tempo, "__len__") else tempo)))
        beat_times = librosa.frames_to_time(beat_frames, sr=sr)
        offset_ms = int(round(float(beat_times[0]) * 1000)) if len(beat_times) > 0 else 0
        return {
            "bpm": max(60, min(200, bpm_val or 120)),
            "beatOffsetMs": max(0, offset_ms),
            "detector": "librosa",
        }
    except Exception:
        pass

    # Pure-Python fallback via FFmpeg PCM mono 8kHz energy envelope
    cmd = [
        ffmpeg_bin,
        "-v", "error",
        "-i", str(audio_path),
        "-t", "30",
        "-ac", "1",
        "-ar", "8000",
        "-f", "s16le",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=15, check=True)
        pcm = proc.stdout
        if len(pcm) < 3200:
            return {"bpm": 120, "beatOffsetMs": 0, "detector": "fallback_default"}
        samples = struct.unpack(f"<{len(pcm) // 2}h", pcm)
        hop = 160  # 20ms frames -> 50 Hz envelope
        energies = []
        for i in range(0, len(samples) - hop, hop):
            frame = samples[i : i + hop]
            e = sum(abs(x) for x in frame) / hop
            energies.append(e)
        onsets = [max(0.0, energies[i] - energies[i - 1]) for i in range(1, len(energies))]
        # Find first strong onset -> beat_offset_ms
        peak_val = max(onsets) if onsets else 0.0
        first_idx = next((i for i, v in enumerate(onsets) if v >= peak_val * 0.35), 0)
        offset_ms = first_idx * 20

        # Autocorrelation over 70..170 BPM (lags 18..43 frames at 50Hz)
        best_lag = 25  # 120 BPM
        best_score = -1.0
        n = len(onsets)
        for lag in range(18, min(44, n // 2)):
            score = sum(onsets[i] * onsets[i + lag] for i in range(n - lag))
            if score > best_score:
                best_score = score
                best_lag = lag
        bpm = max(60, min(200, round(60.0 / (best_lag * 0.02))))
        return {"bpm": int(bpm), "beatOffsetMs": int(offset_ms), "detector": "pcm_onset"}
    except Exception:
        return {"bpm": 120, "beatOffsetMs": 0, "detector": "fallback_default"}
