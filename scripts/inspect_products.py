#!/usr/bin/env python3
"""Inspect downloaded satellite product archives (LISS-IV and SAR).

Verifies ZIP integrity, inspects raster members via GDAL /vsizip/, computes
SHA-256 checksums, and outputs structured QC reports in $CLOUDREMOVAL_DATA_ROOT/qc/.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import List, Optional

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.preprocessing import inspect_product_archive
from cloudremoval.settings import external_path, get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("inspect_products")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inspect integrity and raster metadata of LISS-IV and SAR archives."
    )
    parser.add_argument(
        "--inputs",
        type=Path,
        nargs="+",
        help="One or more ZIP archive paths to inspect",
    )
    parser.add_argument(
        "--zip-dir",
        type=Path,
        help="Directory to scan for *.zip archives",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Directory to save QC reports (defaults to $CLOUDREMOVAL_DATA_ROOT/qc)",
    )
    parser.add_argument(
        "--no-hash",
        action="store_true",
        help="Skip computing SHA-256 file checksums",
    )

    args = parser.parse_args()
    settings = get_settings()
    out_dir = external_path(args.output_dir or settings.qc_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    archives: List[Path] = []
    if args.inputs:
        for p in args.inputs:
            p = external_path(p)
            if p.is_file():
                archives.append(p)
            else:
                logger.warning("Specified input path does not exist: %s", p)
    elif args.zip_dir:
        args.zip_dir = external_path(args.zip_dir)
        if args.zip_dir.is_dir():
            archives.extend(sorted(args.zip_dir.glob("*.zip")))
        else:
            logger.error("ZIP directory does not exist: %s", args.zip_dir)
            return 1
    else:
        # Only inspect the configured project data root. Never search legacy
        # workspaces or an arbitrary user directory for products.
        archives.extend(sorted(settings.raw_dir.glob("*.zip")))

    if not archives:
        logger.error("No ZIP archives found to inspect.")
        return 1

    logger.info("Found %d archives to inspect.", len(archives))
    reports = []

    for zpath in archives:
        logger.info("Inspecting archive: %s (%0.1f MB)...", zpath.name, zpath.stat().st_size / 1e6)
        report = inspect_product_archive(zpath, compute_hash=not args.no_hash)
        reports.append(report)

        report_filename = out_dir / f"product_inspection_{zpath.stem}.json"
        with open(report_filename, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        logger.info("Wrote report to: %s", report_filename)

    # Consolidated summary
    summary_path = out_dir / "products_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump({"total_inspected": len(reports), "products": reports}, f, indent=2)

    # Print summary table
    print("\n" + "=" * 90)
    print("PRODUCT QUALITY CONTROL & RASTER INSPECTION SUMMARY")
    print("=" * 90)
    header = f"{'Archive Stem':40s} | {'Sensor':18s} | {'Size':8s} | {'Integrity':9s} | {'Cloud Mask'}"
    print(header)
    print("-" * 90)

    for r in reports:
        stem = Path(r["archive_name"]).stem
        short_stem = stem[:38] + ".." if len(stem) > 40 else stem
        integrity = "VALID" if r.get("integrity_ok") else "CORRUPT"
        has_mask = "N/A" if r.get("cloud_status") == "not_applicable" else "UNVERIFIED"
        size_str = f"{r.get('archive_size_mb', 0):.1f} MB"
        sensor_str = r.get("sensor", "Unknown")[:18]
        print(f"{short_stem:40s} | {sensor_str:18s} | {size_str:8s} | {integrity:9s} | {has_mask}")

    print("=" * 90)
    print("QC Findings:")
    print("1. All archives tested for ZIP CRC integrity.")
    print("2. Mask filenames alone do not verify a cloud mask; optical cloud status remains unknown.")
    print(f"3. All detailed reports saved under: {out_dir}\n")

    return 0 if all(r.get("integrity_ok") and r.get("rasters") and all(
        band.get("status") == "ok" for band in r["rasters"]) for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
