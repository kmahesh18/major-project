#!/usr/bin/env python3
"""Bounded Bhoonidhi catalogue audit script.

Performs bounded STAC queries against Bhoonidhi for LISS-IV and EOS-04 SAR products.
Supports importing existing audit evidence or running live authenticated searches.
Never prints or leaks credentials or tokens.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure package is importable
repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.bhoonidhi import (
    COLLECTION_LISS4_RS2A,
    COLLECTION_SAR_EOS04,
    BhoonidhiAuth,
    BhoonidhiClient,
    BhoonidhiError,
    analyze_catalogue_features,
)
from cloudremoval.settings import get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("audit_bhoonidhi")

PRESET_AOIS = {
    "hyderabad": [78.38, 17.31, 78.55, 17.46],
    "delhi": [76.84, 28.40, 77.35, 28.88],
    "chennai": [80.12, 12.90, 80.33, 13.23],
    "bangalore": [77.46, 12.83, 77.75, 13.14],
    "kolkata": [88.24, 22.45, 88.45, 22.65],
}


def parse_bbox(aoi_arg: Optional[str], bbox_arg: Optional[List[float]]) -> List[float]:
    if bbox_arg and len(bbox_arg) == 4:
        return bbox_arg
    if aoi_arg:
        aoi_lower = aoi_arg.lower()
        if aoi_lower in PRESET_AOIS:
            return PRESET_AOIS[aoi_lower]
        try:
            parts = [float(p.strip()) for p in aoi_arg.split(",")]
            if len(parts) == 4:
                return parts
        except ValueError:
            pass
    return PRESET_AOIS["hyderabad"]


def import_existing_audit(import_dir: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Load existing audit JSON features from a directory."""
    logger.info("Importing existing catalogue audit records from %s", import_dir)
    optical_feats: List[Dict[str, Any]] = []
    sar_feats: List[Dict[str, Any]] = []

    liss_file = import_dir / "liss_online.json"
    sar_file = import_dir / "sar_online.json"

    if liss_file.exists():
        data = json.loads(liss_file.read_text(encoding="utf-8"))
        optical_feats = data.get("features", [])
        logger.info("Loaded %d optical features from %s", len(optical_feats), liss_file.name)

    if sar_file.exists():
        data = json.loads(sar_file.read_text(encoding="utf-8"))
        sar_feats = data.get("features", [])
        logger.info("Loaded %d SAR features from %s", len(sar_feats), sar_file.name)

    return optical_feats, sar_feats


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit Bhoonidhi STAC catalogue for LISS-IV and EOS-04 SAR."
    )
    parser.add_argument(
        "--aoi",
        type=str,
        default="hyderabad",
        help="Named preset (hyderabad, delhi, chennai, bangalore, kolkata) or 'min_lon,min_lat,max_lon,max_lat'",
    )
    parser.add_argument(
        "--bbox",
        type=float,
        nargs=4,
        metavar=("MIN_LON", "MIN_LAT", "MAX_LON", "MAX_LAT"),
        help="Bounding box coordinates",
    )
    parser.add_argument(
        "--start",
        type=str,
        default="2023-10-01",
        help="Start date YYYY-MM-DD (default: 2023-10-01)",
    )
    parser.add_argument(
        "--end",
        type=str,
        default="2024-12-31",
        help="End date YYYY-MM-DD (default: 2024-12-31)",
    )
    parser.add_argument(
        "--max-gap-days",
        type=int,
        default=15,
        help="Max temporal gap in days for candidate Optical-SAR pairs (default: 15)",
    )
    parser.add_argument(
        "--list-collections",
        action="store_true",
        help="Query and print available Bhoonidhi collections, then exit",
    )
    parser.add_argument(
        "--import-existing",
        type=Path,
        help="Path to directory containing existing audit JSON files to import without live API query",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Output directory (defaults to $CLOUDREMOVAL_DATA_ROOT/catalogue)",
    )

    args = parser.parse_args()
    settings = get_settings()
    out_dir = args.output_dir or settings.catalogue_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    client = BhoonidhiClient()

    if args.list_collections:
        logger.info("Listing Bhoonidhi collections...")
        try:
            collections = client.list_collections()
            print(f"Total collections available: {len(collections)}")
            for c in collections:
                cid = c.get("id") or c.get("name")
                title = c.get("title") or ""
                print(f"  - {cid:35s} | {title}")
            return 0
        except BhoonidhiError as e:
            logger.error("Failed to list collections: %s", e)
            return 1

    bbox = parse_bbox(args.aoi, args.bbox)
    aoi_name = args.aoi.lower() if args.aoi in PRESET_AOIS else "custom"
    logger.info("Target AOI: %s (BBox: %s), Period: %s to %s", aoi_name, bbox, args.start, args.end)

    if args.import_existing:
        optical_features, sar_features = import_existing_audit(args.import_existing)
    else:
        logger.info("Executing live bounded query against Bhoonidhi API...")
        try:
            optical_res = client.search_collection(
                collections=[COLLECTION_LISS4_RS2A],
                bbox=bbox,
                start_date=args.start,
                end_date=args.end,
            )
            optical_features = optical_res.get("features", [])

            sar_res = client.search_collection(
                collections=[COLLECTION_SAR_EOS04],
                bbox=bbox,
                start_date=args.start,
                end_date=args.end,
            )
            sar_features = sar_res.get("features", [])
        except BhoonidhiError as e:
            logger.error("Live Bhoonidhi search failed: %s", e)
            logger.info("Consider using --import-existing to audit previously downloaded records.")
            return 1

    # Save raw features
    optical_out = out_dir / f"liss4_{aoi_name}_{args.start}_{args.end}.json"
    sar_out = out_dir / f"sar_{aoi_name}_{args.start}_{args.end}.json"

    with open(optical_out, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": optical_features}, f, indent=2)
    with open(sar_out, "w", encoding="utf-8") as f:
        json.dump({"type": "FeatureCollection", "features": sar_features}, f, indent=2)

    logger.info("Saved optical features to %s", optical_out)
    logger.info("Saved SAR features to %s", sar_out)

    # Perform thorough analysis
    summary = analyze_catalogue_features(
        optical_features,
        sar_features,
        max_optical_sar_gap_days=args.max_gap_days,
    )

    summary_file = out_dir / f"audit_summary_{aoi_name}.json"
    with open(summary_file, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("\n" + "=" * 60)
    print(f"BHOONIDHI CATALOGUE AUDIT REPORT: {aoi_name.upper()}")
    print("=" * 60)
    print(f"BBox: {bbox}")
    print(f"Optical (LISS-IV) Products Found: {summary['optical_total']} (Online: {summary['optical_online']})")
    print(f"  - Known Cloud Cover:   {summary['optical_cloud_status_breakdown']['known']}")
    print(f"  - UNKNOWN Cloud Cover: {summary['optical_cloud_status_breakdown']['unknown']}")
    print(f"SAR (EOS-04) Products Found:     {summary['sar_total']} (Online: {summary['sar_online']})")
    print(f"Candidate Optical-SAR Pairs (<= {args.max_gap_days}d gap): {summary['candidate_pairs_found']}")
    print("-" * 60)

    if summary["optical_cloud_status_breakdown"]["unknown"] > 0:
        print("CRITICAL FINDING: LISS-IV STAC metadata DOES NOT contain cloud cover fraction.")
        print("All cloud statuses must be treated as UNKNOWN until raster-level QC.")

    if summary["candidate_pairs"]:
        print("\nTop 5 Closest Candidate Pairs:")
        sorted_pairs = sorted(summary["candidate_pairs"], key=lambda p: p["temporal_gap_days"])
        for p in sorted_pairs[:5]:
            print(
                f"  Gap {p['temporal_gap_days']:2d}d | Opt: {p['optical_id']} ({p['optical_datetime']}) "
                f"| SAR: {p['sar_id']} ({p['sar_datetime']})"
            )

    print("=" * 60)
    print(f"Summary written to: {summary_file}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
