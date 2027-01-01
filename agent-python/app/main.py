from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hmac
import logging
import time
import uuid

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from app.config import settings
from app.db import close_db_pool
from app.llm.client import WorkflowError
from app.rag.router import router as rag_router
from app.tts.router import router as tts_router
from app.video.audio.preview_router import router as video_audio_preview_router
from app.video.router import router as video_router
from app.workflows.router import router as workflows_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("ordo.agent")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    close_db_pool()


app = FastAPI(
    title="Ordo v2 Agent Service",
    version="0.1.0",
    docs_url="/docs" if settings.app_env == "dev" else None,
    redoc_url=None,
    lifespan=lifespan,
)


@app.middleware("http")
async def trace_id_middleware(request: Request, call_next):
    trace_id = (request.headers.get("X-Trace-Id") or "").strip() or uuid.uuid4().hex
    request.state.trace_id = trace_id
    started = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    response.headers["X-Trace-Id"] = trace_id
    logger.info(
        "trace_id=%s method=%s path=%s status=%s elapsed_ms=%s",
        trace_id,
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
    )
    return response


@app.exception_handler(WorkflowError)
async def workflow_error_handler(request: Request, exc: WorkflowError):
    trace_id = getattr(request.state, "trace_id", "")
    body: dict[str, object] = {
        "ok": False,
        "error": exc.message,
        "traceId": trace_id,
        "usageRecords": exc.usage_records,
    }
    if exc.code:
        body["code"] = exc.code
    if exc.gap is not None:
        body["gap"] = exc.gap
    if exc.details is not None:
        body["details"] = exc.details
    return JSONResponse(
        status_code=exc.status_code,
        content=body,
        headers={"X-Trace-Id": trace_id} if trace_id else None,
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    trace_id = getattr(request.state, "trace_id", "")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "ok": False,
            "error": exc.detail,
            "traceId": trace_id,
        },
        headers={"X-Trace-Id": trace_id} if trace_id else None,
    )


def verify_internal_token(
    x_internal_token: str | None = Header(default=None, alias="X-Internal-Token"),
) -> None:
    expected = settings.internal_token
    if not x_internal_token or not hmac.compare_digest(x_internal_token, expected):
        raise HTTPException(status_code=401, detail="Unauthorized internal request")


@app.get("/internal/health", dependencies=[Depends(verify_internal_token)])
async def internal_health(request: Request):
    return {
        "ok": True,
        "service": "ordo-agent-python",
        "status": "up",
        "traceId": request.state.trace_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


app.include_router(rag_router, dependencies=[Depends(verify_internal_token)])
app.include_router(tts_router, dependencies=[Depends(verify_internal_token)])
app.include_router(video_audio_preview_router, dependencies=[Depends(verify_internal_token)])
app.include_router(video_router, dependencies=[Depends(verify_internal_token)])
app.include_router(workflows_router, dependencies=[Depends(verify_internal_token)])
