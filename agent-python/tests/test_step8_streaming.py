from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient
import httpx
import pytest

from app.config import settings
from app.llm.client import AsyncLlmClient, LlmConfig, LlmError, WorkflowError
from app.main import app
from app.workflows.draft_graph import run_draft_workflow
from app.workflows.partial_json import extract_partial_json_string_fields
from app.workflows.refine_graph import (
    resolve_selection_span,
    run_refine_workflow,
    splice_selection_body,
)


def _mock_sse_bytes(chunks: list[str], usage: dict[str, int] | None = None, finish_reason: str = "stop") -> bytes:
    lines: list[str] = []
    for piece in chunks:
        payload = {"choices": [{"delta": {"content": piece}, "finish_reason": None}]}
        lines.append(f"data: {json.dumps(payload, ensure_ascii=False)}\n\n")
    end_payload: dict[str, Any] = {"choices": [{"delta": {}, "finish_reason": finish_reason}]}
    if usage is not None:
        end_payload["usage"] = usage
    lines.append(f"data: {json.dumps(end_payload, ensure_ascii=False)}\n\n")
    lines.append("data: [DONE]\n\n")
    return "".join(lines).encode("utf-8")


def _sample_state() -> dict[str, Any]:
    return {
        "profile": {
            "platform": "小红书",
            "audience": "考研数学二备考同学",
            "positioning": "每日一题，讲透高数不定积分核心换元法",
            "tone": "直接、清晰、少废话",
            "writingRules": "先给题干，再分步骤讲解，最后提醒易错点。",
        },
        "sources": [
            {
                "id": "src-integral",
                "kind": "user",
                "title": "不定积分第二类换元法例题：sqrt(1-x^2)",
                "content": (
                    "【原题】求不定积分 ∫ sqrt(1 - x^2) dx。\n"
                    "【核心方法】令 x = sin t，t ∈ (-π/2, π/2)，则 dx = cos t dt，sqrt(1 - x^2) = cos t。\n"
                    "【化简】原式 = ∫ cos^2 t dt = 1/2 ∫ (1 + cos 2t) dt = t/2 + (sin 2t)/4 + C。\n"
                    "【回代答案】= (1/2) arcsin x + (1/2) x sqrt(1 - x^2) + C。\n"
                    "【易错提醒】注意限定 t 的范围使 cos t >= 0，回代时 sin 2t = 2 sin t cos t = 2x sqrt(1-x^2)。"
                ),
            },
            {
                "id": "src-tomato",
                "kind": "user",
                "title": "番茄工作法时间管理笔记",
                "content": "每25分钟专注工作后休息5分钟，每四个番茄钟长休息20分钟。",
            },
        ],
        "items": [],
        "playbook": [
            {"id": "pb1", "enabled": True, "scope": ["draft"], "rule": "开头先点出常见卡壳点，再给步骤"}
        ],
    }


def test_partial_json_extractor_streaming_and_escapes():
    full = '{"status":"draft","title":"不定积分\\u6362元","body":"第一行\\n第二行[1]带\\"引号\\"[2]","nested":{"body":"ignore"}}'
    seen_titles: list[str] = []
    seen_bodies: list[str] = []
    for cut in range(1, len(full) + 1):
        partial = extract_partial_json_string_fields(full[:cut], ("title", "body"))
        if "title" in partial:
            seen_titles.append(partial["title"])
        if "body" in partial:
            seen_bodies.append(partial["body"])

    assert seen_titles[-1] == "不定积分换元"
    assert seen_bodies[-1] == '第一行\n第二行带"引号"'
    assert any(b.startswith("第一行") and len(b) < len(seen_bodies[-1]) for b in seen_bodies)


