from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pdfplumber

from crosswalk.ingestion.oscal import is_oscal_catalog, parse_oscal_catalog
from crosswalk.ingestion.spreadsheet import parse_excel, parse_spreadsheet_dataframe
from crosswalk.ingestion.scf import is_scf_export, parse_scf_export
from crosswalk.models import Control, IngestionError

CONTROL_ID_PATTERNS = [
    re.compile(r"\b(CC\d+(?:\.\d+)?)\b"),
    re.compile(r"\b([A-Z]{2}\.[A-Z]{2}-\d+)\b"),
    re.compile(r"\b(GV\.[A-Z]{2}-\d+)\b"),
    re.compile(r"\b(GOV-\d+)\b"),
    re.compile(r"\b(\d+(?:\.\d+)+)\b"),
]


def detect_format(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return _detect_json_format(path)
    if suffix in {".csv", ".tsv"}:
        return "csv"
    if suffix in {".xlsx", ".xls", ".xlsm"}:
        return "excel"
    if suffix == ".pdf":
        return "pdf"
    raise IngestionError(f"Unsupported file format: {suffix}", reference=str(path))


def _detect_json_format(path: Path) -> str:
    try:
        with path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
    except json.JSONDecodeError as exc:
        raise IngestionError(
            f"Invalid JSON: {exc.msg}",
            reference=f"{path}:{exc.lineno}",
        ) from exc

    if isinstance(payload, dict) and is_oscal_catalog(payload):
        return "oscal"
    if is_scf_export(payload):
        return "scf"
    return "json"


def load_framework(path: Path, framework_name: str | None = None) -> list[Control]:
    path = Path(path)
    if not path.exists():
        raise IngestionError(f"File not found: {path}", reference=str(path))

    fmt = detect_format(path)
    name = framework_name or path.stem.replace("_", " ")

    if fmt == "oscal":
        return parse_oscal_catalog(path, name)
    if fmt == "scf":
        return parse_scf_export(path, name)
    if fmt == "excel":
        return parse_excel(path, name)
    if fmt == "json":
        return parse_json(path, name)
    if fmt == "csv":
        return parse_csv(path, name)
    return parse_pdf(path, name)


def parse_json(path: Path, framework_name: str) -> list[Control]:
    try:
        with path.open(encoding="utf-8") as f:
            payload = json.load(f)
    except json.JSONDecodeError as exc:
        raise IngestionError(
            f"Invalid JSON: {exc.msg}",
            reference=f"{path}:{exc.lineno}",
        ) from exc

    if isinstance(payload, dict):
        if "controls" in payload:
            records = payload["controls"]
            framework_name = payload.get("framework", framework_name)
        else:
            records = [payload]
    elif isinstance(payload, list):
        records = payload
    else:
        raise IngestionError("JSON must be an object or array of controls", reference=str(path))

    controls: list[Control] = []
    for idx, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            raise IngestionError(
                f"Control at index {idx - 1} must be an object",
                reference=f"{path}:record[{idx - 1}]",
            )
        control_id = str(record.get("id") or record.get("control_id") or "").strip()
        title = str(record.get("title") or record.get("name") or "").strip()
        description = str(record.get("description") or record.get("text") or "").strip()
        category = str(record.get("category") or record.get("function") or "").strip()

        if not control_id:
            raise IngestionError(
                "Control missing required field 'id'",
                reference=f"{path}:record[{idx - 1}]",
            )
        if not title and not description:
            raise IngestionError(
                f"Control {control_id} missing title and description",
                reference=f"{path}:record[{idx - 1}]",
            )

        controls.append(
            Control(
                id=control_id,
                title=title or control_id,
                description=description,
                category=category,
                framework=framework_name,
            )
        )

    if not controls:
        raise IngestionError("No controls found in JSON file", reference=str(path))

    return controls


def parse_csv(
    path: Path,
    framework_name: str,
    id_col: str = "id",
    title_col: str = "title",
    description_col: str = "description",
    category_col: str = "category",
) -> list[Control]:
    try:
        df = pd.read_csv(path)
    except Exception as exc:
        raise IngestionError(f"Failed to read CSV: {exc}", reference=str(path)) from exc

    return parse_spreadsheet_dataframe(df, framework_name, str(path))


def _extract_control_id(line: str) -> str | None:
    for pattern in CONTROL_ID_PATTERNS:
        match = pattern.search(line)
        if match:
            return match.group(1)
    return None


def parse_pdf(path: Path, framework_name: str) -> list[Control]:
    controls: list[Control] = []
    current_id: str | None = None
    current_title = ""
    current_lines: list[str] = []
    current_category = ""

    try:
        with pdfplumber.open(path) as pdf:
            for page_num, page in enumerate(pdf.pages, start=1):
                text = page.extract_text() or ""
                for raw_line in text.splitlines():
                    line = raw_line.strip()
                    if not line:
                        continue

                    control_id = _extract_control_id(line)
                    if control_id and (
                        line.startswith(control_id)
                        or re.match(rf"^{re.escape(control_id)}\s", line)
                    ):
                        if current_id:
                            controls.append(
                                _build_pdf_control(
                                    current_id,
                                    current_title,
                                    current_lines,
                                    current_category,
                                    framework_name,
                                )
                            )
                        current_id = control_id
                        remainder = line[len(control_id) :].strip(" :-–—")
                        current_title = remainder or control_id
                        current_lines = []
                        continue

                    if current_id:
                        if not current_category and line.isupper() and len(line.split()) <= 4:
                            current_category = line.title()
                        else:
                            current_lines.append(line)

                if not controls and page_num == 1 and not current_id:
                    continue
    except Exception as exc:
        raise IngestionError(f"Failed to parse PDF: {exc}", reference=str(path)) from exc

    if current_id:
        controls.append(
            _build_pdf_control(
                current_id,
                current_title,
                current_lines,
                current_category,
                framework_name,
            )
        )

    if not controls:
        raise IngestionError(
            "No controls detected in PDF. Use OSCAL JSON, SCF JSON, CSV, or legacy JSON.",
            reference=str(path),
        )

    return controls


def _build_pdf_control(
    control_id: str,
    title: str,
    lines: list[str],
    category: str,
    framework_name: str,
) -> Control:
    description = " ".join(lines).strip()
    return Control(
        id=control_id,
        title=title,
        description=description,
        category=category,
        framework=framework_name,
    )
