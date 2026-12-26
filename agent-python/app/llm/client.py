from __future__ import annotations

from dataclasses import dataclass, field
import inspect
import ipaddress
import json
import logging
import re
import socket
import time
from typing import Any, Callable
from urllib.parse import urlparse
import uuid

import httpx

from app.config import settings

logger = logging.getLogger("ordo.llm")

MAX_REQUEST_BYTES = 12_000
MAX_VIDEO_PLAN_REQUEST_BYTES = 24_000
MAX_VIDEO_CODE_REQUEST_BYTES = 64_000
MAX_VLM_IMAGE_BYTES = 1_500_000
MAX_OUTPUT_TOKENS = 1_600
MAX_VIDEO_PLAN_OUTPUT_TOKENS = 4_096
MAX_VIDEO_CODE_OUTPUT_TOKENS = 6_144
MIN_ACCOUNT_BALANCE_CNY = 1.0


def _resolve_max_request_bytes(task_label: str) -> int:
    label = str(task_label or "").strip().lower()
    if label.startswith("video_scene_code"):
        return MAX_VIDEO_CODE_REQUEST_BYTES
    if label.startswith(("video_storyboard", "video_concepts", "video_style_compile")):
        return MAX_VIDEO_PLAN_REQUEST_BYTES
    return MAX_REQUEST_BYTES

_REASONER_RE = re.compile(r"reasoner|r1|qwq|^o[134]", re.IGNORECASE)
_PURE_REASONING_MODEL_RE = re.compile(
    r"(?:^|[-_.:/])(?:thinking|reasoner|r1|qwq|o1|o3|o4)(?:$|[-_.:/])|glm-5\.4|qwen3\.8",
    re.IGNORECASE,
)
_CODEX_OR_GPT5_RE = re.compile(r"(?:^|[-_.:/])(?:gpt-5|codex)(?:$|[-_.:/])", re.IGNORECASE)
_RESPONSES_NO_TEMP_RE = re.compile(
    r"(?:^|[-_.:/])(?:gpt-5|codex|o1|o3|o4|reasoner|r1|qwq|thinking)(?:$|[-_.:/])",
    re.IGNORECASE,
)
VALID_THINKING_MODES = ("default", "off", "on")
VALID_THINKING_DIALECTS = ("none", "dashscope", "deepseek_object", "openai_effort")
VALID_API_PROTOCOLS = ("openai_chat", "openai_responses")
_OBFUSCATED_IP_RE = re.compile(r"^(?:\d+|0x[0-9a-f]+)$", re.IGNORECASE)
_DECIMAL_RE = re.compile(r"^\d+(?:\.\d+)?$")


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


def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return True
    if isinstance(ip_obj, ipaddress.IPv4Address):
        octets = ip_obj.packed
        # CGNAT / Alibaba metadata 100.64.0.0/10
        if octets[0] == 100 and 64 <= octets[1] <= 127:
            return True
    return False


def is_private_or_local_hostname(raw_host: str) -> bool:
    host = str(raw_host or "").strip().lower().strip("[]")
    if not host:
        return True
    if (
        host == "localhost"
        or host.endswith(".localhost")
        or host.endswith(".local")
        or host.endswith(".internal")
        or host.endswith(".localdomain")
    ):
        return True
    if _OBFUSCATED_IP_RE.match(host):
        return True
    try:
        ip_obj = ipaddress.ip_address(host)
        return _is_forbidden_ip(ip_obj)
    except ValueError:
        return False


def normalize_and_validate_base_url(
    raw_url: str,
    *,
    allow_local_http: bool = False,
    resolve_dns: bool = False,
) -> str:
    trimmed = str(raw_url or "").strip().rstrip("/")
    trimmed = re.sub(r"/(?:chat/completions|responses)$", "", trimmed, flags=re.IGNORECASE)
    if not trimmed:
        raise LlmError("请填写有效的接口地址（Base URL）。", status_code=400)
    parsed = urlparse(trimmed)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise LlmError("接口地址格式无效，请填写完整的 http(s):// 地址。", status_code=400)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise LlmError("接口地址不能包含账号密码、查询参数或锚点。", status_code=400)

    host_lower = parsed.hostname.lower()
    is_local_host = host_lower in ("localhost", "127.0.0.1", "::1")
    if allow_local_http:
        if parsed.scheme != "https" and not (parsed.scheme == "http" and is_local_host):
            raise LlmError("远程接口必须使用 https://，仅本机（localhost / 127.0.0.1）允许 http://。", status_code=400)
    else:
        if parsed.scheme != "https":
            raise LlmError("公网多租户模式要求模型接口必须使用 https://，不允许 http:// 本地或内网地址。", status_code=400)
        if is_private_or_local_hostname(host_lower):
            raise LlmError("公网多租户模式禁止访问本机或内网私有地址，请填写公网模型服务地址。", status_code=400)
        if resolve_dns:
            try:
                infos = socket.getaddrinfo(host_lower, parsed.port or 443, proto=socket.IPPROTO_TCP)
                for info in infos:
                    sock_ip = info[4][0]
                    ip_obj = ipaddress.ip_address(sock_ip)
                    if _is_forbidden_ip(ip_obj):
                        raise LlmError("目标域名解析到内网或本机保留地址，已拦截（SSRF 防护）。", status_code=400)
            except LlmError:
                raise
            except OSError:
                # Let HTTP client surface normal network/DNS error if resolution fails
                pass
    return trimmed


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


def _is_unbounded_video_task(task_label: str) -> bool:
    return str(task_label or "").startswith("video_")


def _resolve_allowed_max_tokens(task_label: str) -> int:
    task_str = str(task_label or "")
    if task_str.startswith("video_scene_code"):
        return MAX_VIDEO_CODE_OUTPUT_TOKENS
    if task_str.startswith(("video_storyboard", "video_concepts", "video_style_compile")):
        return MAX_VIDEO_PLAN_OUTPUT_TOKENS
    return MAX_OUTPUT_TOKENS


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


def _resolve_timeout_sec(task_label: str, *, is_reasoner: bool, thinking_enabled: bool = False) -> float:
    task_str = str(task_label or "")
    if task_str.startswith(("video_scene_code", "video_storyboard")):
        return max(float(settings.llm_reasoner_timeout_sec), 180.0)
    if task_str.startswith(("video_concepts", "video_style_compile")):
        return max(float(settings.llm_reasoner_timeout_sec), 120.0)
    if is_reasoner or thinking_enabled:
        return max(float(settings.llm_reasoner_timeout_sec), 120.0)
    return float(settings.llm_timeout_sec)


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


