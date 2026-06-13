from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from crosswalk.models import Control, IngestionError


def is_oscal_catalog(payload: dict[str, Any]) -> bool:
    return isinstance(payload.get("catalog"), dict)


def _flatten_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return " ".join(_flatten_text(item) for item in value).strip()
    return str(value).strip()


def _extract_prose(control: dict[str, Any]) -> str:
    chunks: list[str] = []
    for part in control.get("parts") or []:
        prose = part.get("prose")
        if prose:
            chunks.append(prose.strip())
        for nested in part.get("parts") or []:
            nested_prose = nested.get("prose")
            if nested_prose:
                chunks.append(nested_prose.strip())
    return " ".join(chunks).strip()


def _control_title(control: dict[str, Any]) -> str:
    title = _flatten_text(control.get("title"))
    if title and title != control.get("id"):
        return title
    prose = _extract_prose(control)
    if prose:
        return prose.split(".")[0][:120]
    return str(control.get("id", ""))


def _walk_controls(
    groups: list[dict[str, Any]],
    framework_name: str,
    category: str = "",
) -> list[Control]:
    controls: list[Control] = []
    for group in groups or []:
        group_title = _flatten_text(group.get("title")) or category
        for control in group.get("controls") or []:
            controls.extend(
                _control_to_models(control, framework_name, group_title)
            )
        controls.extend(
            _walk_controls(group.get("groups") or [], framework_name, group_title)
        )
    return controls


def _control_to_models(
    control: dict[str, Any],
    framework_name: str,
    category: str,
) -> list[Control]:
    control_id = str(control.get("id") or "").strip()
    if not control_id:
        return []

    title = _control_title(control)
    description = _extract_prose(control)
    if not description:
        description = title

    nested = control.get("controls") or []
    if nested and not description and title == control_id:
        description = _flatten_text(nested[0].get("title"))

    result = [
        Control(
            id=control_id,
            title=title,
            description=description,
            category=category,
            framework=framework_name,
            oscal_id=control_id,
        )
    ]
    for child in nested:
        result.extend(_control_to_models(child, framework_name, category))
    return result


def parse_oscal_catalog(path: Path, framework_name: str | None = None) -> list[Control]:
    try:
        with path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
    except json.JSONDecodeError as exc:
        raise IngestionError(
            f"Invalid OSCAL JSON: {exc.msg}",
            reference=f"{path}:{exc.lineno}",
        ) from exc

    if not is_oscal_catalog(payload):
        raise IngestionError("JSON is not an OSCAL catalog document", reference=str(path))

    catalog = payload["catalog"]
    metadata = catalog.get("metadata") or {}
    meta_title = _flatten_text(metadata.get("title"))
    version = _flatten_text(metadata.get("version"))
    if meta_title:
        name = f"{meta_title} {version}".strip() if version else meta_title
    else:
        name = framework_name or path.stem.replace("_", " ")

    controls = _walk_controls(catalog.get("groups") or [], name)
    top_level = catalog.get("controls") or []
    for control in top_level:
        controls.extend(_control_to_models(control, name, ""))

    if not controls:
        raise IngestionError("No controls found in OSCAL catalog", reference=str(path))

    return controls


def normalize_control_id(control_id: str) -> str:
    match = re.match(r"^([A-Z]{2})\.([A-Z]{2})-(\d+)$", control_id.strip().upper())
    if not match:
        return control_id.strip().upper()
    return f"{match.group(1)}.{match.group(2)}-{int(match.group(3))}"


def build_control_index(controls: list[Control]) -> dict[str, Control]:
    index: dict[str, Control] = {}
    for control in controls:
        index[control.id] = control
        index[normalize_control_id(control.id)] = control
        if control.oscal_id:
            index[normalize_control_id(control.oscal_id)] = control
    return index
