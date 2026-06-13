"""Download and prepare bundled framework catalogs."""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path
from typing import Callable

from crosswalk.frameworks.registry import DATA_DIR, get_framework

ProgressCallback = Callable[[str], None] | None

DOWNLOADS = {
    "scf": {
        "url": "https://raw.githubusercontent.com/runyx1325/scf-oscal-catalog-model/main/SCF-OSCAL%20Releases/2022.3/JSON/JSON_Data_SCF%202022.3.json",
        "path": DATA_DIR / "scf" / "scf_2022.3.json",
    },
    "nist_csf": {
        "url": "https://raw.githubusercontent.com/usnistgov/oscal-content/main/nist.gov/CSF/v2.0/json/NIST_CSF_v2.0_catalog.json",
        "path": DATA_DIR / "oscal" / "nist_csf_2.0_catalog.json",
    },
    "nist_800_53": {
        "url": "https://raw.githubusercontent.com/usnistgov/oscal-content/main/nist.gov/SP800-53/rev5/json/NIST_SP-800-53_rev5_catalog.json",
        "path": DATA_DIR / "oscal" / "nist_sp800_53_rev5_catalog.json",
    },
}


def _notify(message: str, callback: ProgressCallback) -> None:
    if callback:
        callback(message)


def download_file(url: str, path: Path, label: str, callback: ProgressCallback = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    _notify(f"Downloading {label}...", callback)
    urllib.request.urlretrieve(url, path)
    return path


def build_scf_derived_catalogs(callback: ProgressCallback = None) -> None:
    scf_path = DOWNLOADS["scf"]["path"]
    if not scf_path.exists():
        return

    scf = json.loads(scf_path.read_text())
    derived_specs = [
        ("HIPAA Security Rule", "2013", "US\nHIPAA", "hipaa", "hipaa_security_rule_catalog.json"),
        ("ISO/IEC 27001", "2022", "ISO\n27001\nv2022", "iso27001", "iso_27001_2022_catalog.json"),
    ]

    for title, version, column, prefix, filename in derived_specs:
        target = DATA_DIR / "oscal" / filename
        if target.exists():
            continue

        ids: dict[str, dict[str, str]] = {}
        for row in scf:
            vals = row.get(column)
            if not vals:
                continue
            if not isinstance(vals, list):
                vals = [vals]
            for val in vals:
                cid = str(val).strip()
                if not cid or cid in ids:
                    continue
                desc = row.get("Secure Controls Framework (SCF)\nControl Description", [""])
                ids[cid] = {
                    "title": cid,
                    "description": (desc[0] if isinstance(desc, list) else str(desc))[:240],
                }

        payload = {
            "catalog": {
                "uuid": f"crosswalk-{prefix}",
                "metadata": {"title": title, "version": version, "oscal-version": "1.1.2"},
                "groups": [
                    {
                        "id": prefix,
                        "title": title,
                        "controls": [
                            {
                                "id": cid,
                                "title": meta["title"],
                                "parts": [{"name": "statement", "prose": meta["description"] or cid}],
                            }
                            for cid, meta in sorted(ids.items())
                        ],
                    }
                ],
            }
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2))
        _notify(f"Prepared {filename}", callback)


def ensure_download(key: str, callback: ProgressCallback = None) -> Path:
    spec = DOWNLOADS[key]
    path = Path(spec["path"])
    if path.exists():
        return path
    download_file(spec["url"], path, key.upper(), callback)
    if key == "scf":
        build_scf_derived_catalogs(callback)
    return path


def ensure_framework(spec, callback: ProgressCallback = None) -> Path:
    if spec.path.exists():
        return spec.path

    if spec.key in DOWNLOADS:
        ensure_download(spec.key, callback)

    if spec.key in {"hipaa", "iso_27001"}:
        ensure_download("scf", callback)
        build_scf_derived_catalogs(callback)

    if not spec.path.exists():
        raise FileNotFoundError(
            f"Framework data for '{spec.key}' is missing at {spec.path}. "
            "Check your network connection and retry."
        )
    return spec.path


def ensure_scf(callback: ProgressCallback = None) -> Path:
    path = ensure_download("scf", callback)
    build_scf_derived_catalogs(callback)
    return path


def ensure_for_run(
    framework_a: str,
    framework_b: str,
    mapping_mode: str,
    callback: ProgressCallback = None,
) -> None:
    for value in (framework_a, framework_b):
        if Path(value).exists():
            continue
        spec = get_framework(value)
        if spec:
            ensure_framework(spec, callback)

    if mapping_mode in {"hybrid", "scf"}:
        ensure_scf(callback)
