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


@pytest.mark.asyncio
async def test_responses_api_sse_payload_usage_vlm_and_json_fallback():
    assert (
        normalize_and_validate_base_url("https://relay.example.com/v1/responses/", allow_local_http=False)
        == "https://relay.example.com/v1"
    )

    seen_requests: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_requests.append((request.url.path, body))

        if body.get("model") == "json-fallback-model":
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": '{"ok":true}'}],
                        }
                    ],
                    "usage": {"input_tokens": 120, "output_tokens": 30, "total_tokens": 150},
                },
            )

        if body.get("model") == "trunc-responses":
            sse = (
                'event: response.output_text.delta\n'
                'data: {"type":"response.output_text.delta","delta":"partial"}\n\n'
                'event: response.incomplete\n'
                'data: {"type":"response.incomplete","response":{"status":"incomplete",'
                '"incomplete_details":{"reason":"max_output_tokens"},'
                '"usage":{"input_tokens":200,"output_tokens":1600,"total_tokens":1800,'
                '"output_tokens_details":{"reasoning_tokens":1550}}}}\n\n'
            )
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

        if body.get("model") == "fail-responses":
            sse = (
                'event: response.failed\n'
                'data: {"type":"response.failed","response":{"status":"failed",'
                '"error":{"message":"upstream quota exceeded"}}}\n\n'
            )
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

        sse = (
            'event: response.output_text.delta\n'
            'data: {"type":"response.output_text.delta","delta":"{\\"answer\\":"}\n\n'
            'event: response.output_text.delta\n'
            'data: {"type":"response.output_text.delta","delta":"42}"}\n\n'
            'event: response.completed\n'
            'data: {"type":"response.completed","response":{"status":"completed",'
            '"usage":{"input_tokens":300,"output_tokens":80,"total_tokens":380,'
            '"input_tokens_details":{"cached_tokens":100},'
            '"output_tokens_details":{"reasoning_tokens":20}}}}\n\n'
        )
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    # 1) Codex / GPT-5 video task: SSE transport, store=False, instructions extracted, no max_output_tokens, no temperature
    codex_client = AsyncLlmClient(
        LlmConfig(
            provider_id="custom-codex",
            provider_name="Codex Relay",
            base_url="https://relay.example.com/v1/responses",
            model="gpt-5-codex",
            api_key="sk-test",
            check_balance=False,
            api_protocol="openai_responses",
            thinking_mode="off",
        ),
        transport=httpx.MockTransport(handler),
    )
    res_video = await codex_client.chat(
        [
            {"role": "system", "content": "You are a storyboard director."},
            {"role": "user", "content": "Plan 3 shots."},
        ],
        task_label="video_concepts",
        temperature=0.9,
    )
    assert res_video.content == '{"answer":42}'
    assert res_video.usage == {"prompt_tokens": 300, "completion_tokens": 80, "total_tokens": 380}
    path0, body0 = seen_requests[-1]
    assert path0 == "/v1/responses"
    assert body0["stream"] is True
    assert body0["store"] is False
    assert body0["instructions"] == "You are a storyboard director."
    assert body0["input"] == [{"role": "user", "content": [{"type": "input_text", "text": "Plan 3 shots."}]}]
    assert "max_output_tokens" not in body0
    assert "temperature" not in body0
    assert body0["reasoning"] == {"effort": "low"}

    # 2) Non-video JSON workflow via chat_stream: enforces max_output_tokens <= 1600, maps response_format -> text.format, emits deltas
    streamed: list[str] = []
    text_client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://relay.example.com/v1",
            model="gpt-4o-mini",
            api_key="sk-test",
            check_balance=False,
            api_protocol="openai_responses",
            thinking_mode="default",
        ),
        transport=httpx.MockTransport(handler),
    )
    res_stream = await text_client.chat_stream(
        [{"role": "user", "content": "Return JSON"}],
        response_format={"type": "json_object"},
        task_label="draft",
        on_delta=lambda piece, _full: streamed.append(piece),
    )
    assert streamed == ['{"answer":', "42}"]
    assert res_stream.content == '{"answer":42}'
    assert res_stream.ttft_ms is not None and res_stream.ttft_ms >= 1
    _, body1 = seen_requests[-1]
    assert body1["max_output_tokens"] == MAX_OUTPUT_TOKENS
    assert body1["text"] == {"format": {"type": "json_object"}}
    assert "reasoning" not in body1

    # 3) Non-video temperature passed on standard non-reasoning model + VLM image_url converted to input_image
    vlm_client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://relay.example.com/v1",
            model="gpt-4o",
            api_key="sk-test",
            check_balance=False,
            api_protocol="openai_responses",
        ),
        transport=httpx.MockTransport(handler),
    )
    fake_img = "data:image/jpeg;base64," + ("A" * 20_000)  # > 12_000 total bytes, text < 12_000
    await vlm_client.chat(
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Audit this frame"},
                    {"type": "image_url", "image_url": {"url": fake_img, "detail": "high"}},
                ],
            }
        ],
        task_label="video_vlm_qc",
        temperature=0.2,
    )
    _, body2 = seen_requests[-1]
    assert body2["temperature"] == 0.2
    assert body2["input"][0]["content"][1] == {"type": "input_image", "image_url": fake_img, "detail": "high"}

    # 4) Plain application/json fallback when relay ignores stream=true
    json_client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://relay.example.com/v1",
            model="json-fallback-model",
            api_key="sk-test",
            check_balance=False,
            api_protocol="openai_responses",
        ),
        transport=httpx.MockTransport(handler),
    )
    res_json = await json_client.chat([{"role": "user", "content": "hi"}], task_label="review")
    assert res_json.content == '{"ok":true}'
    assert res_json.usage == {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150}

    # 5) Incomplete truncation surfaces reasoning exhaustion hint & records failure
    trunc_client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://relay.example.com/v1",
            model="trunc-responses",
            api_key="sk-test",
            check_balance=False,
            api_protocol="openai_responses",
        ),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LlmError) as exc_trunc:
        await trunc_client.chat([{"role": "user", "content": "hi"}], task_label="draft")
    assert "finish_reason=length" in exc_trunc.value.message
    assert "reasoning_tokens=1550" in exc_trunc.value.message
    assert "深度思考耗尽了输出上限" in exc_trunc.value.message

    # 6) response.failed raises LlmError with 0 auto-retry
    fail_client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://relay.example.com/v1",
            model="fail-responses",
            api_key="sk-test",
            check_balance=False,
            api_protocol="openai_responses",
        ),
        transport=httpx.MockTransport(handler),
    )
    before_calls = len(seen_requests)
    with pytest.raises(LlmError) as exc_fail:
        await fail_client.chat([{"role": "user", "content": "hi"}], task_label="draft")
    assert len(seen_requests) == before_calls + 1
    assert "upstream quota exceeded" in exc_fail.value.message
    assert "没有自动重试" in exc_fail.value.message


