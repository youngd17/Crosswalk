from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from crosswalk.data.fetch import ensure_download, ensure_for_run
from crosswalk.frameworks.registry import DATA_DIR


def test_ensure_download_skips_when_present(tmp_path, monkeypatch):
    target = tmp_path / "scf.json"
    target.write_text("[]")
    monkeypatch.setattr(
        "crosswalk.data.fetch.DOWNLOADS",
        {
            "scf": {
                "url": "https://example.com/scf.json",
                "path": target,
            }
        },
    )

    with patch("crosswalk.data.fetch.urllib.request.urlretrieve") as mock_retrieve:
        path = ensure_download("scf")
        mock_retrieve.assert_not_called()

    assert path == target


def test_ensure_for_run_downloads_scf_in_hybrid_mode(monkeypatch):
    calls: list[str] = []

    monkeypatch.setattr(
        "crosswalk.data.fetch.ensure_scf",
        lambda callback=None: calls.append("scf") or DATA_DIR / "scf" / "scf_2022.3.json",
    )
    monkeypatch.setattr(
        "crosswalk.data.fetch.ensure_framework",
        lambda spec, callback=None: calls.append(spec.key) or spec.path,
    )

    ensure_for_run("soc2", "nist_csf", "hybrid")
    assert "scf" in calls


def test_ensure_for_run_skips_scf_in_semantic_mode(monkeypatch):
    calls: list[str] = []

    monkeypatch.setattr(
        "crosswalk.data.fetch.ensure_scf",
        lambda callback=None: calls.append("scf"),
    )
    monkeypatch.setattr(
        "crosswalk.data.fetch.ensure_framework",
        lambda spec, callback=None: spec.path,
    )

    ensure_for_run("soc2", "nist_csf", "semantic")
    assert "scf" not in calls
