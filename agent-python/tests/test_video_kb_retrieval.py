from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

from app.llm.client import WorkflowError
from app.rag.hybrid_search import ParentSearchHit, _build_filter_clauses
from app.rag.indexer import ensure_sources_indexed
from app.video.facts.factory import _default_rag_adapter
from app.video.workflows.scene_code_patch import (
    _resolve_focus_sample_times,
    decode_html_unicode_escapes,
    resolve_full_scene_sample_times,
)
from app.video.workflows.storyboard_graph import run_concepts_pipeline


def test_inline_kb_adapter_accepts_user_and_knowledge_but_excludes_builtin_and_published():
    sources = [
        {"id": "s_builtin", "title": "内置示例", "kind": "builtin", "content": "考研积分内置示例"},
        {"id": "s_pub", "title": "已发布笔记", "kind": "user", "sourceType": "published", "content": "考研积分已发布"},
        {"id": "s_user", "title": "考研积分 #01", "kind": "user", "content": "分部积分与换元积分核心技巧"},
        {"id": "s_legacy", "title": "历史资料", "kind": "knowledge", "content": "考研积分真题解析"},
    ]
    res = _default_rag_adapter("考研积分", {"kbSources": sources})
    hit_ids = {h["sourceId"] for h in res["hits"]}
    assert hit_ids == {"s_user", "s_legacy"}
    assert res["evidenceGrade"] == "strong"


def test_inline_kb_adapter_returns_empty_when_only_builtin_exists():
    sources = [{"id": "s_builtin", "title": "内置示例", "kind": "builtin", "content": "一人效率实验室"}]
    res = _default_rag_adapter("一人效率实验室", {"kbSources": sources})
    assert res["hits"] == []
    assert res["evidenceGrade"] == "none"


def test_hybrid_search_filter_clauses_support_single_and_multi_kind():
    c1, p1 = _build_filter_clauses(7, None, "user")
    assert "s.kind = %s" in c1
    assert p1 == [7, "user"]

    c2, p2 = _build_filter_clauses(7, None, ("user", "knowledge"))
    assert "s.kind = ANY(%s)" in c2
    assert p2 == [7, ["user", "knowledge"]]


def test_ensure_sources_indexed_supports_multi_kind():
    executed: list[tuple[str, list[object]]] = []

    class _Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql, params):
            executed.append((sql, list(params)))

        def fetchall(self):
            return []

    class _Conn:
        def cursor(self):
            return _Cursor()

    provider = SimpleNamespace(provider_name="local_onnx")
    synced = ensure_sources_indexed(_Conn(), user_id=9, kind=("user", "knowledge"), provider=provider)
    assert synced == []
    assert len(executed) == 1
    assert "kind = ANY(%s)" in executed[0][0]
    assert executed[0][1] == [9, ["user", "knowledge"]]


def test_live_pg_kb_adapter_passes_user_and_knowledge_kinds_and_filters_published(monkeypatch):
    captured: dict[str, object] = {}

    class _FakeConn:
        def __init__(self):
            self.committed = False

        def commit(self):
            self.committed = True

    fake_conn = _FakeConn()

    @contextmanager
    def _fake_get_conn():
        yield fake_conn

    def _fake_hybrid_search(conn, *, user_id, query, kind=None, top_k=8, ensure_indexed=False, **kwargs):
        captured["user_id"] = user_id
        captured["query"] = query
        captured["kind"] = kind
        captured["top_k"] = top_k
        captured["ensure_indexed"] = ensure_indexed
        return SimpleNamespace(
            synced_source_ids=["s1"],
            hits=[
                ParentSearchHit(
                    parent_id="p1",
                    child_id="c1",
                    source_id="s1",
                    source_title="考研积分 #01",
                    source_kind="user",
                    source_type="text",
                    section_title="例题1",
                    parent_content="换元法求不定积分详解",
                    matched_child_content="换元法",
                    rrf_score=0.032,
                    bm25_rank=1,
                    bm25_score=0.9,
                    vector_rank=1,
                    vector_score=0.88,
                ),
                ParentSearchHit(
                    parent_id="p2",
                    child_id="c2",
                    source_id="s2",
                    source_title="已发布复盘",
                    source_kind="user",
                    source_type="published",
                    section_title="发布记录",
                    parent_content="不应混入知识库证据",
                    matched_child_content="复盘",
                    rrf_score=0.02,
                    bm25_rank=2,
                    bm25_score=0.5,
                    vector_rank=2,
                    vector_score=0.6,
                ),
            ],
        )

    import app.db as app_db
    import app.rag.hybrid_search as hs_mod

    monkeypatch.setattr(app_db, "get_connection", _fake_get_conn)
    monkeypatch.setattr(hs_mod, "hybrid_search", _fake_hybrid_search)

    res = _default_rag_adapter("考研积分", {"userId": 12})
    assert captured == {
        "user_id": 12,
        "query": "考研积分",
        "kind": ("user", "knowledge"),
        "top_k": 5,
        "ensure_indexed": True,
    }
    assert fake_conn.committed is True
    assert len(res["hits"]) == 1
    assert res["hits"][0]["sourceId"] == "s1"
    assert res["evidenceGrade"] == "strong"


