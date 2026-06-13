from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from crosswalk.data.fetch import DOWNLOADS, build_scf_derived_catalogs, download_file, ensure_download


def download(name: str, url: str, path: Path) -> None:
    download_file(url, path, name)
    size_mb = path.stat().st_size / (1024 * 1024)
    print(f"  saved ({size_mb:.1f} MB)")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Download OSCAL and SCF framework catalogs")
    parser.add_argument(
        "targets",
        nargs="*",
        choices=[*DOWNLOADS.keys(), "derived", "all"],
        default=["all"],
    )
    args = parser.parse_args()
    targets = list(DOWNLOADS.keys()) if not args.targets or "all" in args.targets else args.targets

    for name in targets:
        if name == "derived":
            continue
        spec = DOWNLOADS[name]
        print(f"Downloading {name} -> {spec['path']}")
        download(name, spec["url"], Path(spec["path"]))

    if not args.targets or "all" in args.targets or "derived" in args.targets:
        build_scf_derived_catalogs(lambda msg: print(msg))

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