def _format_thinking_error_hint(status_code: int, detail: str, api_protocol: str = "openai_chat") -> str:
    if detail:
        low = detail.lower()
        if (
            api_protocol == "openai_chat"
            and status_code in (400, 404, 405, 410, 422)
            and ("/responses" in low or "responses api" in low or "改用" in detail and "responses" in low)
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


def _normalize_api_protocol(raw: str | None) -> str:
    val = str(raw or "openai_chat").strip().lower()
    return val if val in VALID_API_PROTOCOLS else "openai_chat"


def _messages_to_responses_input(messages: list[dict[str, Any]]) -> tuple[str | None, list[dict[str, Any]]]:
    """Converts OpenAI Chat messages to Responses API (instructions, input) format."""
    instructions_parts: list[str] = []
    input_items: list[dict[str, Any]] = []

    for msg in messages:
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "user").strip().lower()
        raw_content = msg.get("content")

        if role in ("system", "developer"):
            if isinstance(raw_content, str):
                text = raw_content.strip()
                if text:
                    instructions_parts.append(text)
            elif isinstance(raw_content, list):
                joined = "\n".join(
                    str(p.get("text") or "").strip()
                    for p in raw_content
                    if isinstance(p, dict) and str(p.get("text") or "").strip()
                ).strip()
                if joined:
                    instructions_parts.append(joined)
            continue

        mapped_role = "assistant" if role == "assistant" else "user"
        text_type = "output_text" if mapped_role == "assistant" else "input_text"
        parts: list[dict[str, Any]] = []

        if isinstance(raw_content, str):
            parts.append({"type": text_type, "text": raw_content})
        elif isinstance(raw_content, list):
            for p in raw_content:
                if not isinstance(p, dict):
                    continue
                ptype = str(p.get("type") or "").strip().lower()
                if ptype in ("text", "input_text", "output_text"):
                    parts.append({"type": text_type, "text": str(p.get("text") or "")})
                elif ptype == "image_url":
                    img = p.get("image_url")
                    if isinstance(img, dict):
                        url = str(img.get("url") or "").strip()
                        if url:
                            img_part: dict[str, Any] = {"type": "input_image", "image_url": url}
                            if isinstance(img.get("detail"), str) and img["detail"].strip():
                                img_part["detail"] = img["detail"].strip()
                            parts.append(img_part)
                    elif isinstance(img, str) and img.strip():
                        parts.append({"type": "input_image", "image_url": img.strip()})
                elif ptype == "input_image":
                    url = str(p.get("image_url") or "").strip()
                    if url:
                        img_part = {"type": "input_image", "image_url": url}
                        if isinstance(p.get("detail"), str) and p["detail"].strip():
                            img_part["detail"] = p["detail"].strip()
                        parts.append(img_part)
        elif raw_content is not None:
            parts.append({"type": text_type, "text": str(raw_content)})

        if parts:
            input_items.append({"role": mapped_role, "content": parts})

    instructions = "\n\n".join(instructions_parts).strip() or None
    return instructions, input_items


