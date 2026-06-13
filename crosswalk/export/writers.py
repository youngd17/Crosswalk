from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from crosswalk.export.deliverables import enrich_result_dict, split_deliverables
from crosswalk.models import MappingResult


def _mappings_dataframe(result: MappingResult) -> pd.DataFrame:
    rows = [mapping.to_export_dict() for mapping in result.mappings]
    if not rows:
        return pd.DataFrame(
            columns=[
                "source_framework",
                "source_control_id",
                "source_canonical_id",
                "source_control_title",
                "target_framework",
                "target_control_id",
                "target_canonical_id",
                "target_control_title",
                "confidence_score",
                "confidence_label",
                "mapping_direction",
                "mapping_source",
                "review_required",
                "recommended_action",
                "evidence_request_ids",
                "match_rationale",
            ]
        )
    df = pd.DataFrame(rows)
    df["match_rationale"] = df["match_rationale"].apply(lambda items: ", ".join(items))
    df["evidence_request_ids"] = df["evidence_request_ids"].apply(
        lambda items: ", ".join(items) if isinstance(items, list) else items
    )
    return df


def _output_stem(result: MappingResult) -> str:
    slug_a = result.framework_a.lower().replace(" ", "_").replace("/", "_")
    slug_b = result.framework_b.lower().replace(" ", "_").replace("/", "_")
    timestamp = datetime.now().strftime("%Y%m%d")
    return f"crosswalk_{slug_a}_{slug_b}_{timestamp}"


def export_json(result: MappingResult, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(enrich_result_dict(result), handle, indent=2)
    return output_path


def export_csv(result: MappingResult, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _mappings_dataframe(result).to_csv(output_path, index=False)
    return output_path


def export_excel(result: MappingResult, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    mappings_df = _mappings_dataframe(result)
    deliverables, review_queue = split_deliverables(result)
    deliverables_df = pd.DataFrame(deliverables)
    review_df = pd.DataFrame(review_queue)
    evidence_df = pd.DataFrame(enrich_result_dict(result)["evidence_data"].values())
    unmapped_a = pd.DataFrame([c.to_dict() for c in result.unmapped_a])
    unmapped_b = pd.DataFrame([c.to_dict() for c in result.unmapped_b])
    summary = pd.DataFrame(
        [
            {"metric": "framework_a", "value": result.framework_a},
            {"metric": "framework_b", "value": result.framework_b},
            {"metric": "total_mappings", "value": len(result.mappings)},
            {"metric": "deliverable_count", "value": len(deliverables)},
            {"metric": "review_queue_count", "value": len(review_queue)},
            {"metric": "coverage_a_pct", "value": result.coverage_a_pct},
            {"metric": "coverage_b_pct", "value": result.coverage_b_pct},
            {"metric": "unmapped_a_count", "value": len(result.unmapped_a)},
            {"metric": "unmapped_b_count", "value": len(result.unmapped_b)},
        ]
    )

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        summary.to_excel(writer, sheet_name="Summary", index=False)
        deliverables_df.to_excel(writer, sheet_name="Deliverables", index=False)
        review_df.to_excel(writer, sheet_name="Review Queue", index=False)
        mappings_df.to_excel(writer, sheet_name="All Mappings", index=False)
        if not evidence_df.empty:
            evidence_df.to_excel(writer, sheet_name="Evidence Data", index=False)
        if not unmapped_a.empty:
            unmapped_a.to_excel(writer, sheet_name="Unmapped A", index=False)
        if not unmapped_b.empty:
            unmapped_b.to_excel(writer, sheet_name="Unmapped B", index=False)

    return output_path


def export_pdf(result: MappingResult, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    deliverables, review_queue = split_deliverables(result)
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(output_path), pagesize=letter)
    story = [
        Paragraph("Crosswalk Mapping Report", styles["Title"]),
        Spacer(1, 12),
        Paragraph(
            f"{result.framework_a} ↔ {result.framework_b}",
            styles["Heading2"],
        ),
        Paragraph(
            f"Deliverables: {len(deliverables)} | Review queue: {len(review_queue)} | "
            f"Coverage: {result.framework_a} {result.coverage_a_pct:.1f}% | "
            f"{result.framework_b} {result.coverage_b_pct:.1f}%",
            styles["Normal"],
        ),
        Spacer(1, 12),
    ]

    top_rows = [["Source", "Target", "Score", "Label", "Review"]]
    for mapping in result.mappings[:40]:
        export_row = mapping.to_export_dict()
        top_rows.append(
            [
                f"{mapping.source.id}: {mapping.source.title[:40]}",
                f"{mapping.target.id}: {mapping.target.title[:40]}",
                str(round(mapping.score)),
                mapping.label,
                "Yes" if export_row["review_required"] else "No",
            ]
        )

    table = Table(top_rows, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(table)
    doc.build(story)
    return output_path


def write_results(
    result: MappingResult,
    output_dir: Path,
    formats: list[str],
    stem: str | None = None,
) -> list[Path]:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    base = stem or _output_stem(result)
    written: list[Path] = []

    if "json" in formats or "both" in formats:
        path = export_json(result, output_dir / f"{base}.json")
        written.append(path)
    if "csv" in formats or "both" in formats:
        path = export_csv(result, output_dir / f"{base}.csv")
        written.append(path)
    if "excel" in formats:
        path = export_excel(result, output_dir / f"{base}.xlsx")
        written.append(path)
    if "pdf" in formats:
        path = export_pdf(result, output_dir / f"{base}.pdf")
        written.append(path)

    return written
