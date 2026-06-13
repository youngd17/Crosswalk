from __future__ import annotations

from crosswalk.frameworks.registry import FRAMEWORKS, get_framework
from crosswalk.ingestion.oscal import build_control_index, normalize_control_id
from crosswalk.matching.matcher import compute_coverage
from crosswalk.models import Control, Mapping


SCF_AUTHORITATIVE_SCORE = 95.0


def _resolve_framework_key(framework_name: str, path_hint: str | None = None) -> str | None:
    if path_hint:
        spec = get_framework(path_hint)
        if spec:
            return spec.key
    for spec in FRAMEWORKS.values():
        if spec.name.lower() in framework_name.lower():
            return spec.key
    return None


def _lookup_target(
    target_ids: list[str],
    target_index: dict[str, Control],
) -> list[Control]:
    matches: list[Control] = []
    seen: set[str] = set()
    for target_id in target_ids:
        for candidate in (
            target_id,
            normalize_control_id(target_id),
            target_id.upper(),
        ):
            control = target_index.get(candidate)
            if control and control.id not in seen:
                matches.append(control)
                seen.add(control.id)
                break
    return matches


def map_via_scf_hub(
    controls_a: list[Control],
    controls_b: list[Control],
    scf_controls: list[Control],
    framework_a_key: str,
    framework_b_key: str,
    top_n: int = 3,
    min_confidence: float = 0.0,
) -> tuple[list[Mapping], float, float, list[Control], list[Control]]:
    index_b = build_control_index(controls_b)
    index_a = build_control_index(controls_a)

    mappings_ab: list[Mapping] = []
    mappings_ba: list[Mapping] = []

    for scf_control in scf_controls:
        refs_a = scf_control.crosswalks.get(framework_a_key, [])
        refs_b = scf_control.crosswalks.get(framework_b_key, [])
        if not refs_a or not refs_b:
            continue

        sources = _lookup_target(refs_a, index_a)
        targets = _lookup_target(refs_b, index_b)
        if not sources or not targets:
            continue

        for source in sources:
            for target in targets[:top_n]:
                mapping = Mapping(
                    source=source,
                    target=target,
                    score=SCF_AUTHORITATIVE_SCORE,
                    label="High",
                    direction="A_to_B",
                    rationale=[f"SCF {scf_control.id}", "authoritative crosswalk"],
                    mapping_source="scf",
                )
                if mapping.score >= min_confidence:
                    mappings_ab.append(mapping)

        for source in targets:
            for target in sources[:top_n]:
                mapping = Mapping(
                    source=source,
                    target=target,
                    score=SCF_AUTHORITATIVE_SCORE,
                    label="High",
                    direction="B_to_A",
                    rationale=[f"SCF {scf_control.id}", "authoritative crosswalk"],
                    mapping_source="scf",
                )
                if mapping.score >= min_confidence:
                    mappings_ba.append(mapping)

    mappings_ab = _dedupe_mappings(mappings_ab, top_n)
    mappings_ba = _dedupe_mappings(mappings_ba, top_n)
    all_mappings = mappings_ab + mappings_ba

    coverage_a, unmapped_a = compute_coverage(controls_a, all_mappings, "A_to_B")
    coverage_b, unmapped_b = compute_coverage(controls_b, all_mappings, "B_to_A")
    return all_mappings, coverage_a, coverage_b, unmapped_a, unmapped_b


def map_direct_scf_crosswalk(
    scf_controls: list[Control],
    target_controls: list[Control],
    target_framework_key: str,
    direction: str,
    top_n: int = 3,
    min_confidence: float = 0.0,
) -> list[Mapping]:
    target_index = build_control_index(target_controls)
    mappings: list[Mapping] = []

    for scf_control in scf_controls:
        refs = scf_control.crosswalks.get(target_framework_key, [])
        targets = _lookup_target(refs, target_index)
        if not targets:
            continue

        for target in targets[:top_n]:
            if direction == "A_to_B":
                source, mapped_target = scf_control, target
            else:
                source, mapped_target = target, scf_control
            mapping = Mapping(
                source=source,
                target=mapped_target,
                score=SCF_AUTHORITATIVE_SCORE,
                label="High",
                direction=direction,
                rationale=[target_framework_key, f"SCF {scf_control.id}"],
                mapping_source="scf",
            )
            if mapping.score >= min_confidence:
                mappings.append(mapping)

    return _dedupe_mappings(mappings, top_n)


def map_scf_to_framework(
    scf_controls: list[Control],
    other_controls: list[Control],
    other_framework_key: str,
    scf_on_side_a: bool,
    top_n: int = 3,
    min_confidence: float = 0.0,
) -> list[Mapping]:
    if scf_on_side_a:
        ab = map_direct_scf_crosswalk(
            scf_controls, other_controls, other_framework_key, "A_to_B", top_n, min_confidence
        )
        ba = map_direct_scf_crosswalk(
            scf_controls, other_controls, other_framework_key, "B_to_A", top_n, min_confidence
        )
    else:
        ab = map_direct_scf_crosswalk(
            scf_controls, other_controls, other_framework_key, "B_to_A", top_n, min_confidence
        )
        ba = map_direct_scf_crosswalk(
            scf_controls, other_controls, other_framework_key, "A_to_B", top_n, min_confidence
        )
    return merge_mappings(ab, ba, top_n)


def _dedupe_mappings(mappings: list[Mapping], top_n: int) -> list[Mapping]:
    grouped: dict[tuple[str, str], list[Mapping]] = {}
    for mapping in mappings:
        key = (mapping.source.id, mapping.direction)
        grouped.setdefault(key, []).append(mapping)

    deduped: list[Mapping] = []
    for group in grouped.values():
        group.sort(key=lambda item: (-item.score, item.target.id))
        seen_targets: set[str] = set()
        for mapping in group:
            if mapping.target.id in seen_targets:
                continue
            seen_targets.add(mapping.target.id)
            deduped.append(mapping)
            if len(seen_targets) >= top_n:
                break
    return deduped


def merge_mappings(
    primary: list[Mapping],
    supplemental: list[Mapping],
    top_n: int,
) -> list[Mapping]:
    combined = primary + supplemental
    return _dedupe_mappings(combined, top_n)
