from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.llm.client import AsyncLlmClient, LlmConfig
from app.workflows.diagnose_graph import run_diagnose_workflow, run_video_storyboard_workflow
from app.workflows.plan_graph import run_evaluate_idea_workflow, run_plan_workflow
from app.workflows.review_graph import run_review_verify_workflow

router = APIRouter(prefix="/internal/workflows", tags=["workflows"])


class LlmConfigPayload(BaseModel):
    providerId: str = Field(min_length=1)
    providerName: str = ""
    baseUrl: str = Field(min_length=1)
    model: str = Field(min_length=1)
    apiKey: str = ""
    allowLocalHttp: bool = False
    checkBalance: bool = True


class PlanWorkflowRequest(BaseModel):
    userId: int | None = None
    syncDb: bool = True
    llmConfig: LlmConfigPayload
    state: dict[str, Any]
    remainingMinutes: int = 120
    count: int = 3
    focus: str = ""
    allowWeakEvidence: bool = False
    unusedOnly: bool = False


class EvaluateIdeaWorkflowRequest(BaseModel):
    userId: int | None = None
    llmConfig: LlmConfigPayload
    state: dict[str, Any]
    idea: Any = ""


class ReviewVerifyWorkflowRequest(BaseModel):
    userId: int | None = None
    llmConfig: LlmConfigPayload
    state: dict[str, Any]
    item: dict[str, Any]


class DiagnoseWorkflowRequest(BaseModel):
    userId: int | None = None
    syncDb: bool = True
    llmConfig: LlmConfigPayload
    state: dict[str, Any]
    question: Any = ""
    trendHint: Any = ""
    focus: Any = ""


class VideoStoryboardWorkflowRequest(BaseModel):
    userId: int | None = None
    llmConfig: LlmConfigPayload
    state: dict[str, Any]
    item: dict[str, Any]
    aspectRatio: str = "9:16"


def _make_client(cfg: LlmConfigPayload, request: Request) -> AsyncLlmClient:
    trace_id = getattr(request.state, "trace_id", "")
    return AsyncLlmClient(
        LlmConfig(
            provider_id=cfg.providerId,
            provider_name=cfg.providerName or cfg.providerId,
            base_url=cfg.baseUrl,
            model=cfg.model,
            api_key=cfg.apiKey,
            allow_local_http=cfg.allowLocalHttp,
            check_balance=cfg.checkBalance,
        ),
        trace_id=trace_id,
    )


@router.post("/plan")
async def post_plan_workflow(req: PlanWorkflowRequest, request: Request) -> dict[str, Any]:
    client = _make_client(req.llmConfig, request)
    return await run_plan_workflow(
        client,
        req.state,
        remaining_minutes=req.remainingMinutes,
        count=req.count,
        focus=req.focus,
        allow_weak_evidence=req.allowWeakEvidence,
        unused_only=req.unusedOnly,
        user_id=req.userId,
        sync_db=req.syncDb,
    )


@router.post("/evaluate-idea")
async def post_evaluate_idea_workflow(req: EvaluateIdeaWorkflowRequest, request: Request) -> dict[str, Any]:
    client = _make_client(req.llmConfig, request)
    return await run_evaluate_idea_workflow(
        client,
        req.state,
        idea=req.idea,
    )


@router.post("/review-verify")
async def post_review_verify_workflow(req: ReviewVerifyWorkflowRequest, request: Request) -> dict[str, Any]:
    client = _make_client(req.llmConfig, request)
    return await run_review_verify_workflow(
        client,
        req.state,
        req.item,
    )


@router.post("/diagnose")
async def post_diagnose_workflow(req: DiagnoseWorkflowRequest, request: Request) -> dict[str, Any]:
    client = _make_client(req.llmConfig, request)
    return await run_diagnose_workflow(
        client,
        req.state,
        question=req.question,
        trend_hint=req.trendHint,
        focus=req.focus,
        user_id=req.userId,
        sync_db=req.syncDb,
    )


@router.post("/video-storyboard")
async def post_video_storyboard_workflow(req: VideoStoryboardWorkflowRequest, request: Request) -> dict[str, Any]:
    client = _make_client(req.llmConfig, request)
    return await run_video_storyboard_workflow(
        client,
        req.state,
        req.item,
        aspect_ratio=req.aspectRatio,
    )
