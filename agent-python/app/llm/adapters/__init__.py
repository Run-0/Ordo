from __future__ import annotations

from app.llm.adapters.base import (
    AdapterCallResult,
    DeltaEmitter,
    LlmProtocolAdapter,
    PreparedRequest,
    iter_limited_sse_lines,
    read_limited_bytes,
)
from app.llm.types import _normalize_api_protocol

__all__ = [
    "DeltaEmitter",
    "PreparedRequest",
    "AdapterCallResult",
    "LlmProtocolAdapter",
    "read_limited_bytes",
    "iter_limited_sse_lines",
    "get_protocol_adapter",
]


def get_protocol_adapter(api_protocol: str | None) -> LlmProtocolAdapter:
    from app.llm.adapters.chat_completions import ChatCompletionsAdapter
    from app.llm.adapters.responses_api import ResponsesApiAdapter

    normalized = _normalize_api_protocol(api_protocol)
    if normalized == "openai_responses":
        return ResponsesApiAdapter()
    return ChatCompletionsAdapter()
