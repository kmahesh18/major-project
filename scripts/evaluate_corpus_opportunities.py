#!/usr/bin/env python3
"""Evaluate all pairwise training/validation/test opportunities and SAR compatibility.

Performs:
1. Combinatorial optical pair analysis across all 8 LISS-IV scenes.
2. Evaluates spatial footprint overlap, temporal baselines, cloud/clear complementarity.
3. Evaluates SAR multimodal compatibility with optical scenes in Assam Kaziranga.
4. Categorizes every scene and pair into explicit lifecycle statuses:
   ACCEPTED_FOR_TRAINING, ACCEPTED_FOR_EVALUATION, REJECTED, or QC_PENDING.
5. Emits structured opportunity JSON reports to $CLOUDREMOVAL_DATA_ROOT/qc/.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime
from itertools import combinations
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from shapely.geometry import box, shape

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.settings import external_path, get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("evaluate_opportunities")


def compute_bbox_overlap(bounds1: List[float], bounds2: List[float]) -> Tuple[float, float, float]:
    """Compute intersection area and overlap fractions between two bounding boxes."""
    b1 = box(bounds1[0], bounds1[1], bounds1[2], bounds1[3])
    b2 = box(bounds2[0], bounds2[1], bounds2[2], bounds2[3])
    if not b1.intersects(b2):
        return 0.0, 0.0, 0.0
    inter = b1.intersection(b2).area
    frac1 = inter / b1.area if b1.area > 0 else 0.0
    frac2 = inter / b2.area if b2.area > 0 else 0.0
    return inter, frac1, frac2


def evaluate_optical_pairs(optical_scenes: Dict[str, Any], masks_summary: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Evaluate all pairwise combinations of optical scenes."""
    pairs = []
    scene_keys = list(optical_scenes.keys())

    for sc1_id, sc2_id in combinations(scene_keys, 2):
        s1 = optical_scenes[sc1_id]
        s2 = optical_scenes[sc2_id]

        fp1 = s1.get("footprint_metadata", {})
        fp2 = s2.get("footprint_metadata", {})

        # Geographic compatibility: Must share Path and Row
        path1, row1 = fp1.get("path"), fp1.get("row")
        path2, row2 = fp2.get("path"), fp2.get("row")

        same_orbit = (path1 == path2) and (row1 == row2) and path1 is not None

        # Bounding box overlap using BAND2 raster bounds
        b2_1 = s1.get("rasters", {}).get("BAND2", {})
        b2_2 = s2.get("rasters", {}).get("BAND2", {})

        crs1 = b2_1.get("crs_epsg")
        crs2 = b2_2.get("crs_epsg")

        same_crs = (crs1 == crs2) and crs1 is not None

        overlap_frac1, overlap_frac2 = 0.0, 0.0
        if same_crs and b2_1.get("bounds") and b2_2.get("bounds"):
            _, overlap_frac1, overlap_frac2 = compute_bbox_overlap(b2_1["bounds"], b2_2["bounds"])

        # Temporal gap
        d1_str = s1.get("date_of_pass")
        d2_str = s2.get("date_of_pass")
        gap_days = None
        if d1_str and d2_str:
            try:
                dt1 = datetime.strptime(d1_str, "%d-%b-%Y")
                dt2 = datetime.strptime(d2_str, "%d-%b-%Y")
                gap_days = abs((dt1 - dt2).days)
            except Exception:
                pass

        # Cloud fractions from masks_summary if available
        # Find scene info in masks_summary
        m1_info = next((v for v in masks_summary.values() if v.get("scene_id") == sc1_id), None)
        m2_info = next((v for v in masks_summary.values() if v.get("scene_id") == sc2_id), None)

        c1 = m1_info.get("cloud_fraction_over_valid") if m1_info else None
        c2 = m2_info.get("cloud_fraction_over_valid") if m2_info else None

        # Determine target vs reference
        # Role assignment: scene with higher cloud is candidate target
        target_id, ref_id = sc1_id, sc2_id
        target_cloud, ref_cloud = c1, c2
        if c1 is not None and c2 is not None:
            if c2 > c1:
                target_id, ref_id = sc2_id, sc1_id
                target_cloud, ref_cloud = c2, c1

        # Disposition decision
        disposition = "REJECTED"
        reasons = []

        if not same_orbit:
            reasons.append(f"Different orbital paths: {path1}_{row1} vs {path2}_{row2}")
        elif not same_crs:
            reasons.append(f"Different projection CRS: {crs1} vs {crs2}")
        elif min(overlap_frac1, overlap_frac2) < 0.80:
            reasons.append(f"Insufficient spatial overlap: {min(overlap_frac1, overlap_frac2)*100:.1f}% < 80%")
        elif gap_days is None or gap_days > 90:
            reasons.append(f"Excessive temporal gap: {gap_days} days > 90 days (phenological shift / land cover change)")
        elif target_cloud is not None and target_cloud < 0.05:
            reasons.append(f"Insufficient target cloud coverage: {target_cloud*100:.1f}% < 5.0% (zero/low cloud)")
        elif ref_cloud is not None and ref_cloud > 0.02:
            reasons.append(f"Excessive reference cloud contamination: {ref_cloud*100:.1f}% > 2.0%")
        else:
            if target_cloud is not None and ref_cloud is not None:
                disposition = "ACCEPTED"
            else:
                disposition = "QC_PENDING"
                reasons.append("Official full-scene mask review pending for one or both scenes")

        pair_record = {
            "pair_id": f"{path1}_{row1}_{target_id[:15]}_{ref_id[:15]}",
            "aoi": "assam_kaziranga_floodplain" if path1 == "111" else "chilika_lake_odisha",
            "orbital_footprint": f"Path {path1}, Row {row1}",
            "target_scene_id": target_id,
            "reference_scene_id": ref_id,
            "temporal_gap_days": gap_days,
            "spatial_overlap_min_fraction": min(overlap_frac1, overlap_frac2),
            "target_cloud_fraction": target_cloud,
            "reference_cloud_fraction": ref_cloud,
            "status": disposition,
            "reasons": reasons,
        }
        pairs.append(pair_record)

    return pairs