@pytest.mark.asyncio
async def test_chat_completions_400_mentions_responses_surfaces_protocol_hint():
    attempts = 0

    def relay_400(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(
            400,
            json={
                "error": {
                    "message": "本站已停用 /v1/chat/completions 接口，请改用 /v1/responses （Responses API）。"
                }
            },
        )

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="custom-codex",
            provider_name="Codex Relay",
            base_url="https://relay.example.com/v1",
            model="gpt-5-codex",
            api_key="sk-test",
            check_balance=False,
            api_protocol="openai_chat",
        ),
        transport=httpx.MockTransport(relay_400),
    )
    with pytest.raises(LlmError) as exc:
        await client.chat([{"role": "user", "content": "hello"}], task_label="video_concepts")
    assert attempts == 1
    assert "OpenAI Responses API" in exc.value.message
    assert "设置 → AI 供应商" in exc.value.message
    assert "没有自动重试" in exc.value.message


@pytest.mark.asyncio
async def test_unbounded_length_truncation_without_reasoning_surfaces_provider_cap_hint():
    sse_body = (
        'data: {"id":"cmpl-cap","choices":[{"index":0,"delta":{"content":"<!doctype html>"},"finish_reason":null}]}\n\n'
        'data: {"id":"cmpl-cap","choices":[{"index":0,"delta":{},"finish_reason":"length"}],'
        '"usage":{"prompt_tokens":1800,"completion_tokens":8192,"total_tokens":9992}}\n\n'
        "data: [DONE]\n\n"
    )

    def stream_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse_body.encode("utf-8"), headers={"content-type": "text/event-stream"})

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="custom-bailian",
            provider_name="Bailian",
            base_url="https://maas.aliyuncs.com/compatible-mode/v1",
            model="deepseek-v4.1-flash-1017",
            api_key="sk-test",
            check_balance=False,
        ),
        transport=httpx.MockTransport(stream_handler),
    )
    with pytest.raises(LlmError) as exc:
        await client.chat_stream([{"role": "user", "content": "hi"}], task_label="video_scene_code_try1")
    assert "finish_reason=length" in exc.value.message
    assert "completion_tokens=8192" in exc.value.message
    assert "max_tokens=unbounded" in exc.value.message
    assert "已触达当前模型或中转站自身的单次输出上限" in exc.value.message
    assert "深度思考耗尽" not in exc.value.message
    # C-034: truncated HTTP-200 billed tokens must record real prompt/total/cost while keeping status='failed'
    rec = exc.value.usage_records[-1]
    assert rec["status"] == "failed"
    assert rec["promptTokens"] == 1800
    assert rec["completionTokens"] == 8192
    assert rec["totalTokens"] == 9992
    assert rec["estimatedCny"] > 0.0


