from __future__ import annotations

import inspect
import json
import logging
import re
import time
from typing import Any, Callable
import uuid

import httpx

from app.config import settings
from app.llm.adapters import PreparedRequest, get_protocol_adapter, read_limited_bytes
from app.llm.adapters.responses_api import (
    _extract_responses_text,
    _map_response_format_to_responses_text,
    _messages_to_responses_input,
    _normalize_responses_usage,
    _responses_status_to_finish_reason,
)
from app.llm.dialects import (
    _CODEX_OR_GPT5_RE,
    _PURE_REASONING_MODEL_RE,
    _REASONER_RE,
    _RESPONSES_NO_TEMP_RE,
    _apply_responses_thinking_mode,
    _apply_thinking_mode,
    _extract_error_detail_from_bytes,
    _extract_reasoning_tokens,
    _extract_remote_error_detail,
    _format_reasoning_exhausted_hint,
    _format_thinking_error_hint,
    _infer_thinking_dialect,
    redact_secrets,
)
from app.llm.security import (
    SsrfPinnedAsyncTransport,
    _is_forbidden_ip,
    _parse_decimal,
    _verify_deepseek_balance,
    is_private_or_local_hostname,
    normalize_and_validate_base_url,
)
from app.llm.types import (
    MAX_ERROR_RESPONSE_BYTES,
    MAX_OUTPUT_TOKENS,
    MAX_REQUEST_BYTES,
    MAX_VIDEO_CODE_OUTPUT_TOKENS,
    MAX_VIDEO_CODE_REQUEST_BYTES,
    MAX_VIDEO_PLAN_OUTPUT_TOKENS,
    MAX_VIDEO_PLAN_REQUEST_BYTES,
    MAX_VLM_IMAGE_BYTES,
    MIN_ACCOUNT_BALANCE_CNY,
    VALID_API_PROTOCOLS,
    VALID_THINKING_DIALECTS,
    VALID_THINKING_MODES,
    VLM_FALLBACK_VISION_TOKENS,
    LlmChatResult,
    LlmConfig,
    LlmError,
    WorkflowError,
    _is_unbounded_video_task,
    _normalize_api_protocol,
    _resolve_allowed_max_tokens,
    _resolve_max_request_bytes,
    _resolve_timeout_sec,
    compute_truncated_billing,
    estimate_fallback_prompt_tokens,
    estimate_usage_cny,
)

logger = logging.getLogger("ordo.llm")

__all__ = [
    "MAX_REQUEST_BYTES",
    "MAX_VIDEO_PLAN_REQUEST_BYTES",
    "MAX_VIDEO_CODE_REQUEST_BYTES",
    "MAX_VLM_IMAGE_BYTES",
    "MAX_OUTPUT_TOKENS",
    "MAX_VIDEO_PLAN_OUTPUT_TOKENS",
    "MAX_VIDEO_CODE_OUTPUT_TOKENS",
    "MIN_ACCOUNT_BALANCE_CNY",
    "VALID_THINKING_MODES",
    "VALID_THINKING_DIALECTS",
    "VALID_API_PROTOCOLS",
    "LlmConfig",
    "LlmChatResult",
    "WorkflowError",
    "LlmError",
    "AsyncLlmClient",
    "is_private_or_local_hostname",
    "normalize_and_validate_base_url",
    "estimate_usage_cny",
    "_resolve_max_request_bytes",
    "_is_unbounded_video_task",
    "_resolve_allowed_max_tokens",
    "_resolve_timeout_sec",
    "_normalize_api_protocol",
    "_infer_thinking_dialect",
    "_apply_thinking_mode",
    "_apply_responses_thinking_mode",
    "_extract_reasoning_tokens",
    "_extract_remote_error_detail",
    "_format_reasoning_exhausted_hint",
    "_format_thinking_error_hint",
    "_is_forbidden_ip",
    "_parse_decimal",
    "_verify_deepseek_balance",
    "_messages_to_responses_input",
    "_map_response_format_to_responses_text",
    "_extract_responses_text",
    "_normalize_responses_usage",
    "_responses_status_to_finish_reason",
    "_REASONER_RE",
    "_PURE_REASONING_MODEL_RE",
    "_CODEX_OR_GPT5_RE",
    "_RESPONSES_NO_TEMP_RE",
]


