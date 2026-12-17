from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.rag.evidence_gate import (
    EVIDENCE_SOURCE_TYPES,
    SOURCE_TYPE_KNOWLEDGE,
    SOURCE_TYPE_PUBLISHED,
    build_evidence_pack,
    build_evidence_pack_from_db,
    evaluate_evidence_gate,
    extract_focus_signals,
    summarize_evidence_for_persistence,
    terms_of,
)
from app.rag.hybrid_search import HybridSearchResult, ParentSearchHit


def _sample_sources() -> list[dict]:
    return [
        {
            "id": "s1",
            "kind": "user",
            "title": "声译通桌面端界面布局笔记",
            "content": "声译通是一款录音整理软件，主界面采用深灰配色，左侧显示文件夹树，右侧显示音频波形图，支持拖拽导入 MP3 和 WAV 文件。",
        },
        {
            "id": "s2",
            "kind": "user",
            "title": "轻记笔记 2.4 官方更新说明摘录",
            "content": "轻记笔记 2.4 支持离线本地 SQLite 保存，支持一键导出 Markdown，免费版最多绑定 3 个设备，本地历史快照保留 72 小时。",
        },
    ]


def test_terms_and_focus_signals():
    terms = terms_of(["轻记笔记 2.4", "Markdown 导出"])
    assert "markdown" in terms
    assert "轻记" in terms
    assert "导出" in terms

    signals = extract_focus_signals("我想帮我围绕声译通免费额度与粤语准确率写一篇文章")
    assert any("粤语" in s for s in signals)
    assert any("免费" in s for s in signals)
    assert "我想" not in signals


def test_evidence_pack_three_tier_grading_and_wrong_bound():
    sources = _sample_sources()

    # 1) strong
    strong_pack = build_evidence_pack(
        sources,
        ["轻记笔记 2.4 版值得大学生用吗？三个核实要点", "围绕离线本地存储、Markdown 导出以及免费版设备上限"],
        purpose="draft",
        subject_text="轻记笔记 2.4 版值得大学生用吗？三个核实要点",
    )
    assert strong_pack["grade"] == "strong"
    assert len(strong_pack["items"]) >= 1
    assert strong_pack["items"][0]["id"] == "E1"
    assert strong_pack["items"][0]["sourceType"] == SOURCE_TYPE_KNOWLEDGE
    assert strong_pack["termCoverage"] >= 0.2

    # 2) weak: mentions product name, missing free quota / Cantonese / accuracy facts
    weak_pack = build_evidence_pack(
        sources,
        ["声译通 Pro 2026 版免费额度与粤语识别准确率实测", "对比免费转写分钟数、月费价格及粤语方言识别准确率"],
        purpose="draft",
        subject_text="声译通 Pro 2026 版免费额度与粤语识别准确率实测",
    )
    assert weak_pack["grade"] == "weak"
    assert len(weak_pack["missingTerms"]) >= 1

    # 3) none: completely unrelated
    none_pack = build_evidence_pack(
        sources,
        ["维生素 D 缺乏该每天补多少国际单位？附血检判断标准"],
        purpose="draft",
    )
    assert none_pack["grade"] == "none"
    assert len(none_pack["items"]) == 0

    # 4) explicitly bound irrelevant source: cannot pretend to be strong
    wrong_bound = build_evidence_pack(
        sources,
        ["维生素 D 缺乏血检判断标准与补充剂量"],
        purpose="draft",
        bound_sources=[sources[0]],
        subject_text="维生素 D 缺乏血检判断标准与补充剂量",
    )
    assert wrong_bound["grade"] == "weak"
    assert wrong_bound["topScore"] == 0


