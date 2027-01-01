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
    _CODEX_OR_GPT5_RE,
    _REASONER_RE,
    _apply_responses_thinking_mode,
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


class ResponsesApiAdapter:
    """Protocol adapter for OpenAI Responses API (/responses), including Codex/GPT-5 relays."""

    protocol_name = "openai_responses"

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
        effective_model = (config.model or "").strip() or "gpt-5"
        is_reasoner = bool(_REASONER_RE.search(effective_model))
        is_codex_or_gpt5 = bool(_CODEX_OR_GPT5_RE.search(effective_model))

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
            config.thinking_mode,
            model=effective_model,
            is_reasoner=is_reasoner,
        )
        safe_temp = _resolve_safe_temperature(
            temperature,
            model=effective_model,
            is_reasoner=is_reasoner,
            thinking_enabled=thinking_enabled,
        )
        if safe_temp is not None:
            payload["temperature"] = safe_temp

        if (
            (effective_max_tokens is not None and payload.get("max_output_tokens") != effective_max_tokens)
            or payload["stream"] is not True
            or payload["store"] is not False
        ):
            raise LlmError("模型请求超出已授权参数范围。", status_code=400)

        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        vlm_text_bytes: int | None = None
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
            vlm_text_bytes = len(
                json.dumps(text_only_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            )

        timeout_sec = _resolve_timeout_sec(
            task_label,
            is_reasoner=(is_reasoner or is_codex_or_gpt5),
            thinking_enabled=thinking_enabled,
        )
        headers: dict[str, str] = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream, application/json",
        }
        if config.api_key:
            headers["Authorization"] = f"Bearer {config.api_key}"

        return PreparedRequest(
            protocol=self.protocol_name,
            endpoint_path="/responses",
            effective_model=effective_model,
            effective_max_tokens=effective_max_tokens,
            serialized_body=serialized,
            payload_bytes=len(serialized),
            vlm_text_bytes=vlm_text_bytes,
            timeout_sec=timeout_sec,
            headers=headers,
            use_stream_transport=True,
            require_strict_usage=False,
            require_explicit_finish_reason=False,
            truncation_label="模型返回内容不完整或被截断",
            log_success_event="llm_responses",
            log_truncation_event="llm_responses_truncated",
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
        full_chunks: list[str] = []
        finish_reason: str | None = None
        usage_obj: dict[str, Any] | None = None
        failed_detail: str | None = None
        ttft_ms: int | None = None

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
                if isinstance(body, dict) and isinstance(body.get("error"), (dict, str)) and body.get("error"):
                    err_val = body.get("error")
                    err_msg = err_val.get("message", "") if isinstance(err_val, dict) else str(err_val)
                    failed_detail = str(err_msg or "").strip()[:160] or "模型返回错误"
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
                        await emit_delta(content_text, content_text)
            else:
                current_event = ""
                async for raw_line in iter_limited_sse_lines(response, MAX_RESPONSE_BODY_BYTES):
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
                            await emit_delta(piece, "".join(full_chunks))
                    elif etype == "response.output_text.done":
                        if not full_chunks:
                            done_text = evt.get("text")
                            if isinstance(done_text, str) and done_text:
                                if ttft_ms is None:
                                    ttft_ms = max(1, round((time.perf_counter() - started) * 1000))
                                full_chunks.append(done_text)
                                await emit_delta(done_text, done_text)
                    elif etype in ("response.completed", "response.incomplete", "response.cancelled", "response.done"):
                        resp_obj = evt.get("response") if isinstance(evt.get("response"), dict) else evt
                        fr, fail_msg = _responses_status_to_finish_reason(resp_obj)
                        if fail_msg:
                            failed_detail = fail_msg
                        elif fr:
                            finish_reason = fr
                        elif etype == "response.cancelled":
                            finish_reason = "cancelled"
                        normalized_u = _normalize_responses_usage(resp_obj.get("usage"))
                        if normalized_u is not None:
                            usage_obj = normalized_u
                        if not full_chunks:
                            fallback_text = _extract_responses_text(resp_obj)
                            if fallback_text:
                                if ttft_ms is None:
                                    ttft_ms = max(1, round((time.perf_counter() - started) * 1000))
                                full_chunks.append(fallback_text)
                                await emit_delta(fallback_text, fallback_text)
                    elif etype in ("response.failed", "error"):
                        resp_obj = evt.get("response") if isinstance(evt.get("response"), dict) else evt
                        _, fail_msg = _responses_status_to_finish_reason(resp_obj)
                        if fail_msg:
                            failed_detail = fail_msg
                        else:
                            err_obj = evt.get("error")
                            raw_msg = ""
                            if isinstance(err_obj, dict) and isinstance(err_obj.get("message"), str):
                                raw_msg = err_obj["message"]
                            elif isinstance(err_obj, str):
                                raw_msg = err_obj
                            elif isinstance(evt.get("message"), str):
                                raw_msg = evt["message"]
                            failed_detail = raw_msg.strip()[:160] or "模型流式返回失败"

        return AdapterCallResult(
            content="".join(full_chunks),
            finish_reason=finish_reason,
            usage=usage_obj,
            ttft_ms=ttft_ms,
            failed_detail=failed_detail,
        )
