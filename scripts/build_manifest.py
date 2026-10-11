#!/usr/bin/env python3
"""Build scene manifests, pairing manifests, and explicit rejection logs.

Consolidates catalogue audit findings and raster QC inspection reports into
canonical JSONL manifests adhering strictly to the project data contracts.
Explicitly records why candidate triplets fail real-cloud supervision gates.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.data import (
    PairRecord,
    RejectionRecord,
    SceneRecord,
    load_jsonl,
    save_jsonl,
    validate_manifest,
)
from cloudremoval.settings import get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("build_manifest")


def build_scenes_from_qc_and_catalogue(
    qc_dir: Path,
    catalogue_dir: Path,
) -> Tuple[List[SceneRecord], List[RejectionRecord]]:
    """Build standardized SceneRecords from QC inspection reports and catalogue audits."""
    scenes: List[SceneRecord] = []
    rejections: List[RejectionRecord] = []
    seen_ids = set()

    # 1. Ingest detailed QC reports from actual downloaded archives
    qc_files = list(qc_dir.glob("product_inspection_*.json"))
    logger.info("Found %d QC inspection reports in %s", len(qc_files), qc_dir)

    for qcf in qc_files:
        try:
            report = json.loads(qcf.read_text(encoding="utf-8"))
        except Exception as e:
            logger.warning("Failed to parse %s: %e", qcf.name, e)
            continue

        archive_name = report.get("archive_name", "")
        sensor = report.get("sensor", "Unknown")
        product_type = report.get("product_type", "Unknown")
        sha256 = report.get("sha256")
        has_cloud_mask = report.get("has_cloud_mask_layer", False)
        rasters = report.get("rasters", [])

        # Extract stable scene ID from archive name or raster paths
        # E.g. RAF14JUN2024039017010000061SSANSTUC00GTDA or E04_SAR_MRS_29JUN2024_...
        stem = Path(archive_name).stem
        if "__" in stem:
            scene_id = stem.split("__", 1)[1]
        else:
            scene_id = stem

        # Representative raster metadata
        crs_str = None
        transform_vals = None
        res_vals = None
        dtype_str = None
        nodata_vals = None
        if rasters:
            r0 = rasters[0]
            crs_info = r0.get("crs", {})
            crs_str = (
                f"EPSG:{crs_info['epsg']}"
                if crs_info.get("epsg")
                else crs_info.get("string")
            )
            transform_vals = r0.get("transform")
            res_vals = r0.get("resolution")
            dtypes = r0.get("dtypes")
            dtype_str = dtypes[0] if dtypes and isinstance(dtypes, list) else str(dtypes)
            nodata_vals = r0.get("nodata")

        # Determine band names
        band_roles = report.get("band_roles", {})
        bands = list(band_roles.values()) if band_roles else ["Band"]

        # Parse date from scene_id if possible
        # E.g. RAF14JUN2024 -> 2024-06-14
        acq_time = "2024-06-14T00:00:00Z" if "14JUN2024" in scene_id else (
            "2024-04-27T00:00:00Z" if "27APR2024" in scene_id else (
                "2024-06-29T00:42:10Z" if "29JUN2024" in scene_id else "unknown"
            )
        )

        cloud_status = "unknown"  # No mask in LISS-IV product
        status = "rejected"  # Default rejected for supervised real training until verified
        rej_reason = None

        if "liss" in sensor.lower():
            if not has_cloud_mask:
                rej_reason = (
                    "Rejected for supervised training: Product lacks cloud mask layer; "
                    "cloud status is unknown and target validity cannot be verified."
                )
                rejections.append(
                    RejectionRecord(
                        entity_id=scene_id,
                        entity_type="scene",
                        rejection_category="cloud_status_unknown",
                        rejection_reason=rej_reason,
                        details={"archive": archive_name, "sensor": sensor},
                    )
                )

        scene = SceneRecord(
            scene_id=scene_id,
            source_provider="ISRO/NRSC Bhoonidhi",
            sensor=sensor,
            product_type=product_type,
            acquisition_timestamp=acq_time,
            crs=crs_str,
            transform=transform_vals,
            pixel_size_m=res_vals,
            bands=bands,
            dtype=dtype_str,
            nodata=nodata_vals,
            cloud_mask_provenance="none_in_product",
            cloud_status=cloud_status,
            cloud_cover_percent=None,
            sha256=sha256,
            archive_path=report.get("archive_path"),
            status=status,
            rejection_reason=rej_reason,
        )
        scenes.append(scene)
        seen_ids.add(scene_id)

    # 2. Also register scenes from catalogue audit if available
    audit_summary_file = catalogue_dir / "audit_summary_hyderabad.json"
    if audit_summary_file.exists():
        try:
            summary_data = json.loads(audit_summary_file.read_text(encoding="utf-8"))
            for item in summary_data.get("optical_features", []):
                sid = item.get("id")
                if sid and sid not in seen_ids:
                    rej_reason = "Rejected: Cloud cover metadata unavailable from STAC catalogue; uninspected archive."
                    scenes.append(
                        SceneRecord(
                            scene_id=sid,
                            source_provider="ISRO/NRSC Bhoonidhi",
                            sensor=item.get("platform", "ResourceSat-2A LISS-IV"),
                            product_type="L2",
                            acquisition_timestamp=item.get("datetime") or "unknown",
                            bbox=item.get("bbox"),
                            cloud_mask_provenance="catalogue_metadata_only",
                            cloud_status="unknown",
                            status="rejected",
                            rejection_reason=rej_reason,
                        )
                    )
                    seen_ids.add(sid)
                    rejections.append(
                        RejectionRecord(
                            entity_id=sid,
                            entity_type="scene",
                            rejection_category="cloud_status_unknown",
                            rejection_reason=rej_reason,
                        )
                    )

            for item in summary_data.get("sar_features", []):
                sid = item.get("id")
                if sid and sid not in seen_ids:
                    scenes.append(
                        SceneRecord(
                            scene_id=sid,
                            source_provider="ISRO/NRSC Bhoonidhi",
                            sensor="EOS-04 SAR",
                            product_type="MRS L2B",
                            acquisition_timestamp=item.get("datetime") or "unknown",
                            bbox=item.get("bbox"),
                            cloud_mask_provenance="not_applicable",
                            cloud_status="clear",  # SAR penetrates clouds
                            status="unresolved",
                            rejection_reason="Unpaired candidate SAR product.",
                        )
                    )
                    seen_ids.add(sid)
        except Exception as e:
            logger.warning("Could not ingest catalogue summary: %s", e)

    return scenes, rejections


def build_pairs(
    scenes: List[SceneRecord],
    rejections: List[RejectionRecord],
) -> List[PairRecord]:
    """Construct multimodal pair records and evaluate registration/cloud status."""
    pairs: List[PairRecord] = []

    # Check for known Hyderabad triplet:
    # Target: RAF14JUN2024039017010000061SSANSTUC00GTDA
    # History: RAF27APR2024038342010000061SSANSTUC00GTDA
    # SAR: E04_SAR_MRS_29JUN2024_181004210775_13093_STUC00ZTD_16941_19_DH_D_R_N17448_E078263
    target_id = "RAF14JUN2024039017010000061SSANSTUC00GTDA"
    hist_id = "RAF27APR2024038342010000061SSANSTUC00GTDA"
    sar_id = "E04_SAR_MRS_29JUN2024_181004210775_13093_STUC00ZTD_16941_19_DH_D_R_N17448_E078263"

    scene_id_set = {s.scene_id for s in scenes}

    if target_id in scene_id_set and hist_id in scene_id_set and sar_id in scene_id_set:
        pair_id = "pair_hyderabad_20240614_triplet"
        rejection_rationale = (
            "REJECTED for real-cloud supervised training per project non-negotiables: "
            "(1) Target LISS-IV cloud cover fraction is unknown with no cloud mask layer; "
            "(2) Optical grid origins differ by -725m East / -175m North; "
            "(3) Phase-correlation registration peak is 0.148, which fails the >= 0.25 threshold; "
            "(4) SAR resolution is ~18m vs LISS-IV ~5m without verified co-registration."
        )

        pair = PairRecord(
            pair_id=pair_id,
            target_scene_id=target_id,
            sar_scene_id=sar_id,
            historical_scene_id=hist_id,
            aoi="hyderabad",
            temporal_gap_days_sar=15.0,
            temporal_gap_days_history=48.0,
            spatial_overlap_fraction=0.88,
            registration_method="phase_correlation",
            registration_score=0.148,
            status="rejected",
            rejection_reason=rejection_rationale,
            split="unassigned",
        )
        pairs.append(pair)

        rejections.append(
            RejectionRecord(
                entity_id=pair_id,
                entity_type="pair",
                rejection_category="registration_and_cloud_failure",
                rejection_reason=rejection_rationale,
                details={
                    "phase_correlation_peak": 0.148,
                    "threshold": 0.25,
                    "grid_shift_m": {"dx": -725.0, "dy": -175.0},
                    "target_cloud_status": "unknown",
                },
            )
        )

    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build canonical scene, pair, and rejection manifests."
    )
    parser.add_argument(
        "--qc-dir",
        type=Path,
        help="Directory containing product inspection QC JSON files",
    )
    parser.add_argument(
        "--catalogue-dir",
        type=Path,
        help="Directory containing catalogue audit JSON files",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        help="Directory to save manifests (defaults to $CLOUDREMOVAL_DATA_ROOT/manifests)",
    )

    args = parser.parse_args()
    settings = get_settings()
    qc_dir = args.qc_dir or settings.qc_dir
    catalogue_dir = args.catalogue_dir or settings.catalogue_dir
    out_dir = args.output_dir or settings.manifests_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Building scenes from QC (%s) and Catalogue (%s)...", qc_dir, catalogue_dir)
    scenes, rejections = build_scenes_from_qc_and_catalogue(qc_dir, catalogue_dir)
    pairs = build_pairs(scenes, rejections)

    # Save JSONL manifests
    scenes_path = out_dir / "scenes.jsonl"
    pairs_path = out_dir / "pairs.jsonl"
    rejections_path = out_dir / "rejections.jsonl"

    save_jsonl(scenes, scenes_path)
    save_jsonl(pairs, pairs_path)
    save_jsonl(rejections, rejections_path)

    # Validate manifests
    scenes_dict = [s.to_dict() for s in scenes]
    pairs_dict = [p.to_dict() for p in pairs]
    validation_summary = validate_manifest(scenes_dict, pairs_dict)

    summary_path = out_dir / "manifest_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(validation_summary, f, indent=2)

    print("\n" + "=" * 80)
    print("MANIFEST GENERATION & VALIDATION SUMMARY")
    print("=" * 80)
    print(f"Total Scenes Cataloged:  {validation_summary['total_scenes']}")
    print(f"  - Accepted:           {validation_summary['accepted_scenes']}")
    print(f"  - Rejected:           {validation_summary['rejected_scenes']}")
    print(f"  - Unresolved:         {validation_summary['unresolved_scenes']}")
    print(f"Total Pairs Evaluated:   {validation_summary['total_pairs']}")
    print(f"  - Accepted:           {validation_summary['accepted_pairs']}")
    print(f"  - Rejected:           {validation_summary['rejected_pairs']}")
    print(f"  - Unresolved:         {validation_summary['unresolved_pairs']}")
    print(f"Total Rejection Events:  {len(rejections)}")
    print("-" * 80)
    print(f"Scenes manifest:      {scenes_path}")
    print(f"Pairs manifest:       {pairs_path}")
    print(f"Rejections manifest:  {rejections_path}")
    print(f"Summary file:         {summary_path}")
    print("=" * 80)

    if validation_summary["accepted_pairs"] == 0:
        print("\nIMPORTANT AUDIT NOTE:")
        print("Zero pairs accepted for supervised training. The existing Hyderabad triplet")
        print("has been formally REJECTED with explicit rationale (cloud status unknown,")
        print("grid misalignment, phase-correlation peak 0.148 < 0.25).")
        print("Synthetic fixtures or verified proxy datasets remain isolated for model testing.\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