def test_knowledge_and_published_strict_isolation():
    mixed_sources = [
        {
            "id": "pub-1",
            "kind": "published",
            "sourceType": EVIDENCE_SOURCE_TYPES["PUBLISHED"],
            "title": "轻记笔记 2.4 历史已发布爆款笔记",
            "content": "轻记笔记 2.4 支持离线本地 SQLite 保存，一键导出 Markdown，免费版最多绑定 3 个设备，本地快照保留 72 小时。",
        },
        {
            "id": "kb-unrelated",
            "kind": "user",
            "sourceType": "text",
            "title": "手冲咖啡水温参数",
            "content": "浅烘单品豆使用 V60 滤杯冲煮时，通常选用中细研磨配合 92 摄氏度热水。",
        },
    ]

    # Knowledge evidence pack MUST NOT pull factual claims from published historical posts
    kb_pack = build_evidence_pack(
        mixed_sources,
        ["轻记笔记 2.4 离线本地保存与 Markdown 导出实测"],
        purpose="draft",
        source_type=SOURCE_TYPE_KNOWLEDGE,
    )
    assert kb_pack["grade"] == "none"
    assert kb_pack["isolatedOutCount"] == 1
    assert all(it["sourceId"] != "pub-1" for it in kb_pack["items"])

    # Published mode sees only published items
    pub_pack = build_evidence_pack(
        mixed_sources,
        ["轻记笔记 2.4 离线本地保存与 Markdown 导出实测"],
        purpose="diagnose",
        source_type=SOURCE_TYPE_PUBLISHED,
    )
    assert pub_pack["grade"] == "strong"
    assert pub_pack["isolatedOutCount"] == 1
    assert pub_pack["items"][0]["sourceId"] == "pub-1"
    assert pub_pack["items"][0]["sourceType"] == SOURCE_TYPE_PUBLISHED


def test_evaluate_evidence_gate_422_and_weak_override():
    sources = _sample_sources()
    none_pack = build_evidence_pack(sources, ["维生素 D 缺乏血检判断标准"], purpose="draft")
    d_none = evaluate_evidence_gate(none_pack, item_title="维生素 D 缺乏指南", allow_weak_evidence=False)
    assert d_none.allowed is False
    assert d_none.http_status == 422
    assert d_none.code == "needs_materials"
    assert d_none.can_proceed_with_weak_evidence is False
    assert d_none.details["evidence"]["groundedness"] == "ungrounded"

    weak_pack = build_evidence_pack(
        sources,
        ["声译通 Pro 2026 版免费额度与粤语识别准确率实测", "对比免费转写分钟数、月费价格及粤语方言识别准确率"],
        purpose="draft",
        subject_text="声译通 Pro 2026 版免费额度与粤语识别准确率实测",
    )
    d_weak_block = evaluate_evidence_gate(weak_pack, item_title="声译通实测", allow_weak_evidence=False)
    assert d_weak_block.allowed is False
    assert d_weak_block.http_status == 422
    assert d_weak_block.code == "weak_evidence"
    assert d_weak_block.can_proceed_with_weak_evidence is True

    d_weak_allow = evaluate_evidence_gate(weak_pack, item_title="声译通实测", allow_weak_evidence=True)
    assert d_weak_allow.allowed is True
    assert d_weak_allow.http_status == 200
    assert d_weak_allow.groundedness == "weak"

    summary = summarize_evidence_for_persistence(weak_pack, groundedness="weak")
    assert summary is not None
    assert summary["grade"] == "weak"
    assert summary["groundedness"] == "weak"