def _map_response_format_to_responses_text(response_format: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(response_format, dict):
        return None
    rf_type = str(response_format.get("type") or "").strip()
    if rf_type == "json_object":
        return {"format": {"type": "json_object"}}
    if rf_type == "json_schema" and isinstance(response_format.get("json_schema"), dict):
        js = response_format["json_schema"]
        fmt: dict[str, Any] = {"type": "json_schema"}
        if isinstance(js.get("name"), str) and js["name"].strip():
            fmt["name"] = js["name"].strip()
        if isinstance(js.get("schema"), dict):
            fmt["schema"] = js["schema"]
        if isinstance(js.get("strict"), bool):
            fmt["strict"] = js["strict"]
        return {"format": fmt}
    return {"format": dict(response_format)}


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


def _extract_responses_text(resp_obj: Any) -> str:
    if not isinstance(resp_obj, dict):
        return ""
    direct = resp_obj.get("output_text")
    if isinstance(direct, str) and direct:
        return direct
    output = resp_obj.get("output")
    if not isinstance(output, list):
        return ""
    pieces: list[str] = []
    for item in output:
        if not isinstance(item, dict):
            continue
        content = item.get("content")
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") in ("output_text", "text") and isinstance(part.get("text"), str):
                    pieces.append(part["text"])
        elif isinstance(item.get("text"), str) and item.get("type") in ("output_text", "text"):
            pieces.append(item["text"])
    return "".join(pieces)


def _normalize_responses_usage(raw_usage: Any) -> dict[str, Any] | None:
    if not isinstance(raw_usage, dict):
        return None
    p_tok = raw_usage.get("input_tokens")
    if not isinstance(p_tok, int) or isinstance(p_tok, bool):
        p_tok = raw_usage.get("prompt_tokens")
    c_tok = raw_usage.get("output_tokens")
    if not isinstance(c_tok, int) or isinstance(c_tok, bool):
        c_tok = raw_usage.get("completion_tokens")
    if (
        not isinstance(p_tok, int)
        or isinstance(p_tok, bool)
        or p_tok < 0
        or not isinstance(c_tok, int)
        or isinstance(c_tok, bool)
        or c_tok < 0
    ):
        return None
    t_raw = raw_usage.get("total_tokens")
    t_tok = t_raw if isinstance(t_raw, int) and not isinstance(t_raw, bool) and t_raw >= 0 else (p_tok + c_tok)
    normalized: dict[str, Any] = {
        "prompt_tokens": p_tok,
        "completion_tokens": c_tok,
        "total_tokens": t_tok,
    }
    in_details = raw_usage.get("input_tokens_details")
    if isinstance(in_details, dict):
        cached = in_details.get("cached_tokens")
        if isinstance(cached, int) and not isinstance(cached, bool) and cached >= 0:
            normalized["prompt_cache_hit_tokens"] = cached
    out_details = raw_usage.get("output_tokens_details")
    if isinstance(out_details, dict):
        r_tok = out_details.get("reasoning_tokens")
        if isinstance(r_tok, int) and not isinstance(r_tok, bool) and r_tok >= 0:
            normalized["completion_tokens_details"] = {"reasoning_tokens": r_tok}
    return normalized


def _responses_status_to_finish_reason(resp_obj: Any) -> tuple[str | None, str | None]:
    """Returns (finish_reason, failure_message) for a Responses API response object."""
    if not isinstance(resp_obj, dict):
        return None, None
    status = str(resp_obj.get("status") or "").strip().lower()
    if status == "completed":
        return "stop", None
    if status == "incomplete":
        details = resp_obj.get("incomplete_details")
        reason = str(details.get("reason") or "").strip().lower() if isinstance(details, dict) else ""
        if reason == "max_output_tokens":
            return "length", None
        if reason == "content_filter":
            return "content_filter", None
        return reason or "incomplete", None
    if status == "failed":
        err = resp_obj.get("error")
        if isinstance(err, dict) and isinstance(err.get("message"), str) and err["message"].strip():
            return "failed", err["message"].strip()[:160]
        if isinstance(err, str) and err.strip():
            return "failed", err.strip()[:160]
        return "failed", "模型返回失败状态"
    if status == "cancelled":
        return "cancelled", None
    return None, None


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


def _extract_remote_error_detail(response: httpx.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict):
            err = data.get("error")
            if isinstance(err, dict) and isinstance(err.get("message"), str):
                return err["message"].strip()[:160]
            if isinstance(err, str):
                return err.strip()[:160]
            if isinstance(data.get("message"), str):
                return data["message"].strip()[:160]
    except Exception:
        pass
    text = (response.text or "").strip()
    return text[:160] if text else ""


def _parse_decimal(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not _DECIMAL_RE.match(s):
        return None
    return float(s)


def _verify_deepseek_balance(payload: Any) -> None:
    if not isinstance(payload, dict) or payload.get("is_available") is not True:
        raise LlmError("无法确认可用余额，已暂停模型生成。", status_code=400)
    infos = payload.get("balance_infos")
    cny = None
    if isinstance(infos, list):
        for entry in infos:
            if isinstance(entry, dict) and entry.get("currency") == "CNY":
                cny = entry
                break
    if not isinstance(cny, dict):
        raise LlmError("无法确认可用余额，已暂停模型生成。", status_code=400)
    granted = _parse_decimal(cny.get("granted_balance"))
    topped = _parse_decimal(cny.get("topped_up_balance"))
    if granted is None or topped is None:
        raise LlmError("无法确认可用余额，已暂停模型生成。", status_code=400)
    if (granted + topped) < MIN_ACCOUNT_BALANCE_CNY:
        raise LlmError(
            f"可用账户余额不足 ¥{MIN_ACCOUNT_BALANCE_CNY:.2f}，已停止，不会自动充值。",
            status_code=400,
        )


class AsyncLlmClient:
    """Hardened async OpenAI-compatible LLM client with zero auto-retry, SSRF guard, 12KB & 1600-token caps."""

    def __init__(
        self,
        config: LlmConfig,
        *,
        trace_id: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.config = config
        self.trace_id = trace_id
        self._transport = transport
        self.usage_records: list[dict[str, Any]] = []
        self._allow_local = bool(config.allow_local_http or settings.allow_local_http)
        self.clean_base_url = normalize_and_validate_base_url(
            config.base_url,
            allow_local_http=self._allow_local,
            resolve_dns=(transport is None and not self._allow_local),
        )

    def _build_client(self, timeout_sec: float, *, stream_mode: bool = False) -> httpx.AsyncClient:
        timeout = (
            httpx.Timeout(connect=15.0, read=max(60.0, timeout_sec), write=30.0, pool=15.0)
            if stream_mode
            else httpx.Timeout(timeout_sec)
        )
        kwargs: dict[str, Any] = {
            "timeout": timeout,
            "follow_redirects": False,
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.AsyncClient(**kwargs)

    async def _check_deepseek_balance(self) -> None:
        if self.config.provider_id != "DeepSeek" or not self.config.check_balance:
            return
        headers = {"Accept": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        try:
            async with self._build_client(15.0) as client:
                resp = await client.get(f"{self.clean_base_url}/user/balance", headers=headers)
        except httpx.TimeoutException as exc:
            raise LlmError("查询模型账户余额超时，已暂停调用（未自动重试）。", status_code=503) from exc
        except httpx.HTTPError as exc:
            raise LlmError(f"查询模型账户余额失败：{exc}", status_code=502) from exc
        if resp.status_code >= 400:
            detail = _extract_remote_error_detail(resp)
            suffix = f" · {detail}" if detail else ""
            raise LlmError(f"模型余额检查失败（HTTP {resp.status_code}{suffix}），未发起生成。", status_code=400)
        try:
            data = resp.json()
        except Exception as exc:
            raise LlmError("模型余额返回不是有效 JSON，已暂停调用。", status_code=502) from exc
        _verify_deepseek_balance(data)

    async def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None = None,
        task_label: str = "AI 调用",
        max_output_tokens: int | None = None,
        temperature: float | None = None,
    ) -> LlmChatResult:
        if _normalize_api_protocol(self.config.api_protocol) == "openai_responses":
            return await self._call_responses_api(
                messages,
                response_format=response_format,
                task_label=task_label,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
                on_delta=None,
                is_stream_caller=False,
            )
        effective_model = (self.config.model or "").strip() or "deepseek-chat"
        is_reasoner = bool(_REASONER_RE.search(effective_model))

        unbounded_video = _is_unbounded_video_task(task_label)
        if unbounded_video:
            effective_max_tokens: int | None = None if max_output_tokens is None else int(max_output_tokens)
            if effective_max_tokens is not None and effective_max_tokens < 1:
                raise LlmError("模型请求超出已授权参数范围。", status_code=400, usage_records=self.usage_records)
        else:
            effective_max_tokens = MAX_OUTPUT_TOKENS if max_output_tokens is None else int(max_output_tokens)
            if effective_max_tokens < 1 or effective_max_tokens > MAX_OUTPUT_TOKENS:
                raise LlmError("模型请求超出已授权参数范围。", status_code=400, usage_records=self.usage_records)

        payload: dict[str, Any] = {
            "model": effective_model,
            "messages": messages,
            "stream": False,
        }
        if effective_max_tokens is not None:
            payload["max_tokens"] = effective_max_tokens
        if response_format is not None:
            payload["response_format"] = response_format
        thinking_enabled = _apply_thinking_mode(
            payload,
            self.config.thinking_mode,
            self.config.thinking_dialect,
            model=effective_model,
            is_reasoner=is_reasoner,
            base_url=self.clean_base_url,
        )
        if temperature is not None and not is_reasoner and not thinking_enabled:
            payload["temperature"] = round(max(0.0, min(1.5, float(temperature))), 2)

        # Guardrail verification: immutable caps
        if (effective_max_tokens is not None and payload.get("max_tokens") != effective_max_tokens) or payload["stream"] is not False:
            raise LlmError("模型请求超出已授权参数范围。", status_code=400, usage_records=self.usage_records)

        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        payload_bytes = len(serialized.encode("utf-8"))
        max_req_bytes = _resolve_max_request_bytes(task_label)
        if str(task_label or "") == "video_vlm_qc":
            text_only_payload = {
                **payload,
                "messages": [
                    {
                        **m,
                        "content": [
                            p for p in m["content"] if not (isinstance(p, dict) and p.get("type") == "image_url")
                        ]
                        if isinstance(m.get("content"), list)
                        else m.get("content"),
                    }
                    for m in messages
                ],
            }
            text_bytes = len(json.dumps(text_only_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            if text_bytes > MAX_REQUEST_BYTES or payload_bytes > (MAX_REQUEST_BYTES + MAX_VLM_IMAGE_BYTES):
                raise LlmError(
                    f"VLM 审片请求超出费用保护上限（文本上限 {MAX_REQUEST_BYTES} 字节，图像上限 {MAX_VLM_IMAGE_BYTES} 字节）。",
                    status_code=400,
                    usage_records=self.usage_records,
                )
        elif payload_bytes > max_req_bytes:
            raise LlmError(
                f"本次资料过长，超过单次费用保护上限（{max_req_bytes} 字节）。请缩短资料后重试。",
                status_code=400,
                usage_records=self.usage_records,
            )

        await self._check_deepseek_balance()

        request_id = str(uuid.uuid4())
        started = time.perf_counter()
        timeout_sec = _resolve_timeout_sec(task_label, is_reasoner=is_reasoner, thinking_enabled=thinking_enabled)
        headers = {"Content-Type": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        endpoint = f"{self.clean_base_url}/chat/completions"

        def _record_failure(error_msg: str) -> None:
            latency = max(1, round((time.perf_counter() - started) * 1000))
            self.usage_records.append(
                {
                    "requestId": request_id,
                    "provider": self.config.provider_id,
                    "model": effective_model,
                    "status": "failed",
                    "promptTokens": 0,
                    "completionTokens": 0,
                    "totalTokens": 0,
                    "estimatedCny": 0.0,
                    "taskLabel": task_label,
                    "errorMessage": error_msg[:300],
                    "latencyMs": latency,
                    "ttftMs": None,
                }
            )

        try:
            async with self._build_client(timeout_sec) as client:
                response = await client.post(endpoint, headers=headers, content=serialized.encode("utf-8"))
        except httpx.TimeoutException as exc:
            msg = "模型请求超时。没有自动重试，也没有覆盖或替换原稿。"
            _record_failure(msg)
            raise LlmError(msg, status_code=504, usage_records=self.usage_records) from exc
        except httpx.HTTPError as exc:
            msg = f"模型网络请求失败（{type(exc).__name__}）。没有自动重试，也没有覆盖或替换原稿。"
            _record_failure(msg)
            raise LlmError(msg, status_code=502, usage_records=self.usage_records) from exc

        latency_ms = max(1, round((time.perf_counter() - started) * 1000))

        if response.status_code >= 400:
            detail = _extract_remote_error_detail(response)
            suffix = f" · {detail}" if detail else ""
            hint = _format_thinking_error_hint(response.status_code, detail, "openai_chat")
            msg = f"模型生成未成功（HTTP {response.status_code}{suffix}）。{hint}没有自动重试，也没有覆盖或替换原稿。"
            _record_failure(msg)
            raise LlmError(msg, status_code=502 if response.status_code >= 500 else 400, usage_records=self.usage_records)

        try:
            body = response.json()
        except Exception as exc:
            msg = "模型返回内容不是有效 JSON，未保存生成结果。"
            _record_failure(msg)
            raise LlmError(msg, status_code=502, usage_records=self.usage_records) from exc

        choices = body.get("choices") if isinstance(body, dict) else None
        choice = choices[0] if isinstance(choices, list) and choices else None
        message = choice.get("message") if isinstance(choice, dict) else None
        finish_reason = choice.get("finish_reason") if isinstance(choice, dict) else None
        usage = body.get("usage") if isinstance(body, dict) else None

        if not isinstance(message, dict) or finish_reason not in ("stop", "tool_calls"):
            c_tok_raw = usage.get("completion_tokens") if isinstance(usage, dict) else None
            r_tok_raw = _extract_reasoning_tokens(usage)
            reasoning_part = f", reasoning_tokens={r_tok_raw}" if r_tok_raw is not None else ""
            raw_content = str(message.get("content") or "") if isinstance(message, dict) else ""
            flat_content = re.sub(r"\s+", " ", raw_content).strip()
            content_chars = len(raw_content)
            head_snip = flat_content[:120]
            tail_snip = flat_content[-120:] if content_chars > 120 else ""
            max_tokens_display = str(effective_max_tokens) if effective_max_tokens is not None else "unbounded"
            reason_hint = _format_reasoning_exhausted_hint(
                c_tok_raw, r_tok_raw, finish_reason=finish_reason, max_tokens=effective_max_tokens
            )
            logger.warning(
                "trace_id=%s llm_truncated provider=%s model=%s task=%s finish_reason=%s completion=%s reasoning=%s max_tokens=%s content_chars=%d head=%r tail=%r",
                self.trace_id,
                self.config.provider_id,
                effective_model,
                task_label,
                finish_reason,
                c_tok_raw,
                r_tok_raw,
                max_tokens_display,
                content_chars,
                head_snip,
                tail_snip,
            )
            msg = (
                f"模型返回内容不完整或被截断（finish_reason={finish_reason}, "
                f"completion_tokens={c_tok_raw}{reasoning_part}, max_tokens={max_tokens_display}），未保存为草稿。{reason_hint}"
            )
            _record_failure(msg)
            if isinstance(c_tok_raw, int) and not isinstance(c_tok_raw, bool) and c_tok_raw >= 0:
                self.usage_records[-1]["completionTokens"] = c_tok_raw
            raise LlmError(msg, status_code=502, usage_records=self.usage_records)

        p_tok = usage.get("prompt_tokens") if isinstance(usage, dict) else None
        c_tok = usage.get("completion_tokens") if isinstance(usage, dict) else None
        if (
            not isinstance(p_tok, int)
            or isinstance(p_tok, bool)
            or p_tok < 0
            or not isinstance(c_tok, int)
            or isinstance(c_tok, bool)
            or c_tok < 0
        ):
            msg = "模型没有返回可核对的用量信息，未保存生成结果。"
            _record_failure(msg)
            raise LlmError(msg, status_code=502, usage_records=self.usage_records)

        t_tok_raw = usage.get("total_tokens")
        t_tok = t_tok_raw if isinstance(t_tok_raw, int) and not isinstance(t_tok_raw, bool) and t_tok_raw >= 0 else (p_tok + c_tok)
        estimated_cny = estimate_usage_cny(self.config.provider_id, effective_model, usage)

        self.usage_records.append(
            {
                "requestId": request_id,
                "provider": self.config.provider_id,
                "model": effective_model,
                "status": "success",
                "promptTokens": p_tok,
                "completionTokens": c_tok,
                "totalTokens": t_tok,
                "estimatedCny": estimated_cny,
                "taskLabel": task_label,
                "errorMessage": None,
                "latencyMs": latency_ms,
                "ttftMs": None,
            }
        )

        logger.info(
            "trace_id=%s llm_call provider=%s model=%s task=%s bytes=%d prompt=%d completion=%d cny=%.6f latency_ms=%d",
            self.trace_id,
            self.config.provider_id,
            effective_model,
            task_label,
            payload_bytes,
            p_tok,
            c_tok,
            estimated_cny,
            latency_ms,
        )

        return LlmChatResult(
            content=str(message.get("content") or ""),
            finish_reason=str(finish_reason),
            usage={
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": t_tok,
            },
            estimated_cny=estimated_cny,
            request_id=request_id,
            provider=self.config.provider_id,
            model=effective_model,
            latency_ms=latency_ms,
            ttft_ms=None,
        )

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None = None,
        task_label: str = "AI 流式调用",
        on_delta: Callable[[str, str], Any] | None = None,
        max_output_tokens: int | None = None,
    ) -> LlmChatResult:
        """
        Hardened streaming OpenAI-compatible chat call.
        Preserves all guardrails: SSRF check, 12KB byte cap, task-whitelisted max_tokens,
        DeepSeek balance check, zero automatic retries, plus real-time TTFT tracking.
        """
        if _normalize_api_protocol(self.config.api_protocol) == "openai_responses":
            return await self._call_responses_api(
                messages,
                response_format=response_format,
                task_label=task_label,
                max_output_tokens=max_output_tokens,
                temperature=None,
                on_delta=on_delta,
                is_stream_caller=True,
            )
        effective_model = (self.config.model or "").strip() or "deepseek-chat"
        is_reasoner = bool(_REASONER_RE.search(effective_model))

        unbounded_video = _is_unbounded_video_task(task_label)
        if unbounded_video:
            effective_max_tokens: int | None = None if max_output_tokens is None else int(max_output_tokens)
            if effective_max_tokens is not None and effective_max_tokens < 1:
                raise LlmError("模型流式请求超出已授权参数范围。", status_code=400, usage_records=self.usage_records)
        else:
            effective_max_tokens = MAX_OUTPUT_TOKENS if max_output_tokens is None else int(max_output_tokens)
            if effective_max_tokens < 1 or effective_max_tokens > MAX_OUTPUT_TOKENS:
                raise LlmError("模型流式请求超出已授权参数范围。", status_code=400, usage_records=self.usage_records)

        payload: dict[str, Any] = {
            "model": effective_model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if effective_max_tokens is not None:
            payload["max_tokens"] = effective_max_tokens
        if response_format is not None:
            payload["response_format"] = response_format
        thinking_enabled = _apply_thinking_mode(
            payload,
            self.config.thinking_mode,
            self.config.thinking_dialect,
            model=effective_model,
            is_reasoner=is_reasoner,
            base_url=self.clean_base_url,
        )

        if (effective_max_tokens is not None and payload.get("max_tokens") != effective_max_tokens) or payload["stream"] is not True:
            raise LlmError("模型流式请求超出已授权参数范围。", status_code=400, usage_records=self.usage_records)

        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        payload_bytes = len(serialized.encode("utf-8"))
        max_req_bytes = _resolve_max_request_bytes(task_label)
        if payload_bytes > max_req_bytes:
            raise LlmError(
                f"本次资料过长，超过单次费用保护上限（{max_req_bytes} 字节）。请缩短资料后重试。",
                status_code=400,
                usage_records=self.usage_records,
            )

        await self._check_deepseek_balance()

        request_id = str(uuid.uuid4())
        started = time.perf_counter()
        timeout_sec = _resolve_timeout_sec(task_label, is_reasoner=is_reasoner, thinking_enabled=thinking_enabled)
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream, application/json",
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        endpoint = f"{self.clean_base_url}/chat/completions"
        ttft_ms: int | None = None

        def _record_failure(error_msg: str) -> None:
            latency = max(1, round((time.perf_counter() - started) * 1000))
            self.usage_records.append(
                {
                    "requestId": request_id,
                    "provider": self.config.provider_id,
                    "model": effective_model,
                    "status": "failed",
                    "promptTokens": 0,
                    "completionTokens": 0,
                    "totalTokens": 0,
                    "estimatedCny": 0.0,
                    "taskLabel": task_label,
                    "errorMessage": error_msg[:300],
                    "latencyMs": latency,
                    "ttftMs": ttft_ms,
                }
            )

        async def _emit_delta(piece: str, full_text: str) -> None:
            if on_delta is None:
                return
            maybe = on_delta(piece, full_text)
            if inspect.isawaitable(maybe):
                await maybe

        full_chunks: list[str] = []
        finish_reason: str | None = None
        usage_obj: dict[str, Any] | None = None

        try:
            async with self._build_client(timeout_sec, stream_mode=True) as client:
                async with client.stream(
                    "POST",
                    endpoint,
                    headers=headers,
                    content=serialized.encode("utf-8"),
                ) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        detail = _extract_remote_error_detail(response)
                        suffix = f" · {detail}" if detail else ""
                        hint = _format_thinking_error_hint(response.status_code, detail, "openai_chat")
                        msg = f"模型生成未成功（HTTP {response.status_code}{suffix}）。{hint}没有自动重试，也没有覆盖或替换原稿。"
                        _record_failure(msg)
                        raise LlmError(
                            msg,
                            status_code=502 if response.status_code >= 500 else 400,
                            usage_records=self.usage_records,
                        )

                    content_type = (response.headers.get("content-type") or "").lower()
                    if "application/json" in content_type and "text/event-stream" not in content_type:
                        raw_bytes = await response.aread()
                        try:
                            body = json.loads(raw_bytes.decode("utf-8"))
                        except Exception as exc:
                            msg = "模型返回内容不是有效 JSON，未保存生成结果。"
                            _record_failure(msg)
                            raise LlmError(msg, status_code=502, usage_records=self.usage_records) from exc
                        choices = body.get("choices") if isinstance(body, dict) else None
                        choice = choices[0] if isinstance(choices, list) and choices else None
                        message = choice.get("message") if isinstance(choice, dict) else None
                        finish_reason = choice.get("finish_reason") if isinstance(choice, dict) else None
                        usage_obj = body.get("usage") if isinstance(body, dict) else None
                        content_text = str(message.get("content") or "") if isinstance(message, dict) else ""
                        if content_text:
                            ttft_ms = max(1, round((time.perf_counter() - started) * 1000))
                            full_chunks.append(content_text)
                            await _emit_delta(content_text, content_text)
                    else:
                        async for raw_line in response.aiter_lines():
                            line = raw_line.strip()
                            if not line or line.startswith(":"):
                                continue
                            if not line.startswith("data:"):
                                continue
                            data_str = line[5:].strip()
                            if not data_str or data_str == "[DONE]":
                                continue
                            try:
                                chunk = json.loads(data_str)
                            except Exception:
                                continue
                            if not isinstance(chunk, dict):
                                continue
                            if isinstance(chunk.get("usage"), dict):
                                usage_obj = chunk["usage"]
                            choices = chunk.get("choices")
                            if isinstance(choices, list) and choices:
                                ch0 = choices[0] if isinstance(choices[0], dict) else {}
                                fr = ch0.get("finish_reason")
                                if isinstance(fr, str) and fr:
                                    finish_reason = fr
                                delta = ch0.get("delta")
                                piece = delta.get("content") if isinstance(delta, dict) else None
                                if isinstance(piece, str) and piece:
                                    if ttft_ms is None:
                                        ttft_ms = max(1, round((time.perf_counter() - started) * 1000))
                                    full_chunks.append(piece)
                                    await _emit_delta(piece, "".join(full_chunks))
        except LlmError:
            raise
        except httpx.TimeoutException as exc:
            msg = "模型流式请求超时。没有自动重试，也没有覆盖或替换原稿。"
            _record_failure(msg)
            raise LlmError(msg, status_code=504, usage_records=self.usage_records) from exc
        except httpx.HTTPError as exc:
            msg = f"模型流式网络请求失败（{type(exc).__name__}）。没有自动重试，也没有覆盖或替换原稿。"
            _record_failure(msg)
            raise LlmError(msg, status_code=502, usage_records=self.usage_records) from exc

        latency_ms = max(1, round((time.perf_counter() - started) * 1000))
        full_content = "".join(full_chunks)

        if not full_content.strip() or (finish_reason is not None and finish_reason not in ("stop", "tool_calls")):
            flat_content = re.sub(r"\s+", " ", full_content).strip()
            content_chars = len(full_content)
            head_snip = flat_content[:120]
            tail_snip = flat_content[-120:] if content_chars > 120 else ""
            c_tok_raw = usage_obj.get("completion_tokens") if isinstance(usage_obj, dict) else None
            r_tok_raw = _extract_reasoning_tokens(usage_obj)
            max_tokens_display = str(effective_max_tokens) if effective_max_tokens is not None else "unbounded"
            reason_hint = _format_reasoning_exhausted_hint(
                c_tok_raw, r_tok_raw, finish_reason=finish_reason, max_tokens=effective_max_tokens
            )
            logger.warning(
                "trace_id=%s llm_stream_truncated provider=%s model=%s task=%s finish_reason=%s completion=%s reasoning=%s max_tokens=%s content_chars=%d head=%r tail=%r",
                self.trace_id,
                self.config.provider_id,
                effective_model,
                task_label,
                finish_reason,
                c_tok_raw,
                r_tok_raw,
                max_tokens_display,
                content_chars,
                head_snip,
                tail_snip,
            )
            reasoning_part = f", reasoning_tokens={r_tok_raw}" if r_tok_raw is not None else ""
            msg = (
                f"模型流式返回内容不完整或被截断（finish_reason={finish_reason}, "
                f"completion_tokens={c_tok_raw}{reasoning_part}, max_tokens={max_tokens_display}），未保存为草稿。{reason_hint}"
            )
            _record_failure(msg)
            if isinstance(c_tok_raw, int) and not isinstance(c_tok_raw, bool) and c_tok_raw >= 0:
                self.usage_records[-1]["completionTokens"] = c_tok_raw
            raise LlmError(msg, status_code=502, usage_records=self.usage_records)

        if finish_reason is None:
            finish_reason = "stop"

        p_tok = usage_obj.get("prompt_tokens") if isinstance(usage_obj, dict) else None
        c_tok = usage_obj.get("completion_tokens") if isinstance(usage_obj, dict) else None
        if (
            isinstance(p_tok, int)
            and not isinstance(p_tok, bool)
            and p_tok >= 0
            and isinstance(c_tok, int)
            and not isinstance(c_tok, bool)
            and c_tok >= 0
        ):
            t_tok_raw = usage_obj.get("total_tokens") if isinstance(usage_obj, dict) else None
            t_tok = (
                t_tok_raw
                if isinstance(t_tok_raw, int) and not isinstance(t_tok_raw, bool) and t_tok_raw >= 0
                else (p_tok + c_tok)
            )
            effective_usage = dict(usage_obj or {})
            effective_usage["prompt_tokens"] = p_tok
            effective_usage["completion_tokens"] = c_tok
            effective_usage["total_tokens"] = t_tok
        else:
            # Conservative fallback estimate if an OpenAI-compatible relay omits stream usage
            p_tok = max(1, payload_bytes // 3)
            c_tok = max(1, len(full_content.encode("utf-8")) // 3)
            t_tok = p_tok + c_tok
            effective_usage = {
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": t_tok,
            }

        estimated_cny = estimate_usage_cny(self.config.provider_id, effective_model, effective_usage)
        self.usage_records.append(
            {
                "requestId": request_id,
                "provider": self.config.provider_id,
                "model": effective_model,
                "status": "success",
                "promptTokens": p_tok,
                "completionTokens": c_tok,
                "totalTokens": t_tok,
                "estimatedCny": estimated_cny,
                "taskLabel": task_label,
                "errorMessage": None,
                "latencyMs": latency_ms,
                "ttftMs": ttft_ms,
            }
        )

        logger.info(
            "trace_id=%s llm_stream provider=%s model=%s task=%s bytes=%d prompt=%d completion=%d cny=%.6f ttft_ms=%s latency_ms=%d",
            self.trace_id,
            self.config.provider_id,
            effective_model,
            task_label,
            payload_bytes,
            p_tok,
            c_tok,
            estimated_cny,
            ttft_ms,
            latency_ms,
        )

        return LlmChatResult(
            content=full_content,
            finish_reason=str(finish_reason),
            usage={
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": t_tok,
            },
            estimated_cny=estimated_cny,
            request_id=request_id,
            provider=self.config.provider_id,
            model=effective_model,
            latency_ms=latency_ms,
            ttft_ms=ttft_ms,
        )

    async def _call_responses_api(
        self,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None = None,
        task_label: str = "AI 调用",
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_delta: Callable[[str, str], Any] | None = None,
        is_stream_caller: bool = False,
    ) -> LlmChatResult:
        """
        Hardened OpenAI Responses API (/responses) call shared by chat() and chat_stream().
        Uses SSE streaming over the wire (stream=True, store=False, top-level instructions) to support
        both official OpenAI Responses API and Codex-style relays, while also accepting plain JSON bodies.
        Preserves all guardrails: SSRF, byte caps, max_output_tokens cap, DeepSeek balance check, 0 auto-retry.
        """
        effective_model = (self.config.model or "").strip() or "gpt-5"
        is_reasoner = bool(_REASONER_RE.search(effective_model))
        is_codex_or_gpt5 = bool(_CODEX_OR_GPT5_RE.search(effective_model))

        unbounded_video = _is_unbounded_video_task(task_label)
        if unbounded_video:
            effective_max_tokens: int | None = None if max_output_tokens is None else int(max_output_tokens)
            if effective_max_tokens is not None and effective_max_tokens < 1:
                raise LlmError("模型请求超出已授权参数范围。", status_code=400, usage_records=self.usage_records)
        else:
            effective_max_tokens = MAX_OUTPUT_TOKENS if max_output_tokens is None else int(max_output_tokens)
            if effective_max_tokens < 1 or effective_max_tokens > MAX_OUTPUT_TOKENS:
                raise LlmError("模型请求超出已授权参数范围。", status_code=400, usage_records=self.usage_records)

        instructions, input_items = _messages_to_responses_input(messages)
        payload: dict[str, Any] = {
            "model": effective_model,
            "input": input_items,
            "stream": True,
            "store": False,
        }
        if instructions:
            payload["instructions"] = instructions
        if effective_max_tokens is not None:
            payload["max_output_tokens"] = effective_max_tokens
        mapped_text = _map_response_format_to_responses_text(response_format)
        if mapped_text is not None:
            payload["text"] = mapped_text
        thinking_enabled = _apply_responses_thinking_mode(
            payload,
            self.config.thinking_mode,
            model=effective_model,
            is_reasoner=is_reasoner,
        )
        if (
            temperature is not None
            and not is_reasoner
            and not thinking_enabled
            and not _RESPONSES_NO_TEMP_RE.search(effective_model)
        ):
            payload["temperature"] = round(max(0.0, min(1.5, float(temperature))), 2)

        if (
            (effective_max_tokens is not None and payload.get("max_output_tokens") != effective_max_tokens)
            or payload["stream"] is not True
            or payload["store"] is not False
        ):
            raise LlmError("模型请求超出已授权参数范围。", status_code=400, usage_records=self.usage_records)

        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        payload_bytes = len(serialized.encode("utf-8"))
        max_req_bytes = _resolve_max_request_bytes(task_label)
        if str(task_label or "") == "video_vlm_qc":
            text_only_payload = {
                **payload,
                "input": [
                    {
                        **item,
                        "content": [
                            p
                            for p in item["content"]
                            if not (isinstance(p, dict) and p.get("type") in ("input_image", "image_url"))
                        ]
                        if isinstance(item.get("content"), list)
                        else item.get("content"),
                    }
                    for item in input_items
                ],
            }
            text_bytes = len(json.dumps(text_only_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
            if text_bytes > MAX_REQUEST_BYTES or payload_bytes > (MAX_REQUEST_BYTES + MAX_VLM_IMAGE_BYTES):
                raise LlmError(
                    f"VLM 审片请求超出费用保护上限（文本上限 {MAX_REQUEST_BYTES} 字节，图像上限 {MAX_VLM_IMAGE_BYTES} 字节）。",
                    status_code=400,
                    usage_records=self.usage_records,
                )
        elif payload_bytes > max_req_bytes:
            raise LlmError(
                f"本次资料过长，超过单次费用保护上限（{max_req_bytes} 字节）。请缩短资料后重试。",
                status_code=400,
                usage_records=self.usage_records,
            )

        await self._check_deepseek_balance()

        request_id = str(uuid.uuid4())
        started = time.perf_counter()
        timeout_sec = _resolve_timeout_sec(
            task_label,
            is_reasoner=(is_reasoner or is_codex_or_gpt5),
            thinking_enabled=thinking_enabled,
        )
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream, application/json",
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"

        endpoint = f"{self.clean_base_url}/responses"
        ttft_ms: int | None = None

        def _record_failure(error_msg: str) -> None:
            latency = max(1, round((time.perf_counter() - started) * 1000))
            self.usage_records.append(
                {
                    "requestId": request_id,
                    "provider": self.config.provider_id,
                    "model": effective_model,
                    "status": "failed",
                    "promptTokens": 0,
                    "completionTokens": 0,
                    "totalTokens": 0,
                    "estimatedCny": 0.0,
                    "taskLabel": task_label,
                    "errorMessage": error_msg[:300],
                    "latencyMs": latency,
                    "ttftMs": ttft_ms if is_stream_caller else None,
                }
            )

        async def _emit_delta(piece: str, full_text: str) -> None:
            if on_delta is None:
                return
            maybe = on_delta(piece, full_text)
            if inspect.isawaitable(maybe):
                await maybe

        full_chunks: list[str] = []
        finish_reason: str | None = None
        usage_obj: dict[str, Any] | None = None
        failed_detail: str | None = None

        try:
            async with self._build_client(timeout_sec, stream_mode=True) as client:
                async with client.stream(
                    "POST",
                    endpoint,
                    headers=headers,
                    content=serialized.encode("utf-8"),
                ) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        detail = _extract_remote_error_detail(response)
                        suffix = f" · {detail}" if detail else ""
                        hint = _format_thinking_error_hint(response.status_code, detail, "openai_responses")
                        msg = f"模型生成未成功（HTTP {response.status_code}{suffix}）。{hint}没有自动重试，也没有覆盖或替换原稿。"
                        _record_failure(msg)
                        raise LlmError(
                            msg,
                            status_code=502 if response.status_code >= 500 else 400,
                            usage_records=self.usage_records,
                        )

                    content_type = (response.headers.get("content-type") or "").lower()
                    if "application/json" in content_type and "text/event-stream" not in content_type:
                        raw_bytes = await response.aread()
                        try:
                            body = json.loads(raw_bytes.decode("utf-8"))
                        except Exception as exc:
                            msg = "模型返回内容不是有效 JSON，未保存生成结果。"
                            _record_failure(msg)
                            raise LlmError(msg, status_code=502, usage_records=self.usage_records) from exc
                        if isinstance(body, dict) and isinstance(body.get("error"), (dict, str)) and body.get("error"):
                            err_val = body.get("error")
                            err_msg = err_val.get("message", "") if isinstance(err_val, dict) else str(err_val)
                            failed_detail = str(err_msg or "模型返回错误").strip()[:160]
                        else:
                            fr, fail_msg = _responses_status_to_finish_reason(body)
                            if fail_msg:
                                failed_detail = fail_msg
                            else:
                                finish_reason = fr
                            usage_obj = _normalize_responses_usage(body.get("usage") if isinstance(body, dict) else None)
                            content_text = _extract_responses_text(body)
                            if content_text:
                                ttft_ms = max(1, round((time.perf_counter() - started) * 1000))
                                full_chunks.append(content_text)
                                await _emit_delta(content_text, content_text)
                    else:
                        current_event = ""
                        async for raw_line in response.aiter_lines():
                            line = raw_line.strip()
                            if not line:
                                current_event = ""
                                continue
                            if line.startswith(":"):
                                continue
                            if line.startswith("event:"):
                                current_event = line[6:].strip()
                                continue
                            if not line.startswith("data:"):
                                continue
                            data_str = line[5:].strip()
                            if not data_str or data_str == "[DONE]":
                                continue
                            try:
                                evt = json.loads(data_str)
                            except Exception:
                                continue
                            if not isinstance(evt, dict):
                                continue
                            etype = str(evt.get("type") or current_event or "").strip()

                            if etype == "response.output_text.delta":
                                piece = evt.get("delta")
                                if isinstance(piece, str) and piece:
                                    if ttft_ms is None:
                                        ttft_ms = max(1, round((time.perf_counter() - started) * 1000))
                                    full_chunks.append(piece)
                                    await _emit_delta(piece, "".join(full_chunks))
                            elif etype == "response.output_text.done":
                                if not full_chunks:
                                    done_text = evt.get("text")
                                    if isinstance(done_text, str) and done_text:
                                        if ttft_ms is None:
                                            ttft_ms = max(1, round((time.perf_counter() - started) * 1000))
                                        full_chunks.append(done_text)
                                        await _emit_delta(done_text, done_text)
                            elif etype in ("response.completed", "response.incomplete", "response.done"):
                                resp_obj = evt.get("response") if isinstance(evt.get("response"), dict) else evt
                                fr, fail_msg = _responses_status_to_finish_reason(resp_obj)
                                if fail_msg:
                                    failed_detail = fail_msg
                                elif fr:
                                    finish_reason = fr
                                normalized_u = _normalize_responses_usage(resp_obj.get("usage"))
                                if normalized_u is not None:
                                    usage_obj = normalized_u
                                if not full_chunks:
                                    fallback_text = _extract_responses_text(resp_obj)
                                    if fallback_text:
                                        if ttft_ms is None:
                                            ttft_ms = max(1, round((time.perf_counter() - started) * 1000))
                                        full_chunks.append(fallback_text)
                                        await _emit_delta(fallback_text, fallback_text)
                            elif etype in ("response.failed", "error"):
                                resp_obj = evt.get("response") if isinstance(evt.get("response"), dict) else evt
                                _, fail_msg = _responses_status_to_finish_reason(resp_obj)
                                if fail_msg:
                                    failed_detail = fail_msg
                                else:
                                    err_obj = evt.get("error")
                                    if isinstance(err_obj, dict) and isinstance(err_obj.get("message"), str):
                                        failed_detail = err_obj["message"].strip()[:160]
                                    elif isinstance(evt.get("message"), str):
                                        failed_detail = evt["message"].strip()[:160]
                                    else:
                                        failed_detail = "模型流式返回失败"
        except LlmError:
            raise
        except httpx.TimeoutException as exc:
            msg = (
                "模型流式请求超时。没有自动重试，也没有覆盖或替换原稿。"
                if is_stream_caller
                else "模型请求超时。没有自动重试，也没有覆盖或替换原稿。"
            )
            _record_failure(msg)
            raise LlmError(msg, status_code=504, usage_records=self.usage_records) from exc
        except httpx.HTTPError as exc:
            msg = (
                f"模型流式网络请求失败（{type(exc).__name__}）。没有自动重试，也没有覆盖或替换原稿。"
                if is_stream_caller
                else f"模型网络请求失败（{type(exc).__name__}）。没有自动重试，也没有覆盖或替换原稿。"
            )
            _record_failure(msg)
            raise LlmError(msg, status_code=502, usage_records=self.usage_records) from exc

        if failed_detail:
            msg = f"模型生成未成功（{failed_detail}）。没有自动重试，也没有覆盖或替换原稿。"
            _record_failure(msg)
            raise LlmError(msg, status_code=502, usage_records=self.usage_records)

        latency_ms = max(1, round((time.perf_counter() - started) * 1000))
        full_content = "".join(full_chunks)

        if not full_content.strip() or (finish_reason is not None and finish_reason not in ("stop", "tool_calls")):
            flat_content = re.sub(r"\s+", " ", full_content).strip()
            content_chars = len(full_content)
            head_snip = flat_content[:120]
            tail_snip = flat_content[-120:] if content_chars > 120 else ""
            c_tok_raw = usage_obj.get("completion_tokens") if isinstance(usage_obj, dict) else None
            r_tok_raw = _extract_reasoning_tokens(usage_obj)
            max_tokens_display = str(effective_max_tokens) if effective_max_tokens is not None else "unbounded"
            reason_hint = _format_reasoning_exhausted_hint(
                c_tok_raw, r_tok_raw, finish_reason=finish_reason, max_tokens=effective_max_tokens
            )
            logger.warning(
                "trace_id=%s llm_responses_truncated provider=%s model=%s task=%s finish_reason=%s completion=%s reasoning=%s max_tokens=%s content_chars=%d head=%r tail=%r",
                self.trace_id,
                self.config.provider_id,
                effective_model,
                task_label,
                finish_reason,
                c_tok_raw,
                r_tok_raw,
                max_tokens_display,
                content_chars,
                head_snip,
                tail_snip,
            )
            reasoning_part = f", reasoning_tokens={r_tok_raw}" if r_tok_raw is not None else ""
            msg = (
                f"模型返回内容不完整或被截断（finish_reason={finish_reason}, "
                f"completion_tokens={c_tok_raw}{reasoning_part}, max_tokens={max_tokens_display}），未保存为草稿。{reason_hint}"
            )
            _record_failure(msg)
            if isinstance(c_tok_raw, int) and not isinstance(c_tok_raw, bool) and c_tok_raw >= 0:
                self.usage_records[-1]["completionTokens"] = c_tok_raw
            raise LlmError(msg, status_code=502, usage_records=self.usage_records)

        if finish_reason is None:
            finish_reason = "stop"

        if isinstance(usage_obj, dict):
            p_tok = usage_obj["prompt_tokens"]
            c_tok = usage_obj["completion_tokens"]
            t_tok = usage_obj["total_tokens"]
            effective_usage = dict(usage_obj)
        else:
            p_tok = max(1, payload_bytes // 3)
            c_tok = max(1, len(full_content.encode("utf-8")) // 3)
            t_tok = p_tok + c_tok
            effective_usage = {
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": t_tok,
            }

        estimated_cny = estimate_usage_cny(self.config.provider_id, effective_model, effective_usage)
        reported_ttft = ttft_ms if is_stream_caller else None
        self.usage_records.append(
            {
                "requestId": request_id,
                "provider": self.config.provider_id,
                "model": effective_model,
                "status": "success",
                "promptTokens": p_tok,
                "completionTokens": c_tok,
                "totalTokens": t_tok,
                "estimatedCny": estimated_cny,
                "taskLabel": task_label,
                "errorMessage": None,
                "latencyMs": latency_ms,
                "ttftMs": reported_ttft,
            }
        )

        logger.info(
            "trace_id=%s llm_responses provider=%s model=%s task=%s bytes=%d prompt=%d completion=%d cny=%.6f ttft_ms=%s latency_ms=%d",
            self.trace_id,
            self.config.provider_id,
            effective_model,
            task_label,
            payload_bytes,
            p_tok,
            c_tok,
            estimated_cny,
            reported_ttft,
            latency_ms,
        )

        return LlmChatResult(
            content=full_content,
            finish_reason=str(finish_reason),
            usage={
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": t_tok,
            },
            estimated_cny=estimated_cny,
            request_id=request_id,
            provider=self.config.provider_id,
            model=effective_model,
            latency_ms=latency_ms,
            ttft_ms=reported_ttft,
        )
