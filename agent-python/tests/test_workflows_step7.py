from __future__ import annotations

import json
import httpx
import pytest

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.workflows.diagnose_graph import run_diagnose_workflow, run_video_storyboard_workflow
from app.workflows.plan_graph import run_evaluate_idea_workflow, run_plan_workflow
from app.workflows.review_graph import run_review_verify_workflow


def _make_mock_client(response_payload: dict, *, calls_counter: list[int] | None = None) -> AsyncLlmClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls_counter is not None:
            calls_counter.append(1)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(response_payload, ensure_ascii=False),
                        },
                    }
                ],
                "usage": {"prompt_tokens": 500, "completion_tokens": 250, "total_tokens": 750},
            },
        )

    return AsyncLlmClient(
        LlmConfig(
            provider_id="OpenAI",
            provider_name="OpenAI",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            api_key="sk-mock",
            check_balance=False,
        ),
        trace_id="test-trace",
        transport=httpx.MockTransport(handler),
    )


def _sample_state() -> dict:
    return {
        "profile": {
            "platform": "小红书",
            "audience": "考研高数零基础学生",
            "positioning": "每天一道高数经典母题拆解",
            "tone": "真诚清晰、通俗易懂",
            "writingRules": "开头直接抛题，不写废话",
        },
        "sources": [
            {
                "id": "src-1",
                "kind": "user",
                "title": "定积分区间再现经典母题",
                "content": "【原题】求 ∫_0^π x·sinx / (1+cos²x) dx。【思路】令 t = π - x，利用区间再现性质相加得 2I = π ∫_0^π sinx/(1+cos²x) dx。【答案】π²/4。",
            },
            {
                "id": "src-2",
                "kind": "user",
                "title": "分部积分表格法速算",
                "content": "【原题】求 ∫ x²·e^x dx。【思路】列表法左导右积，符号正负交替，一步写出结果 (x²-2x+2)e^x + C。",
            },
        ],
        "items": [
            {
                "id": "item-pub-1",
                "title": "定积分区间再现经典母题拆解",
                "publishedTitle": "考研高数区间再现秒杀法",
                "angle": "讲透令 t = π - x 区间再现",
                "body": "先看原题：求 ∫_0^π x·sinx / (1+cos²x) dx。令 t = π - x，最终答案 π²/4。",
                "status": "published",
                "archived": False,
                "sourceIds": ["src-1"],
                "publishedAt": "2026-12-10T08:00:00Z",
                "metrics": {
                    "impressions": 5000,
                    "views": 650,
                    "likes": 80,
                    "comments": 12,
                    "saves": 95,
                    "shares": 10,
                    "newFollowers": 15,
                    "avgWatchSeconds": 38.5,
                },
            }
        ],
        "playbook": [
            {
                "id": "pb-1",
                "enabled": True,
                "scope": ["planning", "idea", "drafting"],
                "rule": "标题包含具体考法关键词，提升收藏率",
                "evidence": "区间再现篇收藏 95 次",
            }
        ],
    }


@pytest.mark.asyncio
async def test_plan_graph_focus_gate_blocks_missing_material_at_zero_cost():
    calls: list[int] = []
    client = _make_mock_client({"status": "plan", "candidates": []}, calls_counter=calls)
    with pytest.raises(WorkflowError) as exc:
        await run_plan_workflow(
            client,
            _sample_state(),
            count=2,
            focus="线性代数特征值正交对角化",
            sync_db=False,
        )
    assert exc.value.status_code == 422
    assert exc.value.code == "needs_materials"
    assert exc.value.gap["gapType"] == "no_local_match"
    assert len(calls) == 0  # zero LLM calls!
    assert exc.value.usage_records == []


@pytest.mark.asyncio
async def test_plan_graph_success_and_overlap_detection():
    mock_out = {
        "status": "plan",
        "reason": "优先推荐未写过的分部积分表格法",
        "candidates": [
            {
                "title": "分部积分表格法一步速算 x²e^x",
                "angle": "基于分部积分表格法速算资料，对比传统分部与左导右积表格法",
                "reason": "该资料尚未使用且非常适合高数基础提速",
                "estimatedMinutes": 35,
                "sourceIds": ["src-2"],
            }
        ],
    }
    client = _make_mock_client(mock_out)
    res = await run_plan_workflow(
        client,
        _sample_state(),
        count=1,
        focus="分部积分表格法",
        unused_only=True,
        sync_db=False,
    )
    assert len(res["candidates"]) == 1
    assert res["candidates"][0]["sourceIds"] == ["src-2"]
    assert res["candidates"][0]["evidenceGrade"] == "strong"
    assert res["candidates"][0]["overlapInfo"]["duplicateRisk"] is False
    assert len(res["usageRecords"]) == 1
    assert res["usageRecords"][0]["status"] == "success"


@pytest.mark.asyncio
async def test_evaluate_idea_graph():
    mock_out = {
        "status": "evaluated",
        "fit": "recommended",
        "fitReason": "贴合考研高数提速痛点",
        "evidenceEvaluation": "知识库已有分部积分表格法资料支撑",
        "recommendedTitle": "分部积分老算错符号？表格法 30 秒搞定",
        "recommendedAngle": "用 ∫ x²e^x dx 演示左导右积",
        "estimatedMinutes": 30,
        "matchedSourceIds": ["src-2", "non-existent-id"],
    }
    client = _make_mock_client(mock_out)
    res = await run_evaluate_idea_workflow(client, _sample_state(), idea="讲一下分部积分表格法怎么避免正负号算错")
    assert res["fit"] == "recommended"
    assert res["matchedSourceIds"] == ["src-2"]
    assert len(res["usageRecords"]) == 1