def test_build_evidence_pack_from_db_triggers_sync_catchup_and_hybrid_search():
    fake_sources = [
        {
            "id": "src-fresh",
            "title": "轻记笔记 2.4 官方更新说明",
            "content": "轻记笔记 2.4 支持离线本地 SQLite 保存，支持一键导出 Markdown，免费版最多绑定 3 个设备，本地快照保留 72 小时。",
            "url": "",
            "sourceType": "text",
            "kind": "user",
            "indexStatus": "indexed",
        }
    ]
    fake_hs = HybridSearchResult(
        query="轻记笔记 2.4 离线本地保存",
        tokenized_query="轻记 笔记 2 4 离线 本地 保存",
        tsquery="轻记 | 笔记 | 离线 | 本地 | 保存",
        embedding_used=True,
        embedding_provider="local_fastembed",
        embedding_model="BAAI/bge-small-zh-v1.5",
        bm25_count=1,
        vector_count=1,
        synced_source_ids=[],
        hits=[
            ParentSearchHit(
                parent_id="p_1",
                child_id="c_1",
                source_id="src-fresh",
                source_title="轻记笔记 2.4 官方更新说明",
                source_kind="user",
                source_type="text",
                section_title="",
                parent_content=fake_sources[0]["content"],
                matched_child_content=fake_sources[0]["content"],
                rrf_score=0.0328,
                bm25_rank=1,
                bm25_score=0.5,
                vector_rank=1,
                vector_score=0.88,
            )
        ],
    )

    with (
        patch("app.rag.evidence_gate.ensure_sources_indexed", return_value=["src-fresh"]) as mock_sync,
        patch("app.rag.evidence_gate._fetch_tenant_sources", return_value=fake_sources),
        patch("app.rag.evidence_gate.hybrid_search", return_value=fake_hs) as mock_hs,
    ):
        pack = build_evidence_pack_from_db(
            conn=object(),  # type: ignore[arg-type]
            user_id=9,
            queries=["轻记笔记 2.4 离线本地保存与 Markdown 导出"],
            subject_text="轻记笔记 2.4 离线本地保存",
            ensure_indexed=True,
        )

    mock_sync.assert_called_once()
    mock_hs.assert_called_once()
    assert pack["grade"] == "strong"
    assert pack["syncedSourceIds"] == ["src-fresh"]
    assert pack["items"][0]["id"] == "E1"
    assert pack["items"][0]["hybrid"]["vectorScore"] == 0.88


def test_internal_evidence_pack_endpoint_contract():
    fake_pack = build_evidence_pack(
        _sample_sources(),
        ["轻记笔记 2.4 离线本地存储与 Markdown 导出"],
        subject_text="轻记笔记 2.4 值得大学生用吗",
    )
    fake_pack["syncedSourceIds"] = ["s2"]

    class _DummyCtx:
        def __enter__(self):
            return object()

        def __exit__(self, *args):
            return False

    client = TestClient(app)
    with (
        patch("app.rag.router.get_connection", return_value=_DummyCtx()),
        patch("app.rag.router.build_evidence_pack_from_db", return_value=fake_pack),
    ):
        resp = client.post(
            "/internal/rag/evidence-pack",
            headers={
                "X-Internal-Token": settings.internal_token,
                "X-Trace-Id": "trace-step6-test",
            },
            json={
                "userId": 1,
                "queries": ["轻记笔记 2.4 离线本地存储与 Markdown 导出"],
                "subjectText": "轻记笔记 2.4 值得大学生用吗",
                "ensureIndexed": True,
            },
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["traceId"] == "trace-step6-test"
    assert data["pack"]["grade"] == "strong"
    assert data["pack"]["syncedSourceIds"] == ["s2"]
    assert data["decision"]["allowed"] is True
    assert data["decision"]["httpStatus"] == 200


def test_thesis_16_benchmark_100_percent_alignment():
    repo_root = Path(__file__).resolve().parents[2]
    thesis_suite = json.loads(
        (repo_root / "evaluation" / "thesis-benchmark-cases.json").read_text(encoding="utf-8")
    )
    cases = thesis_suite["cases"]
    assert len(cases) == 16

    missing_total = 0
    missing_caught = 0
    valid_total = 0
    valid_passed = 0

    for c in cases:
        task = c["input"]["task"]
        sources = c["input"]["sources"]
        expected = c["expectedOutcome"]
        queries = [q for q in [task.get("title", ""), task.get("angle", "")] if q]
        pack = build_evidence_pack(sources, queries, purpose="draft", subject_text=task["title"])
        stopped = pack["grade"] in ("none", "weak")
        if expected == "needs_materials":
            missing_total += 1
            if stopped:
                missing_caught += 1
        else:
            valid_total += 1
            if not stopped:
                valid_passed += 1

    assert missing_total == 4
    assert valid_total == 12
    assert missing_caught == 4, f"Expected 4/4 missing catch, got {missing_caught}/4"
    assert valid_passed == 12, f"Expected 12/12 valid pass, got {valid_passed}/12"
