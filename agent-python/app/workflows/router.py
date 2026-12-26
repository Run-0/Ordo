from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, AsyncIterator, Awaitable, Callable

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.llm.client import AsyncLlmClient, LlmConfig, WorkflowError
from app.rag.embeddings import EmbeddingError, EmbeddingProvider
from app.rag.router import EmbeddingConfigPayload, resolve_provider_from_payload
from app.workflows.diagnose_graph import run_diagnose_workflow, run_video_storyboard_workflow
from app.workflows.draft_graph import run_draft_workflow
from app.workflows.plan_graph import run_evaluate_idea_workflow, run_plan_workflow
from app.workflows.refine_graph import run_refine_workflow
from app.workflows.review_graph import run_review_verify_workflow

logger = logging.getLogger("ordo.workflows.router")
router = APIRouter(prefix="/internal/workflows", tags=["workflows"])


class LlmConfigPayload(BaseModel):
    providerId: str = Field(min_length=1)
    providerName: str = ""
    baseUrl: str = Field(min_length=1)
    model: str = Field(min_length=1)
    apiKey: str = ""
    allowLocalHttp: bool = False
    checkBalance: bool = True
    thinkingMode: str = "default"
    thinkingDialect: str = "none"
    apiProtocol: str = "openai_chat"


class PlanWorkflowRequest(BaseModel):
    userId: int | None = None
    syncDb: bool = True
    llmConfig: LlmConfigPayload
    embeddingConfig: EmbeddingConfigPayload | None = None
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
    embeddingConfig: EmbeddingConfigPayload | None = None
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


class DraftWorkflowRequest(BaseModel):
    userId: int | None = None
    syncDb: bool = True
    llmConfig: LlmConfigPayload
    embeddingConfig: EmbeddingConfigPayload | None = None
    state: dict[str, Any]
    item: dict[str, Any]
    allowWeakEvidence: bool = False


class RefineWorkflowRequest(BaseModel):
    userId: int | None = None
    llmConfig: LlmConfigPayload
    state: dict[str, Any]
    item: dict[str, Any]
    instruction: Any = ""
    selection: Any = None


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
            thinking_mode=(cfg.thinkingMode or "default").strip(),
            thinking_dialect=(cfg.thinkingDialect or "none").strip(),
            api_protocol=(cfg.apiProtocol or "openai_chat").strip(),
        ),
        trace_id=trace_id,
    )


def _resolve_embedding_safe(cfg: EmbeddingConfigPayload | None) -> EmbeddingProvider | None:
    if cfg is None:
        return None
    try:
        return resolve_provider_from_payload(cfg)
    except EmbeddingError as exc:
        logger.warning("Invalid dynamic embeddingConfig ignored (degrading to BM25/default): %s", exc)
        return None


@router.post("/plan")
async def post_plan_workflow(req: PlanWorkflowRequest, request: Request) -> dict[str, Any]:
    client = _make_client(req.llmConfig, request)
    emb_provider = _resolve_embedding_safe(req.embeddingConfig)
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
        embedding_provider=emb_provider,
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
    emb_provider = _resolve_embedding_safe(req.embeddingConfig)
    return await run_diagnose_workflow(
        client,
        req.state,
        question=req.question,
        trend_hint=req.trendHint,
        focus=req.focus,
        user_id=req.userId,
        sync_db=req.syncDb,
        embedding_provider=emb_provider,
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


def _format_sse(event_name: str, payload: dict[str, Any]) -> str:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event_name}\ndata: {data}\n\n"


def _create_sse_response(
    client: AsyncLlmClient,
    runner: Callable[[Callable[[str], Awaitable[None]], Callable[[dict[str, str]], Awaitable[None]]], Awaitable[dict[str, Any]]],
    fallback_error: str,
) -> StreamingResponse:
    async def event_stream() -> AsyncIterator[str]:
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

        async def on_status(message: str) -> None:
            await queue.put(("status", {"message": message}))

        async def on_stream(delta: dict[str, str]) -> None:
            await queue.put(("delta", delta))

        async def producer() -> None:
            try:
                result = await runner(on_status, on_stream)
                await queue.put(("result", result))
            except WorkflowError as exc:
                err_payload: dict[str, Any] = {
                    "error": exc.message,
                    "status": exc.status_code,
                    "usageRecords": exc.usage_records if exc.usage_records else list(client.usage_records),
                }
                if exc.code:
                    err_payload["code"] = exc.code
                if exc.gap is not None:
                    err_payload["gap"] = exc.gap
                if exc.details is not None:
                    err_payload["details"] = exc.details
                await queue.put(("error", err_payload))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("Unhandled streaming workflow error: %s", exc)
                await queue.put(
                    (
                        "error",
                        {
                            "error": fallback_error,
                            "status": 500,
                            "usageRecords": list(client.usage_records),
                        },
                    )
                )
            finally:
                await queue.put(None)

        task = asyncio.create_task(producer())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                event_name, payload = item
                yield _format_sse(event_name, payload)
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/draft-stream")
async def post_draft_stream_workflow(req: DraftWorkflowRequest, request: Request) -> StreamingResponse:
    client = _make_client(req.llmConfig, request)
    emb_provider = _resolve_embedding_safe(req.embeddingConfig)
    return _create_sse_response(
        client,
        lambda on_status, on_stream: run_draft_workflow(
            client,
            req.state,
            req.item,
            allow_weak_evidence=req.allowWeakEvidence,
            user_id=req.userId,
            sync_db=req.syncDb,
            embedding_provider=emb_provider,
            on_status=on_status,
            on_stream=on_stream,
        ),
        fallback_error="AI 起草没有完成，已保留原稿。",
    )


@router.post("/refine-stream")
async def post_refine_stream_workflow(req: RefineWorkflowRequest, request: Request) -> StreamingResponse:
    client = _make_client(req.llmConfig, request)
    return _create_sse_response(
        client,
        lambda on_status, on_stream: run_refine_workflow(
            client,
            req.state,
            req.item,
            instruction=req.instruction,
            selection=req.selection,
            on_status=on_status,
            on_stream=on_stream,
        ),
        fallback_error="AI 微调没有完成，已保留原稿。",
    )
