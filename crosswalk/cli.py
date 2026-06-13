from __future__ import annotations

import sys
import time
from pathlib import Path

import click
from tqdm import tqdm

from crosswalk import __version__
from crosswalk.data.fetch import ensure_for_run, ensure_scf
from crosswalk.frameworks.registry import FRAMEWORKS
from crosswalk.frameworks.registry import resolve_framework_path as _resolve_framework_path
from crosswalk.models import IngestionError, MappingError
from crosswalk.pipeline import run_and_export


@click.group()
@click.version_option(__version__, prog_name="crosswalk")
def main() -> None:
    """Crosswalk — map compliance frameworks to an Excel crosswalk in one command."""


@main.command("map")
@click.option("-a", "--framework-a", required=True, help="Framework A (e.g. soc2, nist_csf, ./rcm.xlsx).")
@click.option("-b", "--framework-b", required=True, help="Framework B (e.g. nist_csf, hipaa, iso_27001).")
@click.option(
    "-o",
    "--output",
    "output_dir",
    required=True,
    type=click.Path(path_type=Path),
    help="Output directory for the Excel crosswalk.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["excel", "csv", "json", "both", "pdf"], case_sensitive=False),
    default="excel",
    show_default=True,
    help="Output format (excel recommended).",
)
@click.option("--min-confidence", default=0.0, show_default=True, type=float, hidden=True)
@click.option("--top-n", default=3, show_default=True, type=int, hidden=True)
@click.option(
    "--mode",
    "mapping_mode",
    type=click.Choice(["hybrid", "scf", "semantic"], case_sensitive=False),
    default="hybrid",
    show_default=True,
    hidden=True,
)
@click.option(
    "--backend",
    "semantic_backend",
    type=click.Choice(["local", "claude"], case_sensitive=False),
    default="local",
    show_default=True,
    hidden=True,
)
@click.option("--scf-path", type=click.Path(path_type=Path), default=None, hidden=True)
def map_command(
    framework_a: str,
    framework_b: str,
    output_dir: Path,
    output_format: str,
    min_confidence: float,
    top_n: int,
    mapping_mode: str,
    semantic_backend: str,
    scf_path: Path | None,
) -> None:
    """Map two frameworks and export a crosswalk workbook.

    Quick start:

      crosswalk map -a soc2 -b nist_csf -o ./results
    """
    progress = tqdm(total=7, desc="Crosswalk", bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt}")

    def callback(message: str) -> None:
        progress.set_description(message[:40])
        progress.update(1)

    try:
        callback("Checking framework data...")
        ensure_for_run(framework_a, framework_b, mapping_mode.lower(), callback)
    except FileNotFoundError as exc:
        progress.close()
        click.echo(f"Setup error: {exc}", err=True)
        sys.exit(1)

    path_a = _resolve_framework_path(framework_a)
    path_b = _resolve_framework_path(framework_b)

    if not path_a.exists():
        progress.close()
        click.echo(f"Error: framework A not found: {framework_a}", err=True)
        sys.exit(1)
    if not path_b.exists():
        progress.close()
        click.echo(f"Error: framework B not found: {framework_b}", err=True)
        sys.exit(1)

    start = time.perf_counter()
    try:
        result, written = run_and_export(
            framework_a_path=path_a,
            framework_b_path=path_b,
            output_dir=output_dir,
            output_format=output_format.lower(),
            top_n=top_n,
            min_confidence=min_confidence,
            mapping_mode=mapping_mode.lower(),
            semantic_backend=semantic_backend.lower(),
            scf_path=scf_path,
            progress_callback=callback,
        )
    except IngestionError as exc:
        progress.close()
        ref = f" ({exc.reference})" if exc.reference else ""
        click.echo(f"Input error: {exc}{ref}", err=True)
        sys.exit(1)
    except MappingError as exc:
        progress.close()
        click.echo(f"Mapping error: {exc}", err=True)
        sys.exit(2)
    except KeyboardInterrupt:
        progress.close()
        click.echo("Aborted.", err=True)
        sys.exit(1)

    progress.close()
    elapsed = time.perf_counter() - start

    excel_path = next((path for path in written if path.suffix == ".xlsx"), None)
    primary = excel_path or written[0]

    click.echo("")
    click.echo(f"Done in {elapsed:.1f}s")
    click.echo(f"Coverage: {result.coverage_a_pct:.0f}% / {result.coverage_b_pct:.0f}%")
    click.echo(f"Deliverables: {result.metadata.get('deliverable_count', 0)} high-confidence mappings")
    click.echo(f"Review queue: {result.metadata.get('review_queue_count', 0)} need manual review")
    click.echo(f"Output: {primary}")
    if len(written) > 1:
        for path in written:
            if path != primary:
                click.echo(f"Also saved: {path}")


@main.command("frameworks")
def list_frameworks() -> None:
    """List supported framework aliases."""
    click.echo("Supported frameworks (missing files download automatically on first run):")
    for spec in FRAMEWORKS.values():
        status = "ready" if spec.path.exists() else "downloads on first use"
        click.echo(f"  {spec.key:14} {spec.name} ({status})")


@main.command("fetch")
@click.option("--scf-only", is_flag=True, help="Download SCF data only.")
def fetch_command(scf_only: bool) -> None:
    """Pre-download framework data (optional — map does this automatically)."""
    if scf_only:
        path = ensure_scf(lambda msg: click.echo(msg))
        click.echo(f"SCF ready: {path}")
        return

    ensure_for_run("soc2", "nist_csf", "hybrid", lambda msg: click.echo(msg))
    click.echo("Framework data ready.")


if __name__ == "__main__":
    main()
