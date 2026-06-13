from __future__ import annotations

import numpy as np

from crosswalk.models import Control, Mapping
from crosswalk.scoring.confidence import (
    calibrate_score,
    confidence_label,
    cosine_similarity,
    extract_rationale,
    tfidf_overlap,
)


def _top_matches(
    source: Control,
    targets: list[Control],
    target_embeddings: np.ndarray,
    top_n: int,
    min_confidence: float,
) -> list[tuple[Control, float, list[str]]]:
    if source.embedding is None:
        raise ValueError(f"Source control {source.id} has no embedding")

    scores: list[tuple[Control, float, list[str]]] = []
    for target, target_embedding in zip(targets, target_embeddings):
        semantic = cosine_similarity(source.embedding, target_embedding)
        keyword = tfidf_overlap(source.text, target.text)
        score = calibrate_score(semantic, keyword)
        if score >= min_confidence:
            rationale = extract_rationale(source.text, target.text)
            scores.append((target, score, rationale))

    scores.sort(key=lambda item: item[1], reverse=True)
    return scores[:top_n]


def map_controls(
    sources: list[Control],
    targets: list[Control],
    target_embeddings: np.ndarray,
    direction: str,
    top_n: int = 3,
    min_confidence: float = 0.0,
) -> list[Mapping]:
    mappings: list[Mapping] = []
    for source in sources:
        matches = _top_matches(source, targets, target_embeddings, top_n, min_confidence)
        for target, score, rationale in matches:
            mappings.append(
                Mapping(
                    source=source,
                    target=target,
                    score=score,
                    label=confidence_label(score),
                    direction=direction,
                    rationale=rationale,
                )
            )
    return mappings


def compute_coverage(controls: list[Control], mappings: list[Mapping], direction: str) -> tuple[float, list[Control]]:
    mapped_ids = {
        m.source.id
        for m in mappings
        if m.direction == direction and m.label != "None"
    }
    if not controls:
        return 0.0, []
    unmapped = [c for c in controls if c.id not in mapped_ids]
    coverage = (len(controls) - len(unmapped)) / len(controls) * 100.0
    return coverage, unmapped


def match_frameworks(
    controls_a: list[Control],
    controls_b: list[Control],
    embeddings_a: np.ndarray,
    embeddings_b: np.ndarray,
    top_n: int = 3,
    min_confidence: float = 0.0,
) -> tuple[list[Mapping], float, float, list[Control], list[Control]]:
    for control, embedding in zip(controls_a, embeddings_a):
        control.embedding = embedding
    for control, embedding in zip(controls_b, embeddings_b):
        control.embedding = embedding

    mappings_ab = map_controls(
        controls_a,
        controls_b,
        embeddings_b,
        direction="A_to_B",
        top_n=top_n,
        min_confidence=min_confidence,
    )
    mappings_ba = map_controls(
        controls_b,
        controls_a,
        embeddings_a,
        direction="B_to_A",
        top_n=top_n,
        min_confidence=min_confidence,
    )
    all_mappings = mappings_ab + mappings_ba

    coverage_a, unmapped_a = compute_coverage(controls_a, all_mappings, "A_to_B")
    coverage_b, unmapped_b = compute_coverage(controls_b, all_mappings, "B_to_A")

    return all_mappings, coverage_a, coverage_b, unmapped_a, unmapped_b
