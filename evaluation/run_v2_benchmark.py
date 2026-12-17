"""Ordo v2 Reproducible Engineering Benchmark Suite (¥0 LLM cost via local mock OpenAI).

Measures and verifies:
  1. Same-User Redisson Concurrency Lock (12 parallel AI requests -> exact 1x200 + 11x409 fast-fail)
  2. Multi-User Concurrent Isolation & Atomic Redis Lua Daily Budget (6 users x burst -> 0 over-deduct, PG == Redis)
  3. PG 16 Chinese Hybrid Retrieval Latency (GIN BM25 + pgvector HNSW 512d + RRF over 30 docs / 50 queries -> P50/P95/P99)
  4. Java SSE Gateway Proxy TTFT Overhead (Direct Python SSE vs Java WebClient+SseEmitter proxy -> median ms delta)
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import time
from typing import Any

import httpx

JAVA_BASE = os.environ.get("TARGET_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
PYTHON_BASE = os.environ.get("PYTHON_AGENT_URL", "http://127.0.0.1:8001").rstrip("/")
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "ordo-dev-internal-token-change-me")
MOCK_LLM_URL = os.environ.get("MOCK_LLM_BASE_URL", "http://127.0.0.1:18080").rstrip("/")
RUN_TAG = os.environ.get("BENCH_RUN_ID", str(int(time.time())))


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * p
    lo = int(idx)
    hi = min(lo + 1, len(ordered) - 1)
    frac = idx - lo
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * frac, 2)


async def register_and_configure_user(
    client: httpx.AsyncClient,
    email: str,
    password: str = "BenchPass2026!",
    daily_limit_cny: float = 5.0,
) -> dict[str, Any]:
    # 1. Captcha
    cap = (await client.get(f"{JAVA_BASE}/api/auth/captcha")).json()
    cid = cap["challengeId"]
    dev_cap = (await client.get(f"{JAVA_BASE}/api/auth/dev-captcha", params={"id": cid})).json()
    target_x = dev_cap["targetX"]
    trail = [[round(target_x * i / 8, 1), 1 if i % 2 == 0 else -1, i * 28] for i in range(9)]
    verify = (
        await client.post(
            f"{JAVA_BASE}/api/auth/captcha/verify",
            json={"challengeId": cid, "offsetX": target_x, "durationMs": 260, "trail": trail},
        )
    ).json()
    captcha_token = verify["captchaToken"]

    # 2. Send OTP & peek dev-inbox
    r_send = await client.post(
        f"{JAVA_BASE}/api/auth/send-code",
        json={"email": email, "purpose": "register", "captchaToken": captcha_token},
    )
    if r_send.status_code != 200:
        raise RuntimeError(f"send-code failed for {email}: {r_send.status_code} {r_send.text}")
    inbox = (await client.get(f"{JAVA_BASE}/api/auth/dev-inbox", params={"email": email})).json()
    code = inbox["messages"][0]["code"]

    # 3. Register
    r_reg = await client.post(
        f"{JAVA_BASE}/api/auth/register",
        json={"email": email, "code": code, "password": password, "displayName": email.split("@")[0]},
    )
    if r_reg.status_code not in (200, 201):
        raise RuntimeError(f"register failed for {email}: {r_reg.status_code} {r_reg.text}")
    reg_data = r_reg.json()
    token = reg_data["accessToken"]
    user_id = reg_data["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    # 4. Save MockLocalLLM provider + daily budget guard
    r_prov = await client.post(
        f"{JAVA_BASE}/api/connection/provider",
        headers=headers,
        json={
            "custom": True,
            "name": "MockBenchLLM",
            "baseUrl": MOCK_LLM_URL,
            "apiKey": f"sk-bench-{user_id}-0001",
            "syncModels": True,
            "activate": True,
        },
    )
    if r_prov.status_code != 200:
        raise RuntimeError(f"save provider failed: {r_prov.status_code} {r_prov.text}")

    r_guard = await client.post(
        f"{JAVA_BASE}/api/connection/guard",
        headers=headers,
        json={"dailyLimitCny": daily_limit_cny},
    )
    if r_guard.status_code != 200:
        raise RuntimeError(f"update guard failed: {r_guard.status_code} {r_guard.text}")

    return {"userId": user_id, "email": email, "token": token, "headers": headers}


async def create_source_and_item(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    title: str,
    content: str,
    body: str = "",
) -> tuple[str, str]:
    r_src = await client.post(
        f"{JAVA_BASE}/api/sources",
        headers=headers,
        json={"title": title, "content": content, "sourceType": "knowledge", "kind": "note"},
    )
    if r_src.status_code not in (200, 201):
        raise RuntimeError(f"create source failed: {r_src.status_code} {r_src.text}")
    src_list = r_src.json().get("sources") or []
    src_id = next((s["id"] for s in src_list if s.get("title") == title), src_list[0]["id"])

    r_item = await client.post(
        f"{JAVA_BASE}/api/plan",
        headers=headers,
        json={"items": [{"title": title, "angle": "实测压测切入点", "reason": "自动化并发与延迟压测", "sourceIds": [src_id]}]},
    )
    if r_item.status_code not in (200, 201):
        raise RuntimeError(f"create item failed: {r_item.status_code} {r_item.text}")
    item_list = r_item.json().get("items") or []
    item_id = next((it["id"] for it in item_list if it.get("title") == title), item_list[0]["id"])

    if body:
        r_upd = await client.patch(
            f"{JAVA_BASE}/api/items/{item_id}",
            headers=headers,
            json={"title": title, "body": body},
        )
        if r_upd.status_code != 200:
            raise RuntimeError(f"update item failed: {r_upd.status_code} {r_upd.text}")
    return src_id, item_id


async def bench_same_user_lock(client: httpx.AsyncClient, emails_created: list[str]) -> dict[str, Any]:
    email = f"bench-lock-{RUN_TAG}@example.com"
    emails_created.append(email)
    user = await register_and_configure_user(client, email, daily_limit_cny=5.0)
    _, item_id = await create_source_and_item(
        client,
        user["headers"],
        title="同用户并发锁压测选题",
        content="一人公司内容运营复盘数据：封面点击率 11.8%，收藏率 9.5%。",
        body="BENCH_HOLD_LOCK 一人公司每周三篇垂直干货，封面点击率从 4.2% 提升至 11.8%，收藏率达到 9.5%。",
    )

    concurrency = 12

    async def fire_one() -> tuple[int, float]:
        t0 = time.perf_counter()
        resp = await client.post(
            f"{JAVA_BASE}/api/items/{item_id}/review",
            headers=user["headers"],
            json={"aiVerify": True},
        )
        return resp.status_code, (time.perf_counter() - t0) * 1000.0

    results = await asyncio.gather(*[fire_one() for _ in range(concurrency)])
    ok_200 = [ms for code, ms in results if code == 200]
    conflict_409 = [ms for code, ms in results if code == 409]
    others = [(code, round(ms, 1)) for code, ms in results if code not in (200, 409)]

    # Verify lock released by running one follow-up call
    followup_code, followup_ms = await fire_one()

    logs = (await client.get(f"{JAVA_BASE}/api/connection/logs", headers=user["headers"])).json()
    billed_attempts = len(logs.get("logs", []))

    assert len(ok_200) == 1, f"Expected exact 1 HTTP 200, got {len(ok_200)} (others={others})"
    assert len(conflict_409) == concurrency - 1, f"Expected {concurrency - 1} HTTP 409, got {len(conflict_409)}"
    assert followup_code == 200, f"Expected lock released after completion, got {followup_code}"
    assert billed_attempts == 2, f"Expected exact 2 billed attempts (1 burst + 1 followup), got {billed_attempts}"

    return {
        "concurrency": concurrency,
        "http200Count": len(ok_200),
        "http409Count": len(conflict_409),
        "otherStatusCount": len(others),
        "winnerLatencyMs": round(ok_200[0], 2),
        "reject409P50Ms": percentile(conflict_409, 0.50),
        "reject409P95Ms": percentile(conflict_409, 0.95),
        "reject409MaxMs": round(max(conflict_409), 2),
        "lockReleasedFollowupHttp": followup_code,
        "billedAttemptsTotal": billed_attempts,
    }


async def bench_multi_user_budget(client: httpx.AsyncClient, emails_created: list[str]) -> dict[str, Any]:
    # 6 users, each dailyLimitCny = 0.06 (600 毫). Each BENCH_BUDGET call costs exact 0.0300 CNY (300 毫).
    # Each user runs 5 sequential+overlapping attempts -> exact 2 succeed (¥0.0600 == cap), 3+ blocked, ZERO over-deduct!
    num_users = 6
    calls_per_user = 5
    limit_cny = 0.06
    users = []
    items = []
    for i in range(num_users):
        email = f"bench-budget-{i}-{RUN_TAG}@example.com"
        emails_created.append(email)
        u = await register_and_configure_user(client, email, daily_limit_cny=limit_cny)
        _, item_id = await create_source_and_item(
            client,
            u["headers"],
            title=f"租户{i}预算原子预扣验证选题",
            content=f"租户{i}专有素材：每周三篇垂直干货，点击率 11.8%。",
            body=f"BENCH_BUDGET 租户{i}草稿：封面点击率 11.8%，收藏率 9.5%。",
        )
        users.append(u)
        items.append(item_id)

    async def drive_user(idx: int) -> dict[str, Any]:
        u = users[idx]
        item_id = items[idx]
        codes: list[int] = []
        latencies: list[float] = []
        for _ in range(calls_per_user):
            t0 = time.perf_counter()
            r = await client.post(
                f"{JAVA_BASE}/api/items/{item_id}/review",
                headers=u["headers"],
                json={"aiVerify": True},
            )
            latencies.append((time.perf_counter() - t0) * 1000.0)
            codes.append(r.status_code)

        # Check isolation: fetch /api/state and verify only own sources/items exist
        state = (await client.get(f"{JAVA_BASE}/api/state", headers=u["headers"])).json()
        state_str = json.dumps(state, ensure_ascii=False)
        leaked = any(f"租户{other}专有素材" in state_str for other in range(num_users) if other != idx)

        status = (await client.get(f"{JAVA_BASE}/api/connection/status", headers=u["headers"])).json()
        spent_cny = float(status["usageSummary"]["todaySpentCny"])
        logs = (await client.get(f"{JAVA_BASE}/api/connection/logs", headers=u["headers"])).json()
        db_sum = round(sum(float(x.get("estimatedCny") or 0) for x in logs.get("logs", []) if x.get("status") == "success"), 6)
        return {
            "userIdx": idx,
            "http200": codes.count(200),
            "blocked": sum(1 for c in codes if c in (400, 429)),
            "other": sum(1 for c in codes if c not in (200, 400, 429)),
            "spentCny": round(spent_cny, 6),
            "dbLogSumCny": db_sum,
            "overDeduct": spent_cny > limit_cny + 1e-6,
            "tenantLeaked": leaked,
            "p50Ms": percentile(latencies, 0.50),
        }

    per_user = await asyncio.gather(*[drive_user(i) for i in range(num_users)])
    total_200 = sum(x["http200"] for x in per_user)
    total_blocked = sum(x["blocked"] for x in per_user)
    over_deducts = sum(1 for x in per_user if x["overDeduct"])
    leaks = sum(1 for x in per_user if x["tenantLeaked"])
    mismatches = sum(1 for x in per_user if abs(x["spentCny"] - x["dbLogSumCny"]) > 1e-5)

    assert over_deducts == 0, f"Over-deduction detected: {per_user}"
    assert leaks == 0, f"Cross-tenant leakage detected: {per_user}"
    assert mismatches == 0, f"PG vs status summary mismatch: {per_user}"
    assert total_200 == num_users * 2, f"Expected exact {num_users * 2} allowed calls, got {total_200}: {per_user}"
    assert total_blocked == num_users * (calls_per_user - 2), f"Expected {num_users * 3} blocked calls, got {total_blocked}"

    return {
        "concurrentUsers": num_users,
        "attemptsPerUser": calls_per_user,
        "dailyLimitCny": limit_cny,
        "costPerCallCny": 0.03,
        "totalAllowedHttp200": total_200,
        "totalBlockedByBudget": total_blocked,
        "overDeductionCount": over_deducts,
        "pgRedisMismatchCount": mismatches,
        "crossTenantLeakCount": leaks,
    }


async def bench_hybrid_retrieval(client: httpx.AsyncClient, emails_created: list[str]) -> dict[str, Any]:
    email = f"bench-rag-{RUN_TAG}@example.com"
    emails_created.append(email)
    user = await register_and_configure_user(client, email, daily_limit_cny=5.0)
    user_id = user["userId"]

    corpus_topics = [
        ("小红书封面点击率优化实测", "将封面主标题控制在14字以内，使用高对比底色并前置具体数字结论，实测封面点击率从4.2%提升到11.8%，自然流量推荐放大2.7倍。"),
        ("一人公司内容日历与周更节奏", "独立创作者不适合盲目日更，每周固定3篇深度痛点干货配合2条短复盘，能兼顾完读率与创作可持续性。"),
        ("RAG 混合检索与 Evidence Gate 原理", "通过 PostgreSQL GIN 全文索引实现 BM25 词法召回，结合 pgvector HNSW 向量索引与 RRF 倒数排名融合，在证据不足时触发 HTTP 422 受控停止。"),
        ("独立开发 SaaS 冷启动定价策略", "前期先验证付费意愿而非堆砌功能，提供基础免费版加月付专业版，并用真实客户案例提升转化率。"),
        ("短视频口播前3秒留存脚本结构", "口播脚本第一句必须抛反常识结论或具体痛点数字，第二句交代适用人群，第三句给出可立即照做的第一步动作。"),
        ("Spring Boot 3 与 Redis Lua 原子防刷", "将每日费用预扣和精确结算写入单条 Redis Lua 脚本，结合 Redisson 分布式锁，杜绝高并发下的超扣与重复计费。"),
    ]

    # Seed 30 knowledge sources via Java API + explicitly index in Python so all 30 are indexed before timing
    internal_headers = {"X-Internal-Token": INTERNAL_TOKEN}
    total_parents = 0
    total_children = 0
    for idx in range(30):
        base_title, base_body = corpus_topics[idx % len(corpus_topics)]
        title = f"{base_title} #{idx + 1}"
        content = (
            f"{base_body}\n\n补充实验批次 #{idx + 1}：记录了不同受众分段下的完播率、收藏率与评论互动变化，"
            f"涵盖标题字数控制、段落留白节奏、实测样本量 N={120 + idx * 15} 与复盘迭代周期。"
        )
        r_src = await client.post(
            f"{JAVA_BASE}/api/sources",
            headers=user["headers"],
            json={"title": title, "content": content, "sourceType": "knowledge", "kind": "note"},
        )
        src_list = r_src.json().get("sources") or []
        src_id = next((s["id"] for s in src_list if s.get("title") == title), src_list[0]["id"])
        r_idx = await client.post(
            f"{PYTHON_BASE}/internal/rag/index-source",
            headers=internal_headers,
            json={"userId": user_id, "sourceId": src_id},
        )
        if r_idx.status_code == 200:
            idx_json = r_idx.json()
            total_parents += int(idx_json.get("parentCount") or 0)
            total_children += int(idx_json.get("childCount") or 0)

    queries = [
        "小红书封面点击率怎么从4%提升到11%",
        "一人公司每周更新几篇干货最合适",
        "PostgreSQL GIN 和 pgvector HNSW 混合检索 RRF 原理",
        "Redis Lua 原子预扣怎么防止并发超扣",
        "短视频口播前3秒留存脚本怎么写",
        "独立开发 SaaS 冷启动如何定价",
        "证据不足时 Evidence Gate 如何受控停止",
        "内容复盘收藏率与评论互动怎么分析",
        "Spring Boot 分布式锁防重复计费方案",
        "如何控制标题字数提高自然流量推荐",
    ]

    # Warm-up 5 queries
    for q in queries[:5]:
        await client.post(
            f"{PYTHON_BASE}/internal/rag/search",
            headers=internal_headers,
            json={"userId": user_id, "query": q, "topK": 6},
        )

    # Timed 50 queries
    latencies_ms: list[float] = []
    hit_counts: list[int] = []
    bm25_counts: list[int] = []
    vec_counts: list[int] = []
    embedding_used_all = True
    for i in range(50):
        q = queries[i % len(queries)]
        t0 = time.perf_counter()
        resp = await client.post(
            f"{PYTHON_BASE}/internal/rag/search",
            headers=internal_headers,
            json={"userId": user_id, "query": q, "topK": 6},
        )
        dt_ms = (time.perf_counter() - t0) * 1000.0
        assert resp.status_code == 200, f"RAG search failed: {resp.status_code} {resp.text}"
        data = resp.json()
        latencies_ms.append(dt_ms)
        hit_counts.append(len(data.get("hits") or []))
        bm25_counts.append(int(data.get("bm25Count") or 0))
        vec_counts.append(int(data.get("vectorCount") or 0))
        if not data.get("embeddingUsed"):
            embedding_used_all = False

    assert total_children >= 30, f"Expected >=30 indexed child chunks, got {total_children}"
    assert statistics.mean(hit_counts) >= 1.0, f"Expected non-zero hits, got {hit_counts}"
    assert embedding_used_all, "Expected local ONNX embedding to be active for all hybrid queries"

    return {
        "indexedSources": 30,
        "indexedParents": total_parents,
        "indexedChildren": total_children,
        "embeddingModel": "BAAI/bge-small-zh-v1.5 (512d ONNX)",
        "timedQueries": len(latencies_ms),
        "avgHitsPerQuery": round(statistics.mean(hit_counts), 2),
        "avgBm25Candidates": round(statistics.mean(bm25_counts), 2),
        "avgVectorCandidates": round(statistics.mean(vec_counts), 2),
        "minMs": round(min(latencies_ms), 2),
        "p50Ms": percentile(latencies_ms, 0.50),
        "p95Ms": percentile(latencies_ms, 0.95),
        "p99Ms": percentile(latencies_ms, 0.99),
        "meanMs": round(statistics.mean(latencies_ms), 2),
    }


async def bench_sse_ttft_overhead(client: httpx.AsyncClient, emails_created: list[str]) -> dict[str, Any]:
    email = f"bench-sse-{RUN_TAG}@example.com"
    emails_created.append(email)
    user = await register_and_configure_user(client, email, daily_limit_cny=5.0)
    src_id, item_id = await create_source_and_item(
        client,
        user["headers"],
        title="BENCH_TTFT_FAST 一人公司内容运营实测",
        content="一人公司每周固定 3 篇垂直干货，标题 18 字内，封面点击率 11.8%，收藏率 9.5%。",
    )

    # Measure 8 rounds through Java SSE proxy (/api/items/{id}/ai-draft)
    # vs 8 rounds direct Python (/internal/workflows/draft-stream)
    java_ttfts: list[float] = []
    python_ttfts: list[float] = []
    internal_headers = {"X-Internal-Token": INTERNAL_TOKEN}

    # Build direct Python payload matching Java's request
    state = (await client.get(f"{JAVA_BASE}/api/state", headers=user["headers"])).json()
    src_obj = next(s for s in state["sources"] if s["id"] == src_id)
    item_obj = next(it for it in state["items"] if it["id"] == item_id)

    for _ in range(8):
        # Clear item body so ai-draft works cleanly each round
        await client.patch(
            f"{JAVA_BASE}/api/items/{item_id}",
            headers=user["headers"],
            json={"title": item_obj["title"], "body": ""},
        )
        t0 = time.perf_counter()
        first_delta_ms = None
        async with client.stream(
            "POST",
            f"{JAVA_BASE}/api/items/{item_id}/ai-draft",
            headers={**user["headers"], "Accept": "text/event-stream"},
            json={"allowWeakEvidence": False},
        ) as resp:
            assert resp.status_code == 200, f"Java SSE draft failed: {resp.status_code}"
            async for line in resp.aiter_lines():
                if line.startswith("event:") and line.split(":", 1)[1].strip() == "delta" and first_delta_ms is None:
                    first_delta_ms = (time.perf_counter() - t0) * 1000.0
        assert first_delta_ms is not None, "No delta event received from Java SSE"
        java_ttfts.append(first_delta_ms)

        # Direct Python SSE
        t1 = time.perf_counter()
        py_first_ms = None
        async with client.stream(
            "POST",
            f"{PYTHON_BASE}/internal/workflows/draft-stream",
            headers=internal_headers,
            json={
                "userId": user["userId"],
                "syncDb": False,
                "item": {**item_obj, "body": ""},
                "state": {"profile": state["profile"], "sources": [src_obj]},
                "allowWeakEvidence": False,
                "llmConfig": {
                    "providerId": "custom-mock",
                    "providerName": "MockBenchLLM",
                    "baseUrl": MOCK_LLM_URL,
                    "apiKey": "sk-bench-py-0001",
                    "model": "gpt-4o-mini",
                    "allowLocalHttp": True,
                },
            },
        ) as resp:
            assert resp.status_code == 200, f"Python SSE draft failed: {resp.status_code}"
            async for line in resp.aiter_lines():
                if line.startswith("event:") and line.split(":", 1)[1].strip() == "delta" and py_first_ms is None:
                    py_first_ms = (time.perf_counter() - t1) * 1000.0
        assert py_first_ms is not None, "No delta event received from Python SSE"
        python_ttfts.append(py_first_ms)

    java_p50 = percentile(java_ttfts, 0.50)
    py_p50 = percentile(python_ttfts, 0.50)
    return {
        "rounds": len(java_ttfts),
        "pythonDirectTtftP50Ms": py_p50,
        "javaProxyTtftP50Ms": java_p50,
        "javaProxyOverheadP50Ms": round(max(0.0, java_p50 - py_p50), 2),
        "javaProxyTtftP95Ms": percentile(java_ttfts, 0.95),
    }


async def main() -> None:
    emails_created: list[str] = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(60.0)) as client:
        # Health check
        h_java = await client.get(f"{JAVA_BASE}/api/health")
        h_py = await client.get(f"{PYTHON_BASE}/internal/health", headers={"X-Internal-Token": INTERNAL_TOKEN})
        assert h_java.status_code == 200 and h_py.status_code == 200, "Services not healthy"

        b1 = await bench_same_user_lock(client, emails_created)
        b2 = await bench_multi_user_budget(client, emails_created)
        b3 = await bench_hybrid_retrieval(client, emails_created)
        b4 = await bench_sse_ttft_overhead(client, emails_created)

    summary = {
        "runId": RUN_TAG,
        "sameUserConcurrencyLock": b1,
        "multiUserAtomicBudget": b2,
        "hybridRetrievalLatency": b3,
        "sseGatewayProxyTtft": b4,
        "testEmails": emails_created,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
