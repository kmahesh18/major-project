#!/usr/bin/env python3
"""Generate a comprehensive human-review package for the Assam Oct/Dec 2024 candidate pair.

Extracts full-resolution crops (512x512) over representative cloudy and clear ground
regions in Assam Kaziranga, producing side-by-side comparison panels, contour overlays,
and quantitative mask-vs-reference metrics.
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import cv2
import numpy as np
import rasterio
from rasterio.windows import Window
from PIL import Image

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
logger = logging.getLogger("assam_review")


def stretch_percentile(arr: np.ndarray, p_low: float = 2.0, p_high: float = 98.0) -> np.ndarray:
    valid = arr[arr > 0]
    if len(valid) == 0:
        return np.zeros_like(arr, dtype=np.uint8)
    p2 = np.percentile(valid, p_low)
    p98 = np.percentile(valid, p_high)
    scaled = np.clip((arr - p2) / max(1e-5, p98 - p2), 0.0, 1.0) * 255.0
    scaled[arr == 0] = 0
    return scaled.astype(np.uint8)


def make_rgb(b2: np.ndarray, b3: np.ndarray) -> np.ndarray:
    """Natural color proxy: R=B3 (Red), G=B2 (Green), B=0.8*B2 - 0.2*B3."""
    blue_proxy = np.clip(0.8 * b2.astype(np.float32) - 0.2 * b3.astype(np.float32), 0, 1023)
    r = stretch_percentile(b3)
    g = stretch_percentile(b2)
    b = stretch_percentile(blue_proxy)
    return np.stack([r, g, b], axis=-1)


def make_cir(b2: np.ndarray, b3: np.ndarray, b4: np.ndarray) -> np.ndarray:
    """False-color infrared composite: R=B4 (NIR), G=B3 (Red), B=B2 (Green)."""
    r = stretch_percentile(b4)
    g = stretch_percentile(b3)
    b = stretch_percentile(b2)
    return np.stack([r, g, b], axis=-1)


COLOR_LEGEND = {
    0: (34, 139, 34),    # Clear land/water: Forest Green
    1: (255, 255, 255),  # Cloud: Pure White
    2: (80, 80, 80),     # Shadow: Dark Slate
    3: (0, 200, 255),    # Haze: Sky Blue
    4: (255, 0, 0),      # Saturation: Bright Red
    5: (0, 0, 0),        # NoData: Black
    255: (255, 215, 0),  # Unknown: Gold/Yellow
}


def colorize_mask(mask: np.ndarray) -> np.ndarray:
    color = np.zeros((*mask.shape, 3), dtype=np.uint8)
    for cls_val, rgb in COLOR_LEGEND.items():
        color[mask == cls_val] = rgb
    return color


def create_cloud_outline_overlay(base_rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Overlay semi-transparent cloud mask and red boundary contour on base RGB."""
    overlay = base_rgb.copy()
    cloud_bool = (mask == 1).astype(np.uint8)
    
    # Yellow/Cyan tint on cloud region
    tint = np.array([255, 120, 0], dtype=np.uint8) # Orange tint
    alpha = 0.35
    for c in range(3):
        overlay[:, :, c] = np.where(
            cloud_bool == 1,
            (overlay[:, :, c] * (1 - alpha) + tint[c] * alpha).astype(np.uint8),
            overlay[:, :, c]
        )
    
    # Draw red contour
    contours, _ = cv2.findContours(cloud_bool, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(overlay, contours, -1, (255, 0, 0), 2)
    return overlay


def generate_review_package():
    data_root = external_path(Path("data/liss4-cloud-removal-data"))
    extracted = data_root / "extracted"
    out_dir = data_root / "qc/mask_review/assam_oct_dec_review"
    out_dir.mkdir(parents=True, exist_ok=True)

    oct_dir = extracted / "ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB/RAF19OCT2024040821011100053SSANSTUC00GTDB"
    dec_dir = extracted / "ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB/RAF06DEC2024041503011100053SSANSTUC00GTDB"

    oct_mask_path = data_root / "masks/RAF19OCT2024040821011100053SSANSTUC00GTDB.tif"
    dec_mask_path = data_root / "masks/RAF06DEC2024041503011100053SSANSTUC00GTDB.tif"

    # Define 4 regions of interest (ROI) in October coordinates
    # dx=24, dy=57 is the header offset between October and December
    dx_dec = 24
    dy_dec = 57

    rois = [
        {
            "id": "roi_1_dense_cumulus_core",
            "name": "Dense Convective Cumulus Cloud Core",
            "row": 12032,
            "col": 7936,
            "size": 512,
            "description": "Thick opaque cumulonimbus core over Kaziranga southern foothills with shadow fringe.",
        },
        {
            "id": "roi_2_eastern_floodplain_clouds",
            "name": "Eastern Floodplain Cumulus over Agriculture and Water",
            "row": 8448,
            "col": 14592,
            "size": 512,
            "description": "Scattered cumulus cloud cells obscuring agricultural fields and alluvial water bodies.",
        },
        {
            "id": "roi_3_forest_margin_cloud_puffs",
            "name": "Kaziranga Forest Margin with Isolated Cloud Puffs",
            "row": 13824,
            "col": 8192,
            "size": 512,
            "description": "Isolated small cloud puffs over dense semi-evergreen canopy with distinct ground shadows.",
        },
        {
            "id": "roi_4_northern_plains_clear_alignment",
            "name": "Northern Agricultural Plains (ORB Alignment Zone)",
            "row": 4100,
            "col": 7100,
            "size": 512,
            "description": "Completely clear high-contrast field boundaries and roads used for sub-pixel ORB RANSAC verification.",
        },
        {
            "id": "roi_5_brahmaputra_river_sandbars",
            "name": "Brahmaputra Braided River Channels and Sandbars",
            "row": 8000,
            "col": 8000,
            "size": 512,
            "description": "Dynamic post-monsoon braided alluvial sandbars, testing seasonal water-level and sediment changes.",
        },
    ]

    with rasterio.open(oct_dir / "BAND2.tif") as s_oct_b2, \
         rasterio.open(oct_dir / "BAND3.tif") as s_oct_b3, \
         rasterio.open(oct_dir / "BAND4.tif") as s_oct_b4, \
         rasterio.open(oct_mask_path) as s_oct_mask, \
         rasterio.open(dec_dir / "BAND2.tif") as s_dec_b2, \
         rasterio.open(dec_dir / "BAND3.tif") as s_dec_b3, \
         rasterio.open(dec_dir / "BAND4.tif") as s_dec_b4, \
         rasterio.open(dec_mask_path) as s_dec_mask:

        review_manifest = {
            "pair_id": "assam_kaziranga_floodplain_RAF19OCT2024_RAF06DEC2024",
            "target_scene_id": "RAF19OCT2024040821011100053SSANSTUC00GTDB",
            "reference_scene_id": "RAF06DEC2024041503011100053SSANSTUC00GTDB",
            "temporal_baseline_days": 48,
            "rois": [],
        }

        for roi in rois:
            r = roi["row"]
            c = roi["col"]
            sz = roi["size"]

            w_oct = Window(c, r, sz, sz)
            w_dec = Window(c + dx_dec, r + dy_dec, sz, sz)

            # Read October
            oct_b2 = s_oct_b2.read(1, window=w_oct)
            oct_b3 = s_oct_b3.read(1, window=w_oct)
            oct_b4 = s_oct_b4.read(1, window=w_oct)
            oct_m = s_oct_mask.read(1, window=w_oct)

            # Read December
            dec_b2 = s_dec_b2.read(1, window=w_dec)
            dec_b3 = s_dec_b3.read(1, window=w_dec)
            dec_b4 = s_dec_b4.read(1, window=w_dec)
            dec_m = s_dec_mask.read(1, window=w_dec)

            # Composites
            oct_rgb = make_rgb(oct_b2, oct_b3)
            oct_cir = make_cir(oct_b2, oct_b3, oct_b4)
            oct_cmask = colorize_mask(oct_m)

            dec_rgb = make_rgb(dec_b2, dec_b3)
            dec_cir = make_cir(dec_b2, dec_b3, dec_b4)
            dec_cmask = colorize_mask(dec_m)

            # Overlays
            oct_cloud_on_oct_rgb = create_cloud_outline_overlay(oct_rgb, oct_m)
            oct_cloud_on_dec_rgb = create_cloud_outline_overlay(dec_rgb, oct_m)

            # Save individual panel images
            prefix = roi["id"]
            img_paths = {
                "oct_rgb": str(out_dir / f"{prefix}_oct_rgb.png"),
                "oct_cir": str(out_dir / f"{prefix}_oct_cir.png"),
                "oct_mask": str(out_dir / f"{prefix}_oct_mask.png"),
                "oct_overlay": str(out_dir / f"{prefix}_oct_overlay.png"),
                "dec_rgb": str(out_dir / f"{prefix}_dec_rgb.png"),
                "dec_cir": str(out_dir / f"{prefix}_dec_cir.png"),
                "dec_mask": str(out_dir / f"{prefix}_dec_mask.png"),
                "ground_truth_under_cloud": str(out_dir / f"{prefix}_ground_truth_under_cloud.png"),
                "quad_comparison": str(out_dir / f"{prefix}_quad_comparison.png"),
            }

            Image.fromarray(oct_rgb).save(img_paths["oct_rgb"])
            Image.fromarray(oct_cir).save(img_paths["oct_cir"])
            Image.fromarray(oct_cmask).save(img_paths["oct_mask"])
            Image.fromarray(oct_cloud_on_oct_rgb).save(img_paths["oct_overlay"])

            Image.fromarray(dec_rgb).save(img_paths["dec_rgb"])
            Image.fromarray(dec_cir).save(img_paths["dec_cir"])
            Image.fromarray(dec_cmask).save(img_paths["dec_mask"])
            Image.fromarray(oct_cloud_on_dec_rgb).save(img_paths["ground_truth_under_cloud"])

            # Quad comparison layout: [OCT RGB | OCT Mask] on top, [DEC RGB | Cloud on DEC] on bottom
            top_row = np.hstack([oct_rgb, oct_cloud_on_oct_rgb])
            bot_row = np.hstack([dec_rgb, oct_cloud_on_dec_rgb])
            quad = np.vstack([top_row, bot_row])
            Image.fromarray(quad).save(img_paths["quad_comparison"])

            # Compute statistics for this ROI
            total_px = sz * sz
            cloud_px = int(np.sum(oct_m == 1))
            shadow_px = int(np.sum(oct_m == 2))
            haze_px = int(np.sum(oct_m == 3))
            clear_px = int(np.sum(oct_m == 0))

            # What is under the target cloud in December?
            if cloud_px > 0:
                dec_under_cloud = dec_m[oct_m == 1]
                dec_clear_under_cloud_px = int(np.sum(dec_under_cloud == 0))
                dec_cloud_under_cloud_px = int(np.sum(dec_under_cloud == 1))
                dec_clear_fraction = dec_clear_under_cloud_px / cloud_px
            else:
                dec_clear_under_cloud_px = 0
                dec_cloud_under_cloud_px = 0
                dec_clear_fraction = 1.0

            roi_data = {
                "id": roi["id"],
                "name": roi["name"],
                "description": roi["description"],
                "window": {"row": r, "col": c, "size": sz},
                "cloud_fraction": round(cloud_px / total_px, 4),
                "shadow_fraction": round(shadow_px / total_px, 4),
                "clear_fraction": round(clear_px / total_px, 4),
                "dec_clear_under_target_cloud_fraction": round(dec_clear_fraction, 4),
                "artifacts": img_paths,
            }
            review_manifest["rois"].append(roi_data)
            logger.info("Processed %s: Cloud=%.2f%%, Dec clear under cloud=%.2f%%",
                        roi["name"], (cloud_px / total_px) * 100, dec_clear_fraction * 100)

        manifest_path = out_dir / "assam_oct_dec_review_manifest.json"
        write_artifact(manifest_path, review_manifest)
        logger.info("Assam review manifest written to %s", manifest_path)


if __name__ == "__main__":
    generate_review_package()
