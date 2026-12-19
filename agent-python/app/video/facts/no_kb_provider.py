from __future__ import annotations

import ast
import operator
import re
from typing import Any

from app.video.facts.base import FactBundle, FactItem

_ALLOWED_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_ALLOWED_UNARY = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

# Match simple arithmetic expressions like "120 / 30 = 4" or "80 - 20 = 60"
_EQ_RE = re.compile(
    r"(?P<lhs>\d+(?:\.\d+)?\s*[+\-*/]\s*\d+(?:\.\d+)?(?:\s*[+\-*/]\s*\d+(?:\.\d+)?)*)\s*=\s*(?P<rhs>-?\d+(?:\.\d+)?)"
)
# Match ratio/percentage jump: "从 50 涨到 80（增长 60%）"
_GROWTH_RE = re.compile(
    r"从\s*(?P<a>\d+(?:\.\d+)?)\s*(?:涨到|增长到|提升到|降到|变到|到)\s*(?P<b>\d+(?:\.\d+)?)"
    r"[^。\n]{0,16}?(?P<pct>\d+(?:\.\d+)?)\s*%"
)


def safe_eval_arithmetic(expr: str) -> float | None:
    """Strictly evaluates numeric + - * / ** AST expressions without eval()."""
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError:
        return None

    def _visit(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
            return _ALLOWED_UNARY[type(node.op)](_visit(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
            left = _visit(node.left)
            right = _visit(node.right)
            if isinstance(node.op, ast.Div) and abs(right) < 1e-12:
                raise ZeroDivisionError()
            if isinstance(node.op, ast.Pow) and abs(right) > 12:
                raise ValueError("exponent too large")
            return _ALLOWED_BINOPS[type(node.op)](left, right)
        raise ValueError("disallowed ast node")

    try:
        return round(_visit(tree), 4)
    except Exception:
        return None


def verify_numeric_claims(text: str) -> list[dict[str, Any]]:
    """Deterministic Python arithmetic check to catch LLM / copy math errors."""
    checks: list[dict[str, Any]] = []
    raw = str(text or "")

    for m in _EQ_RE.finditer(raw):
        lhs = m.group("lhs")
        claimed = float(m.group("rhs"))
        actual = safe_eval_arithmetic(lhs)
        if actual is None:
            continue
        ok = abs(actual - claimed) <= max(0.05, abs(actual) * 0.01)
        checks.append(
            {
                "expr": f"{lhs.strip()} = {claimed}",
                "expected": actual,
                "claimed": claimed,
                "passed": ok,
                "note": "算术验算一致" if ok else f"算术偏差：计算结果应为 {actual}，原文写为 {claimed}",
            }
        )

    for m in _GROWTH_RE.finditer(raw):
        a = float(m.group("a"))
        b = float(m.group("b"))
        claimed_pct = float(m.group("pct"))
        if abs(a) < 1e-9:
            continue
        actual_pct = round(abs(b - a) / a * 100.0, 2)
        ok = abs(actual_pct - claimed_pct) <= 1.0
        checks.append(
            {
                "expr": f"({b} - {a}) / {a} * 100%",
                "expected": actual_pct,
                "claimed": claimed_pct,
                "passed": ok,
                "note": "增幅验算一致" if ok else f"增幅偏差：实际变化率约 {actual_pct}%，原文写为 {claimed_pct}%",
            }
        )

    return checks


class NoKbFactProvider:
    """Standalone creation FactProvider (knowledgeMode = NONE). Zero KB/RAG dependency, zero web search."""

    def build_facts(self, topic: str, context: dict[str, Any] | None = None) -> FactBundle:
        ctx = context or {}
        clean_topic = str(topic or "").strip() or "未命名知识选题"
        ref_text = str(ctx.get("referenceText") or ctx.get("body") or "").strip()

        warnings: list[str] = []
        facts: list[FactItem] = []

        if ref_text:
            # Split reference text into crisp visual facts
            blocks = [
                re.sub(r"\s+", " ", seg).strip()
                for seg in re.split(r"[\n。！？；;]+", ref_text)
                if len(seg.strip()) >= 6
            ]
            for idx, block in enumerate(blocks[:6], start=1):
                checks = verify_numeric_claims(block)
                failed = [c for c in checks if not c["passed"]]
                tag = "参考文本数值待核对" if failed else "参考文本已核对"
                if failed:
                    warnings.append(f"事实 #{idx} 数值验算异常：{failed[0]['note']}")
                facts.append(
                    FactItem(
                        id=f"fact_ref_{idx}",
                        claim=block[:60],
                        detail=block[:220],
                        evidence_ids=(),
                        citation="用户参考文本",
                        verification_tag=tag,
                        numeric_checks=tuple(checks),
                    )
                )

        if not facts:
            # Pure topic without reference text -> generate structured general-knowledge slots tagged for human check
            warnings.append("当前为独立创作且未提供参考文本，以下要点属于「公开通识/待核实」，请在分镜页人工核对关键数据。")
            templates = [
                (f"先抛出核心反常识问题：{clean_topic}", "用具体场景建立观众代入感，点出常见直觉误区。"),
                (f"拆解「{clean_topic}」背后的关键机制", "提炼 1 个最核心的因果链或结构对比，避免堆砌术语。"),
                ("用可视化对比呈现差异与边界条件", "用具体日常道具演绎常见直觉误区与真实规律之间的因果差异。"),
                ("给出一句可直接执行的行动结论", "收束回开篇问题，留下清晰记忆点。"),
            ]
            for idx, (claim, detail) in enumerate(templates, start=1):
                facts.append(
                    FactItem(
                        id=f"fact_gen_{idx}",
                        claim=claim,
                        detail=detail,
                        evidence_ids=(),
                        citation="",
                        verification_tag="公开通识/待核实",
                    )
                )

        return FactBundle(
            knowledge_mode="NONE",
            topic=clean_topic,
            facts=tuple(facts),
            warnings=tuple(warnings),
            evidence_grade="standalone",
            meta={"hasReferenceText": bool(ref_text)},
        )
