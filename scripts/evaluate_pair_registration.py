#!/usr/bin/env python3
"""Evaluate co-registration precision between two LISS-IV scenes.

Measures:
1. Spatial footprint overlap fraction in geographic coordinates.
2. ORB feature matching + RANSAC affine transform on clear ground regions.
3. Sub-pixel residual statistics (mean, std, max).
4. Unshifted vs shifted phase correlation peak.

Adheres to Gate 6: Spatial Co-Registration criteria.
"""
from __future__ import annotations

import argparse
import math
import logging
import sys
from pathlib import Path
from typing import Any, Dict

import cv2
import numpy as np
import rasterio
from rasterio.windows import from_bounds

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.data import write_artifact
from cloudremoval.settings import external_path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("pair_registration")


def to_8bit(arr: np.ndarray) -> np.ndarray:
    """Robust percentile contrast stretching to 8-bit for feature matching."""
    val = arr[arr > 0]
    if len(val) == 0:
        return np.zeros_like(arr, dtype=np.uint8)
    p2, p98 = np.percentile(val, 2), np.percentile(val, 98)
    s = np.clip((arr - p2) / max(1e-5, p98 - p2), 0, 1) * 255.0
    return s.astype(np.uint8)


def registration_gate_failures(
    overlap_target: float,
    overlap_reference: float,
    inliers: int,
    inlier_ratio: float,
    mean_residual: float,
    phase_peak: float,
) -> list[str]:
    """Return every Gate 6 failure instead of accepting partial evidence."""
    failures = []
    values = (overlap_target, overlap_reference, inliers, inlier_ratio, mean_residual, phase_peak)
    if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in values):
        return ["ERR_REGISTRATION_NONFINITE_OR_MISSING_METRICS"]
    if not (0 <= overlap_target <= 1 and 0 <= overlap_reference <= 1 and 0 <= inlier_ratio <= 1
            and inliers >= 0 and int(inliers) == inliers and mean_residual >= 0):
        return ["ERR_REGISTRATION_INVALID_METRICS"]
    if min(overlap_target, overlap_reference) < 0.80:
        failures.append("ERR_REGISTRATION_OVERLAP_BELOW_80_PERCENT")
    if inliers < 100:
        failures.append("ERR_REGISTRATION_INLIERS_BELOW_100")
    if inlier_ratio < 0.40:
        failures.append("ERR_REGISTRATION_INLIER_RATIO_BELOW_40_PERCENT")
    if mean_residual > 1.50:
        failures.append("ERR_REGISTRATION_RESIDUAL_EXCEEDED_1_50_PIXELS")
    if phase_peak <= 0.30:
        failures.append("ERR_REGISTRATION_PHASE_PEAK_BELOW_0_30")
    return failures


