from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

KnowledgeMode = Literal["NONE", "KB"]


@dataclass(frozen=True)
class FactItem:
    id: str
    claim: str
    detail: str = ""
    evidence_ids: tuple[str, ...] = ()
    citation: str = ""
    verification_tag: str = "参考文本已核对"
    numeric_checks: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "claim": self.claim,
            "detail": self.detail,
            "evidenceIds": list(self.evidence_ids),
            "citation": self.citation,
            "verificationTag": self.verification_tag,
            "numericChecks": list(self.numeric_checks),
        }


@dataclass(frozen=True)
class FactBundle:
    knowledge_mode: KnowledgeMode
    topic: str
    facts: tuple[FactItem, ...]
    warnings: tuple[str, ...] = ()
    evidence_grade: str = "none"
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "knowledgeMode": self.knowledge_mode,
            "topic": self.topic,
            "facts": [f.to_dict() for f in self.facts],
            "warnings": list(self.warnings),
            "evidenceGrade": self.evidence_grade,
            "meta": dict(self.meta),
        }


class FactProvider(Protocol):
    """Dependency-inversion boundary: video engine ONLY depends on this contract."""

    def build_facts(self, topic: str, context: dict[str, Any] | None = None) -> FactBundle:
        ...