def test_ssrf_blocks_trailing_dots_shorthand_octal_ports_and_dns_fail_closed(monkeypatch):
    import socket

    for bad in (
        "https://localhost./v1",
        "https://foo.localhost./v1",
        "https://metadata.google.internal./v1",
        "https://redis/v1",
        "https://127.1/v1",
        "https://0177.0.0.1/v1",
        "https://0x7f.0.0.1/v1",
        "https://api.openai.com:99999/v1",
        "https://api.openai.com:0/v1",
    ):
        with pytest.raises(LlmError) as exc:
            normalize_and_validate_base_url(bad, allow_local_http=False)
        assert exc.value.status_code == 400

    # Fail-closed on DNS OSError when resolve_dns=True (C-021)
    def raise_dns(_host, _port, **_kw):
        raise socket.gaierror("SERVFAIL")

    monkeypatch.setattr(socket, "getaddrinfo", raise_dns)
    with pytest.raises(LlmError) as exc_dns:
        normalize_and_validate_base_url("https://api.example.com/v1", allow_local_http=False, resolve_dns=True)
    assert exc_dns.value.status_code == 502

    # AsyncLlmClient.__init__ must NOT synchronously block on socket.getaddrinfo (C-030)
    client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://api.example.com/v1",
            model="gpt-4o-mini",
            api_key="sk-test",
            check_balance=False,
        )
    )
    assert client.clean_base_url == "https://api.example.com/v1"


@pytest.mark.asyncio
async def test_ssrf_pinned_network_backend_pins_ip_and_fails_closed(monkeypatch):
    import asyncio
    import socket
    from app.llm.security import SsrfPinnedNetworkBackend

    connected_hosts: list[tuple[str, int]] = []

    class FakeInnerBackend:
        async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
            connected_hosts.append((host, port))
            return "fake-stream"

        async def sleep(self, seconds):
            return None

    backend = SsrfPinnedNetworkBackend(FakeInnerBackend())
    loop = asyncio.get_running_loop()

    # 1. DNS failure fails closed with 502
    async def fail_getaddrinfo(*_args, **_kwargs):
        raise socket.gaierror("NXDOMAIN")

    monkeypatch.setattr(loop, "getaddrinfo", fail_getaddrinfo)
    with pytest.raises(LlmError) as exc_fail:
        await backend.connect_tcp("api.example.com", 443)
    assert exc_fail.value.status_code == 502

    # 2. Private IP resolution blocked with 400
    async def private_getaddrinfo(*_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]

    monkeypatch.setattr(loop, "getaddrinfo", private_getaddrinfo)
    with pytest.raises(LlmError) as exc_priv:
        await backend.connect_tcp("rebind.example.com", 443)
    assert exc_priv.value.status_code == 400
    assert connected_hosts == []

    # 3. Public IP is pinned at TCP connect time (preventing DNS rebinding)
    async def public_getaddrinfo(*_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    monkeypatch.setattr(loop, "getaddrinfo", public_getaddrinfo)
    stream = await backend.connect_tcp("api.example.com", 443)
    assert stream == "fake-stream"
    assert connected_hosts == [("93.184.216.34", 443)]


@pytest.mark.asyncio
async def test_redacts_byok_api_key_in_remote_error_and_usage_logs():
    secret = "sk-live-supersecret987654321"

    def err_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"error": {"message": f"Incorrect API key provided: {secret} (Bearer abcdef12345678)"}},
        )

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            api_key=secret,
            check_balance=False,
        ),
        transport=httpx.MockTransport(err_handler),
    )
    with pytest.raises(LlmError) as exc:
        await client.chat([{"role": "user", "content": "hi"}], task_label="测试")
    assert secret not in exc.value.message
    assert "abcdef12345678" not in exc.value.message
    assert "[REDACTED]" in exc.value.message
    assert secret not in (exc.value.usage_records[-1]["errorMessage"] or "")


