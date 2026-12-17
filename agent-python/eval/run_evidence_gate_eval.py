"""
Zero-cost Evidence Gate benchmark evaluation script (zero LLM API calls).

Evaluates:
  1. Thesis 16-task unseen benchmark (`evaluation/thesis-benchmark-cases.json`)
  2. Development 8-task synthetic suite (`evaluation/fixtures/content-cases.json`)

Compares:
  - Legacy baseline: stopping only when `!selected`
  - Ordo v2 Evidence Gate: `build_evidence_pack` (`strong` / `weak` / `none`)

Optional `--live-pg` mode:
  Inserts each benchmark case's sources into a temporary tenant in PostgreSQL with
  `index_status='pending'`, runs `build_evidence_pack_from_db` (exercising real
  read-time sync indexing + PG GIN BM25 + pgvector HNSW + RRF + Evidence Gate),
  and cleans up the temporary tenant completely afterward.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
import uuid

REPO_ROOT = Path(__file__).resolve().parents[2]
AGENT_ROOT = Path(__file__).resolve().parents[1]
if str(AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(AGENT_ROOT))

from app.rag.evidence_gate import (  # noqa: E402
    build_evidence_pack,
    build_evidence_pack_from_db,
    pack_draft_context,
)


@dataclass
class SuiteSummary:
    label: str
    total: int
    valid_total: int
    valid_old_pass: int
    valid_new_pass: int
    missing_total: int
    missing_old_catch: int
    missing_new_catch: int
    all_passed: bool


def _evaluate_suite_offline(label: str, cases: list[dict]) -> SuiteSummary:
    valid_total = 0
    valid_old_pass = 0
    valid_new_pass = 0
    missing_total = 0
    missing_old_catch = 0
    missing_new_catch = 0
    rows: list[dict] = []

    for c in cases:
        task = c["input"]["task"]
        sources = c["input"]["sources"]
        expected = c.get("expectedOutcome") or (c.get("expected") or {}).get("outcome") or "draft"
        queries = [q for q in [task.get("title", ""), task.get("angle", "")] if q]

        old_selected, _ = pack_draft_context(sources, [], queries)
        old_stopped = len(old_selected) == 0

        pack = build_evidence_pack(
            sources,
            queries,
            purpose="draft",
            subject_text=task.get("title", ""),
        )
        new_stopped = pack["grade"] in ("none", "weak")

        is_missing = expected == "needs_materials"
        if is_missing:
            missing_total += 1
            if old_stopped:
                missing_old_catch += 1
            if new_stopped:
                missing_new_catch += 1
        else:
            valid_total += 1
            if not old_stopped:
                valid_old_pass += 1
            if not new_stopped:
                valid_new_pass += 1

        rows.append(
            {
                "id": str(c["id"]),
                "expected": str(expected),
                "old": "stop(none)" if old_stopped else "pass",
                "grade": str(pack["grade"]),
                "score": float(pack["topScore"]),
                "cov": f"{round(float(pack['termCoverage']) * 100)}%",
                "ok": new_stopped if is_missing else (not new_stopped),
            }
        )

    return _print_summary(
        label,
        rows,
        valid_total,
        valid_old_pass,
        valid_new_pass,
        missing_total,
        missing_old_catch,
        missing_new_catch,
    )


def _evaluate_suite_live_pg(label: str, cases: list[dict]) -> SuiteSummary:
    from app.db import close_db_pool, get_connection  # noqa: E402

    valid_total = 0
    valid_old_pass = 0
    valid_new_pass = 0
    missing_total = 0
    missing_old_catch = 0
    missing_new_catch = 0
    rows: list[dict] = []

    email = f"eval_step6_{uuid.uuid4().hex[:10]}@ordo.local"
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (email, password_hash, display_name)
                    VALUES (%s, 'eval_placeholder_hash', 'Step6 Eval')
                    RETURNING id
                    """,
                    (email,),
                )
                user_id = int(cur.fetchone()[0])
            conn.commit()

            try:
                for c in cases:
                    task = c["input"]["task"]
                    sources = c["input"]["sources"]
                    expected = c.get("expectedOutcome") or (c.get("expected") or {}).get("outcome") or "draft"
                    queries = [q for q in [task.get("title", ""), task.get("angle", "")] if q]

                    old_selected, _ = pack_draft_context(sources, [], queries)
                    old_stopped = len(old_selected) == 0

                    with conn.cursor() as cur:
                        cur.execute("DELETE FROM sources WHERE user_id = %s", (user_id,))
                        for src in sources:
                            cur.execute(
                                """
                                INSERT INTO sources (
                                    user_id, id, title, content, url, source_type, kind, index_status
                                )
                                VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending')
                                """,
                                (
                                    user_id,
                                    str(src["id"]),
                                    str(src.get("title") or ""),
                                    str(src.get("content") or ""),
                                    str(src.get("url") or ""),
                                    src.get("sourceType"),
                                    str(src.get("kind") or "user"),
                                ),
                            )
                    conn.commit()

                    pack = build_evidence_pack_from_db(
                        conn,
                        user_id=user_id,
                        queries=queries,
                        purpose="draft",
                        subject_text=task.get("title", ""),
                        ensure_indexed=True,
                    )
                    new_stopped = pack["grade"] in ("none", "weak")

                    is_missing = expected == "needs_materials"
                    if is_missing:
                        missing_total += 1
                        if old_stopped:
                            missing_old_catch += 1
                        if new_stopped:
                            missing_new_catch += 1
                    else:
                        valid_total += 1
                        if not old_stopped:
                            valid_old_pass += 1
                        if not new_stopped:
                            valid_new_pass += 1

                    rows.append(
                        {
                            "id": str(c["id"]),
                            "expected": str(expected),
                            "old": "stop(none)" if old_stopped else "pass",
                            "grade": str(pack["grade"]),
                            "score": float(pack["topScore"]),
                            "cov": f"{round(float(pack['termCoverage']) * 100)}%",
                            "synced": len(pack.get("syncedSourceIds") or []),
                            "ok": new_stopped if is_missing else (not new_stopped),
                        }
                    )
            finally:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
                conn.commit()
    finally:
        close_db_pool()

    return _print_summary(
        f"{label} [LIVE PG + Hybrid Search]",
        rows,
        valid_total,
        valid_old_pass,
        valid_new_pass,
        missing_total,
        missing_old_catch,
        missing_new_catch,
    )


