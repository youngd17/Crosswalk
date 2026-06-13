from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from crosswalk.frameworks.registry import FRAMEWORKS
from crosswalk.ingestion.oscal import normalize_control_id
from crosswalk.models import Control, IngestionError

SCF_DESCRIPTION_KEY = "Secure Controls Framework (SCF)\nControl Description"
SCF_DOMAIN_KEY = "SCF Domain"
SCF_CONTROL_KEY = "SCF Control"
SCF_NUMBER_KEY = "SCF #"
SCF_FUNCTION_KEY = "Function Grouping"
SCF_ERL_KEY = "Evidence Request List (ERL) #"


def is_scf_export(payload: Any) -> bool:
    if not isinstance(payload, list) or not payload:
        return False
    first = payload[0]
    return isinstance(first, dict) and SCF_NUMBER_KEY in first


def _flatten_value(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        result: list[str] = []
        for item in value:
            result.extend(_flatten_value(item))
        return result
    text = str(value).strip()
    return [text] if text and text.lower() != "nan" else []


def _known_scf_columns(record: dict[str, Any]) -> dict[str, list[str]]:
    crosswalks: dict[str, list[str]] = {}
    for spec in FRAMEWORKS.values():
        if not spec.scf_column or spec.scf_column not in record:
            continue
        values = _flatten_value(record.get(spec.scf_column))
        if values:
            crosswalks[spec.key] = values

    for key, value in record.items():
        if key in {
            SCF_NUMBER_KEY,
            SCF_DOMAIN_KEY,
            SCF_CONTROL_KEY,
            SCF_DESCRIPTION_KEY,
            SCF_FUNCTION_KEY,
            "UUID",
            "Relative Control Weighting",
            "SCF Control Question",
            "Methods To Comply With SCF Controls",
            "Evidence Request List (ERL) #",
        }:
            continue
        if key.startswith("SP-CMM") or key.startswith("SCRM"):
            continue
        values = _flatten_value(value)
        if not values:
            continue
        if all(re.fullmatch(r"[A-Z0-9.\-]+", v.upper()) for v in values):
            slug = re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_")
            crosswalks[slug] = values
    return crosswalks


def parse_scf_export(path: Path, framework_name: str | None = None) -> list[Control]:
    try:
        with path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
    except json.JSONDecodeError as exc:
        raise IngestionError(
            f"Invalid SCF JSON: {exc.msg}",
            reference=f"{path}:{exc.lineno}",
        ) from exc

    if not is_scf_export(payload):
        raise IngestionError("JSON is not an SCF export document", reference=str(path))

    name = framework_name or "Secure Controls Framework"
    controls: list[Control] = []
    for idx, record in enumerate(payload):
        if not isinstance(record, dict):
            raise IngestionError(
                f"SCF record at index {idx} must be an object",
                reference=f"{path}:record[{idx}]",
            )

        control_id = str(record.get(SCF_NUMBER_KEY) or "").strip()
        if not control_id:
            continue

        title_parts = _flatten_value(record.get(SCF_CONTROL_KEY))
        title = title_parts[0] if title_parts else control_id
        description_parts = _flatten_value(record.get(SCF_DESCRIPTION_KEY))
        description = " ".join(description_parts) if description_parts else title
        category = _flatten_value(record.get(SCF_DOMAIN_KEY))
        category_text = category[0] if category else _flatten_value(record.get(SCF_FUNCTION_KEY))[0:1]
        category_label = category_text[0] if category_text else ""

        crosswalks = _known_scf_columns(record)
        normalized_crosswalks = {
            key: [normalize_control_id(value) for value in values]
            for key, values in crosswalks.items()
        }
        evidence_refs = _flatten_value(record.get(SCF_ERL_KEY))

        controls.append(
            Control(
                id=control_id,
                title=title,
                description=description,
                category=category_label,
                framework=name,
                oscal_id=control_id,
                crosswalks=normalized_crosswalks,
                evidence_refs=evidence_refs,
                metadata={"scf_uuid": record.get("UUID"), "relative_control_weighting": record.get("Relative Control Weighting")},
            )
        )

    if not controls:
        raise IngestionError("No controls found in SCF export", reference=str(path))

    return controls
