from __future__ import annotations

import json
import httpx
import pytest

from app.llm.client import (
    MAX_OUTPUT_TOKENS,
    MAX_REQUEST_BYTES,
    MAX_VIDEO_CODE_OUTPUT_TOKENS,
    MAX_VIDEO_CODE_REQUEST_BYTES,
    MAX_VIDEO_PLAN_OUTPUT_TOKENS,
    MAX_VIDEO_PLAN_REQUEST_BYTES,
    AsyncLlmClient,
    LlmConfig,
    LlmError,
    _resolve_timeout_sec,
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
            thinking_mode="off",
            thinking_dialect="deepseek_object",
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


@pytest.mark.asyncio
async def test_video_plan_whitelist_and_truncation_diagnostics(caplog):
    seen: list[dict] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "{}"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            },
        )

    # Default thinking_mode omits vendor-specific fields regardless of host
    default_client = AsyncLlmClient(
        LlmConfig(
            provider_id="DeepSeek",
            provider_name="Relay",
            base_url="https://relay.example.com/v1",
            model="deepseek-chat",
            api_key="sk-test",
            check_balance=False,
        ),
        transport=httpx.MockTransport(ok_handler),
    )
    for task_label in ("video_concepts", "video_storyboard_try1", "video_style_compile", "video_scene_code_try1"):
        await default_client.chat(
            [{"role": "user", "content": "hi"}],
            task_label=task_label,
        )
        assert "max_tokens" not in seen[-1]
        assert "thinking" not in seen[-1]
        assert "enable_thinking" not in seen[-1]
        assert "reasoning_effort" not in seen[-1]

    # Non-video tasks still strictly enforce MAX_OUTPUT_TOKENS = 1600
    with pytest.raises(LlmError) as exc_non_video:
        await default_client.chat(
            [{"role": "user", "content": "hi"}],
            task_label="草稿生成",
            max_output_tokens=MAX_OUTPUT_TOKENS + 1,
        )
    assert exc_non_video.value.status_code == 400

    # Explicit positive max_output_tokens on video tasks is passed through; <1 is rejected
    await default_client.chat(
        [{"role": "user", "content": "hi"}],
        task_label="video_scene_code_try1",
        max_output_tokens=8192,
    )
    assert seen[-1]["max_tokens"] == 8192
    with pytest.raises(LlmError):
        await default_client.chat(
            [{"role": "user", "content": "hi"}],
            task_label="video_scene_code_try1",
            max_output_tokens=0,
        )

    # Truncation error surfaces finish_reason, completion_tokens, max_tokens and logs safe head/tail snippet
    def trunc_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "length", "message": {"role": "assistant", "content": "{\"partial\":" + "x" * 200}}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 1600, "total_tokens": 2100},
            },
        )

    trunc_client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            api_key="sk-test",
            check_balance=False,
        ),
        transport=httpx.MockTransport(trunc_handler),
    )
    with caplog.at_level("WARNING", logger="ordo.llm"):
        with pytest.raises(LlmError) as exc_trunc:
            await trunc_client.chat([{"role": "user", "content": "hi"}], task_label="draft")
    assert "finish_reason=length" in exc_trunc.value.message
    assert "completion_tokens=1600" in exc_trunc.value.message
    assert f"max_tokens={MAX_OUTPUT_TOKENS}" in exc_trunc.value.message
    assert exc_trunc.value.usage_records[-1]["completionTokens"] == 1600
    assert any("llm_truncated" in rec.message and "partial" in rec.message for rec in caplog.records)


