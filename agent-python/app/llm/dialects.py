from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

import httpx

_BEARER_SECRET_RE = re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-+/=]{8,}")
_API_KEY_SECRET_RE = re.compile(r"\b(?:sk-(?:proj-|ant-)?[A-Za-z0-9_\-]{8,}|key-[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z_\-]{16,}|ghp_[A-Za-z0-9]{16,})\b")

_REASONER_RE = re.compile(r"reasoner|r1|qwq|^o[134]", re.IGNORECASE)
_PURE_REASONING_MODEL_RE = re.compile(
    r"(?:^|[-_.:/])(?:thinking|reasoner|r1|qwq|o1|o3|o4)(?:$|[-_.:/])|glm-5\.4|qwen3\.8",
    re.IGNORECASE,
)
_CODEX_OR_GPT5_RE = re.compile(r"(?:^|[-_.:/])(?:gpt-5|codex)(?:$|[-_.:/])", re.IGNORECASE)
_FIXED_TEMPERATURE_MODEL_RE = re.compile(
    r"(?:^|[-_.:/])(?:gpt-5|codex|o1|o3|o4|reasoner|r1|qwq|thinking|kimi-k2\.5|kimi-k3)(?:$|[-_.:/])",
    re.IGNORECASE,
)
# Backward-compatible alias exported by app.llm.client
_RESPONSES_NO_TEMP_RE = _FIXED_TEMPERATURE_MODEL_RE


def _resolve_safe_temperature(
    temperature: float | None,
    *,
    model: str,
    is_reasoner: bool,
    thinking_enabled: bool,
) -> float | None:
    """Returns a cross-provider safe temperature in [0.01, 1.0], or None when the model/mode forbids it."""
    if temperature is None or is_reasoner or thinking_enabled:
        return None
    if _FIXED_TEMPERATURE_MODEL_RE.search(model or ""):
        return None
    return round(max(0.01, min(1.0, float(temperature))), 2)


def _infer_thinking_dialect(base_url: str) -> str:
    host = (urlparse(str(base_url or "").strip()).hostname or "").lower()
    if not host:
        return "none"
    if (
        host == "dashscope.aliyuncs.com"
        or host.endswith(".dashscope.aliyuncs.com")
        or host == "dashscope-intl.aliyuncs.com"
        or host.endswith(".dashscope-intl.aliyuncs.com")
        or host == "maas.aliyuncs.com"
        or host.endswith(".maas.aliyuncs.com")
    ):
        return "dashscope"
    if (
        host == "api.deepseek.com"
        or host.endswith(".deepseek.com")
        or host == "volces.com"
        or host.endswith(".volces.com")
        or host == "bigmodel.cn"
        or host.endswith(".bigmodel.cn")
        or host == "xiaomimimo.com"
        or host.endswith(".xiaomimimo.com")
    ):
        return "deepseek_object"
    if host == "api.openai.com" or host.endswith(".api.openai.com"):
        return "openai_effort"
    return "none"


def _apply_thinking_mode(
    payload: dict[str, Any],
    thinking_mode: str,
    thinking_dialect: str,
    *,
    model: str,
    is_reasoner: bool,
    base_url: str = "",
) -> bool:
    """Applies provider thinking dialect + semantic 3-state mode; returns True if thinking is explicitly enabled."""
    mode = str(thinking_mode or "default").strip().lower()
    dialect = str(thinking_dialect or "none").strip().lower()
    if mode == "default":
        return False
    if dialect == "none" and mode in ("off", "on") and base_url:
        dialect = _infer_thinking_dialect(base_url)
    if dialect == "none":
        return False
    # Never send disable flags to pure reasoning-only models (prevents Bailian/DeepSeek 400)
    if mode == "off" and (is_reasoner or _PURE_REASONING_MODEL_RE.search(model or "")):
        return False

    if dialect == "dashscope":
        payload["enable_thinking"] = (mode == "on")
    elif dialect == "deepseek_object":
        payload["thinking"] = {"type": "enabled" if mode == "on" else "disabled"}
    elif dialect == "openai_effort":
        payload["reasoning_effort"] = "medium" if mode == "on" else "none"
    else:
        return False
    return mode == "on"