def evaluate_pair(
    target_archive: Path,
    target_id: str,
    ref_archive: Path,
    ref_id: str,
    output_path: Path,
) -> Dict[str, Any]:
    vsi_target = f"/vsizip/{target_archive}/{target_id}/BAND3.tif"
    vsi_ref = f"/vsizip/{ref_archive}/{ref_id}/BAND3.tif"

    logger.info("Opening rasters for co-registration analysis...")
    with rasterio.open(vsi_target) as s_tgt, rasterio.open(vsi_ref) as s_ref:
        if not s_tgt.crs or s_tgt.crs != s_ref.crs or s_tgt.res != s_ref.res:
            raise ValueError("Registration diagnostic requires matching known CRS and pixel size")
        b_tgt = s_tgt.bounds
        b_ref = s_ref.bounds

        # Overlap box in projected coordinates
        inter_left = max(b_tgt.left, b_ref.left)
        inter_bottom = max(b_tgt.bottom, b_ref.bottom)
        inter_right = min(b_tgt.right, b_ref.right)
        inter_top = min(b_tgt.top, b_ref.top)

        if inter_right <= inter_left or inter_top <= inter_bottom:
            raise ValueError("No spatial overlap between target and reference rasters")

        area_tgt = (b_tgt.right - b_tgt.left) * (b_tgt.top - b_tgt.bottom)
        area_ref = (b_ref.right - b_ref.left) * (b_ref.top - b_ref.bottom)
        area_inter = (inter_right - inter_left) * (inter_top - inter_bottom)

        overlap_tgt = area_inter / area_tgt
        overlap_ref = area_inter / area_ref
        logger.info("Spatial overlap: %.1f%% of target, %.1f%% of reference", overlap_tgt * 100, overlap_ref * 100)

        # Select test regions within the overlap area (avoiding pure clouds or pure water)
        # Center tile
        cx = (inter_left + inter_right) / 2.0
        cy = (inter_bottom + inter_top) / 2.0
        tile_size_m = 2048 * 5.0  # ~10 km window

        win_tgt = from_bounds(cx - tile_size_m/2, cy - tile_size_m/2,
                              cx + tile_size_m/2, cy + tile_size_m/2, s_tgt.transform)
        win_ref = from_bounds(cx - tile_size_m/2, cy - tile_size_m/2,
                              cx + tile_size_m/2, cy + tile_size_m/2, s_ref.transform)

        arr_tgt = s_tgt.read(1, window=win_tgt).astype(np.float32)
        arr_ref = s_ref.read(1, window=win_ref).astype(np.float32)

        # Phase correlation unshifted
        shift_raw, resp_raw = cv2.phaseCorrelate(arr_tgt, arr_ref)
        logger.info("Raw phase correlation: shift=(%.2f, %.2f) px, peak=%.4f",
                    shift_raw[0], shift_raw[1], resp_raw)

        # ORB feature matching
        img_tgt = to_8bit(arr_tgt)
        img_ref = to_8bit(arr_ref)

        orb = cv2.ORB_create(nfeatures=5000)
        kp1, des1 = orb.detectAndCompute(img_tgt, None)
        kp2, des2 = orb.detectAndCompute(img_ref, None)

        if des1 is None or des2 is None or len(des1) < 10 or len(des2) < 10:
            logger.warning("Few ORB features detected in center window; testing offset region...")
            # Try northern quarter of overlap
            cy_north = cy + (inter_top - cy) / 2.0
            win_tgt = from_bounds(cx - tile_size_m/2, cy_north - tile_size_m/2,
                                  cx + tile_size_m/2, cy_north + tile_size_m/2, s_tgt.transform)
            win_ref = from_bounds(cx - tile_size_m/2, cy_north - tile_size_m/2,
                                  cx + tile_size_m/2, cy_north + tile_size_m/2, s_ref.transform)
            arr_tgt = s_tgt.read(1, window=win_tgt).astype(np.float32)
            arr_ref = s_ref.read(1, window=win_ref).astype(np.float32)
            shift_raw, resp_raw = cv2.phaseCorrelate(arr_tgt, arr_ref)
            img_tgt = to_8bit(arr_tgt)
            img_ref = to_8bit(arr_ref)
            kp1, des1 = orb.detectAndCompute(img_tgt, None)
            kp2, des2 = orb.detectAndCompute(img_ref, None)

        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        matches = bf.match(des1, des2) if (des1 is not None and des2 is not None) else []
        logger.info("ORB matches found: %d", len(matches))

        if len(matches) >= 8:
            pts1 = np.float32([kp1[m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
            pts2 = np.float32([kp2[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)

            M, mask = cv2.estimateAffinePartial2D(pts1, pts2, method=cv2.RANSAC, ransacReprojThreshold=3.0)
            inliers = mask.ravel() == 1 if mask is not None else np.zeros(len(matches), dtype=bool)
            num_inliers = int(inliers.sum())
            inlier_ratio = num_inliers / len(matches) if matches else 0

            if num_inliers >= 4 and M is not None:
                dx_px = float(M[0, 2])
                dy_px = float(M[1, 2])
                diff = pts2[inliers] - cv2.transform(pts1[inliers], M)
                residuals = np.linalg.norm(diff, axis=-1)
                mean_res = float(np.mean(residuals))
                std_res = float(np.std(residuals))
            else:
                dx_px, dy_px = float(shift_raw[0]), float(shift_raw[1])
                mean_res = float(np.hypot(dx_px, dy_px))
                std_res = 0.0
                num_inliers = 0
                inlier_ratio = 0.0
        else:
            dx_px, dy_px = float(shift_raw[0]), float(shift_raw[1])
            mean_res = float(np.hypot(dx_px, dy_px))
            std_res = 0.0
            num_inliers = 0
            inlier_ratio = 0.0

        header_shift_x = (s_tgt.transform[2] - s_ref.transform[2]) / 5.0
        header_shift_y = (s_tgt.transform[5] - s_ref.transform[5]) / 5.0

        # Gate 6 is deliberately conjunctive.  A large footprint overlap or a
        # low residual from only a handful of accidental matches is not enough
        # to establish co-registration.
        rmse = float(np.hypot(mean_res, std_res))
        gate_failures = registration_gate_failures(
            overlap_tgt,
            overlap_ref,
            num_inliers,
            inlier_ratio,
            rmse,
            float(resp_raw),
        )
        registration_pass = not gate_failures

        report = {
            "target_scene_id": target_id,
            "reference_scene_id": ref_id,
            "spatial_overlap": {
                "measurement_scope": "raster_bounding_boxes_not_valid_footprints",
                "overlap_target_fraction": round(overlap_tgt, 4),
                "overlap_reference_fraction": round(overlap_ref, 4),
                "overlap_area_m2": round(area_inter, 1),
                "gate_passed": overlap_tgt >= 0.80,
            },
            "header_alignment": {
                "header_shift_x_pixels": round(header_shift_x, 3),
                "header_shift_y_pixels": round(header_shift_y, 3),
                "header_shift_magnitude_pixels": round(float(np.hypot(header_shift_x, header_shift_y)), 3),
            },
            "empirical_registration": {
                "method": "ORB_RANSAC_Affine",
                "total_matches": len(matches),
                "inliers": num_inliers,
                "inlier_ratio": round(inlier_ratio, 3),
                "displacement_x_pixels": round(dx_px, 3),
                "displacement_y_pixels": round(dy_px, 3),
                "mean_residual_pixels": round(mean_res, 3),
                "std_residual_pixels": round(std_res, 3),
                "rmse_residual_pixels": round(rmse, 3),
                "residual_scope": "in_sample_affine_fit_not_independent_holdout",
                "phase_correlation_peak": round(float(resp_raw), 4),
            },
            "gate_6_status": "PASS" if registration_pass else "FAIL",
            "gate_6_failure_reasons": gate_failures,
            "acceptance_decision": "PENDING_FULL_QC" if registration_pass else "REJECTED_REGISTRATION",
            "limitations": ["Single unmasked window; clear stable landmarks not verified.",
                            "Fitted affine is not applied to the training rasters.",
                            "Valid-footprint overlap and independent residual verification remain pending."],
        }

        output_path.parent.mkdir(parents=True, exist_ok=True)
        write_artifact(output_path, report)
        logger.info("Registration evaluation written to %s", output_path)
        logger.info("Gate 6 Status: %s (Residual: %.2f px, Inliers: %d, Overlap: %.1f%%)",
                    report["gate_6_status"], mean_res, num_inliers, overlap_tgt * 100)
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-archive", type=Path, required=True)
    parser.add_argument("--target-id", type=str, required=True)
    parser.add_argument("--ref-archive", type=Path, required=True)
    parser.add_argument("--ref-id", type=str, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    evaluate_pair(
        target_archive=external_path(args.target_archive),
        target_id=args.target_id,
        ref_archive=external_path(args.ref_archive),
        ref_id=args.ref_id,
        output_path=external_path(args.output),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