@pytest.mark.asyncio
async def test_user_selected_thinking_modes_dialects_timeouts_and_400_hint(caplog):
    # Task-aware timeout calculation
    assert _resolve_timeout_sec("video_scene_code_try1", is_reasoner=False) >= 180.0
    assert _resolve_timeout_sec("video_prop_library_try1", is_reasoner=False) >= 180.0
    assert _resolve_timeout_sec("video_storyboard_try1", is_reasoner=False) >= 120.0
    assert _resolve_timeout_sec("draft", is_reasoner=False, thinking_enabled=True) >= 120.0
    assert _resolve_timeout_sec("draft", is_reasoner=False, thinking_enabled=False) == 65.0

    seen: list[dict] = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen.append(body)
        if body.get("stream"):
            if body.get("model") == "trunc-stream":
                sse = (
                    'data: {"choices":[{"delta":{"content":"export default { // partial"},"finish_reason":"length"}],'
                    '"usage":{"prompt_tokens":100,"completion_tokens":6144,"total_tokens":6244,"completion_tokens_details":{"reasoning_tokens":6144}}}\n\n'
                    'data: [DONE]\n\n'
                )
            else:
                sse = (
                    'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}],'
                    '"usage":{"prompt_tokens":10,"completion_tokens":5,"total_tokens":15}}\n\n'
                    'data: [DONE]\n\n'
                )
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "{}"}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
            },
        )

    # Decoupled (thinking_mode, thinking_dialect) works on ANY OpenAI-compatible host
    mode_cases = (
        ("default", "dashscope", "qwen4-max", None, None),
        ("off", "none", "qwen4-max", None, None),
        ("off", "dashscope", "qwen4-max", "enable_thinking", False),
        ("on", "dashscope", "qwen3-max", "enable_thinking", True),
        ("off", "deepseek_object", "custom-model", "thinking", {"type": "disabled"}),
        ("on", "deepseek_object", "custom-model", "thinking", {"type": "enabled"}),
        ("off", "openai_effort", "gpt-5-mini", "reasoning_effort", "none"),
        ("on", "openai_effort", "gpt-5-mini", "reasoning_effort", "medium"),
        # Pure reasoning-only models skip 'off' flags
        ("off", "dashscope", "qwen3-235b-a22b-thinking-2507", None, None),
        ("off", "dashscope", "qwq-32b", None, None),
        ("off", "deepseek_object", "deepseek-reasoner", None, None),
        ("off", "deepseek_object", "glm-5.4", None, None),
        ("off", "dashscope", "qwen3.8-max", None, None),
    )
    for mode, dialect, model, expected_key, expected_val in mode_cases:
        client = AsyncLlmClient(
            LlmConfig(
                provider_id="custom-any",
                provider_name="AnyProvider",
                base_url="https://custom-relay.example.com/v1",
                model=model,
                api_key="sk-test",
                check_balance=False,
                thinking_mode=mode,
                thinking_dialect=dialect,
            ),
            transport=httpx.MockTransport(ok_handler),
        )
        await client.chat([{"role": "user", "content": "hi"}], task_label="video_storyboard_try1")
        payload = seen[-1]
        assert "max_tokens" not in payload
        for k in ("enable_thinking", "thinking", "reasoning_effort"):
            if k == expected_key:
                assert payload[k] == expected_val
            else:
                assert k not in payload

    # Fallback inference by official base_url when stored thinking_dialect is 'none'
    fallback_cases = (
        ("https://ws-abc123.cn-beijing.maas.aliyuncs.com/compatible-mode/v1", "enable_thinking", False),
        ("https://dashscope.aliyuncs.com/compatible-mode/v1", "enable_thinking", False),
        ("https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "enable_thinking", False),
        ("https://api.deepseek.com/v1", "thinking", {"type": "disabled"}),
        ("https://api.openai.com/v1", "reasoning_effort", "none"),
        ("https://evil.example.com/dashscope.aliyuncs.com/v1", None, None),
    )
    for url, expected_key, expected_val in fallback_cases:
        fb_client = AsyncLlmClient(
            LlmConfig(
                provider_id="custom-any",
                provider_name="AnyProvider",
                base_url=url,
                model="qwen4-max",
                api_key="sk-test",
                check_balance=False,
                thinking_mode="off",
                thinking_dialect="none",
            ),
            transport=httpx.MockTransport(ok_handler),
        )
        await fb_client.chat([{"role": "user", "content": "hi"}], task_label="video_storyboard_try1")
        payload = seen[-1]
        for k in ("enable_thinking", "thinking", "reasoning_effort"):
            if k == expected_key:
                assert payload[k] == expected_val
            else:
                assert k not in payload

    # Streaming path honors thinking_mode + thinking_dialect AND omits max_tokens for video_* tasks
    for mode, dialect, expected_key, expected_val in (
        ("off", "dashscope", "enable_thinking", False),
        ("on", "deepseek_object", "thinking", {"type": "enabled"}),
        ("off", "openai_effort", "reasoning_effort", "none"),
    ):
        stream_client = AsyncLlmClient(
            LlmConfig(
                provider_id="custom-any",
                provider_name="AnyProvider",
                base_url="https://custom-relay.example.com/v1",
                model="qwen4-max",
                api_key="sk-test",
                check_balance=False,
                thinking_mode=mode,
                thinking_dialect=dialect,
            ),
            transport=httpx.MockTransport(ok_handler),
        )
        await stream_client.chat_stream(
            [{"role": "user", "content": "hi"}],
            task_label="video_scene_code_try1",
        )
        assert "max_tokens" not in seen[-1]
        assert seen[-1][expected_key] == expected_val

    # Streaming still rejects non-video > 1600 and reports unbounded + reasoning-exhausted diagnostics
    bad_stream_client = AsyncLlmClient(
        LlmConfig(
            provider_id="custom-any",
            provider_name="AnyProvider",
            base_url="https://custom-relay.example.com/v1",
            model="trunc-stream",
            api_key="sk-test",
            check_balance=False,
        ),
        transport=httpx.MockTransport(ok_handler),
    )
    with pytest.raises(LlmError):
        await bad_stream_client.chat_stream(
            [{"role": "user", "content": "hi"}],
            task_label="draft",
            max_output_tokens=MAX_VIDEO_CODE_OUTPUT_TOKENS,
        )
    with caplog.at_level("WARNING", logger="ordo.llm"):
        with pytest.raises(LlmError) as exc_st:
            await bad_stream_client.chat_stream(
                [{"role": "user", "content": "hi"}],
                task_label="video_scene_code_try1",
            )
    assert "finish_reason=length" in exc_st.value.message
    assert "completion_tokens=6144" in exc_st.value.message
    assert "reasoning_tokens=6144" in exc_st.value.message
    assert "max_tokens=unbounded" in exc_st.value.message
    assert "深度思考耗尽了输出上限" in exc_st.value.message
    assert any("llm_stream_truncated" in rec.message for rec in caplog.records)

    # HTTP 400 referencing thinking param adds user-friendly fallback hint
    def bad_400_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "invalid_parameter: enable_thinking is not supported"}})

    hint_client = AsyncLlmClient(
        LlmConfig(
            provider_id="custom-bailian",
            provider_name="Bailian",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            model="qwen-max",
            api_key="sk-test",
            check_balance=False,
            thinking_mode="off",
            thinking_dialect="dashscope",
        ),
        transport=httpx.MockTransport(bad_400_handler),
    )
    with pytest.raises(LlmError) as exc_400:
        await hint_client.chat([{"role": "user", "content": "hi"}], task_label="draft")
    assert "跟随模型默认" in exc_400.value.message

    # Truncation diagnostics surface reasoning_tokens when returned by provider
    def reason_trunc_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "length", "message": {"role": "assistant", "content": ""}}],
                "usage": {
                    "prompt_tokens": 500,
                    "completion_tokens": 4096,
                    "total_tokens": 4596,
                    "completion_tokens_details": {"reasoning_tokens": 4096},
                },
            },
        )

    trunc_client = AsyncLlmClient(
        LlmConfig(
            provider_id="custom-bailian",
            provider_name="Bailian",
            base_url="https://ws-abc123.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
            model="qwen4-max",
            api_key="sk-test",
            check_balance=False,
            thinking_mode="default",
            thinking_dialect="dashscope",
        ),
        transport=httpx.MockTransport(reason_trunc_handler),
    )
    with pytest.raises(LlmError) as exc_rt:
        await trunc_client.chat(
            [{"role": "user", "content": "hi"}],
            task_label="video_storyboard_try1",
        )
    assert "reasoning_tokens=4096" in exc_rt.value.message
    assert "max_tokens=unbounded" in exc_rt.value.message
    assert "深度思考耗尽了输出上限" in exc_rt.value.message


