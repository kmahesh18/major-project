#!/usr/bin/env python3
"""Investigate the Oct 19 - Dec 06 LISS-IV optical pair.

Performs:
1. Extraction of browse quicklooks and Decimated RGB previews (B3=Red, B2=Green, B4=NIR).
2. Radiometric histogram & statistics comparison.
3. Feature-based co-registration using ORB/SIFT keypoints + RANSAC on shared spatial overlap windows.
4. Evaluation of registration residuals (in pixels and meters).
5. Generation of inspection artifact report and summary JSON.
"""

import json
import os
import sys
import zipfile
from pathlib import Path
from typing import Dict, Any, Tuple

import cv2
import numpy as np
from PIL import Image
import rasterio

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.settings import external_path


def extract_browse_jpgs(data_root: Path, out_dir: Path) -> dict:
    raw_dir = data_root / "raw"
    oct_zip = raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB.zip"
    dec_zip = raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB.zip"

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {}

    for label, zp in [("october", oct_zip), ("december", dec_zip)]:
        with zipfile.ZipFile(zp) as zf:
            jpg_names = [n for n in zf.namelist() if n.lower().endswith(".jpg")]
            if jpg_names:
                dst = out_dir / f"{label}_browse.jpg"
                dst.write_bytes(zf.read(jpg_names[0]))
                paths[label] = dst
                print(f"Extracted {label} browse JPG to {dst}")
    return paths


def create_decimated_rgb(data_root: Path, out_dir: Path, decimate_factor: int = 32) -> dict:
    raw_dir = data_root / "raw"
    scenes = {
        "october": {
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB.zip",
            "prefix": "RAF19OCT2024040821011100053SSANSTUC00GTDB"
        },
        "december": {
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB.zip",
            "prefix": "RAF06DEC2024041503011100053SSANSTUC00GTDB"
        }
    }

    outputs = {}
    stats = {}

    for name, info in scenes.items():
        bands = {}
        zp = info["zip"]
        prefix = info["prefix"]
        
        for b in [2, 3, 4]:
            vsi = f"/vsizip/{zp}/{prefix}/BAND{b}.tif"
            with rasterio.open(vsi) as src:
                out_shape = (src.height // decimate_factor, src.width // decimate_factor)
                arr = src.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.bilinear)
                bands[b] = arr

        # False color infrared: Red=B4 (NIR), Green=B3 (Red), Blue=B2 (Green)
        # Natural color approximation: Red=B3 (Red), Green=B2 (Green), Blue=0.5*B2 + 0.1*B3 (proxy blue)
        b2 = bands[2].astype(np.float32)
        b3 = bands[3].astype(np.float32)
        b4 = bands[4].astype(np.float32)

        stats[name] = {
            "shape": list(b2.shape),
            "decimate_factor": decimate_factor,
            "b2_green": {"min": float(b2.min()), "max": float(b2.max()), "mean": float(b2.mean()), "std": float(b2.std())},
            "b3_red": {"min": float(b3.min()), "max": float(b3.max()), "mean": float(b3.mean()), "std": float(b3.std())},
            "b4_nir": {"min": float(b4.min()), "max": float(b4.max()), "mean": float(b4.mean()), "std": float(b4.std())},
            "zero_dn_fraction": float((b2 == 0).sum() / b2.size),
            "saturated_dn_fraction": float((b2 >= 1020).sum() / b2.size)
        }

        # Percentile stretch (2% to 98%)
        def stretch(arr):
            valid = arr[arr > 0]
            if len(valid) == 0:
                return np.zeros_like(arr, dtype=np.uint8)
            p2 = np.percentile(valid, 2)
            p98 = np.percentile(valid, 98)
            scaled = np.clip((arr - p2) / max(1e-5, p98 - p2), 0, 1) * 255.0
            scaled[arr == 0] = 0
            return scaled.astype(np.uint8)

        # Standard False Color Composite (NIR, Red, Green)
        fcc = np.stack([stretch(b4), stretch(b3), stretch(b2)], axis=-1)
        fcc_path = out_dir / f"{name}_fcc_preview.png"
        Image.fromarray(fcc).save(fcc_path)

        # Natural color proxy (Red, Green, Green-Red mix)
        blue_proxy = np.clip(0.8 * b2 - 0.2 * b3, 0, 1023)
        rgb = np.stack([stretch(b3), stretch(b2), stretch(blue_proxy)], axis=-1)
        rgb_path = out_dir / f"{name}_rgb_preview.png"
        Image.fromarray(rgb).save(rgb_path)

        outputs[name] = {
            "fcc_path": str(fcc_path),
            "rgb_path": str(rgb_path)
        }

    return {"previews": outputs, "stats": stats}


