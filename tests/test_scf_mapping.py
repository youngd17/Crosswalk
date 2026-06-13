from __future__ import annotations

import json
from pathlib import Path

import pytest

from crosswalk.ingestion.oscal import parse_oscal_catalog
from crosswalk.ingestion.scf import parse_scf_export
from crosswalk.matching.scf_mapper import map_via_scf_hub

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@pytest.mark.skipif(
    not (DATA_DIR / "scf" / "scf_2022.3.json").exists(),
    reason="SCF export not downloaded",
)
def test_scf_hub_maps_soc2_to_nist_csf():
    scf_controls = parse_scf_export(DATA_DIR / "scf" / "scf_2022.3.json")
    soc2_controls = parse_oscal_catalog(DATA_DIR / "oscal" / "soc2_tsc_2017_catalog.json")
    nist_controls = parse_oscal_catalog(DATA_DIR / "oscal" / "nist_csf_2.0_catalog.json")

    mappings, coverage_a, coverage_b, _, _ = map_via_scf_hub(
        soc2_controls,
        nist_controls,
        scf_controls,
        "soc2",
        "nist_csf",
        top_n=3,
        min_confidence=0,
    )

    assert mappings
    assert all(m.mapping_source == "scf" for m in mappings)
    assert coverage_a > 40
    assert coverage_b > 10
