from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from crosswalk.export.deliverables import enrich_result_dict, mapping_requires_review
from crosswalk.ingestion.loader import detect_format, load_framework
from crosswalk.ingestion.spreadsheet import parse_excel
from crosswalk.models import Control, Mapping, MappingResult
from crosswalk.pipeline import run_mapping_pipeline

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_excel_rcm_ingestion(tmp_path: Path):
    path = tmp_path / "rcm.xlsx"
    pd.DataFrame(
        [
            {
                "Control ID": "RCM-01",
                "Control Title": "Access Management",
                "Description": "Manage logical access to systems.",
                "Domain": "Access Control",
                "Evidence Request List (ERL) #": "E-001, E-002",
            }
        ]
    ).to_excel(path, index=False)

    assert detect_format(path) == "excel"
    controls = parse_excel(path, "Client RCM")
    assert controls[0].id == "RCM-01"
    assert controls[0].evidence_refs == ["E-001", "E-002"]


def test_deliverables_split_and_evidence():
    source = Control(id="A1", title="Source", description="Source desc", framework="A")
    target = Control(id="B1", title="Target", description="Target desc", framework="B", evidence_refs=["E-1"])
    high = Mapping(source, target, 92, "High", "A_to_B", ["direct"], mapping_source="scf")
    low = Mapping(source, target, 45, "Low", "A_to_B", ["weak"], mapping_source="semantic")

    result = MappingResult(
        mappings=[high, low],
        coverage_a_pct=100,
        coverage_b_pct=100,
        unmapped_a=[],
        unmapped_b=[],
        framework_a="A",
        framework_b="B",
    )
    payload = enrich_result_dict(result)

    assert len(payload["deliverables"]) == 1
    assert len(payload["review_queue"]) == 1
    assert payload["evidence_data"]
    assert not mapping_requires_review(high)
    assert mapping_requires_review(low)


@pytest.mark.skipif(
    not (DATA_DIR / "scf" / "scf_2022.3.json").exists(),
    reason="SCF export not downloaded",
)
def test_scf_controls_include_evidence_refs():
    controls = load_framework(DATA_DIR / "scf" / "scf_2022.3.json")
    assert any(control.evidence_refs for control in controls)


@pytest.mark.skipif(
    not (DATA_DIR / "oscal" / "hipaa_security_rule_catalog.json").exists(),
    reason="HIPAA catalog not built",
)
def test_hipaa_catalog_available():
    controls = load_framework(DATA_DIR / "oscal" / "hipaa_security_rule_catalog.json")
    assert len(controls) >= 100
