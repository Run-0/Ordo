# Ordo v2 Architecture Overview

Ordo v2 is a 4-stack multi-tenant AI content operations workbench:

1. **`backend-java/`** (Spring Boot 3.4.3 / JDK 17 / MyBatis-Plus + JdbcTemplate / Flyway / Redisson): Core business domain, authentication, multi-tenant isolation, Redisson concurrency locks, Redis Lua daily budget, BYOK AES-256-GCM encryption, and internal AI gateway.
2. **`agent-python/`** (Python 3.12 / FastAPI / LangGraph / psycopg / fastembed): Hybrid RAG retrieval + evidence gate, OpenAI-compatible LLM protocol adapters (`app/llm/adapters/`), and workflow/video orchestration (`app/workflows/`, `app/video/`).
3. **`frontend/`** (Vue 3 / Vite / Naive UI): Pure-local SPA calling relative `/api/*` via the Java gateway only (zero external CDN, zero `v-html`/`innerHTML`).
4. **`render-worker-node/`** (Node 22, zero production dependencies): Headless CDP browser + FFmpeg video rendering worker (`server.mjs` + `core/`).

Guardrail authority: `.veriloop/arch/architecture.yaml`, `.veriloop/rules/patterns.yaml`, `.veriloop/patterns/{frontend,java,python,node}.yaml`, and `docs/change-guardrails.md`.
