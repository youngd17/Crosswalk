from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"


@dataclass(frozen=True)
class FrameworkSpec:
    key: str
    name: str
    path: Path
    format: str  # oscal, scf, legacy
    scf_column: str | None = None
    aliases: tuple[str, ...] = ()


FRAMEWORKS: dict[str, FrameworkSpec] = {
    "scf": FrameworkSpec(
        key="scf",
        name="Secure Controls Framework 2022.3",
        path=DATA_DIR / "scf" / "scf_2022.3.json",
        format="scf",
        aliases=("scf", "scf_2022.3", "secure_controls_framework"),
    ),
    "nist_csf": FrameworkSpec(
        key="nist_csf",
        name="NIST CSF 2.0",
        path=DATA_DIR / "oscal" / "nist_csf_2.0_catalog.json",
        format="oscal",
        scf_column="NIST\nCSF\nv1.1",
        aliases=("nist_csf", "nist_csf_2.0", "csf", "csf_2.0", "nist_csf_2_0"),
    ),
    "soc2": FrameworkSpec(
        key="soc2",
        name="SOC 2 TSC 2017",
        path=DATA_DIR / "oscal" / "soc2_tsc_2017_catalog.json",
        format="oscal",
        scf_column="AICPA\nTSC 2017\n(SOC 2)",
        aliases=("soc2", "soc2_tsc_2017", "soc_2", "aicpa_tsc"),
    ),
    "nist_800_53": FrameworkSpec(
        key="nist_800_53",
        name="NIST SP 800-53 Rev 5",
        path=DATA_DIR / "oscal" / "nist_sp800_53_rev5_catalog.json",
        format="oscal",
        scf_column="NIST\n800-53\nrev5",
        aliases=("nist_800_53", "800_53", "sp800_53", "nist_sp800_53_rev5"),
    ),
    "hipaa": FrameworkSpec(
        key="hipaa",
        name="HIPAA Security Rule",
        path=DATA_DIR / "oscal" / "hipaa_security_rule_catalog.json",
        format="oscal",
        scf_column="US\nHIPAA",
        aliases=("hipaa", "us_hipaa", "hipaa_security"),
    ),
    "iso_27001": FrameworkSpec(
        key="iso_27001",
        name="ISO/IEC 27001:2022",
        path=DATA_DIR / "oscal" / "iso_27001_2022_catalog.json",
        format="oscal",
        scf_column="ISO\n27001\nv2022",
        aliases=("iso_27001", "iso27001", "iso_27001_2022"),
    ),
}


def get_framework(key: str) -> FrameworkSpec | None:
    normalized = key.lower().replace(" ", "_").replace("-", "_")
    if normalized in FRAMEWORKS:
        return FRAMEWORKS[normalized]
    for spec in FRAMEWORKS.values():
        if normalized in spec.aliases:
            return spec
    return None


def resolve_framework_path(value: str) -> Path:
    path = Path(value)
    if path.exists():
        return path

    spec = get_framework(value)
    if spec and spec.path.exists():
        return spec.path

    bundled_direct = DATA_DIR / value
    if bundled_direct.exists():
        return bundled_direct

    legacy = DATA_DIR / f"{value.replace('-', '_')}.json"
    if legacy.exists():
        return legacy

    return spec.path if spec else path