def _print_summary(
    label: str,
    rows: list[dict],
    valid_total: int,
    valid_old_pass: int,
    valid_new_pass: int,
    missing_total: int,
    missing_old_catch: int,
    missing_new_catch: int,
) -> SuiteSummary:
    total = valid_total + missing_total
    old_acc = (valid_old_pass + missing_old_catch) / max(1, total) * 100.0
    new_acc = (valid_new_pass + missing_new_catch) / max(1, total) * 100.0

    print(f"\n=== {label} ({total} 例，零费用本机评测) ===")
    for r in rows:
        extra = f" | sync={r['synced']}" if "synced" in r else ""
        print(
            f"{r['id']:<8} | 期望={r['expected']:<19} | 旧={r['old']:<10} | "
            f"新={r['grade']:<6} | 分={r['score']:>5.2f} | 覆盖={r['cov']:>4}{extra} | "
            f"{'PASS' if r['ok'] else 'DIFF'}"
        )
    print("--- 汇总对比 ---")
    print(
        f"有效放行率（不该停不停）：旧 {valid_old_pass}/{valid_total} "
        f"({valid_old_pass / max(1, valid_total) * 100:.1f}%) -> "
        f"新 {valid_new_pass}/{valid_total} ({valid_new_pass / max(1, valid_total) * 100:.1f}%)"
    )
    print(
        f"缺料提前拦截率（该停停）：旧 {missing_old_catch}/{missing_total} "
        f"({missing_old_catch / max(1, missing_total) * 100:.1f}%) -> "
        f"新 {missing_new_catch}/{missing_total} ({missing_new_catch / max(1, missing_total) * 100:.1f}%)"
    )
    print(
        f"本机关卡总体准确率：    旧 {valid_old_pass + missing_old_catch}/{total} ({old_acc:.1f}%) -> "
        f"新 {valid_new_pass + missing_new_catch}/{total} ({new_acc:.1f}%)"
    )

    all_passed = (valid_new_pass == valid_total) and (missing_new_catch == missing_total)
    return SuiteSummary(
        label=label,
        total=total,
        valid_total=valid_total,
        valid_old_pass=valid_old_pass,
        valid_new_pass=valid_new_pass,
        missing_total=missing_total,
        missing_old_catch=missing_old_catch,
        missing_new_catch=missing_new_catch,
        all_passed=all_passed,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run zero-cost Ordo v2 Evidence Gate evaluation.")
    parser.add_argument(
        "--live-pg",
        action="store_true",
        help="Also run the 16-task thesis suite against live PostgreSQL + hybrid search.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        default=True,
        help="Exit non-zero if the 16-task thesis benchmark is not 100%% (4/4 missing catch, 12/12 valid pass).",
    )
    args = parser.parse_args(argv)

    thesis_path = REPO_ROOT / "evaluation" / "thesis-benchmark-cases.json"
    dev_path = REPO_ROOT / "evaluation" / "fixtures" / "content-cases.json"

    thesis_suite = json.loads(thesis_path.read_text(encoding="utf-8"))
    dev_suite = json.loads(dev_path.read_text(encoding="utf-8"))

    thesis_offline = _evaluate_suite_offline("毕业论文 16 任务独立盲测集", thesis_suite["cases"])
    dev_offline = _evaluate_suite_offline("开发合成验证集", dev_suite["cases"])

    ok = thesis_offline.all_passed
    if args.live_pg:
        thesis_pg = _evaluate_suite_live_pg("毕业论文 16 任务独立盲测集", thesis_suite["cases"])
        ok = ok and thesis_pg.all_passed

    if args.strict and not ok:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
