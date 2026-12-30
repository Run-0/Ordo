from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.config import settings

MAX_REQUEST_BYTES = 12_000
MAX_VIDEO_PLAN_REQUEST_BYTES = 24_000
MAX_VIDEO_CODE_REQUEST_BYTES = 64_000
MAX_VLM_IMAGE_BYTES = 1_500_000
MAX_ERROR_RESPONSE_BYTES = 8 * 1024
MAX_RESPONSE_BODY_BYTES = 4 * 1024 * 1024
VLM_FALLBACK_VISION_TOKENS = 1_024
MAX_OUTPUT_TOKENS = 1_600
MAX_VIDEO_PLAN_OUTPUT_TOKENS = 4_096
MAX_VIDEO_CODE_OUTPUT_TOKENS = 6_144
MIN_ACCOUNT_BALANCE_CNY = 1.0

VALID_THINKING_MODES = ("default", "off", "on")
VALID_THINKING_DIALECTS = ("none", "dashscope", "deepseek_object", "openai_effort")
VALID_API_PROTOCOLS = ("openai_chat", "openai_responses")


@dataclass(frozen=True)
class LlmConfig:
    provider_id: str
    provider_name: str
    base_url: str
    model: str
    api_key: str = ""
    allow_local_http: bool = False
    check_balance: bool = True
    thinking_mode: str = "default"
    thinking_dialect: str = "none"
    api_protocol: str = "openai_chat"


@dataclass
class LlmChatResult:
    content: str
    finish_reason: str
    usage: dict[str, int]
    estimated_cny: float
    request_id: str
    provider: str
    model: str
    latency_ms: int
    ttft_ms: int | None = None


class WorkflowError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str | None = None,
        gap: dict[str, Any] | None = None,
        details: dict[str, Any] | None = None,
        usage_records: list[dict[str, Any]] | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.gap = gap
        self.details = details
        self.usage_records = list(usage_records or [])


class LlmError(WorkflowError):
    pass


def _resolve_max_request_bytes(task_label: str) -> int:
    label = str(task_label or "").strip().lower()
    if label.startswith("video_scene_code"):
        return MAX_VIDEO_CODE_REQUEST_BYTES
    if label.startswith(("video_storyboard", "video_concepts", "video_style_compile")):
        return MAX_VIDEO_PLAN_REQUEST_BYTES
    return MAX_REQUEST_BYTES


def _is_unbounded_video_task(task_label: str) -> bool:
    return str(task_label or "").startswith("video_")


def _resolve_allowed_max_tokens(task_label: str) -> int:
    task_str = str(task_label or "")
    if task_str.startswith("video_scene_code"):
        return MAX_VIDEO_CODE_OUTPUT_TOKENS
    if task_str.startswith(("video_storyboard", "video_concepts", "video_style_compile")):
        return MAX_VIDEO_PLAN_OUTPUT_TOKENS
    return MAX_OUTPUT_TOKENS


def _resolve_timeout_sec(task_label: str, *, is_reasoner: bool, thinking_enabled: bool = False) -> float:
    task_str = str(task_label or "")
    if task_str.startswith(("video_scene_code", "video_storyboard")):
        return max(float(settings.llm_reasoner_timeout_sec), 180.0)
    if task_str.startswith(("video_concepts", "video_style_compile")):
        return max(float(settings.llm_reasoner_timeout_sec), 120.0)
    if is_reasoner or thinking_enabled:
        return max(float(settings.llm_reasoner_timeout_sec), 120.0)
    return float(settings.llm_timeout_sec)


def _normalize_api_protocol(raw: str | None) -> str:
    val = str(raw or "openai_chat").strip().lower()
    return val if val in VALID_API_PROTOCOLS else "openai_chat"


def estimate_fallback_prompt_tokens(payload_bytes: int, vlm_text_bytes: int | None) -> int:
    if vlm_text_bytes is not None:
        return max(1, vlm_text_bytes // 3) + VLM_FALLBACK_VISION_TOKENS
    return max(1, payload_bytes // 3)


def compute_truncated_billing(
    provider: str,
    model: str,
    usage_obj: Any,
    *,
    payload_bytes: int,
    vlm_text_bytes: int | None,
    full_content: str,
) -> tuple[int, int, int, float]:
    """Returns (prompt_tokens, completion_tokens, total_tokens, estimated_cny) for a truncated HTTP-200 response."""
    c_raw = usage_obj.get("completion_tokens") if isinstance(usage_obj, dict) else None
    p_raw = usage_obj.get("prompt_tokens") if isinstance(usage_obj, dict) else None
    has_p = isinstance(p_raw, int) and not isinstance(p_raw, bool) and p_raw >= 0
    has_c = isinstance(c_raw, int) and not isinstance(c_raw, bool) and c_raw >= 0
    if has_p and has_c:
        t_raw = usage_obj.get("total_tokens") if isinstance(usage_obj, dict) else None
        t_tok = t_raw if isinstance(t_raw, int) and not isinstance(t_raw, bool) and t_raw >= 0 else (p_raw + c_raw)
        billed = dict(usage_obj or {})
        billed.update({"prompt_tokens": p_raw, "completion_tokens": c_raw, "total_tokens": t_tok})
        return p_raw, c_raw, t_tok, estimate_usage_cny(provider, model, billed)
    rec_c = c_raw if has_c else 0
    if rec_c > 0 or len(full_content) > 0:
        p_tok = estimate_fallback_prompt_tokens(payload_bytes, vlm_text_bytes)
        c_tok = rec_c if rec_c > 0 else max(1, len(full_content.encode("utf-8")) // 3)
        t_tok = p_tok + c_tok
        return p_tok, c_tok, t_tok, estimate_usage_cny(provider, model, {"prompt_tokens": p_tok, "completion_tokens": c_tok, "total_tokens": t_tok})
    return 0, 0, 0, 0.0


def estimate_usage_cny(provider: str, _model: str, usage: dict[str, Any] | None) -> float:
    if not isinstance(usage, dict):
        return 0.0
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    p_tok = prompt_tokens if isinstance(prompt_tokens, int) and not isinstance(prompt_tokens, bool) and prompt_tokens >= 0 else 0
    c_tok = completion_tokens if isinstance(completion_tokens, int) and not isinstance(completion_tokens, bool) and completion_tokens >= 0 else 0
    cache_hit = usage.get("prompt_cache_hit_tokens")
    if provider == "DeepSeek" and isinstance(cache_hit, int) and not isinstance(cache_hit, bool) and cache_hit >= 0:
        hit = min(p_tok, cache_hit)
        miss = p_tok - hit
        raw = (miss * 2.0 + hit * 0.04 + c_tok * 8.0) / 1_000_000.0
    else:
        raw = (p_tok * 2.0 + c_tok * 8.0) / 1_000_000.0
    return round(raw, 6)