@pytest.mark.asyncio
async def test_review_graph_verify_and_zero_cost_skip():
    # 1. Zero-cost skip when no sources exist
    calls: list[int] = []
    empty_state = {**_sample_state(), "sources": []}
    client_skip = _make_mock_client({}, calls_counter=calls)
    draft_item = {
        "id": "draft-1",
        "title": "分部积分表格法",
        "body": "求 ∫ x²e^x dx，结果是 (x²-2x+2)e^x + C。",
        "status": "draft",
        "sourceIds": [],
    }
    res_skip = await run_review_verify_workflow(client_skip, empty_state, draft_item)
    assert res_skip["skipped"] is True
    assert len(calls) == 0
    assert res_skip["usageRecords"] == []

    # 2. Normal verification with linked source
    client_ok = _make_mock_client(
        {
            "verdict": "pass",
            "summary": "正文原题与最终答案与知识库完全一致。",
            "findings": [{"level": "pass", "message": "最终结果 (x²-2x+2)e^x + C 与资料完全一致。"}],
        }
    )
    res_ok = await run_review_verify_workflow(
        client_ok,
        _sample_state(),
        {**draft_item, "sourceIds": ["src-2"]},
    )
    assert res_ok["skipped"] is False
    assert res_ok["verdict"] == "pass"
    assert len(res_ok["findings"]) == 1
    assert len(res_ok["usageRecords"]) == 1


@pytest.mark.asyncio
async def test_diagnose_graph_strict_isolation_and_auto_bind_knowledge():
    mock_diag = {
        "status": "diagnosed",
        "directAnswer": "这篇区间再现的收藏很高，说明高数母题拆解很受欢迎。",
        "coreConclusion": "收藏率亮眼，下一步可测试分部积分表格法母题。",
        "comparisons": [
            {"label": "收藏表现", "detail": "区间再现篇 650 阅读换来 95 收藏，干货感强。"},
            {"label": "题型延展", "detail": "目前只发了一篇，建议扩展到分部积分。"},
        ],
        "concreteFixes": [
            {"area": "标题改写", "beforeOrIssue": "标题略偏学术", "suggestion": "加入耗时收益词，例如「30秒搞定」"},
            {"area": "结尾互动", "beforeOrIssue": "缺少练手题", "suggestion": "结尾留一道同类变形题引导评论"},
        ],
        "nextTopics": [
            {
                "title": "分部积分表格法速算 x²e^x",
                "angle": "演示左导右积、正负交替",
                "reason": "使用全新未写过的知识库资料",
                "estimatedMinutes": 35,
                "sourceIds": [],  # test auto-match against unused knowledge source src-2!
            }
        ],
        "suggestedRules": [
            {"rule": "结尾留一道同类型小练习提升评论率", "evidence": "高收藏低评论", "reason": "促进互动"}
        ],
        "staleRuleHints": [
            {"ruleId": "pb-1", "ruleText": "旧", "advice": "继续保留并补充场景词"},
            {"ruleId": "invalid-id", "ruleText": "无效", "advice": "应被过滤"},
        ],
    }
    client = _make_mock_client(mock_diag)
    res = await run_diagnose_workflow(client, _sample_state(), question="为什么收藏高但评论少？", sync_db=False)
    assert res["status"] == "diagnosed"
    assert res["measuredCount"] == 1
    assert res["sourceIsolation"]["performanceSourceType"] == "published"
    assert res["sourceIsolation"]["knowledgeSourceType"] == "knowledge"
    assert res["sourceIsolation"]["unusedKnowledgeCount"] == 1
    # Auto-matched unused knowledge source src-2!
    assert res["nextTopics"][0]["sourceIds"] == ["src-2"]
    assert res["nextTopics"][0]["autoMatchedSources"] is True
    assert res["nextTopics"][0]["evidenceSourceType"] == "knowledge"
    assert res["nextTopics"][0]["duplicateRisk"] is False
    # Stale rule invalid-id filtered out
    assert len(res["staleRuleHints"]) == 1
    assert res["staleRuleHints"][0]["ruleId"] == "pb-1"
    assert len(res["usageRecords"]) == 1


@pytest.mark.asyncio
async def test_video_storyboard_graph_normalizes_motion():
    mock_sb = {
        "status": "storyboard",
        "scenes": [
            {
                "badge": "开场",
                "visualText": "分部积分总算错负号？",
                "narration": "做分部积分老是算错正负号，今天教你三十秒表格法。",
                "motion": {"type": "highlight", "text": "30秒表格法搞定分部积分", "keyword": "表格法"},
            },
            {
                "badge": "步骤",
                "visualText": "左导右积三步走",
                "narration": "第一步左边一直求导到零，第二步右边一直积分，第三步正负交替相乘。",
                "motion": {"type": "steps", "items": ["左边求导到0", "右边连续积分", "正负交替相乘"]},
            },
        ],
    }
    client = _make_mock_client(mock_sb)
    res = await run_video_storyboard_workflow(
        client,
        _sample_state(),
        {"id": "draft-1", "title": "分部积分表格法", "body": "求 ∫ x²e^x dx，左导右积正负交替，一步写出结果。"},
        aspect_ratio="9:16",
    )
    assert len(res["scenes"]) == 2
    assert res["scenes"][0]["motion"]["type"] == "highlight"
    assert res["scenes"][1]["motion"]["type"] == "steps"
    assert len(res["usageRecords"]) == 1