class AsyncLlmClient:
    """
    Hardened async multi-protocol LLM client.
    Enforces all central guardrails (SSRF, byte caps, max_tokens caps, DeepSeek balance check,
    zero automatic retries, unified usage & truncation telemetry) and delegates wire translation
    to protocol adapters under app.llm.adapters.
    """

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
        # Keep __init__ non-blocking on the FastAPI event loop; in multi-tenant mode,
        # async fail-closed DNS + IP pinning runs at TCP connect time via SsrfPinnedAsyncTransport.
        self.clean_base_url = normalize_and_validate_base_url(
            config.base_url,
            allow_local_http=self._allow_local,
            resolve_dns=False,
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
        elif not self._allow_local:
            kwargs["transport"] = SsrfPinnedAsyncTransport()
            kwargs["trust_env"] = False
        return httpx.AsyncClient(**kwargs)

    async def _check_deepseek_balance(self) -> None:
        if self.config.provider_id != "DeepSeek" or not self.config.check_balance:
            return
        headers = {"Accept": "application/json"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        try:
            async with self._build_client(15.0) as client:
                async with client.stream("GET", f"{self.clean_base_url}/user/balance", headers=headers) as resp:
                    status_code = resp.status_code
                    if status_code < 200 or status_code >= 300:
                        err_bytes = await read_limited_bytes(resp, MAX_ERROR_RESPONSE_BYTES, truncate=True)
                        raw_detail = _extract_error_detail_from_bytes(err_bytes)
                        if 300 <= status_code < 400 and not raw_detail:
                            raw_detail = "上游返回重定向响应，已按安全策略拒绝跟随"
                        detail = redact_secrets(raw_detail, self.config.api_key)
                        suffix = f" · {detail}" if detail else ""
                        raise LlmError(f"模型余额检查失败（HTTP {status_code}{suffix}），未发起生成。", status_code=400)
                    raw_body = await read_limited_bytes(resp, 64 * 1024, truncate=False)
        except LlmError:
            raise
        except httpx.InvalidURL as exc:
            raise LlmError("接口地址格式无效，请检查 Base URL 设置。", status_code=400) from exc
        except httpx.TimeoutException as exc:
            raise LlmError("查询模型账户余额超时，已暂停调用（未自动重试）。", status_code=503) from exc
        except httpx.HTTPError as exc:
            raise LlmError(f"查询模型账户余额失败（{type(exc).__name__}）。", status_code=502) from exc
        try:
            data = json.loads(raw_body.decode("utf-8"))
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
        return await self._execute_with_adapter(
            messages,
            response_format=response_format,
            task_label=task_label,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
            on_delta=None,
            is_stream_caller=False,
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
        return await self._execute_with_adapter(
            messages,
            response_format=response_format,
            task_label=task_label,
            max_output_tokens=max_output_tokens,
            temperature=None,
            on_delta=on_delta,
            is_stream_caller=True,
        )

    def _resolve_effective_max_tokens(
        self,
        task_label: str,
        max_output_tokens: int | None,
        *,
        protocol: str,
        is_stream_caller: bool,
    ) -> int | None:
        err_msg = (
            "模型流式请求超出已授权参数范围。"
            if (is_stream_caller and protocol == "openai_chat")
            else "模型请求超出已授权参数范围。"
        )
        if _is_unbounded_video_task(task_label):
            effective = None if max_output_tokens is None else int(max_output_tokens)
            if effective is not None and effective < 1:
                raise LlmError(err_msg, status_code=400, usage_records=self.usage_records)
            return effective

        effective = MAX_OUTPUT_TOKENS if max_output_tokens is None else int(max_output_tokens)
        if effective < 1 or effective > MAX_OUTPUT_TOKENS:
            raise LlmError(err_msg, status_code=400, usage_records=self.usage_records)
        return effective

    def _enforce_byte_caps(self, prepared: PreparedRequest, task_label: str) -> None:
        max_req_bytes = _resolve_max_request_bytes(task_label)
        if prepared.vlm_text_bytes is not None:
            if prepared.vlm_text_bytes > MAX_REQUEST_BYTES or prepared.payload_bytes > (
                MAX_REQUEST_BYTES + MAX_VLM_IMAGE_BYTES
            ):
                raise LlmError(
                    f"VLM 审片请求超出费用保护上限（文本上限 {MAX_REQUEST_BYTES} 字节，图像上限 {MAX_VLM_IMAGE_BYTES} 字节）。",
                    status_code=400,
                    usage_records=self.usage_records,
                )
        elif prepared.payload_bytes > max_req_bytes:
            raise LlmError(
                f"本次资料过长，超过单次费用保护上限（{max_req_bytes} 字节）。请缩短资料后重试。",
                status_code=400,
                usage_records=self.usage_records,
            )

    def _record_usage(
        self,
        *,
        request_id: str,
        model: str,
        status: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        estimated_cny: float,
        task_label: str,
        error_message: str | None,
        latency_ms: int,
        ttft_ms: int | None,
    ) -> None:
        safe_err = redact_secrets(error_message, self.config.api_key)[:300] if error_message else None
        self.usage_records.append(
            {
                "requestId": request_id,
                "provider": self.config.provider_id,
                "model": model,
                "status": status,
                "promptTokens": prompt_tokens,
                "completionTokens": completion_tokens,
                "totalTokens": total_tokens,
                "estimatedCny": estimated_cny,
                "taskLabel": task_label,
                "errorMessage": safe_err,
                "latencyMs": latency_ms,
                "ttftMs": ttft_ms,
            }
        )

    async def _execute_with_adapter(
        self,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None,
        task_label: str,
        max_output_tokens: int | None,
        temperature: float | None,
        on_delta: Callable[[str, str], Any] | None,
        is_stream_caller: bool,
    ) -> LlmChatResult:
        adapter = get_protocol_adapter(self.config.api_protocol)
        effective_max_tokens = self._resolve_effective_max_tokens(
            task_label,
            max_output_tokens,
            protocol=adapter.protocol_name,
            is_stream_caller=is_stream_caller,
        )
        try:
            prepared = adapter.prepare_request(
                self.config,
                self.clean_base_url,
                messages,
                response_format=response_format,
                task_label=task_label,
                effective_max_tokens=effective_max_tokens,
                temperature=temperature,
                is_stream_caller=is_stream_caller,
            )
        except LlmError as exc:
            raise LlmError(exc.message, status_code=exc.status_code, usage_records=self.usage_records) from exc

        self._enforce_byte_caps(prepared, task_label)
        await self._check_deepseek_balance()

        request_id = str(uuid.uuid4())
        started = time.perf_counter()
        endpoint = f"{self.clean_base_url}{prepared.endpoint_path}"
        observed_ttft: list[int | None] = [None]

        def _fail(
            error_msg: str,
            *,
            status_code: int,
            prompt_tokens: int = 0,
            completion_tokens: int = 0,
            total_tokens: int = 0,
            estimated_cny: float = 0.0,
        ) -> None:
            safe_msg = redact_secrets(error_msg, self.config.api_key)
            latency = max(1, round((time.perf_counter() - started) * 1000))
            self._record_usage(
                request_id=request_id,
                model=prepared.effective_model,
                status="failed",
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                estimated_cny=estimated_cny,
                task_label=task_label,
                error_message=safe_msg,
                latency_ms=latency,
                ttft_ms=observed_ttft[0] if is_stream_caller else None,
            )
            raise LlmError(safe_msg, status_code=status_code, usage_records=self.usage_records)

        async def _emit_delta(piece: str, full_text: str) -> None:
            if observed_ttft[0] is None:
                observed_ttft[0] = max(1, round((time.perf_counter() - started) * 1000))
            if on_delta is None:
                return
            maybe = on_delta(piece, full_text)
            if inspect.isawaitable(maybe):
                await maybe

        try:
            async with self._build_client(prepared.timeout_sec, stream_mode=prepared.use_stream_transport) as http_client:
                res = await adapter.execute(
                    http_client,
                    endpoint,
                    prepared,
                    started=started,
                    emit_delta=_emit_delta,
                )
        except LlmError as exc:
            _fail(exc.message, status_code=exc.status_code)
            raise exc  # unreachable
        except httpx.InvalidURL as exc:
            _fail("接口地址格式无效，请检查 Base URL 设置。", status_code=400)
            raise exc  # unreachable
        except httpx.TimeoutException as exc:
            msg = (
                "模型流式请求超时。没有自动重试，也没有覆盖或替换原稿。"
                if is_stream_caller
                else "模型请求超时。没有自动重试，也没有覆盖或替换原稿。"
            )
            _fail(msg, status_code=504)
            raise exc  # unreachable
        except httpx.HTTPError as exc:
            msg = (
                f"模型流式网络请求失败（{type(exc).__name__}）。没有自动重试，也没有覆盖或替换原稿。"
                if is_stream_caller
                else f"模型网络请求失败（{type(exc).__name__}）。没有自动重试，也没有覆盖或替换原稿。"
            )
            _fail(msg, status_code=502)
            raise exc  # unreachable

        if res.ttft_ms is not None:
            observed_ttft[0] = res.ttft_ms

        if res.http_error_status is not None:
            safe_detail = redact_secrets(res.http_error_detail, self.config.api_key)
            suffix = f" · {safe_detail}" if safe_detail else ""
            hint = _format_thinking_error_hint(res.http_error_status, safe_detail, prepared.protocol)
            msg = f"模型生成未成功（HTTP {res.http_error_status}{suffix}）。{hint}没有自动重试，也没有覆盖或替换原稿。"
            _fail(msg, status_code=502 if res.http_error_status >= 500 else 400)

        if res.invalid_json:
            _fail("模型返回内容不是有效 JSON，未保存生成结果。", status_code=502)

        if res.failed_detail:
            safe_fail = redact_secrets(res.failed_detail, self.config.api_key)
            _fail(f"模型生成未成功（{safe_fail}）。没有自动重试，也没有覆盖或替换原稿。", status_code=502)

        latency_ms = max(1, round((time.perf_counter() - started) * 1000))
        full_content = res.content
        finish_reason = res.finish_reason
        usage_obj = res.usage

        truncated = (
            finish_reason not in ("stop", "tool_calls")
            if prepared.require_explicit_finish_reason
            else (not full_content.strip() or (finish_reason is not None and finish_reason not in ("stop", "tool_calls")))
        )
        if truncated:
            flat_content = re.sub(r"\s+", " ", full_content).strip()
            content_chars = len(full_content)
            head_snip = flat_content[:120]
            tail_snip = flat_content[-120:] if content_chars > 120 else ""
            c_tok_raw = usage_obj.get("completion_tokens") if isinstance(usage_obj, dict) else None
            r_tok_raw = _extract_reasoning_tokens(usage_obj)
            max_tokens_display = str(prepared.effective_max_tokens) if prepared.effective_max_tokens is not None else "unbounded"
            reason_hint = _format_reasoning_exhausted_hint(
                c_tok_raw, r_tok_raw, finish_reason=finish_reason, max_tokens=prepared.effective_max_tokens
            )
            logger.warning(
                "trace_id=%s %s provider=%s model=%s task=%s finish_reason=%s completion=%s reasoning=%s max_tokens=%s content_chars=%d head=%r tail=%r",
                self.trace_id,
                prepared.log_truncation_event,
                self.config.provider_id,
                prepared.effective_model,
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
                f"{prepared.truncation_label}（finish_reason={finish_reason}, "
                f"completion_tokens={c_tok_raw}{reasoning_part}, max_tokens={max_tokens_display}），未保存为草稿。{reason_hint}"
            )
            billed_p, billed_c, billed_t, billed_cny = compute_truncated_billing(
                self.config.provider_id,
                prepared.effective_model,
                usage_obj,
                payload_bytes=prepared.payload_bytes,
                vlm_text_bytes=prepared.vlm_text_bytes,
                full_content=full_content,
            )
            _fail(
                msg,
                status_code=502,
                prompt_tokens=billed_p,
                completion_tokens=billed_c,
                total_tokens=billed_t,
                estimated_cny=billed_cny,
            )

        if finish_reason is None:
            finish_reason = "stop"

        p_tok = usage_obj.get("prompt_tokens") if isinstance(usage_obj, dict) else None
        c_tok = usage_obj.get("completion_tokens") if isinstance(usage_obj, dict) else None
        valid_usage = (
            isinstance(p_tok, int)
            and not isinstance(p_tok, bool)
            and p_tok >= 0
            and isinstance(c_tok, int)
            and not isinstance(c_tok, bool)
            and c_tok >= 0
        )
        if valid_usage:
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
        elif prepared.require_strict_usage:
            _fail("模型没有返回可核对的用量信息，未保存生成结果。", status_code=502)
            raise AssertionError("unreachable")
        else:
            p_tok = estimate_fallback_prompt_tokens(prepared.payload_bytes, prepared.vlm_text_bytes)
            c_tok = max(1, len(full_content.encode("utf-8")) // 3)
            t_tok = p_tok + c_tok
            effective_usage = {
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": t_tok,
            }

        estimated_cny = estimate_usage_cny(self.config.provider_id, prepared.effective_model, effective_usage)
        reported_ttft = observed_ttft[0] if is_stream_caller else None
        self._record_usage(
            request_id=request_id,
            model=prepared.effective_model,
            status="success",
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            total_tokens=t_tok,
            estimated_cny=estimated_cny,
            task_label=task_label,
            error_message=None,
            latency_ms=latency_ms,
            ttft_ms=reported_ttft,
        )

        logger.info(
            "trace_id=%s %s provider=%s model=%s task=%s bytes=%d prompt=%d completion=%d cny=%.6f ttft_ms=%s latency_ms=%d",
            self.trace_id,
            prepared.log_success_event,
            self.config.provider_id,
            prepared.effective_model,
            task_label,
            prepared.payload_bytes,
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
            model=prepared.effective_model,
            latency_ms=latency_ms,
            ttft_ms=reported_ttft,
        )
