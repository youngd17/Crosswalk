from __future__ import annotations

import json
import time
from pathlib import Path

from crosswalk.export.writers import write_results
from crosswalk.frameworks.registry import FRAMEWORKS, get_framework
from crosswalk.ingestion.loader import load_framework
from crosswalk.matching.embedder import Embedder
from crosswalk.matching.matcher import match_frameworks
from crosswalk.matching.scf_mapper import map_scf_to_framework, map_via_scf_hub, merge_mappings
from crosswalk.models import Control, IngestionError, MappingError, MappingResult


def _framework_key(path: Path, controls: list[Control]) -> str | None:
    for spec in FRAMEWORKS.values():
        if path.resolve() == spec.path.resolve():
            return spec.key
    for spec in FRAMEWORKS.values():
        if spec.name.lower() in controls[0].framework.lower():
            return spec.key
    return None


def _load_scf_controls(scf_path: Path | None = None, progress_callback=None) -> list[Control]:
    from crosswalk.data.fetch import ensure_scf

    path = scf_path or FRAMEWORKS["scf"].path
    if not path.exists():
        path = ensure_scf(progress_callback)
    return load_framework(path)


def _run_semantic_matching(
    controls_a: list[Control],
    controls_b: list[Control],
    top_n: int,
    min_confidence: float,
    semantic_backend: str,
    progress_callback=None,
) -> tuple[list, float, float, list[Control], list[Control], float, int]:
    if semantic_backend == "claude":
        from crosswalk.matching.claude_mapper import map_frameworks_with_claude

        if progress_callback:
            progress_callback("Mapping with Claude semantic analysis...")
        start = time.perf_counter()
        mappings, coverage_a, coverage_b, unmapped_a, unmapped_b = map_frameworks_with_claude(
            controls_a,
            controls_b,
            top_n=top_n,
            min_confidence=min_confidence,
        )
        elapsed = time.perf_counter() - start
        claude_count = len(mappings)
        return mappings, coverage_a, coverage_b, unmapped_a, unmapped_b, elapsed, claude_count

    if progress_callback:
        progress_callback("Generating local embeddings...")
    embedder = Embedder()
    start = time.perf_counter()
    embeddings_a = embedder.embed_controls(controls_a)
    embeddings_b = embedder.embed_controls(controls_b)
    elapsed = time.perf_counter() - start

    if progress_callback:
        progress_callback("Running local semantic matching...")
    mappings, coverage_a, coverage_b, unmapped_a, unmapped_b = match_frameworks(
        controls_a,
        controls_b,
        embeddings_a,
        embeddings_b,
        top_n=top_n,
        min_confidence=min_confidence,
    )
    return mappings, coverage_a, coverage_b, unmapped_a, unmapped_b, elapsed, 0


