from __future__ import annotations

import json
from pathlib import Path

import pytest

from crosswalk.ingestion.loader import detect_format, load_framework, parse_csv, parse_json
from crosswalk.ingestion.oscal import normalize_control_id, parse_oscal_catalog
from crosswalk.ingestion.scf import parse_scf_export
from crosswalk.models import IngestionError
from crosswalk.scoring.confidence import calibrate_score, confidence_label, extract_rationale
from crosswalk.matching.matcher import match_frameworks
from crosswalk.matching.embedder import Embedder
from crosswalk.pipeline import run_mapping_pipeline
from crosswalk.export.writers import write_results

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
OSCAL_DIR = DATA_DIR / "oscal"
SCF_DIR = DATA_DIR / "scf"


def test_confidence_labels():
    assert confidence_label(90) == "High"
    assert confidence_label(70) == "Medium"
    assert confidence_label(45) == "Low"
    assert confidence_label(10) == "None"


def test_calibrate_score_bounds():
    assert 0 <= calibrate_score(0.0, 0.0) <= 100
    assert calibrate_score(0.95, 0.95) >= 85


def test_extract_rationale_finds_shared_terms():
    rationale = extract_rationale(
        "Logical access controls protect authentication and identity management",
        "Identities and credentials are managed for authentication",
    )
    assert rationale
    assert any("authentication" in term or "identity" in term or "credentials" in term for term in rationale)


def test_normalize_control_id():
    assert normalize_control_id("DE.AE-01") == "DE.AE-1"
    assert normalize_control_id("de.ae-1") == "DE.AE-1"


def test_parse_json_controls(tmp_path: Path):
    payload = {
        "framework": "Test Framework",
        "controls": [
            {"id": "T1", "title": "Test Control", "description": "A sample control description."}
        ],
    }
    path = tmp_path / "framework.json"
    path.write_text(json.dumps(payload))
    controls = parse_json(path, "Fallback")
    assert len(controls) == 1
    assert controls[0].id == "T1"
    assert controls[0].framework == "Test Framework"


def test_parse_csv_controls(tmp_path: Path):
    path = tmp_path / "framework.csv"
    path.write_text("id,title,description,category\nC1,Access,Manage access,Security\n")
    controls = parse_csv(path, "CSV Framework")
    assert controls[0].id == "C1"
    assert controls[0].framework == "CSV Framework"


def test_malformed_json_raises_ingestion_error(tmp_path: Path):
    path = tmp_path / "bad.json"
    path.write_text("{not valid json")
    with pytest.raises(IngestionError):
        load_framework(path)


def test_oscal_catalog_loads():
    path = OSCAL_DIR / "nist_csf_2.0_catalog.json"
    if not path.exists():
        pytest.skip("OSCAL catalog not downloaded")
    controls = parse_oscal_catalog(path)
    assert len(controls) >= 100
    assert any(c.id.startswith("GV.") or c.id.startswith("ID.") for c in controls)
    assert detect_format(path) == "oscal"


def test_soc2_oscal_catalog_loads():
    path = OSCAL_DIR / "soc2_tsc_2017_catalog.json"
    controls = parse_oscal_catalog(path)
    assert len(controls) >= 40
    assert controls[0].oscal_id


def test_scf_export_loads():
    path = SCF_DIR / "scf_2022.3.json"
    if not path.exists():
        pytest.skip("SCF export not downloaded")
    controls = parse_scf_export(path)
    assert len(controls) >= 500
    assert controls[0].crosswalks
    assert detect_format(path) == "scf"


@pytest.mark.slow
def test_match_frameworks_bidirectional():
    controls_a = parse_oscal_catalog(OSCAL_DIR / "soc2_tsc_2017_catalog.json")[:5]
    csf_path = OSCAL_DIR / "nist_csf_2.0_catalog.json"
    if not csf_path.exists():
        pytest.skip("OSCAL catalog not downloaded")
    controls_b = parse_oscal_catalog(csf_path)[:5]
    embedder = Embedder()
    embeddings_a = embedder.embed_controls(controls_a)
    embeddings_b = embedder.embed_controls(controls_b)

    mappings, coverage_a, coverage_b, _, _ = match_frameworks(
        controls_a,
        controls_b,
        embeddings_a,
        embeddings_b,
        top_n=2,
        min_confidence=0,
    )

    directions = {m.direction for m in mappings}
    assert "A_to_B" in directions
    assert "B_to_A" in directions
    assert all(0 <= m.score <= 100 for m in mappings)


@pytest.mark.slow
def test_hybrid_scf_pipeline(tmp_path: Path):
    scf_path = SCF_DIR / "scf_2022.3.json"
    if not scf_path.exists():
        pytest.skip("SCF export not downloaded")

    result = run_mapping_pipeline(
        framework_a_path=OSCAL_DIR / "soc2_tsc_2017_catalog.json",
        framework_b_path=OSCAL_DIR / "nist_csf_2.0_catalog.json",
        top_n=3,
        min_confidence=0,
        mapping_mode="hybrid",
    )
    assert result.mappings
    assert result.metadata["scf_authoritative_mappings"] > 0
    assert result.coverage_a_pct > 50

    written = write_results(result, tmp_path, ["both"])
    assert len(written) == 2
    payload = json.loads(next(p for p in written if p.suffix == ".json").read_text())
    assert payload["metadata"]["mapping_mode"] == "hybrid"


@pytest.mark.slow
def test_scf_only_pipeline(tmp_path: Path):
    scf_path = SCF_DIR / "scf_2022.3.json"
    if not scf_path.exists():
        pytest.skip("SCF export not downloaded")

    result = run_mapping_pipeline(
        framework_a_path=OSCAL_DIR / "soc2_tsc_2017_catalog.json",
        framework_b_path=OSCAL_DIR / "nist_csf_2.0_catalog.json",
        mapping_mode="scf",
        top_n=3,
        min_confidence=0,
    )
    assert all(m.mapping_source == "scf" for m in result.mappings)
