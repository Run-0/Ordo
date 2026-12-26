from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Protocol

import httpx

from app.llm.types import LlmConfig, _normalize_api_protocol

DeltaEmitter = Callable[[str, str], Awaitable[None]]


@dataclass(frozen=True)
class PreparedRequest:
    protocol: str
    endpoint_path: str
    effective_model: str
    effective_max_tokens: int | None
    serialized_body: bytes
    payload_bytes: int
    vlm_text_bytes: int | None
    timeout_sec: float
    headers: dict[str, str]
    use_stream_transport: bool
    require_strict_usage: bool
    require_explicit_finish_reason: bool
    truncation_label: str
    log_success_event: str
    log_truncation_event: str


@dataclass
class AdapterCallResult:
    content: str
    finish_reason: str | None
    usage: dict[str, Any] | None
    ttft_ms: int | None = None
    failed_detail: str | None = None
    http_error_status: int | None = None
    http_error_detail: str = ""
    invalid_json: bool = False


class LlmProtocolAdapter(Protocol):
    protocol_name: str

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
    ) -> PreparedRequest: ...

    async def execute(
        self,
        http_client: httpx.AsyncClient,
        endpoint: str,
        prepared: PreparedRequest,
        *,
        started: float,
        emit_delta: DeltaEmitter,
    ) -> AdapterCallResult: ...


def get_protocol_adapter(api_protocol: str | None) -> LlmProtocolAdapter:
    from app.llm.adapters.chat_completions import ChatCompletionsAdapter
    from app.llm.adapters.responses_api import ResponsesApiAdapter

    normalized = _normalize_api_protocol(api_protocol)
    if normalized == "openai_responses":
        return ResponsesApiAdapter()
    return ChatCompletionsAdapter()