def test_unrelated_topic_is_blocked_by_video_kb_evidence_gate(monkeypatch):
    class _FakeConn:
        def commit(self):
            pass

    @contextmanager
    def _fake_get_conn():
        yield _FakeConn()

    def _fake_low_sim_hybrid(conn, *, user_id, query, kind=None, top_k=8, ensure_indexed=False, **kwargs):
        return SimpleNamespace(
            synced_source_ids=[],
            hits=[
                ParentSearchHit(
                    parent_id="p1",
                    child_id="c1",
                    source_id="s_math",
                    source_title="考研积分 #15",
                    source_kind="user",
                    source_type="text",
                    section_title="例题15",
                    parent_content="分部积分法与换元法求解定积分",
                    matched_child_content="分部积分",
                    rrf_score=0.016,
                    bm25_rank=None,
                    bm25_score=None,
                    vector_rank=1,
                    vector_score=0.41,
                ),
            ],
        )

    import app.db as app_db
    import app.rag.hybrid_search as hs_mod

    monkeypatch.setattr(app_db, "get_connection", _fake_get_conn)
    monkeypatch.setattr(hs_mod, "hybrid_search", _fake_low_sim_hybrid)

    res = _default_rag_adapter("南极帝企鹅如何在零下六十度保暖", {"userId": 12})
    assert res["evidenceGrade"] == "none"
    assert res["hits"] == []
    assert any("未命中" in w for w in res["warnings"])

    # Pipeline raises 422 EMPTY_KNOWLEDGE_BASE instead of silently falling back to general knowledge
    try:
        run_concepts_pipeline(
            topic="南极帝企鹅如何在零下六十度保暖",
            knowledge_mode="KB",
            user_id=12,
        )
        raise AssertionError("Expected WorkflowError 422 when KB evidence grade is none")
    except WorkflowError as exc:
        assert exc.status_code == 422
        assert exc.code == "EMPTY_KNOWLEDGE_BASE"


def test_decode_html_unicode_escapes_preserves_scripts_and_ascii_tags():
    raw = (
        '<div class="formula">\\u222b x dx = \\u5206\\u90e8\\u79ef\\u5206 \\u003csafe\\u003e</div>'
        '<script>const tag = "\\u003cdiv\\u003e\\u222b";</script>'
    )
    decoded = decode_html_unicode_escapes(raw)
    assert '<div class="formula">∫ x dx = 分部积分 \\u003csafe\\u003e</div>' in decoded
    assert '<script>const tag = "\\u003cdiv\\u003e\\u222b";</script>' in decoded


def test_focus_sample_times_ignore_non_time_ranges_and_heal_stale_short_samples():
    scene = {
        "durationSec": 20.0,
        "sampleTimes": [1.1, 2.3, 3.5, 4.7, 5.8, 6.9],  # stale ~7s window on a 20s scene
        "subtitles": [
            {"startSec": 0.0, "endSec": 5.0, "text": "引入"},
            {"startSec": 5.0, "endSec": 12.0, "text": "换元步骤"},
            {"startSec": 12.0, "endSec": 20.0, "text": "最终结论"},
        ],
    }
    full = resolve_full_scene_sample_times(scene)
    assert full is not None
    assert max(full) >= 14.0

    # VLM feedback mentioning frame numbers / font sizes / math intervals without 's'/'秒' must NOT shrink sampling
    vlm_feedback = "[帧01] 帧1-3 标题字号 18-24 偏小，积分区间 0-1 线条重叠"
    samples = _resolve_focus_sample_times(scene, vlm_feedback)
    assert samples == full

    # Explicit time range with 's' or '秒' still focuses properly
    focused = _resolve_focus_sample_times(scene, "重点修 2.0s-6.0s 这一段图表入场")
    assert focused is not None
    assert any(2.0 <= t <= 6.0 for t in focused)

