from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import numpy as np


@dataclass
class Control:
    id: str
    title: str
    description: str
    framework: str
    category: str = ""
    oscal_id: str = ""
    crosswalks: dict[str, list[str]] = field(default_factory=dict)
    evidence_refs: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    embedding: np.ndarray | None = field(default=None, repr=False)

    @property
    def text(self) -> str:
        parts = [self.title, self.description]
        return " ".join(p for p in parts if p).strip()

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "framework": self.framework,
        }
        if self.oscal_id:
            payload["oscal_id"] = self.oscal_id
        if self.crosswalks:
            payload["crosswalks"] = self.crosswalks
        if self.evidence_refs:
            payload["evidence_request_ids"] = self.evidence_refs
        if self.metadata:
            payload["metadata"] = self.metadata
        return payload


@dataclass
class Mapping:
    source: Control
    target: Control
    score: float
    label: str
    direction: str
    rationale: list[str]
    mapping_source: str = "semantic"
    review_required: bool = False

    def to_export_dict(self) -> dict[str, Any]:
        review_required = self.review_required or self.score < 85 or self.label in {
            "Medium",
            "Low",
            "None",
        }
        return {
            "source_framework": self.source.framework,
            "source_control_id": self.source.id,
            "source_canonical_id": self.source.oscal_id or self.source.id,
            "source_control_title": self.source.title,
            "target_framework": self.target.framework,
            "target_control_id": self.target.id,
            "target_canonical_id": self.target.oscal_id or self.target.id,
            "target_control_title": self.target.title,
            "confidence_score": round(self.score),
            "confidence_label": self.label,
            "mapping_direction": self.direction,
            "mapping_source": self.mapping_source,
            "review_required": review_required,
            "recommended_action": "Manual review required" if review_required else "Accept as-is",
            "match_rationale": self.rationale,
            "evidence_request_ids": sorted(
                set(self.source.evidence_refs + self.target.evidence_refs)
            ),
        }


@dataclass
class MappingResult:
    mappings: list[Mapping]
    coverage_a_pct: float
    coverage_b_pct: float
    unmapped_a: list[Control]
    unmapped_b: list[Control]
    framework_a: str
    framework_b: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "metadata": {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "framework_a": self.framework_a,
                "framework_b": self.framework_b,
                "total_mappings": len(self.mappings),
                "coverage_a_pct": round(self.coverage_a_pct, 1),
                "coverage_b_pct": round(self.coverage_b_pct, 1),
                **self.metadata,
            },
            "mappings": [m.to_export_dict() for m in self.mappings],
            "unmapped": {
                "framework_a": [c.to_dict() for c in self.unmapped_a],
                "framework_b": [c.to_dict() for c in self.unmapped_b],
            },
        }


class IngestionError(Exception):
    """Raised when framework input cannot be parsed."""

    def __init__(self, message: str, reference: str | None = None):
        self.reference = reference
        super().__init__(message)


class MappingError(Exception):
    """Raised when the mapping pipeline fails."""
