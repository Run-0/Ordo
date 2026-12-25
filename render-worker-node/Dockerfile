FROM node:22-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    chromium \
    tini \
    fonts-noto-cjk \
    fonts-jetbrains-mono \
    ca-certificates \
    curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY package.json ./
COPY core ./core
COPY server.mjs ./

RUN mkdir -p /data/video_tmp /data/video_tmp/browser_tmp \
 && chown -R node:node /app /data/video_tmp
USER node

ENV NODE_ENV=production \
    RENDER_WORKER_PORT=8002 \
    FFMPEG_BIN=/usr/bin/ffmpeg \
    RENDER_BROWSER_BIN=/usr/bin/chromium \
    VIDEO_TMP_DIR=/data/video_tmp

EXPOSE 8002

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=6 \
  CMD curl -fsS -H "X-Internal-Token: ${INTERNAL_TOKEN:-ordo-dev-internal-token-change-me}" http://127.0.0.1:8002/internal/health || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["node", "server.mjs"]
