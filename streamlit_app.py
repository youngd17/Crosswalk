"""Crosswalk Streamlit web UI."""

from __future__ import annotations

import io
import json
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from crosswalk.export.writers import export_csv, export_excel, export_json, export_pdf
from crosswalk.ingestion.loader import detect_format, load_framework
from crosswalk.models import IngestionError, MappingError
from crosswalk.frameworks.registry import FRAMEWORKS
from crosswalk.pipeline import run_mapping_pipeline

st.set_page_config(page_title="Crosswalk", page_icon="🛡️", layout="wide")

BUNDLED = {
    spec.name: spec.path
    for spec in FRAMEWORKS.values()
    if spec.path.exists()
}


def _confidence_badge(label: str) -> str:
    colors = {
        "High": "#059669",
        "Medium": "#d97706",
        "Low": "#dc2626",
        "None": "#6b7280",
    }
    color = colors.get(label, "#6b7280")
    return f"<span style='background:{color};color:white;padding:2px 8px;border-radius:4px;font-size:12px'>{label}</span>"


def main() -> None:
    st.title("Crosswalk")
    st.caption("OSCAL-native compliance mapping with Secure Controls Framework (SCF) authoritative crosswalks")

    with st.sidebar:
        st.header("Settings")
        top_n = st.slider("Top matches per control", 1, 10, 3)
        min_confidence = st.slider("Minimum confidence (%)", 0, 100, 30)
        mapping_mode = st.selectbox(
            "Mapping mode",
            ["hybrid", "scf", "semantic"],
            help="Hybrid uses SCF crosswalks first, then semantic NLP for gaps.",
        )
        semantic_backend = st.selectbox(
            "Semantic backend",
            ["local", "claude"],
            help="Use Claude API for semantic gap filling when ANTHROPIC_API_KEY is set.",
        )
        use_bundled = st.checkbox("Use pre-bundled OSCAL/SCF frameworks", value=True)

    col_a, col_b = st.columns(2)

    with col_a:
        st.subheader("Framework A")
        if use_bundled:
            framework_a_name = st.selectbox("Framework A", list(BUNDLED.keys()), key="fa_name")
            path_a = BUNDLED[framework_a_name]
            st.info(f"Using bundled: `{path_a.name}`")
        else:
            upload_a = st.file_uploader(
                "Upload Framework A", type=["pdf", "csv", "json", "xlsx", "xls"], key="fa_upload"
            )
            framework_a_name = st.text_input("Framework A name", value="Framework A")
            path_a = None

    with col_b:
        st.subheader("Framework B")
        if use_bundled:
            framework_b_name = st.selectbox(
                "Framework B",
                list(BUNDLED.keys()),
                index=1,
                key="fb_name",
            )
            path_b = BUNDLED[framework_b_name]
            st.info(f"Using bundled: `{path_b.name}`")
        else:
            upload_b = st.file_uploader(
                "Upload Framework B", type=["pdf", "csv", "json", "xlsx", "xls"], key="fb_upload"
            )
            framework_b_name = st.text_input("Framework B name", value="Framework B")
            path_b = None

    run = st.button("Generate Mapping", type="primary", use_container_width=True)

    if not run:
        st.markdown(
            """
            ### Getting started
            1. Select bundled frameworks (SOC 2, NIST CSF, HIPAA, ISO 27001, NIST 800-53)
            2. Choose **hybrid** mode for SCF crosswalks plus semantic gap filling
            3. Click **Generate Mapping**

            Missing framework data downloads automatically on first run (~20MB one-time).
            """
        )
        return

    try:
        with st.spinner("Running Crosswalk pipeline..."):
            if use_bundled:
                result = run_mapping_pipeline(
                    framework_a_path=path_a,
                    framework_b_path=path_b,
                    top_n=top_n,
                    min_confidence=float(min_confidence),
                    mapping_mode=mapping_mode,
                    semantic_backend=semantic_backend,
                )
            else:
                if not upload_a or not upload_b:
                    st.error("Upload both framework files or enable bundled frameworks.")
                    return
                with tempfile.TemporaryDirectory() as tmp:
                    tmp_path = Path(tmp)
                    file_a = tmp_path / upload_a.name
                    file_b = tmp_path / upload_b.name
                    file_a.write_bytes(upload_a.getvalue())
                    file_b.write_bytes(upload_b.getvalue())
                    detect_format(file_a)
                    detect_format(file_b)
                    result = run_mapping_pipeline(
                        framework_a_path=file_a,
                        framework_b_path=file_b,
                        framework_a_name=framework_a_name,
                        framework_b_name=framework_b_name,
                        top_n=top_n,
                        min_confidence=float(min_confidence),
                        mapping_mode=mapping_mode,
                    semantic_backend=semantic_backend,
                    )
    except IngestionError as exc:
        st.error(f"Input error: {exc}" + (f" ({exc.reference})" if exc.reference else ""))
        return
    except MappingError as exc:
        st.error(f"Mapping error: {exc}")
        return

    st.success("Mapping complete")

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total mappings", len(result.mappings))
    m2.metric(f"{result.framework_a} coverage", f"{result.coverage_a_pct:.1f}%")
    m3.metric(f"{result.framework_b} coverage", f"{result.coverage_b_pct:.1f}%")
    m4.metric("SCF authoritative", result.metadata.get("scf_authoritative_mappings", 0))
    m5.metric("Unmapped controls", len(result.unmapped_a) + len(result.unmapped_b))

    labels = [mapping.label for mapping in result.mappings]
    if labels:
        dist = pd.Series(labels).value_counts().reindex(["High", "Medium", "Low", "None"], fill_value=0)
        st.subheader("Confidence distribution")
        st.bar_chart(dist)

    st.subheader("Mappings")
    rows = []
    for mapping in result.mappings:
        rows.append(
            {
                "Source": f"{mapping.source.id} — {mapping.source.title}",
                "Target": f"{mapping.target.id} — {mapping.target.title}",
                "Score": round(mapping.score),
                "Label": mapping.label,
                "Source Type": mapping.mapping_source,
                "Direction": mapping.direction,
                "Rationale": ", ".join(mapping.rationale),
            }
        )
    df = pd.DataFrame(rows)

    label_filter = st.multiselect(
        "Filter by confidence label",
        ["High", "Medium", "Low", "None"],
        default=["High", "Medium", "Low"],
    )
    direction_filter = st.multiselect(
        "Filter by direction",
        sorted(df["Direction"].unique()) if not df.empty else [],
        default=sorted(df["Direction"].unique()) if not df.empty else [],
    )

    filtered = df[df["Label"].isin(label_filter) & df["Direction"].isin(direction_filter)]
    st.dataframe(filtered, use_container_width=True, hide_index=True)

    with st.expander("View mapping details"):
        if not filtered.empty:
            idx = st.selectbox("Select mapping", range(len(filtered)), format_func=lambda i: filtered.iloc[i]["Source"][:80])
            row = filtered.iloc[idx]
            st.markdown(f"**Score:** {row['Score']} ({row['Label']})")
            st.markdown(f"**Rationale:** {row['Rationale']}")

    st.subheader("Coverage gaps")
    gap_col_a, gap_col_b = st.columns(2)
    with gap_col_a:
        st.markdown(f"**Unmapped in {result.framework_a}** ({len(result.unmapped_a)})")
        if result.unmapped_a:
            st.dataframe(pd.DataFrame([c.to_dict() for c in result.unmapped_a]), hide_index=True)
        else:
            st.write("No coverage gaps detected.")
    with gap_col_b:
        st.markdown(f"**Unmapped in {result.framework_b}** ({len(result.unmapped_b)})")
        if result.unmapped_b:
            st.dataframe(pd.DataFrame([c.to_dict() for c in result.unmapped_b]), hide_index=True)
        else:
            st.write("No coverage gaps detected.")

    st.subheader("Export")
    export_col1, export_col2, export_col3, export_col4 = st.columns(4)

    with export_col1:
        csv_buf = io.StringIO()
        pd.DataFrame([m.to_export_dict() for m in result.mappings]).to_csv(csv_buf, index=False)
        st.download_button("Download CSV", csv_buf.getvalue(), file_name="crosswalk_mappings.csv", mime="text/csv")

    with export_col2:
        st.download_button(
            "Download JSON",
            json.dumps(result.to_dict(), indent=2),
            file_name="crosswalk_mappings.json",
            mime="application/json",
        )

    with export_col3:
        with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
            excel_path = Path(tmp.name)
        export_excel(result, excel_path)
        st.download_button(
            "Download Excel",
            excel_path.read_bytes(),
            file_name="crosswalk_mappings.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    with export_col4:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            pdf_path = Path(tmp.name)
        export_pdf(result, pdf_path)
        st.download_button("Download PDF", pdf_path.read_bytes(), file_name="crosswalk_report.pdf", mime="application/pdf")


if __name__ == "__main__":
    main()
