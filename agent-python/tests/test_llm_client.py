from __future__ import annotations

import json
import httpx
import pytest

from app.llm.client import (
    MAX_OUTPUT_TOKENS,
    MAX_REQUEST_BYTES,
    AsyncLlmClient,
    LlmConfig,
    LlmError,
    estimate_usage_cny,
    normalize_and_validate_base_url,
)


def test_ssrf_guard_blocks_private_and_http_in_multi_tenant():
    for bad in (
        "http://127.0.0.1:8080/v1",
        "https://127.0.0.1/v1",
        "https://169.254.169.254/latest/meta-data",
        "https://100.100.100.200/latest/meta-data",
        "https://10.0.0.1/v1",
        "https://192.168.1.5/v1",
        "https://[::1]/v1",
        "https://2130706433/v1",
        "https://user:pass@api.deepseek.com/v1",
    ):
        with pytest.raises(LlmError):
            normalize_and_validate_base_url(bad, allow_local_http=False)

    ok = normalize_and_validate_base_url("https://api.deepseek.com/v1/chat/completions", allow_local_http=False)
    assert ok == "https://api.deepseek.com/v1"


def test_estimate_usage_cny_with_deepseek_cache_hit():
    cny_cached = estimate_usage_cny(
        "DeepSeek",
        "deepseek-chat",
        {"prompt_tokens": 1000, "prompt_cache_hit_tokens": 800, "completion_tokens": 500},
    )
    # miss=200*2 + hit=800*0.04 + comp=500*8 = 400 + 32 + 4000 = 4432 / 1e6 = 0.004432
    assert cny_cached == 0.004432

    cny_plain = estimate_usage_cny(
        "OpenAI",
        "gpt-4o-mini",
        {"prompt_tokens": 1000, "completion_tokens": 500},
    )
    # (2000 + 4000) / 1e6 = 0.006
    assert cny_plain == 0.006


@pytest.mark.asyncio
async def test_llm_client_caps_and_zero_auto_retry():
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path.endswith("/user/balance"):
            return httpx.Response(
                200,
                json={"is_available": True, "balance_infos": [{"currency": "CNY", "granted_balance": "0.00", "topped_up_balance": "12.50"}]},
            )
        body = json.loads(request.content.decode("utf-8"))
        assert body["max_tokens"] == MAX_OUTPUT_TOKENS
        assert body["stream"] is False
        assert body["thinking"] == {"type": "disabled"}
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "{\"ok\":true}"}}],
                "usage": {"prompt_tokens": 300, "completion_tokens": 120, "total_tokens": 420},
            },
        )

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="DeepSeek",
            provider_name="DeepSeek",
            base_url="https://api.deepseek.com/v1",
            model="deepseek-chat",
            api_key="sk-test-secret-do-not-log",
        ),
        trace_id="trace-1",
        transport=httpx.MockTransport(handler),
    )

    res = await client.chat([{"role": "user", "content": "hello"}], task_label="测试")
    assert res.content == '{"ok":true}'
    assert len(calls) == 2  # balance + chat
    assert len(client.usage_records) == 1
    assert client.usage_records[0]["status"] == "success"
    assert client.usage_records[0]["totalTokens"] == 420

    # 12000-byte payload cap blocks before network call
    oversized = "测" * 5000  # 15000 UTF-8 bytes > MAX_REQUEST_BYTES
    with pytest.raises(LlmError) as exc_big:
        await client.chat([{"role": "user", "content": oversized}], task_label="超长测试")
    assert str(MAX_REQUEST_BYTES) in exc_big.value.message
    assert len(calls) == 2  # no extra HTTP call


@pytest.mark.asyncio
async def test_llm_client_zero_retry_on_500_records_failure():
    attempts = 0

    def fail_handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(500, json={"error": {"message": "upstream overloaded"}})

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            api_key="sk-test",
            check_balance=False,
        ),
        transport=httpx.MockTransport(fail_handler),
    )

    with pytest.raises(LlmError) as exc:
        await client.chat([{"role": "user", "content": "ping"}], task_label="失败测试")
    assert attempts == 1  # strictly zero auto-retry
    assert exc.value.status_code == 502
    assert len(exc.value.usage_records) == 1
    assert exc.value.usage_records[0]["status"] == "failed"
    assert "没有自动重试" in exc.value.message
