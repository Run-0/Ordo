from __future__ import annotations

import json
import re
from typing import Any


def _safe_json_for_script(val: Any) -> str:
    """Escapes `<` and `-->` so JSON embedded in inline `<script>` can never break out or forge cue comments."""
    return (
        json.dumps(val, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace("-->", "--\\u003e")
    )


def _extract_number_highlight(text: str) -> str:
    m = re.search(r"(\d+(?:\.\d+)?\s*(?:%|倍|x|X|万|亿|FPS|fps|ms|秒|天|步|个))", str(text or ""))
    return re.sub(r"\s+", "", m.group(1)) if m else ""


def _html_escape(val: Any) -> str:
    return (
        str(val or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


_TRAILING_SOFT_PUNCT = "，、；：,:;—-· "
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[。！？；，、：!?;,:—…])\s*|(?<=\.)\s+")


def _smart_clip_text(text: Any, max_len: int, *, fallback: str = "") -> str:
    """
    Intelligently shortens Chinese/English captions for deterministic fallback visuals:
    1. Prefer complete clauses split on punctuation (preserving decimals like `0.5`).
    2. Never leave trailing mid-clause fragments like '大多数人思考问题，靠'.
    3. If the first clause alone exceeds `max_len`, trim cleanly at a word/token boundary with '…'.
    """
    limit = max(2, int(max_len))
    raw = re.sub(r"\s+", " ", str(text or "")).strip()
    if not raw and fallback:
        raw = re.sub(r"\s+", " ", str(fallback)).strip()
    if not raw:
        return ""
    if len(raw) <= limit:
        cleaned = raw.rstrip(_TRAILING_SOFT_PUNCT)
        return cleaned or raw

    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(raw) if c and c.strip()]
    if len(clauses) > 1:
        assembled = ""
        for idx, clause in enumerate(clauses):
            cand = (f"{assembled} {clause}".strip() if assembled and assembled[-1].isascii() and clause[0].isascii() else f"{assembled}{clause}")
            cand_clean = cand.rstrip(_TRAILING_SOFT_PUNCT)
            if len(cand_clean) <= limit:
                assembled = cand
            else:
                if idx == 0:
                    break
                break
        best = assembled.rstrip(_TRAILING_SOFT_PUNCT)
        min_accept = min(4, max(2, limit // 2))
        if best and len(best) >= min_accept:
            return best

    # Single clause (or first clause) still exceeds limit: trim cleanly with ellipsis
    budget = max(1, limit - 1)
    head = raw[:budget]
    # Avoid cutting inside an ASCII alphanumeric/decimal token (e.g. '0.5' or 'pipeline')
    if budget < len(raw) and raw[budget - 1].isalnum() and raw[budget - 1].isascii() and (raw[budget].isalnum() or raw[budget] == "."):
        m = re.search(r"[A-Za-z0-9._-]+$", head)
        if m and m.start() >= max(3, budget // 2):
            head = head[: m.start()]
    head = head.rstrip(_TRAILING_SOFT_PUNCT + "。！？!?….")
    if not head:
        head = raw[:budget].strip()
    return f"{head}…"


def _normalize_template_cues(scene: dict[str, Any], dur: float) -> list[dict[str, Any]]:
    raw = scene.get("subtitles") or []
    title = _smart_clip_text(scene.get("keyword") or "核心机制", 36, fallback="核心机制")
    if not isinstance(raw, list) or not raw:
        nar = str(scene.get("narration") or title or "核心拆解").strip()
        raw = [
            {"startSec": 0.0, "endSec": round(min(dur * 0.35, 3.2), 2), "text": _smart_clip_text(nar, 24, fallback=title)},
            {"startSec": round(min(dur * 0.35, 3.2), 2), "endSec": round(dur, 2), "text": _smart_clip_text(nar, 28, fallback=title)},
        ]
    cues: list[dict[str, Any]] = []
    n = max(1, len(raw))
    slice_sec = dur / n
    for idx, item in enumerate(raw):
        sub = item if isinstance(item, dict) else {}
        s0 = float(sub.get("startSec")) if sub.get("startSec") is not None else idx * slice_sec
        s1 = float(sub.get("endSec")) if sub.get("endSec") is not None else min(dur, (idx + 1) * slice_sec)
        txt = str(sub.get("text") or "").strip() or title
        cues.append({
            "index": idx,
            "step": f"{idx + 1:02d}",
            "full_text": txt,
            "text": _smart_clip_text(txt, 28, fallback=title),
            "short": _smart_clip_text(txt, 20, fallback=title),
            "label": _smart_clip_text(txt, 10, fallback=_smart_clip_text(title, 10, fallback="核心要点")),
            "startSec": round(max(0.0, s0), 2),
            "endSec": round(max(s0 + 0.3, s1), 2),
            "subject": _smart_clip_text(sub.get("subject") or "", 24),
            "verb": _smart_clip_text(sub.get("verb") or "", 36),
        })
    return cues