def evaluate_sar_optical_compatibility(
    sar_scenes: Dict[str, Any],
    optical_scenes: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Evaluate SAR-optical co-temporal and spatial alignment opportunities."""
    compatibilities = []

    for sar_id, sar_info in sar_scenes.items():
        sar_rasters = sar_info.get("rasters", {})
        sar_hh = sar_rasters.get("imagery_HH", {})
        sar_bounds = sar_hh.get("bounds")
        sar_crs = sar_hh.get("crs_epsg")
        sar_date_str = sar_info.get("acquisition_date")  # e.g., 2023-10-13 or 13-OCT-2023

        for opt_id, opt_info in optical_scenes.items():
            opt_rasters = opt_info.get("rasters", {})
            opt_b2 = opt_rasters.get("BAND2", {})
            opt_bounds = opt_b2.get("bounds")
            opt_crs = opt_b2.get("crs_epsg")
            opt_date_str = opt_info.get("date_of_pass")

            # Check geographic CRS compatibility (both in UTM Zone 46N)
            same_crs = (sar_crs == opt_crs) and sar_crs is not None

            inter_area, sar_frac, opt_frac = 0.0, 0.0, 0.0
            if same_crs and sar_bounds and opt_bounds:
                inter_area, sar_frac, opt_frac = compute_bbox_overlap(sar_bounds, opt_bounds)

            # Temporal gap in days
            gap_days = None
            if sar_date_str and opt_date_str:
                try:
                    # SAR date format e.g. 2023-10-13
                    # Opt date format e.g. 01-OCT-2023
                    s_dt = datetime.strptime(sar_date_str[:10], "%Y-%m-%d")
                    o_dt = datetime.strptime(opt_date_str, "%d-%b-%Y")
                    gap_days = abs((s_dt - o_dt).days)
                except Exception:
                    pass

            # Multimodal viability decision
            status = "INCOMPATIBLE"
            reasons = []

            if not same_crs or opt_frac < 0.10:
                reasons.append("Zero or negligible spatial overlap (different geographic regions)")
            elif gap_days is None:
                reasons.append("Unable to parse timestamps")
            elif gap_days > 60:
                reasons.append(f"Excessive temporal gap: {gap_days} days > 60 days (significant hydrological change)")
            elif gap_days > 15:
                reasons.append(f"Sub-optimal temporal gap: {gap_days} days (> 15 days phenological shift)")
                status = "MARGINAL_DIAGNOSTIC"
            else:
                status = "VIABLE_MULTIMODAL_OPPORTUNITY"

            compatibilities.append({
                "sar_scene_id": sar_id,
                "optical_scene_id": opt_id,
                "aoi": "assam_kaziranga_floodplain" if same_crs and opt_frac > 0.10 else "cross_regional",
                "sar_date": sar_date_str,
                "optical_date": opt_date_str,
                "temporal_gap_days": gap_days,
                "spatial_overlap_optical_fraction": opt_frac,
                "spatial_overlap_sar_fraction": sar_frac,
                "status": status,
                "reasons": reasons,
            })

    return compatibilities


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, help="Master extracted products inventory JSON")
    parser.add_argument("--mask-summary", type=Path, help="Mask review summary JSON")
    parser.add_argument("--output-dir", type=Path, help="Output directory for reports")
    args = parser.parse_args()

    settings = get_settings()
    inv_file = external_path(args.inventory or settings.qc_dir / "extracted_products_master_inventory.json")
    mask_file = external_path(args.mask_summary or settings.qc_dir / "mask_review" / "mask_review_summary.json")
    out_dir = external_path(args.output_dir or settings.qc_dir)

    if not inv_file.is_file():
        logger.error("Master inventory not found: %s", inv_file)
        return 1

    inventory = json.loads(inv_file.read_text(encoding="utf-8"))
    masks_summary = json.loads(mask_file.read_text(encoding="utf-8")) if mask_file.is_file() else {}

    optical_scenes = {k: v for k, v in inventory.items() if v.get("product_type") == "optical_liss4"}
    sar_scenes = {k: v for k, v in inventory.items() if v.get("product_type") == "sar_eos04_mrs_l2b"}

    logger.info("Evaluating %d optical scenes (%d combinatorial pairs)...",
                len(optical_scenes), len(optical_scenes) * (len(optical_scenes) - 1) // 2)
    optical_pairs = evaluate_optical_pairs(optical_scenes, masks_summary)

    logger.info("Evaluating SAR-optical compatibility (%d SAR x %d Optical = %d combinations)...",
                len(sar_scenes), len(optical_scenes), len(sar_scenes) * len(optical_scenes))
    sar_compat = evaluate_sar_optical_compatibility(sar_scenes, optical_scenes)

    # Save reports
    opt_report_file = out_dir / "optical_pair_opportunities.json"
    with open(opt_report_file, "w", encoding="utf-8") as f:
        json.dump(optical_pairs, f, indent=2)

    sar_report_file = out_dir / "sar_optical_compatibility.json"
    with open(sar_report_file, "w", encoding="utf-8") as f:
        json.dump(sar_compat, f, indent=2)

    print("\n" + "=" * 80)
    print("OPTICAL PAIR OPPORTUNITIES SUMMARY")
    print("=" * 80)
    for p in optical_pairs:
        stat = p["status"]
        t_id = p["target_scene_id"][:15]
        r_id = p["reference_scene_id"][:15]
        gap = p["temporal_gap_days"]
        ovl = p["spatial_overlap_min_fraction"] * 100
        print(f"[{stat:<12}] {t_id} <-> {r_id} | Gap: {gap}d | Overlap: {ovl:4.1f}% | {', '.join(p['reasons']) if p['reasons'] else 'QC PASSED'}")

    print("\n" + "=" * 80)
    print("SAR-OPTICAL MULTIMODAL COMPATIBILITY SUMMARY")
    print("=" * 80)
    viable_sar = [c for c in sar_compat if c["status"] in ("VIABLE_MULTIMODAL_OPPORTUNITY", "MARGINAL_DIAGNOSTIC")]
    for c in viable_sar:
        stat = c["status"]
        s_id = c["sar_scene_id"][:20]
        o_id = c["optical_scene_id"][:15]
        gap = c["temporal_gap_days"]
        ovl = c["spatial_overlap_optical_fraction"] * 100
        print(f"[{stat:<28}] SAR {s_id} <-> OPT {o_id} | Gap: {gap:2d}d | Overlap: {ovl:4.1f}%")
    print("=" * 80)

    return 0


if __name__ == "__main__":
    sys.exit(main())
