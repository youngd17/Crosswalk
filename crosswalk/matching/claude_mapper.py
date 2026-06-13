from __future__ import annotations

import json
import os
import re
from typing import Any

from crosswalk.models import Control, Mapping, MappingError
from crosswalk.scoring.confidence import confidence_label

try:
    import anthropic
except ImportError:  # pragma: no cover
    anthropic = None


DEFAULT_MODEL = "claude-sonnet-4-20250514"
BATCH_SIZE = 8


def _require_client() -> Any:
    if anthropic is None:
        raise MappingError(
            "Anthropic SDK not installed. Run: pip install 'crosswalk[claude]'"
        )
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise MappingError("ANTHROPIC_API_KEY environment variable is required for Claude mapping")
    return anthropic.Anthropic(api_key=api_key)


def _target_catalog(targets: list[Control], limit: int = 120) -> str:
    lines = []
    for control in targets[:limit]:
        lines.append(
            f"- {control.id}: {control.title} — {control.description[:240]}"
        )
    return "\n".join(lines)


def _extract_json(text: str) -> list[dict[str, Any]]:
    fenced = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    raw = fenced.group(1) if fenced else text.strip()
    start = raw.find("[")
    end = raw.rfind("]")
    if start == -1 or end == -1:
        raise MappingError("Claude response did not contain a JSON array")
    return json.loads(raw[start : end + 1])


def _build_prompt(
    sources: list[Control],
    targets: list[Control],
    source_framework: str,
    target_framework: str,
    direction: str,
) -> str:
    source_lines = [
        f"- {control.id}: {control.title} — {control.description[:240]}"
        for control in sources
    ]
    return f"""You are a GRC framework crosswalk analyst. Map controls from {source_framework} to {target_framework}.

Direction: {direction}
Return ONLY a JSON array. Each item must include:
- source_control_id
- target_control_id
- confidence_score (0-100 integer)
- rationale (short array of strings)

Use the Secure Controls Framework as conceptual guidance: prefer direct control equivalence, flag weak overlaps with lower scores.

Source controls:
{chr(10).join(source_lines)}

Target catalog:
{_target_catalog(targets)}

Rules:
- Include up to 3 target matches per source control when justified.
- Use exact target_control_id values from the target catalog.
- Scores >= 85 only for strong direct equivalence.
"""


def map_controls_with_claude(
    sources: list[Control],
    targets: list[Control],
    direction: str,
    top_n: int = 3,
    min_confidence: float = 0.0,
    model: str = DEFAULT_MODEL,
) -> list[Mapping]:
    if not sources or not targets:
        return []

    client = _require_client()
    target_index = {control.id: control for control in targets}
    target_index.update(
        {control.id.upper(): control for control in targets}
    )
    mappings: list[Mapping] = []

    for start in range(0, len(sources), BATCH_SIZE):
        batch = sources[start : start + BATCH_SIZE]
        prompt = _build_prompt(
            batch,
            targets,
            batch[0].framework,
            targets[0].framework,
            direction,
        )
        response = client.messages.create(
            model=model,
            max_tokens=4096,
            temperature=0,
            messages=[{"role": "user", "content": prompt}],
        )
        text_blocks = [block.text for block in response.content if hasattr(block, "text")]
        records = _extract_json("\n".join(text_blocks))

        for record in records:
            source_id = str(record.get("source_control_id", "")).strip()
            target_id = str(record.get("target_control_id", "")).strip()
            source = next((control for control in batch if control.id == source_id), None)
            target = target_index.get(target_id) or target_index.get(target_id.upper())
            if not source or not target:
                continue

            score = float(record.get("confidence_score", 0))
            if score < min_confidence:
                continue
            rationale = record.get("rationale") or []
            if isinstance(rationale, str):
                rationale = [rationale]

            mappings.append(
                Mapping(
                    source=source,
                    target=target,
                    score=score,
                    label=confidence_label(score),
                    direction=direction,
                    rationale=[str(item) for item in rationale][:5],
                    mapping_source="claude",
                )
            )

    return _dedupe(mappings, top_n)


def map_frameworks_with_claude(
    controls_a: list[Control],
    controls_b: list[Control],
    top_n: int = 3,
    min_confidence: float = 0.0,
    model: str = DEFAULT_MODEL,
) -> tuple[list[Mapping], float, float, list[Control], list[Control]]:
    from crosswalk.matching.matcher import compute_coverage

    mappings_ab = map_controls_with_claude(
        controls_a, controls_b, "A_to_B", top_n, min_confidence, model
    )
    mappings_ba = map_controls_with_claude(
        controls_b, controls_a, "B_to_A", top_n, min_confidence, model
    )
    all_mappings = _dedupe(mappings_ab + mappings_ba, top_n)
    coverage_a, unmapped_a = compute_coverage(controls_a, all_mappings, "A_to_B")
    coverage_b, unmapped_b = compute_coverage(controls_b, all_mappings, "B_to_A")
    return all_mappings, coverage_a, coverage_b, unmapped_a, unmapped_b


def _dedupe(mappings: list[Mapping], top_n: int) -> list[Mapping]:
    grouped: dict[tuple[str, str], list[Mapping]] = {}
    for mapping in mappings:
        grouped.setdefault((mapping.source.id, mapping.direction), []).append(mapping)

    deduped: list[Mapping] = []
    for group in grouped.values():
        group.sort(key=lambda item: (-item.score, item.target.id))
        seen: set[str] = set()
        for mapping in group:
            if mapping.target.id in seen:
                continue
            seen.add(mapping.target.id)
            deduped.append(mapping)
            if len(seen) >= top_n:
                break
    return deduped
