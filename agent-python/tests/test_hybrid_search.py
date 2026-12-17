from contextlib import contextmanager
import math

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.rag.hybrid_search import (
    ChildCandidate,
    HybridSearchResult,
    ParentSearchHit,
    expand_fused_to_parents,
    reciprocal_rank_fusion,
)
from app.rag.indexer import IndexResult


def _cand(cid: str, pid: str, score: float, content: str = "snippet") -> ChildCandidate:
    return ChildCandidate(
        child_id=cid,
        parent_id=pid,
        source_id="src_1",
        source_title="标题",
        source_kind="user",
        source_type="markdown",
        section_title="小节",
        content=content,
        score=score,
    )


def test_reciprocal_rank_fusion_boosts_dual_hits():
    bm25 = [
        _cand("c1", "p1", 0.9),
        _cand("c2", "p2", 0.5),
    ]
    vec = [
        _cand("c3", "p3", 0.92),
        _cand("c2", "p2", 0.88),
    ]

    fused = reciprocal_rank_fusion(bm25, vec, k=60)
    # c2 appears in both lists (rank 2 + rank 2) -> highest RRF score!
    assert fused[0].child_id == "c2"
    assert math.isclose(fused[0].rrf_score, 2 / 62, rel_tol=1e-6)
    assert fused[0].bm25_rank == 2
    assert fused[0].vector_rank == 2
    assert {h.child_id for h in fused} == {"c1", "c2", "c3"}


def test_expand_fused_to_parents_deduplicates_and_preserves_order():
    bm25 = [
        _cand("c1_a", "p1", 0.95, "child 1a"),
        _cand("c1_b", "p1", 0.80, "child 1b"),
        _cand("c2_a", "p2", 0.70, "child 2a"),
    ]
    fused = reciprocal_rank_fusion(bm25, [], k=60)
    parent_map = {
        "p1": ("第一章", "完整父块1内容"),
        "p2": ("第二章", "完整父块2内容"),
    }
    hits = expand_fused_to_parents(fused, parent_map, top_k=5)
    assert len(hits) == 2
    assert hits[0].parent_id == "p1"
    assert hits[0].parent_content == "完整父块1内容"
    assert hits[0].matched_child_content == "child 1a"
    assert hits[1].parent_id == "p2"


def test_rag_endpoints_enforce_internal_token_and_return_contract(monkeypatch):
    client = TestClient(app)

    # Missing token -> 401
    resp = client.post("/internal/rag/index-source", json={"userId": 1, "sourceId": "src_1"})
    assert resp.status_code == 401

    resp_s = client.post("/internal/rag/search", json={"userId": 1, "query": "分部积分"})
    assert resp_s.status_code == 401

    @contextmanager
    def fake_conn():
        yield object()

    monkeypatch.setattr("app.rag.router.get_connection", fake_conn)
    monkeypatch.setattr(
        "app.rag.router.index_source",
        lambda conn, user_id, source_id: IndexResult(
            user_id=user_id,
            source_id=source_id,
            index_status="indexed",
            parent_count=2,
            child_count=5,
            embedding_provider="local_fastembed",
            embedding_model="BAAI/bge-small-zh-v1.5",
            embedding_dim=512,
            elapsed_ms=12.3,
        ),
    )
    monkeypatch.setattr(
        "app.rag.router.hybrid_search",
        lambda conn, **kwargs: HybridSearchResult(
            query=kwargs["query"],
            tokenized_query="分部 积分",
            tsquery="分部 | 积分",
            embedding_used=True,
            embedding_provider="local_fastembed",
            embedding_model="BAAI/bge-small-zh-v1.5",
            bm25_count=1,
            vector_count=1,
            synced_source_ids=[],
            hits=[
                ParentSearchHit(
                    parent_id="p_abc_0",
                    child_id="c_abc_0_0",
                    source_id="src_1",
                    source_title="微积分笔记",
                    source_kind="user",
                    source_type="markdown",
                    section_title="分部积分法",
                    parent_content="完整父块内容",
                    matched_child_content="匹配子块",
                    rrf_score=0.03278689,
                    bm25_rank=1,
                    bm25_score=0.8,
                    vector_rank=1,
                    vector_score=0.91,
                )
            ],
        ),
    )

    headers = {
        "X-Internal-Token": settings.internal_token,
        "X-Trace-Id": "trace-rag-test-1",
    }
    r1 = client.post(
        "/internal/rag/index-source",
        json={"userId": 7, "sourceId": "src_1"},
        headers=headers,
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["ok"] is True
    assert body1["indexStatus"] == "indexed"
    assert body1["childCount"] == 5
    assert body1["traceId"] == "trace-rag-test-1"

    r2 = client.post(
        "/internal/rag/search",
        json={"userId": 7, "query": "分部积分法", "topK": 5},
        headers=headers,
    )
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["ok"] is True
    assert body2["embeddingUsed"] is True
    assert len(body2["hits"]) == 1
    assert body2["hits"][0]["parentId"] == "p_abc_0"
    assert body2["traceId"] == "trace-rag-test-1"