def test_feature_registration(data_root: Path, out_dir: Path) -> dict:
    raw_dir = data_root / "raw"
    oct_zip = raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB.zip"
    dec_zip = raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB.zip"

    # We test on multiple distinct overlap windows at native resolution (1024x1024)
    # Center overlap around (col: 8000, row: 8000)
    windows = [
        {"name": "center_river", "col": 8000, "row": 8000, "size": 1024},
        {"name": "north_plains", "col": 7000, "row": 4000, "size": 1024},
        {"name": "south_vegetation", "col": 9000, "row": 12000, "size": 1024}
    ]

    results = []

    for w_def in windows:
        col, row, sz = w_def["col"], w_def["row"], w_def["size"]
        w = ((row, row + sz), (col, col + sz))

        vsi_oct = f"/vsizip/{oct_zip}/RAF19OCT2024040821011100053SSANSTUC00GTDB/BAND3.tif"
        vsi_dec = f"/vsizip/{dec_zip}/RAF06DEC2024041503011100053SSANSTUC00GTDB/BAND3.tif"

        with rasterio.open(vsi_oct) as s_oct, rasterio.open(vsi_dec) as s_dec:
            arr_oct = s_oct.read(1, window=w).astype(np.float32)
            arr_dec = s_dec.read(1, window=w).astype(np.float32)

        # Normalize to 8-bit for feature detector
        def to_8bit(arr):
            p2, p98 = np.percentile(arr[arr > 0], 2), np.percentile(arr[arr > 0], 98)
            s = np.clip((arr - p2) / max(1e-5, p98 - p2), 0, 1) * 255.0
            return s.astype(np.uint8)

        img1 = to_8bit(arr_oct)
        img2 = to_8bit(arr_dec)

        # 1. ORB Detector
        orb = cv2.ORB_create(nfeatures=2000)
        kp1, des1 = orb.detectAndCompute(img1, None)
        kp2, des2 = orb.detectAndCompute(img2, None)

        orb_inliers = 0
        orb_matrix = None
        orb_mean_residual = None

        if des1 is not None and des2 is not None and len(des1) >= 10 and len(des2) >= 10:
            bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
            matches = bf.match(des1, des2)
            matches = sorted(matches, key=lambda x: x.distance)

            if len(matches) >= 10:
                pts1 = np.float32([kp1[m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
                pts2 = np.float32([kp2[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)

                # Estimate affine transform with RANSAC
                M, mask = cv2.estimateAffinePartial2D(pts1, pts2, method=cv2.RANSAC, ransacReprojThreshold=3.0)
                if M is not None and mask is not None:
                    inliers = mask.ravel() == 1
                    orb_inliers = int(inliers.sum())
                    if orb_inliers >= 6:
                        inlier_pts1 = pts1[inliers]
                        inlier_pts2 = pts2[inliers]
                        # Compute residual error
                        transformed = cv2.transform(inlier_pts1, M)
                        diff = inlier_pts2 - transformed
                        residuals = np.linalg.norm(diff, axis=-1)
                        orb_mean_residual = float(np.mean(residuals))
                        orb_matrix = M.tolist()

        # 2. Also compute normalized cross-correlation / phase correlation on center sub-window
        sub_sz = 256
        sub1 = img1[sz//2 - sub_sz//2 : sz//2 + sub_sz//2, sz//2 - sub_sz//2 : sz//2 + sub_sz//2]
        sub2 = img2[sz//2 - sub_sz//2 : sz//2 + sub_sz//2, sz//2 - sub_sz//2 : sz//2 + sub_sz//2]
        
        # Phase correlation via OpenCV
        shift, response = cv2.phaseCorrelate(sub1.astype(np.float32), sub2.astype(np.float32))

        # Save an overlay inspection image
        overlay = np.zeros((sz, sz, 3), dtype=np.uint8)
        overlay[..., 0] = img1  # Red = Oct
        overlay[..., 1] = img2  # Green = Dec
        overlay[..., 2] = img1  # Blue = Oct
        overlay_path = out_dir / f"overlay_{w_def['name']}.png"
        Image.fromarray(overlay).save(overlay_path)

        results.append({
            "window_name": w_def["name"],
            "col": col,
            "row": row,
            "size": sz,
            "orb": {
                "keypoints_oct": len(kp1) if kp1 else 0,
                "keypoints_dec": len(kp2) if kp2 else 0,
                "inlier_matches": orb_inliers,
                "mean_residual_pixels": orb_mean_residual,
                "mean_residual_meters": (orb_mean_residual * 5.0) if orb_mean_residual is not None else None,
                "transform_matrix": orb_matrix
            },
            "phase_correlation": {
                "shift_x_pixels": float(shift[0]),
                "shift_y_pixels": float(shift[1]),
                "response": float(response)
            },
            "overlay_path": str(overlay_path)
        })

    return {"window_tests": results}


def run_investigation(data_root: Path) -> dict:
    out_dir = data_root / "qc" / "close_pair_investigation"
    out_dir.mkdir(parents=True, exist_ok=True)

    print("Step 1: Extracting browse JPGs...")
    browse_paths = extract_browse_jpgs(data_root, out_dir)

    print("Step 2: Creating decimated RGB and False-Color previews...")
    preview_data = create_decimated_rgb(data_root, out_dir, decimate_factor=32)

    print("Step 3: Performing multi-window feature registration...")
    reg_data = test_feature_registration(data_root, out_dir)

    report = {
        "pair": {
            "first": "ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB",
            "second": "ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB",
            "date_first": "2024-10-19",
            "date_second": "2024-12-06",
            "temporal_gap_days": 48.0,
            "season_first": "OCT (Post-monsoon)",
            "season_second": "DEC (Winter)"
        },
        "browse_images": {k: str(v) for k, v in browse_paths.items()},
        "previews_and_statistics": preview_data,
        "registration_investigation": reg_data
    }

    report_path = out_dir / "investigation_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"Investigation complete. Report written to {report_path}")
    return report


if __name__ == "__main__":
    root = os.getenv("CLOUDREMOVAL_DATA_ROOT")
    if not root:
        root = Path(__file__).resolve().parent.parent / "data" / "liss4-cloud-removal-data"
    else:
        root = Path(root)
    run_investigation(root)
