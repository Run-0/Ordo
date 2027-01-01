from __future__ import annotations

import json
import time
from typing import Any

import httpx

from app.llm.adapters.base import (
    AdapterCallResult,
    DeltaEmitter,
    PreparedRequest,
    iter_limited_sse_lines,
    read_limited_bytes,
)
from app.llm.dialects import (
    _REASONER_RE,
    _apply_thinking_mode,
    _extract_error_detail_from_bytes,
    _resolve_safe_temperature,
)
from app.llm.types import (
    MAX_ERROR_RESPONSE_BYTES,
    MAX_RESPONSE_BODY_BYTES,
    LlmConfig,
    LlmError,
    _resolve_timeout_sec,
)


def _extract_error_payload_message(err_val: Any, fallback: str) -> str:
    if isinstance(err_val, dict):
        msg = err_val.get("message")
        if isinstance(msg, str) and msg.strip():
            return msg.strip()[:160]
        code = err_val.get("code")
        if isinstance(code, str) and code.strip():
            return code.strip()[:160]
    elif isinstance(err_val, str) and err_val.strip():
        return err_val.strip()[:160]
    return fallback


class ChatCompletionsAdapter:
    """Protocol adapter for standard OpenAI Chat Completions (/chat/completions)."""

    protocol_name = "openai_chat"

    def prepare_request(
        self,
        config: LlmConfig,
        clean_base_url: str,
        messages: list[dict[str, Any]],
        *,
        response_format: dict[str, Any] | None,
        task_label: str,
        effective_max_tokens: int | None,
        temperature: float | None,
        is_stream_caller: bool,
    ) -> PreparedRequest:
        effective_model = (config.model or "").strip() or "deepseek-chat"
        is_reasoner = bool(_REASONER_RE.search(effective_model))

        payload: dict[str, Any] = {
            "model": effective_model,
            "messages": messages,
            "stream": bool(is_stream_caller),
        }
        if is_stream_caller:
            payload["stream_options"] = {"include_usage": True}
        if effective_max_tokens is not None:
            payload["max_tokens"] = effective_max_tokens
        if response_format is not None:
            payload["response_format"] = response_format

        thinking_enabled = _apply_thinking_mode(
            payload,
            config.thinking_mode,
            config.thinking_dialect,
            model=effective_model,
            is_reasoner=is_reasoner,
            base_url=clean_base_url,
        )
        safe_temp = (
            None
            if is_stream_caller
            else _resolve_safe_temperature(
                temperature,
                model=effective_model,
                is_reasoner=is_reasoner,
                thinking_enabled=thinking_enabled,
            )
        )
        if safe_temp is not None:
            payload["temperature"] = safe_temp

        if (effective_max_tokens is not None and payload.get("max_tokens") != effective_max_tokens) or (
            payload["stream"] is not bool(is_stream_caller)
        ):
            err_msg = "模型流式请求超出已授权参数范围。" if is_stream_caller else "模型请求超出已授权参数范围。"
            raise LlmError(err_msg, status_code=400)

        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        vlm_text_bytes: int | None = None
        if not is_stream_caller and str(task_label or "") == "video_vlm_qc":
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
            vlm_text_bytes = len(
                json.dumps(text_only_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            )

        timeout_sec = _resolve_timeout_sec(task_label, is_reasoner=is_reasoner, thinking_enabled=thinking_enabled)
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if is_stream_caller:
            headers["Accept"] = "text/event-stream, application/json"
        if config.api_key:
            headers["Authorization"] = f"Bearer {config.api_key}"

        return PreparedRequest(
            protocol=self.protocol_name,
            endpoint_path="/chat/completions",
            effective_model=effective_model,
            effective_max_tokens=effective_max_tokens,
            serialized_body=serialized,
            payload_bytes=len(serialized),
            vlm_text_bytes=vlm_text_bytes,
            timeout_sec=timeout_sec,
            headers=headers,
            use_stream_transport=bool(is_stream_caller),
            require_strict_usage=(not is_stream_caller),
            require_explicit_finish_reason=(not is_stream_caller),
            truncation_label="模型流式返回内容不完整或被截断" if is_stream_caller else "模型返回内容不完整或被截断",
            log_success_event="llm_stream" if is_stream_caller else "llm_call",
            log_truncation_event="llm_stream_truncated" if is_stream_caller else "llm_truncated",
        )

    async def execute(
        self,
        http_client: httpx.AsyncClient,
        endpoint: str,
        prepared: PreparedRequest,
        *,
        started: float,
        emit_delta: DeltaEmitter,
    ) -> AdapterCallResult:
        if not prepared.use_stream_transport:
            return await self._execute_non_stream(http_client, endpoint, prepared)
        return await self._execute_stream(http_client, endpoint, prepared, started=started, emit_delta=emit_delta)

    async def _execute_non_stream(
        self,
        http_client: httpx.AsyncClient,
        endpoint: str,
        prepared: PreparedRequest,
    ) -> AdapterCallResult:
        async with http_client.stream(
            "POST",
            endpoint,
            headers=prepared.headers,
            content=prepared.serialized_body,
        ) as response:
            if response.status_code < 200 or response.status_code >= 300:
                err_bytes = await read_limited_bytes(response, MAX_ERROR_RESPONSE_BYTES, truncate=True)
                detail = _extract_error_detail_from_bytes(err_bytes)
                if 300 <= response.status_code < 400 and not detail:
                    detail = "上游返回重定向响应，已按安全策略拒绝跟随"
                return AdapterCallResult(
                    content="",
                    finish_reason=None,
                    usage=None,
                    http_error_status=response.status_code,
                    http_error_detail=detail,
                )
            raw_bytes = await read_limited_bytes(response, MAX_RESPONSE_BODY_BYTES, truncate=False)

        try:
            body = json.loads(raw_bytes.decode("utf-8"))
        except Exception:
            return AdapterCallResult(content="", finish_reason=None, usage=None, invalid_json=True)

        if isinstance(body, dict) and body.get("error"):
            return AdapterCallResult(
                content="",
                finish_reason=None,
                usage=body.get("usage") if isinstance(body.get("usage"), dict) else None,
                failed_detail=_extract_error_payload_message(body.get("error"), "模型返回错误"),
            )

        choices = body.get("choices") if isinstance(body, dict) else None
        choice = choices[0] if isinstance(choices, list) and choices else None
        message = choice.get("message") if isinstance(choice, dict) else None
        finish_reason = choice.get("finish_reason") if isinstance(choice, dict) else None
        usage = body.get("usage") if isinstance(body, dict) else None
        if not isinstance(message, dict):
            return AdapterCallResult(content="", finish_reason=None, usage=usage if isinstance(usage, dict) else None)
        return AdapterCallResult(
            content=str(message.get("content") or ""),
            finish_reason=str(finish_reason) if finish_reason is not None else None,
            usage=usage if isinstance(usage, dict) else None,
        )

    async def _execute_stream(
        self,
        http_client: httpx.AsyncClient,
        endpoint: str,
        prepared: PreparedRequest,
        *,
        started: float,
        emit_delta: DeltaEmitter,
    ) -> AdapterCallResult:
        full_chunks: list[str] = []
        finish_reason: str | None = None
        usage_obj: dict[str, Any] | None = None
        failed_detail: str | None = None
        ttft_ms: int | None = None
        saw_done = False

        async with http_client.stream(
            "POST",
            endpoint,
            headers=prepared.headers,
            content=prepared.serialized_body,
        ) as response:
            if response.status_code < 200 or response.status_code >= 300:
                err_bytes = await read_limited_bytes(response, MAX_ERROR_RESPONSE_BYTES, truncate=True)
                detail = _extract_error_detail_from_bytes(err_bytes)
                if 300 <= response.status_code < 400 and not detail:
                    detail = "上游返回重定向响应，已按安全策略拒绝跟随"
                return AdapterCallResult(
                    content="",
                    finish_reason=None,
                    usage=None,
                    http_error_status=response.status_code,
                    http_error_detail=detail,
                )

            content_type = (response.headers.get("content-type") or "").lower()
            if "application/json" in content_type and "text/event-stream" not in content_type:
                raw_bytes = await read_limited_bytes(response, MAX_RESPONSE_BODY_BYTES, truncate=False)
                try:
                    body = json.loads(raw_bytes.decode("utf-8"))
                except Exception:
                    return AdapterCallResult(content="", finish_reason=None, usage=None, invalid_json=True)
                if isinstance(body, dict) and body.get("error"):
                    return AdapterCallResult(
                        content="",
                        finish_reason=None,
                        usage=body.get("usage") if isinstance(body.get("usage"), dict) else None,
                        failed_detail=_extract_error_payload_message(body.get("error"), "模型返回错误"),
                    )
                choices = body.get("choices") if isinstance(body, dict) else None
                choice = choices[0] if isinstance(choices, list) and choices else None
                message = choice.get("message") if isinstance(choice, dict) else None
                finish_reason = choice.get("finish_reason") if isinstance(choice, dict) else None
                usage_obj = body.get("usage") if isinstance(body, dict) else None
                content_text = str(message.get("content") or "") if isinstance(message, dict) else ""
                if content_text:
                    ttft_ms = max(1, round((time.perf_counter() - started) * 1000))
                    full_chunks.append(content_text)
                    await emit_delta(content_text, content_text)
            else:
                async for raw_line in iter_limited_sse_lines(response, MAX_RESPONSE_BODY_BYTES):
                    line = raw_line.strip()
                    if not line or line.startswith(":") or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if not data_str:
                        continue
                    if data_str == "[DONE]":
                        saw_done = True
                        continue
                    try:
                        chunk = json.loads(data_str)
                    except Exception:
                        continue
                    if not isinstance(chunk, dict):
                        continue
                    if chunk.get("error"):
                        failed_detail = _extract_error_payload_message(chunk.get("error"), "模型流式返回失败")
                        break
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
                            await emit_delta(piece, "".join(full_chunks))

                if not failed_detail and finish_reason is None and not saw_done:
                    failed_detail = "模型流式连接在结束标记前中断"

        return AdapterCallResult(
            content="".join(full_chunks),
            finish_reason=finish_reason,
            usage=usage_obj,
            ttft_ms=ttft_ms,
            failed_detail=failed_detail,
        )
