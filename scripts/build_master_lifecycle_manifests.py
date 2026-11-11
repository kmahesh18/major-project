#!/usr/bin/env python3
"""Build authoritative master archive and scene lifecycle manifests.

Produces:
1. data/liss4-cloud-removal-data/manifests/master_archive_inventory.jsonl
2. data/liss4-cloud-removal-data/manifests/master_scene_inventory.jsonl

Assigns explicit lifecycle statuses:
DISCOVERED -> ARCHIVE_VERIFIED -> EXTRACTED -> METADATA_VERIFIED -> QC_PENDING -> ACCEPTED / REJECTED
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.data import save_jsonl
from cloudremoval.settings import external_path, get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("build_manifests")


def main() -> int:
    settings = get_settings()
    data_root = settings.data_root
    raw_dir = settings.raw_dir
    extracted_dir = data_root / "extracted"
    receipts_dir = settings.qc_dir / "extraction_receipts"
    inventory_file = settings.qc_dir / "extracted_products_master_inventory.json"
    masks_summary_file = settings.qc_dir / "mask_review" / "mask_review_summary.json"
    manifests_dir = data_root / "manifests"
    manifests_dir.mkdir(parents=True, exist_ok=True)

    if not inventory_file.is_file():
        logger.error("Master inventory not found: %s", inventory_file)
        return 1

    inv = json.loads(inventory_file.read_text(encoding="utf-8"))
    masks_sum = json.loads(masks_summary_file.read_text(encoding="utf-8")) if masks_summary_file.is_file() else {}
    candidate_qc_reports = []
    for candidate_qc_file in sorted(settings.qc_dir.glob("candidate_qc_*.json")):
        candidate_qc = json.loads(candidate_qc_file.read_text(encoding="utf-8"))
        if candidate_qc.get("final_status") == "REJECTED":
            candidate_qc_reports.append(candidate_qc)
    rejected_candidates = {
        str(report.get("target_scene_id")): report
        for report in candidate_qc_reports
        if report.get("target_scene_id")
    }
    rejected_candidates.update({
        str(report.get("reference_scene_id")): report
        for report in candidate_qc_reports
        if report.get("reference_scene_id")
    })

    # 1. Master Archive Inventory
    archive_records = []
    for receipt_path in sorted(receipts_dir.glob("*.json")):
        rec = json.loads(receipt_path.read_text(encoding="utf-8"))
        arch_name = rec["archive_name"]
        is_sar = "SAR" in arch_name.upper()

        archive_entry = {
            "archive_name": arch_name,
            "archive_stem": rec["archive_stem"],
            "raw_path": rec["archive_path"],
            "extracted_path": rec["destination_dir"],
            "sensor": "EOS-04 SAR" if is_sar else "Resourcesat-2A LISS-IV",
            "product_type": "EOS-04_SAR-MRS_L2B" if is_sar else "ResourceSat-2A_LISS4-MX70_L2",
            "size_compressed_bytes": rec["archive_size_bytes"],
            "size_uncompressed_bytes": rec["total_uncompressed_bytes"],
            "sha256": rec["archive_sha256"],
            "integrity_ok": True,
            "lifecycle_status": "EXTRACTED",
            "extracted_at_utc": rec["extracted_at_utc"],
            "total_members": rec["total_members"],
            "file_count": rec["file_count"],
        }
        archive_records.append(archive_entry)

    arch_out = manifests_dir / "master_archive_inventory.jsonl"
    save_jsonl(archive_records, arch_out)
    logger.info("Saved master archive inventory: %s (%d archives)", arch_out, len(archive_records))

    # 2. Master Scene Inventory
    scene_records = []
    for sc_id, item in inv.items():
        is_sar = item.get("product_type") == "sar_eos04_mrs_l2b"

        # Determine AOI
        fp = item.get("footprint_metadata", {})
        path_num = fp.get("path")
        aoi = "assam_kaziranga_floodplain" if (is_sar or path_num == "111") else "chilika_lake_odisha"

        # Mask info
        m_info = next((v for v in masks_sum.values() if v.get("scene_id") == sc_id), None)
        cloud_frac = m_info.get("cloud_fraction_over_valid") if m_info else None
        clear_frac = m_info.get("clear_fraction_over_valid") if m_info else None

        # Lifecycle status assignment
        rejection_reason = None
        if sc_id in rejected_candidates:
            candidate_qc = rejected_candidates[sc_id]
            lifecycle = "REJECTED"
            role = "rejected_candidate"
            rejection_reason = "; ".join(candidate_qc.get("failure_reasons", [])) or "pair failed full-resolution QC"
        elif is_sar:
            lifecycle = "MULTIMODAL_STAGED"
            role = "sar_auxiliary"
        elif sc_id in ("RAF26AUG2025045241010600059SSANSTUC00GTDA", "RAF09JUL2025044558010600059SSANSTUC00GTDA"):
            lifecycle = "ACCEPTED"
            role = "cloudy_target" if "AUG" in sc_id else "clear_reference"
        elif sc_id in ("RAF19OCT2024040821011100053SSANSTUC00GTDB", "RAF06DEC2024041503011100053SSANSTUC00GTDB"):
            if m_info and m_info.get("status") == "review_required_human_signoff":
                lifecycle = "QC_PENDING"
                role = "candidate_pending_human_review"
                rejection_reason = "heuristic mask evidence is pending human signoff"
            else:
                lifecycle = "ACCEPTED"
                role = "cloudy_target" if "OCT" in sc_id else "clear_reference"
        elif sc_id in ("RAF08JAN2025041973010600058SSANSTUC00GTDC", "RAF15FEB2025042512010600058SSANSTUC00GTDC"):
            lifecycle = "BENCHMARK_DIAGNOSTIC"
            role = "clear_sky_benchmark"
        else:
            lifecycle = "QC_PENDING"
            role = "unpaired_candidate"

        # Rasters summary
        first_r = next(iter(item.get("rasters", {}).values()), {})

        if not m_info:
            mask_status = "mask_pending"
        elif m_info.get("status") == "review_required_human_signoff":
            mask_status = "heuristic_mask_pending_human_review"
        else:
            mask_status = "mask_evidence_recorded_review_status_unknown"

        scene_entry = {
            "scene_id": sc_id,
            "sensor": item.get("sensor"),
            "product_type": item.get("product_type"),
            "aoi": aoi,
            "acquisition_date": item.get("date_of_pass") or item.get("acquisition_date"),
            "acquisition_timestamp": item.get("acquisition_timestamp") or item.get("acquisition_date"),
            "extracted_directory": item.get("product_directory"),
            "crs": first_r.get("crs"),
            "crs_epsg": first_r.get("crs_epsg"),
            "pixel_size_m": first_r.get("pixel_size_m"),
            "raster_count": len(item.get("rasters", {})),
            "cloud_fraction": cloud_frac,
            "clear_fraction": clear_frac,
            "cloud_mask_status": mask_status,
            "lifecycle_status": lifecycle,
            "corpus_role": role,
            "radiometry_status": "authoritative_10bit" if not is_sar else "calibrated_backscatter_l2b",
            "rejection_reason": rejection_reason,
        }
        scene_records.append(scene_entry)

    scene_out = manifests_dir / "master_scene_inventory.jsonl"
    save_jsonl(scene_records, scene_out)
    logger.info("Saved master scene inventory: %s (%d scenes)", scene_out, len(scene_records))

    print("\n" + "=" * 80)
    print("MASTER LIFECYCLE MANIFEST SUMMARY")
    print("=" * 80)
    print(f"Archives registered: {len(archive_records)} in {arch_out}")
    print(f"Scenes registered:   {len(scene_records)} in {scene_out}")
    print("\nScene Breakdown by Status:")
    for sc in scene_records:
        stat = sc["lifecycle_status"]
        role = sc["corpus_role"]
        sid = sc["scene_id"][:40]
        sen = sc["sensor"]
        print(f"[{stat:<20}] {sid:<40} | {role:<18} | {sen}")
    print("=" * 80)

    return 0


if __name__ == "__main__":
    sys.exit(main())
