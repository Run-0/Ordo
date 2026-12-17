# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    TZ=Asia/Shanghai \
    AGENT_PORT=8001 \
    UVICORN_WORKERS=1 \
    EMBEDDING_CACHE_DIR=/data/fastembed_cache \
    HF_ENDPOINT=https://hf-mirror.com

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv \
    && groupadd --system ordo \
    && useradd --system --gid ordo --home /app ordo \
    && mkdir -p /data/fastembed_cache \
    && chown -R ordo:ordo /app /data/fastembed_cache

COPY pyproject.toml uv.lock ./
ARG UV_INDEX_URL=https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple
RUN uv sync --frozen --no-dev --default-index "${UV_INDEX_URL}"

COPY --chown=ordo:ordo app ./app

USER ordo
EXPOSE 8001
HEALTHCHECK --interval=15s --timeout=5s --start-period=25s --retries=5 \
  CMD curl -fsS -H "X-Internal-Token: ${INTERNAL_TOKEN:-ordo-dev-internal-token-change-me}" http://127.0.0.1:8001/internal/health || exit 1
CMD ["sh", "-c", "exec uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port ${AGENT_PORT:-8001} --workers ${UVICORN_WORKERS:-1}"]
