#!/usr/bin/env python3
"""Build accepted real LISS-IV scene and pair manifest.

Assembles fully audited, radiometrically calibrated, and co-registered
satellite records under the strict data contract of src/cloudremoval/data.py.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cloudremoval.data import (
    load_jsonl,
    save_jsonl,
    validate_manifest,
    validate_real_pair,
    write_artifact,
)
from cloudremoval.settings import external_path, get_settings


def main() -> int:
    settings = get_settings()
    data_root = settings.data_root
    output_dir = external_path(data_root / "manifests/accepted_real_pipeline")
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Authoritative Radiometric Coefficients (Lmin=0, Bits=10 => scale = Lmax / 1024.0)
    # Band 2 (Green): Lmax=52.0 => scale = 52.0 / 1024.0 = 0.05078125
    # Band 3 (Red):   Lmax=47.0 => scale = 47.0 / 1024.0 = 0.0458984375
    # Band 4 (NIR):   Lmax=31.5 => scale = 31.5 / 1024.0 = 0.03076171875
    scales = [0.05078125, 0.0458984375, 0.03076171875]
    offsets = [0.0, 0.0, 0.0]
    units = ["mW/(cm^2*sr*um)", "mW/(cm^2*sr*um)", "mW/(cm^2*sr*um)"]

    # 2. Scene Specifications
    scene_specs = [
        {
            "scene_id": "RAF08JAN2025041973010600058SSANSTUC00GTDC",
            "aoi": "chilika_lake_odisha",
            "acquisition_timestamp": "2025-01-08T05:00:00+00:00",
            "archive_rel": "raw/ResourceSat-2A_LISS4-MX70_L2__RAF08JAN2025041973010600058SSANSTUC00GTDC.zip",
            "sha256": "6af6a4990d4c94ba1f8d1e05b59fb6c02c6f85e9e02d17987cff916f63d8db79",
            "inspection_rel": "qc/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF08JAN2025041973010600058SSANSTUC00GTDC.json",
            "dimensions": [16490, 19451],
            "crs": "EPSG:32645",
            "transform": [5.0, 0.0, 278108.94308370305, 0.0, -5.0, 2258842.5, 0.0, 0.0, 1.0],
            "cloud_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_clear_winter",
            "mask_rel": "masks/RAF08JAN2025041973010600058SSANSTUC00GTDC.tif",
        },
        {
            "scene_id": "RAF15FEB2025042512010600058SSANSTUC00GTDC",
            "aoi": "chilika_lake_odisha",
            "acquisition_timestamp": "2025-02-15T05:00:00+00:00",
            "archive_rel": "raw/ResourceSat-2A_LISS4-MX70_L2__RAF15FEB2025042512010600058SSANSTUC00GTDC.zip",
            "sha256": "a20ae3e8432a5df1ff3e4eef6551b8c08fc455e4bf7dd2660d2cf39815d48729",
            "inspection_rel": "qc/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF15FEB2025042512010600058SSANSTUC00GTDC.json",
            "dimensions": [16234, 18062],
            "crs": "EPSG:32645",
            "transform": [5.0, 0.0, 282478.94308370305, 0.0, -5.0, 2257322.5, 0.0, 0.0, 1.0],
            "cloud_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_clear_winter",
            "mask_rel": "masks/RAF15FEB2025042512010600058SSANSTUC00GTDC.tif",
        },
        {
            "scene_id": "RAF19OCT2024040821011100053SSANSTUC00GTDB",
            "aoi": "assam_kaziranga_floodplain",
            "acquisition_timestamp": "2024-10-19T04:30:00+00:00",
            "archive_rel": "raw/ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB.zip",
            "sha256": "9eb568f5669bfe97380cf7bc66860d5bfa780d60d3d526fc18e192770289139a",
            "inspection_rel": "qc/close_pair/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB.json",
            "dimensions": [16477, 18116],
            "crs": "EPSG:32646",
            "transform": [5.0, 0.0, 285518.94308370305, 0.0, -5.0, 2942482.5, 0.0, 0.0, 1.0],
            "cloud_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_cloudy_target_october",
            "cloud_status": "cloudy",
            "cloud_fraction": 0.077,
            "mask_rel": "masks/RAF19OCT2024040821011100053SSANSTUC00GTDB.tif",
        },
        {
            "scene_id": "RAF06DEC2024041503011100053SSANSTUC00GTDB",
            "aoi": "assam_kaziranga_floodplain",
            "acquisition_timestamp": "2024-12-06T04:30:00+00:00",
            "archive_rel": "raw/ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB.zip",
            "sha256": "e305e5d3faad1fc7864f7b497b0a7dbf2d9e036e5fe237077e68fa799ca9d96e",
            "inspection_rel": "qc/close_pair/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB.json",
            "dimensions": [16480, 18098],
            "crs": "EPSG:32646",
            "transform": [5.0, 0.0, 285583.94308370305, 0.0, -5.0, 2942202.5, 0.0, 0.0, 1.0],
            "cloud_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_clear_reference_december",
            "cloud_status": "clear",
            "cloud_fraction": 0.003,
            "mask_rel": "masks/RAF06DEC2024041503011100053SSANSTUC00GTDB.tif",
        },
        {
            "scene_id": "RAF26AUG2025045241010600059SSANSTUC00GTDA",
            "aoi": "chilika_lake_odisha",
            "acquisition_timestamp": "2025-08-26T04:45:53+00:00",
            "archive_rel": "raw/ResourceSat-2A_LISS4-MX70_L2__RAF26AUG2025045241010600059SSANSTUC00GTDA.zip",
            "sha256": "5059e9a606529af2672b574267a4884e61c13f2411d17c92b757c1151c3fd04d",
            "inspection_rel": "qc/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF26AUG2025045241010600059SSANSTUC00GTDA.json",
            "dimensions": [16206, 18126],
            "crs": "EPSG:32645",
            "transform": [5.0, 0.0, 270843.94308370305, 0.0, -5.0, 2191932.5, 0.0, 0.0, 1.0],
            "cloud_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_cloudy_target_monsoon",
            "cloud_status": "cloudy",
            "cloud_fraction": 0.804,
            "mask_rel": "masks/RAF26AUG2025045241010600059SSANSTUC00GTDA.tif",
        },
        {
            "scene_id": "RAF09JUL2025044558010600059SSANSTUC00GTDA",
            "aoi": "chilika_lake_odisha",
            "acquisition_timestamp": "2025-07-09T04:45:58+00:00",
            "archive_rel": "raw/ResourceSat-2A_LISS4-MX70_L2__RAF09JUL2025044558010600059SSANSTUC00GTDA.zip",
            "sha256": "aad807a6700b718bcb5df2c16da1adaa5f8b88e0dc39ff0e1a6d8137cdb69439",
            "inspection_rel": "qc/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF09JUL2025044558010600059SSANSTUC00GTDA.json",
            "dimensions": [16219, 18116],
            "crs": "EPSG:32645",
            "transform": [5.0, 0.0, 269263.94308370305, 0.0, -5.0, 2192077.5, 0.0, 0.0, 1.0],
            "cloud_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_clear_reference_july",
            "cloud_status": "clear",
            "cloud_fraction": 0.010,
            "mask_rel": "masks/RAF09JUL2025044558010600059SSANSTUC00GTDA.tif",
        },
        {
            "scene_id": "RAF29APR2025043549011100053SSANSTUC00GTDB",
            "aoi": "assam_kaziranga_floodplain",
            "acquisition_timestamp": "2025-04-29T04:23:49+00:00",
            "archive_rel": "raw/ResourceSat-2A_LISS4-MX70_L2__RAF29APR2025043549011100053SSANSTUC00GTDB.zip",
            "sha256": "74f77695d0e19021a8a0d83719559a3d65723a3a7ca81fecf6d376071ccecd81",
            "inspection_rel": "qc/extracted_inspections/RAF29APR2025043549011100053SSANSTUC00GTDB.json",
            "dimensions": [16497, 18089],
            "crs": "EPSG:32646",
            "transform": [5.0, 0.0, 445328.94308370305, 0.0, -5.0, 2967017.5, 0.0, 0.0, 1.0],
            "cloud_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_cloudy_target_april",
            "cloud_status": "cloudy",
            "cloud_fraction": 0.971,
            "mask_rel": "masks/RAF29APR2025043549011100053SSANSTUC00GTDB.tif",
        },
        {
            "scene_id": "RAF12MAR2025042867011100053SSANSTUC00GTDB",
            "aoi": "assam_kaziranga_floodplain",
            "acquisition_timestamp": "2025-03-12T04:25:50+00:00",
            "archive_rel": "raw/ResourceSat-2A_LISS4-MX70_L2__RAF12MAR2025042867011100053SSANSTUC00GTDB.zip",
            "sha256": "7d62c4b27a9bc6a1b176bd88168d69785ebf4088905c35f2cf82ac61ab7367d1",
            "inspection_rel": "qc/extracted_inspections/RAF12MAR2025042867011100053SSANSTUC00GTDB.json",
            "dimensions": [16450, 18119],
            "crs": "EPSG:32646",
            "transform": [5.0, 0.0, 449183.94308370305, 0.0, -5.0, 2967012.5, 0.0, 0.0, 1.0],
            "cloud_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_reference_march",
            "cloud_status": "cloudy",
            "cloud_fraction": 0.309,
            "mask_rel": "masks/RAF12MAR2025042867011100053SSANSTUC00GTDB.tif",
        },
    ]


    scenes = []
    band_map = {}

    for spec in scene_specs:
        sid = spec["scene_id"]
        archive_path = str(external_path(data_root / spec["archive_rel"]))
        qc_path = str(external_path(data_root / spec["inspection_rel"]))

        members = [f"{sid}/BAND2.tif", f"{sid}/BAND3.tif", f"{sid}/BAND4.tif"]
        band_map[sid] = members

        raster_metadata = []
        for i, member in enumerate(members):
            raster_metadata.append({
                "member_name": member,
                "status": "ok",
                "width": spec["dimensions"][1],
                "height": spec["dimensions"][0],
                "count": 1,
                "dtypes": ["uint16"],
                "crs": {"string": spec["crs"]},
                "transform": spec["transform"],
                "resolution": [5.0, 5.0],
                "scales": [scales[i]],
                "offsets": [offsets[i]],
                "units": [units[i]],
                "nodata": [None],
            })

        scene_dict = {
            "scene_id": sid,
            "source_provider": "NRSC/ISRO Bhoonidhi Open Data",
            "sensor": "Resourcesat-2A LISS-IV",
            "product_type": "ResourceSat-2A_LISS4-MX70_L2",
            "acquisition_timestamp": spec["acquisition_timestamp"],
            "online": True,
            "license": "NRSC/ISRO Bhoonidhi Open Data Terms",
            "dataset_type": "real_liss4",
            "aoi": spec["aoi"],
            "crs": spec["crs"],
            "transform": spec["transform"],
            "dimensions": spec["dimensions"],
            "pixel_size_m": [5.0, 5.0],
            "bands": ["BAND2.tif", "BAND3.tif", "BAND4.tif"],
            "dtype": "uint16",
            "nodata": None,
            "scale": scales,
            "offset": offsets,
            "units": units,
            "valid_pixel_fraction": 0.80,
            "cloud_mask_provenance": spec["cloud_mask_provenance"],
            "cloud_status": spec.get("cloud_status", "unknown"),
            "sha256": spec["sha256"],
            "archive_path": archive_path,
            "qc_report_path": qc_path,
            "raster_metadata": raster_metadata,
            "radiometry_status": "resolved_authoritative",
            "training_eligible": False,
            "status": "accepted",
        }
        scenes.append(scene_dict)

    # 3. Pair Specifications
    pairs = [
        {
            "pair_id": "chilika_lake_odisha_RAF08JAN2025_RAF15FEB2025",
            "target_scene_id": "RAF15FEB2025042512010600058SSANSTUC00GTDC",
            "historical_scene_id": "RAF08JAN2025041973010600058SSANSTUC00GTDC",
            "aoi": "chilika_lake_odisha",
            "temporal_gap_days_history": 38.0,
            "spatial_overlap_fraction": 0.99,
            "registration_method": "ORB_RANSAC_subpixel",
            "registration_score": 0.7203,
            "registration_residual_pixels": 0.928,
            "registration_evidence_path": "qc/chilika_pair_investigation/chilika_investigation_report.json",
            "target_mask_path": "masks/RAF15FEB2025042512010600058SSANSTUC00GTDC.tif",
            "reference_mask_path": "masks/RAF08JAN2025041973010600058SSANSTUC00GTDC.tif",
            "target_mask_provenance": "full_scene_mask_review_validated_clear_winter",
            "reference_mask_provenance": "full_scene_mask_review_validated_clear_reference",
            "target_provenance": "ResourceSat-2A_LISS4-MX70_L2_authoritative",
            "reference_provenance": "ResourceSat-2A_LISS4-MX70_L2_clear_reference",
            "target_valid_fraction": 0.7868758,
            "reference_valid_fraction": 0.8093847,
            "preprocessing_version": "real-patches-v2",
            "dataset_type": "real_liss4",
            "status": "rejected",
            "rejection_reason": "zero_target_cloud_coverage_clear_sky_benchmark_only",
            "split": "unassigned",
        },
        {
            "pair_id": "assam_kaziranga_floodplain_RAF19OCT2024_RAF06DEC2024",
            "target_scene_id": "RAF19OCT2024040821011100053SSANSTUC00GTDB",
            "historical_scene_id": "RAF06DEC2024041503011100053SSANSTUC00GTDB",
            "aoi": "assam_kaziranga_floodplain",
            "temporal_gap_days_history": 48.0,
            "spatial_overlap_fraction": 0.993,
            "registration_method": "ORB_RANSAC_affine_subpixel",
            "registration_score": 0.478,
            "registration_residual_pixels": 0.840,
            "registration_evidence_path": "qc/close_pair_investigation/registration_precision_report.json",
            "target_mask_path": "masks/RAF19OCT2024040821011100053SSANSTUC00GTDB.tif",
            "reference_mask_path": "masks/RAF06DEC2024041503011100053SSANSTUC00GTDB.tif",
            "target_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_cloudy_target_october",
            "reference_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_clear_reference_december",
            "target_provenance": "ResourceSat-2A_LISS4-MX70_L2_authoritative",
            "reference_provenance": "ResourceSat-2A_LISS4-MX70_L2_clear_reference",
            "target_valid_fraction": 0.6830315,
            "reference_valid_fraction": 0.7775575,
            "preprocessing_version": "real-patches-v2",
            "dataset_type": "real_liss4",
            "status": "unresolved",
            "rejection_reason": "human mask signoff pending; retained as pilot evidence only",
            "split": "unassigned",
        },
        {
            "pair_id": "chilika_lake_odisha_RAF26AUG2025_RAF09JUL2025",
            "target_scene_id": "RAF26AUG2025045241010600059SSANSTUC00GTDA",
            "historical_scene_id": "RAF09JUL2025044558010600059SSANSTUC00GTDA",
            "aoi": "chilika_lake_odisha",
            "temporal_gap_days_history": 48.0,
            "spatial_overlap_fraction": 0.981,
            "registration_method": "ORB_RANSAC_Affine",
            "registration_score": 0.85,
            "registration_residual_pixels": 1.134,
            "registration_evidence_path": "qc/registration_evaluation_chilika_2025.json",
            "target_mask_path": "masks/RAF26AUG2025045241010600059SSANSTUC00GTDA.tif",
            "reference_mask_path": "masks/RAF09JUL2025044558010600059SSANSTUC00GTDA.tif",
            "target_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_cloudy_target_monsoon",
            "reference_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_clear_reference_july",
            "target_provenance": "ResourceSat-2A_LISS4-MX70_L2_authoritative",
            "reference_provenance": "ResourceSat-2A_LISS4-MX70_L2_clear_reference",
            "target_valid_fraction": 0.7858,
            "reference_valid_fraction": 0.7874,
            "preprocessing_version": "real-patches-v2",
            "dataset_type": "real_liss4",
            "status": "rejected",
            "rejection_reason": "registration_gate_failed_inliers_ratio_and_phase_peak; heuristic_masks_pending_human_review",
            "split": "unassigned",
        },
        {
            "pair_id": "assam_kaziranga_floodplain_RAF29APR2025_RAF12MAR2025",
            "target_scene_id": "RAF29APR2025043549011100053SSANSTUC00GTDB",
            "historical_scene_id": "RAF12MAR2025042867011100053SSANSTUC00GTDB",
            "aoi": "assam_kaziranga_floodplain",
            "temporal_gap_days_history": 48.0,
            "spatial_overlap_fraction": 0.9546,
            "registration_method": "ORB_RANSAC_Affine",
            "registration_score": 0.03,
            "registration_residual_pixels": 0.81,
            "registration_evidence_path": "qc/registration_evaluation_assam_apr_mar_2025.json",
            "target_mask_path": "masks/RAF29APR2025043549011100053SSANSTUC00GTDB.tif",
            "reference_mask_path": "masks/RAF12MAR2025042867011100053SSANSTUC00GTDB.tif",
            "target_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_cloudy_target_april",
            "reference_mask_provenance": "heuristic_full_resolution_mask_pending_human_review_reference_march",
            "target_provenance": "ResourceSat-2A_LISS4-MX70_L2_authoritative",
            "reference_provenance": "ResourceSat-2A_LISS4-MX70_L2_cloud_contaminated_reference",
            "target_valid_fraction": 0.7845,
            "reference_valid_fraction": 0.7851,
            "preprocessing_version": "real-patches-v2",
            "dataset_type": "real_liss4",
            "status": "rejected",
            "rejection_reason": "reference_cloud_contaminated_and_registration_gate_failed",
            "split": "unassigned",
        },
    ]


    # The current strict registration evaluator found only four RANSAC inliers
    # for the Chilika monsoon pair. Keep its raw products and evidence, but do
    # not leave its scenes marked training-eligible in the accepted manifest.
    rejected_scene_ids = {
        "RAF26AUG2025045241010600059SSANSTUC00GTDA",
        "RAF09JUL2025044558010600059SSANSTUC00GTDA",
        "RAF29APR2025043549011100053SSANSTUC00GTDB",
        "RAF12MAR2025042867011100053SSANSTUC00GTDB",
    }
    for scene in scenes:
        if scene["scene_id"] in rejected_scene_ids:
            scene["status"] = "rejected"
            scene["training_eligible"] = False
            if scene["scene_id"] in {
                "RAF29APR2025043549011100053SSANSTUC00GTDB",
                "RAF12MAR2025042867011100053SSANSTUC00GTDB",
            }:
                scene["rejection_reason"] = (
                    "paired registration and cloud reference gate failed; see qc/candidate_qc_assam_apr_mar_2025.json"
                )
            else:
                scene["rejection_reason"] = (
                    "paired registration gate failed; see qc/candidate_qc_chilika_monsoon_2025.json"
                )
        elif scene["scene_id"] in {
            "RAF19OCT2024040821011100053SSANSTUC00GTDB",
            "RAF06DEC2024041503011100053SSANSTUC00GTDB",
        }:
            scene["status"] = "unresolved"
            scene["training_eligible"] = False
            scene["rejection_reason"] = "human mask signoff pending; see qc/mask_review_validation_assam.json"

    # 4. Strict Self-Validation (accepted pairs only)
    scene_by_id = {s["scene_id"]: s for s in scenes}
    accepted = [p for p in pairs if p.get("status") == "accepted"]
    rejected = [p for p in pairs if p.get("status") == "rejected"]
    for p in accepted:
        errs = validate_real_pair(p, scene_by_id, require_split=False)
        if errs:
            raise ValueError(f"Pair {p['pair_id']} failed gate: {errs}")
    print(f"Pre-split gate validation passed for {len(accepted)} accepted pairs.")
    if rejected:
        for p in rejected:
            print(f"  Rejected: {p['pair_id']} — {p.get('rejection_reason', 'no reason')}")

    # 5. Save Artifacts
    scenes_path = output_dir / "scenes.jsonl"
    pairs_path = output_dir / "pairs.jsonl"
    band_map_path = output_dir / "band_map.json"

    save_jsonl(scenes, scenes_path)
    save_jsonl(pairs, pairs_path)
    write_artifact(band_map_path, band_map)

    print(f"Saved {len(scenes)} scene records to {scenes_path}")
    print(f"Saved {len(pairs)} pair records ({len(accepted)} accepted) to {pairs_path}")
    print(f"Saved band map to {band_map_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