@pytest.mark.asyncio
async def test_chat_stream_tracks_ttft_usage_and_zero_retry():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(request.content.decode("utf-8"))
        assert body["stream"] is True
        assert body["max_tokens"] == 1600
        assert body["stream_options"] == {"include_usage": True}
        sse_bytes = _mock_sse_bytes(
            ['{"title":"测试', '标题","body":"测试正文内容"}'],
            usage={"prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165},
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse_bytes)

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="CustomOpenAI",
            provider_name="Mock",
            base_url="http://127.0.0.1:18099/v1",
            model="gpt-4o-mini",
            api_key="test-key",
            allow_local_http=True,
            check_balance=False,
        ),
        transport=httpx.MockTransport(handler),
    )

    deltas: list[str] = []
    res = await client.chat_stream(
        [{"role": "user", "content": "hi"}],
        response_format={"type": "json_object"},
        task_label="流式单测",
        on_delta=lambda piece, _full: deltas.append(piece),
    )
    assert calls == 1
    assert len(deltas) == 2
    assert res.content == '{"title":"测试标题","body":"测试正文内容"}'
    assert res.ttft_ms is not None and res.ttft_ms >= 1
    assert res.usage["total_tokens"] == 165
    assert len(client.usage_records) == 1
    assert client.usage_records[0]["ttftMs"] == res.ttft_ms

    # Verify zero automatic retry on HTTP 500
    fail_calls = 0

    def fail_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal fail_calls
        fail_calls += 1
        return httpx.Response(500, json={"error": {"message": "upstream boom"}})

    fail_client = AsyncLlmClient(
        LlmConfig(
            provider_id="CustomOpenAI",
            provider_name="Mock",
            base_url="http://127.0.0.1:18099/v1",
            model="gpt-4o-mini",
            api_key="test-key",
            allow_local_http=True,
            check_balance=False,
        ),
        transport=httpx.MockTransport(fail_handler),
    )
    with pytest.raises(LlmError) as exc_info:
        await fail_client.chat_stream([{"role": "user", "content": "hi"}])
    assert fail_calls == 1
    assert exc_info.value.status_code == 502
    assert len(exc_info.value.usage_records) == 1
    assert exc_info.value.usage_records[0]["status"] == "failed"


@pytest.mark.asyncio
async def test_chat_stream_enforces_12kb_cap():
    calls = 0

    def handler(_req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={})

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="CustomOpenAI",
            provider_name="Mock",
            base_url="http://127.0.0.1:18099/v1",
            model="gpt-4o-mini",
            allow_local_http=True,
            check_balance=False,
        ),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LlmError) as exc_info:
        await client.chat_stream([{"role": "user", "content": "x" * 13000}])
    assert calls == 0
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_draft_graph_bound_sources_streams_deltas():
    calls = 0
    draft_json = json.dumps(
        {
            "status": "draft",
            "reason": "",
            "missing": [],
            "title": "不定积分 sqrt(1-x^2) 三角换元三步搞定",
            "body": (
                "很多同学一看到根号下 1 减 x 平方的不定积分就发怵，其实抓住第二类换元法三步就能稳稳解出。"
                "第一步，设 x = sin t 且限定 t 在开区间 (-π/2, π/2)，这样 cos t 恒非负，dx = cos t dt，根号直接消成 cos t。"
                "第二步，利用倍角公式把 cos^2 t 降次为 (1 + cos 2t)/2，逐项积分得到 t/2 + (sin 2t)/4 + C。"
                "第三步，回代 x = sin t，利用 sin 2t = 2x sqrt(1-x^2)，最终答案是 (1/2)arcsin x + (1/2)x sqrt(1-x^2) + C。"
                "注意回代时别漏掉区间限定条件，发布前请再核对一遍推导符号。"
            ),
            "usedSourceIds": ["src-integral"],
            "citations": [
                {
                    "ref": 1,
                    "chunkId": "src-integral#p0",
                    "sourceTitle": "不定积分第二类换元法例题：sqrt(1-x^2)",
                    "quote": "令 x = sin t，t ∈ (-π/2, π/2)",
                }
            ],
            "cautions": ["推演过渡句请人工复核"],
        },
        ensure_ascii=False,
    )
    # Split into 25-char chunks to simulate streaming tokens
    pieces = [draft_json[i : i + 25] for i in range(0, len(draft_json), 25)]

    def handler(_req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_mock_sse_bytes(pieces, usage={"prompt_tokens": 300, "completion_tokens": 220, "total_tokens": 520}),
        )

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="CustomOpenAI",
            provider_name="Mock",
            base_url="http://127.0.0.1:18099/v1",
            model="gpt-4o-mini",
            allow_local_http=True,
            check_balance=False,
        ),
        transport=httpx.MockTransport(handler),
    )

    statuses: list[str] = []
    deltas: list[dict[str, str]] = []
    item = {
        "id": "item-1",
        "title": "不定积分 sqrt(1-x^2) 三角换元解法",
        "angle": "讲清为什么令 x = sin t 以及回代易错点",
        "status": "idea",
        "sourceIds": ["src-integral"],
    }

    result = await run_draft_workflow(
        client,
        _sample_state(),
        item,
        allow_weak_evidence=False,
        sync_db=False,
        on_status=lambda m: statuses.append(m),
        on_stream=lambda d: deltas.append(d),
    )

    # Bound sources skip query expansion -> strictly 1 LLM call
    assert calls == 1
    assert len(statuses) >= 2
    assert len(deltas) >= 3
    assert deltas[-1]["title"] == result["title"]
    assert result["sourceIds"] == ["src-integral"]
    assert result["ai"]["groundedness"] == "grounded"
    assert result["ai"]["querySource"] == "bound:direct"
    assert len(result["usageRecords"]) == 1
    assert result["usageRecords"][0]["totalTokens"] == 520