@pytest.mark.asyncio
async def test_chat_completions_stream_rejects_in_stream_error_and_aborted_eof():
    def in_stream_err(_request: httpx.Request) -> httpx.Response:
        sse = (
            'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n'
            'data: {"error":{"message":"upstream boom"}}\n\n'
        )
        return httpx.Response(200, content=sse.encode("utf-8"), headers={"content-type": "text/event-stream"})

    client1 = AsyncLlmClient(
        LlmConfig("OpenAI", "OpenAI", "https://api.openai.com/v1", "gpt-4o-mini", "sk-t", check_balance=False),
        transport=httpx.MockTransport(in_stream_err),
    )
    with pytest.raises(LlmError) as exc1:
        await client1.chat_stream([{"role": "user", "content": "hi"}])
    assert "upstream boom" in exc1.value.message

    def aborted_eof(_request: httpx.Request) -> httpx.Response:
        sse = 'data: {"choices":[{"delta":{"content":"halfway"}}]}\n\n'
        return httpx.Response(200, content=sse.encode("utf-8"), headers={"content-type": "text/event-stream"})

    client2 = AsyncLlmClient(
        LlmConfig("OpenAI", "OpenAI", "https://api.openai.com/v1", "gpt-4o-mini", "sk-t", check_balance=False),
        transport=httpx.MockTransport(aborted_eof),
    )
    with pytest.raises(LlmError) as exc2:
        await client2.chat_stream([{"role": "user", "content": "hi"}])
    assert "中断" in exc2.value.message


@pytest.mark.asyncio
async def test_responses_api_handles_cancelled_and_empty_error_message():
    def cancelled_handler(_request: httpx.Request) -> httpx.Response:
        sse = (
            'data: {"type":"response.output_text.delta","delta":"partial"}\n\n'
            'data: {"type":"response.cancelled","response":{"status":"cancelled"}}\n\n'
        )
        return httpx.Response(200, content=sse.encode("utf-8"), headers={"content-type": "text/event-stream"})

    c1 = AsyncLlmClient(
        LlmConfig("OpenAI", "OpenAI", "https://api.openai.com/v1", "gpt-5", "sk-t", check_balance=False, api_protocol="openai_responses"),
        transport=httpx.MockTransport(cancelled_handler),
    )
    with pytest.raises(LlmError) as exc1:
        await c1.chat([{"role": "user", "content": "hi"}])
    assert "finish_reason=cancelled" in exc1.value.message

    def empty_err_handler(_request: httpx.Request) -> httpx.Response:
        sse = (
            'data: {"type":"response.output_text.delta","delta":"partial"}\n\n'
            'data: {"type":"error","error":{"code":"server_error","message":"   "}}\n\n'
        )
        return httpx.Response(200, content=sse.encode("utf-8"), headers={"content-type": "text/event-stream"})

    c2 = AsyncLlmClient(
        LlmConfig("OpenAI", "OpenAI", "https://api.openai.com/v1", "gpt-5", "sk-t", check_balance=False, api_protocol="openai_responses"),
        transport=httpx.MockTransport(empty_err_handler),
    )
    with pytest.raises(LlmError) as exc2:
        await c2.chat([{"role": "user", "content": "hi"}])
    assert "模型流式返回失败" in exc2.value.message


@pytest.mark.asyncio
async def test_vlm_fallback_tokens_uses_text_bytes_not_base64_image():
    fake_b64 = "A" * 600_000  # ~600 KB base64 image

    def no_usage_responses(_request: httpx.Request) -> httpx.Response:
        sse = (
            'data: {"type":"response.output_text.delta","delta":"{\\"passed\\":true}"}\n\n'
            'data: {"type":"response.completed","response":{"status":"completed"}}\n\n'
        )
        return httpx.Response(200, content=sse.encode("utf-8"), headers={"content-type": "text/event-stream"})

    client = AsyncLlmClient(
        LlmConfig("OpenAI", "OpenAI", "https://api.openai.com/v1", "gpt-5", "sk-t", check_balance=False, api_protocol="openai_responses"),
        transport=httpx.MockTransport(no_usage_responses),
    )
    res = await client.chat(
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Audit this contact sheet"},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{fake_b64}"}},
                ],
            }
        ],
        task_label="video_vlm_qc",
    )
    # Must NOT divide 600KB base64 by 3 (~200,000 tokens); should be ~1100 tokens
    assert res.usage["prompt_tokens"] < 3000
    assert res.estimated_cny < 0.02


