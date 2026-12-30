---
id: PIT-0006
title: Python LLM SSRF Pinning, Response Caps, Secret Redaction & Stream Error Propagation
status: active
recurrence_count: 1
tags: ["security", "ssrf", "streaming", "budget", "redaction", "python"]
applies_to:
  - "agent-python/app/llm/security.py"
  - "agent-python/app/llm/client.py"
  - "agent-python/app/llm/dialects.py"
  - "agent-python/app/llm/types.py"
  - "agent-python/app/llm/adapters/base.py"
  - "agent-python/app/llm/adapters/chat_completions.py"
  - "agent-python/app/llm/adapters/responses_api.py"
severity: P1
source: "Audit AICR audit-guard-llm (C-021, C-022, C-023, C-024, C-025, C-026, C-030, C-034, C-036, C-038)"
---

# PIT-0006: Python LLM SSRF, OOM Caps, Redaction & Stream Integrity

## Root Cause
1. Synchronous `socket.getaddrinfo` blocked the FastAPI event loop, failed open on `OSError`, and discarded resolved IPs (allowing DNS rebinding); hostname/port validators missed trailing dots, octal/shorthand IPv4, and out-of-range ports.
2. Unbounded `response.aread()` / `aiter_lines()` allowed hostile BYOK endpoints to OOM-kill the 768 MB `agent-python` container; raw remote errors echoed plaintext BYOK API keys into `LlmError` and `ai_usage_logs`.
3. Chat Completions streams ignored in-stream `{"error": ...}` and premature EOF without `[DONE]`; Responses API ignored `response.cancelled` and empty `error.message`; VLM fallback token math divided 1.5 MB base64 payloads by 3; truncated HTTP-200 calls recorded `estimated_cny = 0.0`.

## Guardrails & Required Invariants
1. Multi-tenant outbound HTTP must use `SsrfPinnedAsyncTransport` (async fail-closed DNS + connect-time IP pinning while preserving TLS SNI); lexical checks must reject trailing-dot local hosts, single-label hosts, shorthand/octal/hex IPv4, and ports outside `1..65535`.
2. All HTTP responses and SSE streams must be consumed via `read_limited_bytes` / `iter_limited_sse_lines` (error body `<= 8 KB`, JSON/SSE `<= 4 MB`), and all error messages persisted or returned must pass through `redact_secrets`.
3. In-stream errors, `response.cancelled`, empty error payloads, and missing `[DONE]`/`finish_reason` must fail explicitly; VLM fallback tokens must use `vlm_text_bytes`; truncated HTTP-200 completions must record billed tokens and `estimated_cny` while remaining `status='failed'`.