def run_mapping_pipeline(
    framework_a_path: Path,
    framework_b_path: Path,
    framework_a_name: str | None = None,
    framework_b_name: str | None = None,
    top_n: int = 3,
    min_confidence: float = 0.0,
    mapping_mode: str = "hybrid",
    semantic_backend: str = "local",
    scf_path: Path | None = None,
    progress_callback=None,
) -> MappingResult:
    framework_a_path = Path(framework_a_path)
    framework_b_path = Path(framework_b_path)

    try:
        if progress_callback:
            progress_callback("Parsing framework A...")
        controls_a = load_framework(framework_a_path, framework_a_name)

        if progress_callback:
            progress_callback("Parsing framework B...")
        controls_b = load_framework(framework_b_path, framework_b_name)
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(str(exc)) from exc

    if not controls_a or not controls_b:
        raise MappingError("Both frameworks must contain at least one control")

    framework_a = controls_a[0].framework
    framework_b = controls_b[0].framework
    key_a = _framework_key(framework_a_path, controls_a)
    key_b = _framework_key(framework_b_path, controls_b)
    semantic_seconds = 0.0
    claude_mappings = 0

    try:
        if mapping_mode in {"scf", "hybrid"}:
            if progress_callback:
                progress_callback("Loading SCF crosswalk data...")
            scf_controls = _load_scf_controls(scf_path, progress_callback)

            if key_a == "scf" and key_b:
                if progress_callback:
                    progress_callback(f"Mapping SCF ↔ {framework_b} via crosswalk...")
                mappings = map_scf_to_framework(
                    scf_controls, controls_b, key_b, scf_on_side_a=True, top_n=top_n, min_confidence=min_confidence
                )
                from crosswalk.matching.matcher import compute_coverage

                coverage_a, unmapped_a = compute_coverage(controls_a, mappings, "A_to_B")
                coverage_b, unmapped_b = compute_coverage(controls_b, mappings, "B_to_A")
            elif key_b == "scf" and key_a:
                if progress_callback:
                    progress_callback(f"Mapping {framework_a} ↔ SCF via crosswalk...")
                mappings = map_scf_to_framework(
                    scf_controls, controls_a, key_a, scf_on_side_a=False, top_n=top_n, min_confidence=min_confidence
                )
                from crosswalk.matching.matcher import compute_coverage

                coverage_a, unmapped_a = compute_coverage(controls_a, mappings, "A_to_B")
                coverage_b, unmapped_b = compute_coverage(controls_b, mappings, "B_to_A")
            elif key_a and key_b:
                if progress_callback:
                    progress_callback("Mapping via SCF authoritative crosswalks...")
                mappings, coverage_a, coverage_b, unmapped_a, unmapped_b = map_via_scf_hub(
                    controls_a,
                    controls_b,
                    scf_controls,
                    key_a,
                    key_b,
                    top_n=top_n,
                    min_confidence=min_confidence,
                )
            else:
                raise MappingError(
                    "SCF mapping requires bundled/known frameworks "
                    "(soc2, nist_csf, nist_800_53, hipaa, iso_27001) or one side set to scf."
                )

            if mapping_mode == "hybrid":
                from crosswalk.matching.matcher import compute_coverage

                mapped_a = {m.source.id for m in mappings if m.direction == "A_to_B"}
                mapped_b = {m.source.id for m in mappings if m.direction == "B_to_A"}
                gap_a = [control for control in controls_a if control.id not in mapped_a]
                gap_b = [control for control in controls_b if control.id not in mapped_b]
                supplemental: list = []

                if gap_a or gap_b:
                    if progress_callback:
                        progress_callback(
                            f"Filling {len(gap_a) + len(gap_b)} gaps with {semantic_backend} semantic matching..."
                        )

                    if semantic_backend == "claude":
                        from crosswalk.matching.claude_mapper import map_controls_with_claude

                        if gap_a:
                            supplemental.extend(
                                map_controls_with_claude(
                                    gap_a, controls_b, "A_to_B", top_n, min_confidence
                                )
                            )
                        if gap_b:
                            supplemental.extend(
                                map_controls_with_claude(
                                    gap_b, controls_a, "B_to_A", top_n, min_confidence
                                )
                            )
                        claude_mappings = len(supplemental)
                    else:
                        start = time.perf_counter()
                        embedder = Embedder()
                        embeddings_a = embedder.embed_controls(controls_a)
                        embeddings_b = embedder.embed_controls(controls_b)
                        semantic_seconds = time.perf_counter() - start
                        semantic, _, _, _, _ = match_frameworks(
                            controls_a,
                            controls_b,
                            embeddings_a,
                            embeddings_b,
                            top_n=top_n,
                            min_confidence=min_confidence,
                        )
                        supplemental = [
                            m
                            for m in semantic
                            if (m.direction == "A_to_B" and m.source.id not in mapped_a)
                            or (m.direction == "B_to_A" and m.source.id not in mapped_b)
                        ]

                    if supplemental:
                        mappings = merge_mappings(mappings, supplemental, top_n)

                coverage_a, unmapped_a = compute_coverage(controls_a, mappings, "A_to_B")
                coverage_b, unmapped_b = compute_coverage(controls_b, mappings, "B_to_A")
        else:
            mappings, coverage_a, coverage_b, unmapped_a, unmapped_b, semantic_seconds, claude_mappings = _run_semantic_matching(
                controls_a,
                controls_b,
                top_n,
                min_confidence,
                semantic_backend,
                progress_callback,
            )
    except MappingError:
        raise
    except Exception as exc:
        raise MappingError(f"Mapping failed: {exc}") from exc

    scf_mappings = sum(1 for m in mappings if m.mapping_source == "scf")
    semantic_mappings = sum(1 for m in mappings if m.mapping_source == "semantic")
    review_queue_count = sum(1 for m in mappings if m.to_export_dict()["review_required"])
    deliverable_count = len(mappings) - review_queue_count

    return MappingResult(
        mappings=mappings,
        coverage_a_pct=coverage_a,
        coverage_b_pct=coverage_b,
        unmapped_a=unmapped_a,
        unmapped_b=unmapped_b,
        framework_a=framework_a,
        framework_b=framework_b,
        metadata={
            "controls_a": len(controls_a),
            "controls_b": len(controls_b),
            "top_n": top_n,
            "min_confidence": min_confidence,
            "mapping_mode": mapping_mode,
            "semantic_backend": semantic_backend,
            "semantic_seconds": round(semantic_seconds, 2),
            "scf_authoritative_mappings": scf_mappings,
            "semantic_mappings": semantic_mappings,
            "claude_mappings": claude_mappings,
            "review_queue_count": review_queue_count,
            "deliverable_count": deliverable_count,
            "input_format_a": detect_format_label(framework_a_path),
            "input_format_b": detect_format_label(framework_b_path),
        },
    )


def detect_format_label(path: Path) -> str:
    from crosswalk.ingestion.loader import detect_format

    return detect_format(path)


def run_and_export(
    framework_a_path: Path,
    framework_b_path: Path,
    output_dir: Path,
    output_format: str = "both",
    top_n: int = 3,
    min_confidence: float = 0.0,
    mapping_mode: str = "hybrid",
    semantic_backend: str = "local",
    scf_path: Path | None = None,
    progress_callback=None,
) -> tuple[MappingResult, list[Path]]:
    result = run_mapping_pipeline(
        framework_a_path=framework_a_path,
        framework_b_path=framework_b_path,
        top_n=top_n,
        min_confidence=min_confidence,
        mapping_mode=mapping_mode,
        semantic_backend=semantic_backend,
        scf_path=scf_path,
        progress_callback=progress_callback,
    )

    formats = [output_format] if output_format != "both" else ["both"]
    paths = write_results(result, output_dir, formats)
    return result, paths
