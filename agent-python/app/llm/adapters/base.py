from __future__ import annotations

import codecs
from dataclasses import dataclass
from typing import Any, AsyncIterator, Awaitable, Callable, Protocol

import httpx

from app.llm.types import LlmConfig, LlmError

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


async def read_limited_bytes(
    response: httpx.Response,
    max_bytes: int,
    *,
    truncate: bool = False,
) -> bytes:
    """Streams response bytes up to max_bytes to prevent unbounded OOM from hostile BYOK endpoints."""
    buf = bytearray()
    async for chunk in response.aiter_bytes():
        if not chunk:
            continue
        remaining = max_bytes - len(buf)
        if len(chunk) > remaining:
            if truncate:
                if remaining > 0:
                    buf.extend(chunk[:remaining])
                break
            raise LlmError("模型响应体积超过安全上限，已中止接收。", status_code=502)
        buf.extend(chunk)
    return bytes(buf)


async def iter_limited_sse_lines(response: httpx.Response, max_bytes: int) -> AsyncIterator[str]:
    """Incrementally decodes SSE lines while enforcing a strict cumulative byte cap."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    total_bytes = 0
    pending = ""
    async for chunk in response.aiter_bytes():
        if not chunk:
            continue
        total_bytes += len(chunk)
        if total_bytes > max_bytes:
            raise LlmError("模型流式响应体积超过安全上限，已中止接收。", status_code=502)
        text = decoder.decode(chunk, final=False)
        if not text:
            continue
        pending += text
        while "\n" in pending:
            line, pending = pending.split("\n", 1)
            yield line.rstrip("\r")
    tail = decoder.decode(b"", final=True)
    if tail:
        pending += tail
    if pending:
        yield pending.rstrip("\r")