@pytest.mark.asyncio
async def test_video_scene_code_request_byte_cap_is_32kb_only_for_scene_code():
    calls = 0

    def ok_handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if "text/event-stream" in request.headers.get("accept", ""):
            sse = (
                'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":null}]}\n\n'
                'data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":100,"completion_tokens":20,"total_tokens":120}}\n\n'
                'data: [DONE]\n\n'
            )
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            },
        )

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            api_key="sk-test",
            check_balance=False,
        ),
        transport=httpx.MockTransport(ok_handler),
    )

    plan_payload = "x" * 18_000  # > 12_000 and < 24_000
    mid_payload = "x" * 42_000  # > 24_000 and < 64_000
    huge_payload = "x" * 65_000  # > 64_000

    # Ordinary task still blocked at 12_000
    with pytest.raises(LlmError) as exc_plain:
        await client.chat([{"role": "user", "content": plan_payload}], task_label="draft")
    assert str(MAX_REQUEST_BYTES) in exc_plain.value.message
    assert calls == 0

    # video_storyboard / video_concepts allows up to 24_000
    await client.chat([{"role": "user", "content": plan_payload}], task_label="video_storyboard_try1")
    with pytest.raises(LlmError) as exc_plan_over:
        await client.chat([{"role": "user", "content": mid_payload}], task_label="video_storyboard_try1")
    assert str(MAX_VIDEO_PLAN_REQUEST_BYTES) in exc_plan_over.value.message
    assert calls == 1

    # video_scene_code* allows up to 64_000 in both chat and chat_stream
    await client.chat([{"role": "user", "content": mid_payload}], task_label="video_scene_code_try1")
    await client.chat_stream([{"role": "user", "content": mid_payload}], task_label="video_scene_code_try1")
    assert calls == 3

    # video_scene_code* still blocked past 64_000
    with pytest.raises(LlmError) as exc_huge:
        await client.chat_stream([{"role": "user", "content": huge_payload}], task_label="video_scene_code_try1")
    assert str(MAX_VIDEO_CODE_REQUEST_BYTES) in exc_huge.value.message
    assert calls == 3
