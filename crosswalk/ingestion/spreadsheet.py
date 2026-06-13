from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

from crosswalk.models import Control, IngestionError

ID_ALIASES = ("id", "control_id", "control id", "control #", "control number", "scf #", "ref", "reference")
TITLE_ALIASES = ("title", "control", "control name", "control title", "name", "scf control")
DESCRIPTION_ALIASES = (
    "description",
    "control description",
    "text",
    "requirement",
    "objective",
    "statement",
    "secure controls framework (scf)\ncontrol description",
)
CATEGORY_ALIASES = ("category", "domain", "function", "family", "scf domain", "function grouping")
EVIDENCE_ALIASES = (
    "evidence",
    "evidence request",
    "erl",
    "evidence request list (erl) #",
    "evidence request list",
)


def _normalize_header(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value).strip().lower())


def _resolve_column(columns: list[str], aliases: tuple[str, ...]) -> str | None:
    normalized = {_normalize_header(column): column for column in columns}
    for alias in aliases:
        if alias in normalized:
            return normalized[alias]
    for column in columns:
        header = _normalize_header(column)
        if any(alias in header for alias in aliases):
            return column
    return None


def _cell_text(value: Any) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, list):
        return " ".join(_cell_text(item) for item in value).strip()
    return str(value).strip()


def _parse_evidence(value: Any) -> list[str]:
    text = _cell_text(value)
    if not text:
        return []
    parts = re.split(r"[,;\n|]+", text)
    return [part.strip() for part in parts if part.strip()]


def parse_spreadsheet_dataframe(
    df: pd.DataFrame,
    framework_name: str,
    source_reference: str,
) -> list[Control]:
    df = df.dropna(how="all")
    if df.empty:
        raise IngestionError("Spreadsheet contains no data rows", reference=source_reference)

    columns = [str(column) for column in df.columns]
    id_col = _resolve_column(columns, ID_ALIASES)
    title_col = _resolve_column(columns, TITLE_ALIASES)
    description_col = _resolve_column(columns, DESCRIPTION_ALIASES)
    category_col = _resolve_column(columns, CATEGORY_ALIASES)
    evidence_col = _resolve_column(columns, EVIDENCE_ALIASES)

    if not id_col:
        raise IngestionError(
            f"Spreadsheet missing control ID column. Found columns: {', '.join(columns)}",
            reference=source_reference,
        )

    controls: list[Control] = []
    for row_idx, row in df.iterrows():
        line_ref = f"{source_reference}:row {int(row_idx) + 2}"
        control_id = _cell_text(row[id_col])
        if not control_id:
            continue

        title = _cell_text(row[title_col]) if title_col else ""
        description = _cell_text(row[description_col]) if description_col else ""
        category = _cell_text(row[category_col]) if category_col else ""
        evidence_refs = _parse_evidence(row[evidence_col]) if evidence_col else []

        if not title and not description:
            raise IngestionError(
                f"Control {control_id} missing title and description",
                reference=line_ref,
            )

        metadata: dict[str, Any] = {"source_row": int(row_idx) + 2}
        if evidence_refs:
            metadata["evidence_request_ids"] = evidence_refs

        controls.append(
            Control(
                id=control_id,
                title=title or control_id,
                description=description or title,
                category=category,
                framework=framework_name,
                evidence_refs=evidence_refs,
                metadata=metadata,
            )
        )

    if not controls:
        raise IngestionError("No controls found in spreadsheet", reference=source_reference)

    return controls


def parse_excel(path: Path, framework_name: str, sheet_name: str | int | None = 0) -> list[Control]:
    try:
        df = pd.read_excel(path, sheet_name=sheet_name if sheet_name is not None else 0)
    except Exception as exc:
        raise IngestionError(f"Failed to read Excel file: {exc}", reference=str(path)) from exc

    if isinstance(df, dict):
        first_sheet = next(iter(df.values()))
        sheet_label = next(iter(df.keys()))
        return parse_spreadsheet_dataframe(
            first_sheet,
            framework_name,
            f"{path}#{sheet_label}",
        )

    return parse_spreadsheet_dataframe(df, framework_name, str(path))
