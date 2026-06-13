from __future__ import annotations

from typing import Any

from crosswalk.models import Control, Mapping, MappingResult
from crosswalk.scoring.confidence import confidence_label

REVIEW_THRESHOLD = 85


def mapping_requires_review(mapping: Mapping) -> bool:
    return mapping.score < REVIEW_THRESHOLD or mapping.label in {"Medium", "Low", "None"}


def build_evidence_data(result: MappingResult) -> dict[str, dict[str, Any]]:
    evidence: dict[str, dict[str, Any]] = {}

    def register(control: Control) -> None:
        key = f"{control.framework}::{control.id}"
        if key in evidence:
            return
        evidence[key] = {
            "framework": control.framework,
            "canonical_control_id": control.oscal_id or control.id,
            "control_id": control.id,
            "title": control.title,
            "description": control.description,
            "category": control.category,
            "evidence_request_ids": control.evidence_refs,
            "metadata": control.metadata,
        }

    for mapping in result.mappings:
        register(mapping.source)
        register(mapping.target)
    for control in result.unmapped_a + result.unmapped_b:
        register(control)

    return evidence


def split_deliverables(result: MappingResult) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    deliverables: list[dict[str, Any]] = []
    review_queue: list[dict[str, Any]] = []

    for mapping in result.mappings:
        payload = mapping.to_export_dict()
        payload["review_required"] = mapping_requires_review(mapping)
        payload["recommended_action"] = (
            "Accept as-is"
            if not payload["review_required"]
            else "Manual review required"
        )
        if payload["review_required"]:
            review_queue.append(payload)
        else:
            deliverables.append(payload)

    return deliverables, review_queue


def enrich_result_dict(result: MappingResult) -> dict[str, Any]:
    deliverables, review_queue = split_deliverables(result)
    evidence_data = build_evidence_data(result)
    payload = result.to_dict()
    payload["deliverables"] = deliverables
    payload["review_queue"] = review_queue
    payload["evidence_data"] = evidence_data
    payload["metadata"]["deliverable_count"] = len(deliverables)
    payload["metadata"]["review_queue_count"] = len(review_queue)
    payload["metadata"]["evidence_record_count"] = len(evidence_data)
    return payload