@pytest.mark.asyncio
async def test_response_size_cap_aborts_oversized_body_and_sse_stream(monkeypatch):
    from app.llm.adapters import chat_completions as cc_mod

    monkeypatch.setattr(cc_mod, "MAX_RESPONSE_BODY_BYTES", 256)

    def huge_json(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=(b'{"choices":[{"finish_reason":"stop","message":{"content":"' + b"x" * 512 + b'"}}]}'))

    c1 = AsyncLlmClient(
        LlmConfig("OpenAI", "OpenAI", "https://api.openai.com/v1", "gpt-4o-mini", "sk-t", check_balance=False),
        transport=httpx.MockTransport(huge_json),
    )
    with pytest.raises(LlmError) as exc1:
        await c1.chat([{"role": "user", "content": "hi"}])
    assert "超过安全上限" in exc1.value.message

    def huge_sse(_request: httpx.Request) -> httpx.Response:
        chunk = 'data: {"choices":[{"delta":{"content":"' + ("y" * 400) + '"}}]}\n\ndata: [DONE]\n\n'
        return httpx.Response(200, content=chunk.encode("utf-8"), headers={"content-type": "text/event-stream"})

    c2 = AsyncLlmClient(
        LlmConfig("OpenAI", "OpenAI", "https://api.openai.com/v1", "gpt-4o-mini", "sk-t", check_balance=False),
        transport=httpx.MockTransport(huge_sse),
    )
    with pytest.raises(LlmError) as exc2:
        await c2.chat_stream([{"role": "user", "content": "hi"}])
    assert "超过安全上限" in exc2.value.message


@pytest.mark.asyncio
async def test_cross_provider_fixed_temperature_filter_and_clamping():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    for model_name in ("kimi-k3.1-pro", "kimi-k2.5", "moonshotai/kimi-k2.5", "gpt-5", "deepseek-r1"):
        client = AsyncLlmClient(
            LlmConfig(
                provider_id="Qwen",
                provider_name="Bailian",
                base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                model=model_name,
                api_key="sk-test",
                check_balance=False,
            ),
            transport=httpx.MockTransport(handler),
        )
        await client.chat([{"role": "user", "content": "plan"}], task_label="video_concepts", temperature=0.9)
        assert "temperature" not in seen[-1], f"{model_name} must omit temperature"

    # Standard models clamp temperature to cross-provider safe range [0.01, 1.0]
    std_client = AsyncLlmClient(
        LlmConfig(
            provider_id="Zhipu",
            provider_name="Zhipu",
            base_url="https://open.bigmodel.cn/api/paas/v4",
            model="glm-4-plus",
            api_key="sk-test",
            check_balance=False,
        ),
        transport=httpx.MockTransport(handler),
    )
    await std_client.chat([{"role": "user", "content": "a"}], temperature=0.0)
    assert seen[-1]["temperature"] == 0.01
    await std_client.chat([{"role": "user", "content": "b"}], temperature=1.5)
    assert seen[-1]["temperature"] == 1.0
    await std_client.chat([{"role": "user", "content": "c"}], temperature=0.65)
    assert seen[-1]["temperature"] == 0.65

    # Responses protocol also omits temperature for kimi-k3 models
    resp_seen: list[dict] = []

    def resp_handler(request: httpx.Request) -> httpx.Response:
        resp_seen.append(json.loads(request.content.decode("utf-8")))
        sse = (
            'event: response.output_text.delta\ndata: {"type":"response.output_text.delta","delta":"ok"}\n\n'
            'event: response.completed\ndata: {"type":"response.completed","response":{"status":"completed",'
            '"usage":{"input_tokens":10,"output_tokens":5}}}\n\n'
        )
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    kimi_resp_client = AsyncLlmClient(
        LlmConfig(
            provider_id="Custom",
            provider_name="Relay",
            base_url="https://relay.example.com/v1",
            model="kimi-k3.1-pro",
            api_key="sk-test",
            check_balance=False,
            api_protocol="openai_responses",
        ),
        transport=httpx.MockTransport(resp_handler),
    )
    await kimi_resp_client.chat([{"role": "user", "content": "plan"}], task_label="video_concepts", temperature=0.9)
    assert "temperature" not in resp_seen[-1]