def _apply_responses_thinking_mode(
    payload: dict[str, Any],
    thinking_mode: str,
    *,
    model: str,
    is_reasoner: bool,
) -> bool:
    """Applies Responses API reasoning.effort safely; returns True when reasoning is explicitly enabled."""
    mode = str(thinking_mode or "default").strip().lower()
    if mode == "default":
        return False
    if mode == "on":
        payload["reasoning"] = {"effort": "medium"}
        return True
    if mode == "off":
        if is_reasoner or _PURE_REASONING_MODEL_RE.search(model or ""):
            return False
        if _CODEX_OR_GPT5_RE.search(model or ""):
            # Codex / GPT-5 series frequently reject effort="none"; lower to "low" safely.
            payload["reasoning"] = {"effort": "low"}
            return False
        payload["reasoning"] = {"effort": "none"}
        return False
    return False


def _extract_reasoning_tokens(usage: Any) -> int | None:
    if not isinstance(usage, dict):
        return None
    details = usage.get("completion_tokens_details")
    if not isinstance(details, dict):
        return None
    r_tok = details.get("reasoning_tokens")
    if isinstance(r_tok, int) and not isinstance(r_tok, bool) and r_tok >= 0:
        return r_tok
    return None


def redact_secrets(text: str, api_key: str = "") -> str:
    """Scrubs exact BYOK API keys, Bearer tokens, and known secret key patterns before logging or persisting."""
    if not text:
        return ""
    cleaned = str(text)
    key = (api_key or "").strip()
    if len(key) >= 4:
        cleaned = cleaned.replace(key, "[REDACTED]")
    cleaned = _BEARER_SECRET_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _API_KEY_SECRET_RE.sub("[REDACTED]", cleaned)
    return cleaned


def _extract_error_detail_from_bytes(raw_bytes: bytes) -> str:
    if not raw_bytes:
        return ""
    text = raw_bytes.decode("utf-8", errors="replace").strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and isinstance(err.get("message"), str) and err["message"].strip():
                return err["message"].strip()[:160]
            if isinstance(err, str) and err.strip():
                return err.strip()[:160]
            if isinstance(data.get("message"), str) and data["message"].strip():
                return data["message"].strip()[:160]
    except Exception:
        pass
    return text[:160]


def _extract_remote_error_detail(response: httpx.Response) -> str:
    try:
        return _extract_error_detail_from_bytes(response.content[:8192])
    except Exception:
        text = (response.text or "").strip()
        return text[:160] if text else ""


def _format_reasoning_exhausted_hint(
    completion_tokens: Any,
    reasoning_tokens: Any,
    *,
    finish_reason: Any = None,
    max_tokens: Any = None,
) -> str:
    if (
        isinstance(reasoning_tokens, int)
        and not isinstance(reasoning_tokens, bool)
        and isinstance(completion_tokens, int)
        and not isinstance(completion_tokens, bool)
        and completion_tokens > 0
        and reasoning_tokens >= int(completion_tokens * 0.85)
    ):
        return "（深度思考耗尽了输出上限，请在设置中确认协议方言已选对并关闭思考，或切换非纯思考模型。）"
    if str(finish_reason or "").strip().lower() == "length" and max_tokens is None:
        return "（已触达当前模型或中转站自身的单次输出上限，非 Ordo 限制；可重试生成，或换单次输出上限更高的模型。）"
    return ""


def _format_thinking_error_hint(status_code: int, detail: str, api_protocol: str = "openai_chat") -> str:
    if detail:
        low = detail.lower()
        if (
            api_protocol == "openai_chat"
            and status_code in (400, 404, 405, 410, 422)
            and ("/responses" in low or "responses api" in low or ("改用" in detail and "responses" in low))
        ):
            return "（该服务商已改用 OpenAI Responses API，请到「设置 → AI 供应商」将当前渠道的接口协议切换为 OpenAI Responses API。）"
        if (
            api_protocol == "openai_responses"
            and status_code in (400, 404, 405, 501)
            and (
                "chat/completions" in low
                or ("/responses" in low and any(k in low for k in ("not found", "unsupported", "unknown", "invalid url", "404")))
            )
        ):
            return "（当前渠道可能不支持 Responses API，请到「设置 → AI 供应商」将接口协议切回 OpenAI Chat Completions。）"
    if status_code == 400 and detail:
        low = detail.lower()
        if any(k in low for k in ("enable_thinking", "thinking", "reasoning_effort", "reasoning", "invalid_parameter")):
            return "（当前模型不支持所选深度思考参数，请到设置中将深度思考控制切回「跟随模型默认」。）"
    return ""