@pytest.mark.asyncio
async def test_draft_graph_pre422_query_expansion_usage_is_billed():
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        body = json.loads(req.content.decode("utf-8"))
        # First call is query expansion (non-streaming)
        assert body["stream"] is False
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": '{"query":"量子力学薛定谔方程","queries":["量子力学","薛定谔方程"]}'},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 90, "completion_tokens": 25, "total_tokens": 115},
            },
        )

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="CustomOpenAI",
            provider_name="Mock",
            base_url="http://127.0.0.1:18099/v1",
            model="gpt-4o-mini",
            allow_local_http=True,
            check_balance=False,
        ),
        transport=httpx.MockTransport(handler),
    )

    item = {
        "id": "item-unmatched",
        "title": "量子力学薛定谔方程波函数归一化推导",
        "angle": "讲清波函数概率解释",
        "status": "idea",
        "sourceIds": [],
    }
    with pytest.raises(WorkflowError) as exc_info:
        await run_draft_workflow(
            client,
            _sample_state(),
            item,
            allow_weak_evidence=False,
            sync_db=False,
        )

    assert calls == 1
    assert exc_info.value.status_code == 422
    assert len(exc_info.value.usage_records) == 1
    assert exc_info.value.usage_records[0]["totalTokens"] == 115
    assert exc_info.value.usage_records[0]["taskLabel"] == "资料检索词"


@pytest.mark.asyncio
async def test_refine_graph_selection_and_full_modes():
    original_body = (
        "第一段保留不变：很多同学做不定积分总卡在第一步。\n\n"
        "第二段待改写：我们可以用换元法来做这道题。\n\n"
        "第三段保留不变：回代时一定注意区间范围，避免符号出错。"
    )
    selected_text = "第二段待改写：我们可以用换元法来做这道题。"
    start_idx = original_body.index(selected_text)
    end_idx = start_idx + len(selected_text)

    # Verify auto-alignment when start offset shifted slightly by trim
    span = resolve_selection_span(original_body, {"start": start_idx + 2, "end": end_idx + 2, "text": selected_text})
    assert span == {"start": start_idx, "end": end_idx, "text": selected_text}
    assert "第一段保留不变" in splice_selection_body("第一段保留不变\n\n", "", "\n\n第三段保留不变")

    sel_reply = json.dumps(
        {
            "status": "refined",
            "replacement": "第二段已改写：盯住根号里的 1-x^2，直接令 x=sin t 就能把根号一次性化掉。",
            "changeSummary": "把第二段泛泛描述改成直白可执行的换元动作",
        },
        ensure_ascii=False,
    )
    pieces = [sel_reply[i : i + 18] for i in range(0, len(sel_reply), 18)]

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_mock_sse_bytes(pieces, usage={"prompt_tokens": 200, "completion_tokens": 80, "total_tokens": 280}),
        )

    client = AsyncLlmClient(
        LlmConfig(
            provider_id="CustomOpenAI",
            provider_name="Mock",
            base_url="http://127.0.0.1:18099/v1",
            model="gpt-4o-mini",
            allow_local_http=True,
            check_balance=False,
        ),
        transport=httpx.MockTransport(handler),
    )

    deltas: list[dict[str, str]] = []
    item = {
        "id": "item-1",
        "title": "不定积分换元法",
        "body": original_body,
        "status": "draft",
        "sourceIds": ["src-integral"],
    }
    res = await run_refine_workflow(
        client,
        _sample_state(),
        item,
        instruction="把选中段落改得更直白更有动作感",
        selection={"start": start_idx, "end": end_idx, "text": selected_text},
        on_stream=lambda d: deltas.append(d),
    )
    assert res["mode"] == "selection"
    assert res["title"] == "不定积分换元法"
    assert res["body"].startswith("第一段保留不变：")
    assert "直接令 x=sin t" in res["body"]
    assert res["body"].endswith("避免符号出错。")
    assert len(deltas) >= 2
    assert all(d["body"].startswith("第一段保留不变：") and d["body"].endswith("避免符号出错。") for d in deltas)


def test_internal_sse_router_error_framing():
    client = TestClient(app)
    resp = client.post(
        "/internal/workflows/refine-stream",
        headers={"X-Internal-Token": settings.internal_token},
        json={
            "userId": 1,
            "llmConfig": {
                "providerId": "CustomOpenAI",
                "providerName": "Mock",
                "baseUrl": "http://127.0.0.1:18099/v1",
                "model": "gpt-4o-mini",
                "allowLocalHttp": True,
                "checkBalance": False,
            },
            "state": _sample_state(),
            "item": {"id": "i1", "title": "t", "body": "", "status": "idea"},
            "instruction": "把开头改得更吸引人",
        },
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]
    assert "event: error" in resp.text
    assert "当前正文为空" in resp.text
