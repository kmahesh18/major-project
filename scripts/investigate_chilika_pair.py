#!/usr/bin/env python3
"""Investigate and evaluate co-registration for the Chilika Lake LISS-IV optical pair.

Pair:
- RAF08JAN2025041973010600058SSANSTUC00GTDC (2025-01-08)
- RAF15FEB2025042512010600058SSANSTUC00GTDC (2025-02-15)
- Gap: 38.0 days (dry winter season in Odisha)
"""

import json
import os
import sys
import zipfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
import rasterio
from rasterio.windows import from_bounds

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))


def investigate_chilika(data_root: Path):
    raw_dir = data_root / "raw"
    qc_dir = data_root / "qc" / "chilika_pair_investigation"
    qc_dir.mkdir(parents=True, exist_ok=True)

    z_jan = raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF08JAN2025041973010600058SSANSTUC00GTDC.zip"
    z_feb = raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF15FEB2025042512010600058SSANSTUC00GTDC.zip"

    pfx_jan = "RAF08JAN2025041973010600058SSANSTUC00GTDC"
    pfx_feb = "RAF15FEB2025042512010600058SSANSTUC00GTDC"

    # Step 1: Extract Browse JPGs
    browse_paths = {}
    for name, zp, pfx in [("january", z_jan, pfx_jan), ("february", z_feb, pfx_feb)]:
        with zipfile.ZipFile(zp) as zf:
            jpgs = [n for n in zf.namelist() if n.lower().endswith(".jpg") and not n.endswith(".aux.xml")]
            if jpgs:
                dst = qc_dir / f"{name}_browse.jpg"
                dst.write_bytes(zf.read(jpgs[0]))
                browse_paths[name] = str(dst)
                print(f"Extracted browse JPG for {name} to {dst}")

    # Step 2: Decimated Previews & Statistics
    decimate = 32
    stats = {}
    previews = {}

    for name, zp, pfx in [("january", z_jan, pfx_jan), ("february", z_feb, pfx_feb)]:
        bands = {}
        for b in [2, 3, 4]:
            vsi = f"/vsizip/{zp}/{pfx}/BAND{b}.tif"
            with rasterio.open(vsi) as src:
                out_shape = (src.height // decimate, src.width // decimate)
                bands[b] = src.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.bilinear)

        b2, b3, b4 = bands[2].astype(np.float32), bands[3].astype(np.float32), bands[4].astype(np.float32)

        def stretch(arr):
            val = arr[arr > 0]
            if len(val) == 0:
                return np.zeros_like(arr, dtype=np.uint8)
            p2, p98 = np.percentile(val, 2), np.percentile(val, 98)
            s = np.clip((arr - p2) / max(1e-5, p98 - p2), 0, 1) * 255.0
            s[arr == 0] = 0
            return s.astype(np.uint8)

        blue_proxy = np.clip(0.8 * b2 - 0.2 * b3, 0, 1023)
        rgb = np.stack([stretch(b3), stretch(b2), stretch(blue_proxy)], axis=-1)
        rgb_path = qc_dir / f"{name}_rgb_preview.png"
        Image.fromarray(rgb).save(rgb_path)

        fcc = np.stack([stretch(b4), stretch(b3), stretch(b2)], axis=-1)
        fcc_path = qc_dir / f"{name}_fcc_preview.png"
        Image.fromarray(fcc).save(fcc_path)

        previews[name] = {"rgb": str(rgb_path), "fcc": str(fcc_path)}
        stats[name] = {
            "shape": list(b2.shape),
            "b2_mean": float(b2[b2 > 0].mean()),
            "b3_mean": float(b3[b3 > 0].mean()),
            "b4_mean": float(b4[b4 > 0].mean()),
            "nodata_fraction": float((b2 == 0).sum() / b2.size),
        }

    # Step 3: Geographic Coregistration on Overlap Ground Features
    # Chilika lagoon coastal ridge: Easting ~ 320000 to 325120, Northing ~ 2210000 to 2215120
    box_w = 1024 * 5.0
    box_h = 1024 * 5.0
    easting = 320000.0
    northing = 2210000.0

    vsi_jan = f"/vsizip/{z_jan}/{pfx_jan}/BAND3.tif"
    vsi_feb = f"/vsizip/{z_feb}/{pfx_feb}/BAND3.tif"

    with rasterio.open(vsi_jan) as s_jan, rasterio.open(vsi_feb) as s_feb:
        w_jan = from_bounds(easting, northing, easting + box_w, northing + box_h, s_jan.transform)
        w_feb = from_bounds(easting, northing, easting + box_w, northing + box_h, s_feb.transform)

        arr_jan = s_jan.read(1, window=w_jan).astype(np.float32)
        arr_feb = s_feb.read(1, window=w_feb).astype(np.float32)

    def to_8bit(arr):
        v = arr[arr > 0]
        if len(v) == 0:
            return np.zeros_like(arr, dtype=np.uint8)
        p2, p98 = np.percentile(v, 2), np.percentile(v, 98)
        return (np.clip((arr - p2) / max(1e-5, p98 - p2), 0, 1) * 255.0).astype(np.uint8)

    img_jan = to_8bit(arr_jan)
    img_feb = to_8bit(arr_feb)

    # Initial phase correlation on geo-aligned window
    shift_raw, resp_raw = cv2.phaseCorrelate(img_jan.astype(np.float32), img_feb.astype(np.float32))

    # ORB Feature Matching
    orb = cv2.ORB_create(nfeatures=3000)
    kp1, des1 = orb.detectAndCompute(img_jan, None)
    kp2, des2 = orb.detectAndCompute(img_feb, None)

    num_inliers = 0
    mean_res_px = None
    trans_offset = None
    M_list = None

    if des1 is not None and des2 is not None and len(des1) >= 10 and len(des2) >= 10:
        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        matches = bf.match(des1, des2)
        pts1 = np.float32([kp1[m.queryIdx].pt for m in matches]).reshape(-1, 1, 2)
        pts2 = np.float32([kp2[m.trainIdx].pt for m in matches]).reshape(-1, 1, 2)

        M, mask = cv2.estimateAffinePartial2D(pts1, pts2, method=cv2.RANSAC, ransacReprojThreshold=2.5)
        if M is not None and mask is not None:
            inliers = mask.ravel() == 1
            num_inliers = int(inliers.sum())
            if num_inliers >= 6:
                diff = pts2[inliers] - cv2.transform(pts1[inliers], M)
                residuals = np.linalg.norm(diff, axis=-1)
                mean_res_px = float(np.mean(residuals))
                trans_offset = [float(M[0, 2]), float(M[1, 2])]
                M_list = M.tolist()

    # Save visual verification composites
    composite = np.stack([img_jan, img_feb, img_jan], axis=-1)
    comp_path = qc_dir / "chilika_registration_composite.png"
    Image.fromarray(composite).save(comp_path)

    cb = np.zeros_like(img_jan)
    cb_mask = (np.indices((1024, 1024)).sum(axis=0) // 64) % 2 == 0
    cb[cb_mask] = img_jan[cb_mask]
    cb[~cb_mask] = img_feb[~cb_mask]
    cb_path = qc_dir / "chilika_checkerboard.png"
    Image.fromarray(cb).save(cb_path)

    report = {
        "aoi": "Chilika Lake, Odisha",
        "pair_id": "optical-dc9900a3b33df1f1f441",
        "dates": ["2025-01-08", "2025-02-15"],
        "temporal_gap_days": 38.0,
        "previews": previews,
        "radiometry_stats": stats,
        "registration_analysis": {
            "raw_geo_phase_correlation": {
                "shift_xy_pixels": [float(shift_raw[0]), float(shift_raw[1])],
                "response": float(resp_raw)
            },
            "orb_ransac": {
                "inliers": num_inliers,
                "translation_offset_pixels": trans_offset,
                "translation_offset_meters": [trans_offset[0]*5.0, trans_offset[1]*5.0] if trans_offset else None,
                "mean_residual_error_pixels": mean_res_px,
                "mean_residual_error_meters": (mean_res_px * 5.0) if mean_res_px else None,
                "affine_matrix": M_list
            },
            "artifacts": {
                "composite": str(comp_path),
                "checkerboard": str(cb_path)
            }
        }
    }

    out_json = qc_dir / "chilika_investigation_report.json"
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"Chilika pair investigation completed. Saved to {out_json}")
    return report


if __name__ == "__main__":
    root = os.getenv("CLOUDREMOVAL_DATA_ROOT")
    if not root:
        root = Path(__file__).resolve().parent.parent / "data" / "liss4-cloud-removal-data"
    else:
        root = Path(root)
    investigate_chilika(root)
