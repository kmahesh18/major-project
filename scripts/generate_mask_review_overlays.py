#!/usr/bin/env python3
"""Generate reviewable cloud/valid-pixel mask overlays and baseline annotations.

Performs:
1. Extraction of browse and preview overlays with color-coded mask overlays.
2. Production of automated initial mask candidates:
   - Class 5 (NoData): DN == 0 on any/all bands (image borders/corners)
   - Class 4 (Saturation): DN >= 1020 on all bands (over-exposed/thick clouds)
   - Class 0 (Clear candidate): Valid radiometry with typical spectral profile
   - Class 255 (Unknown / To be reviewed): High-reflectance ambiguous features
3. Generates side-by-side composite review images and mask provenance logs.
"""

import json
import os
import sys
import zipfile
import argparse
from pathlib import Path

import numpy as np
from PIL import Image
import rasterio

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))


def generate_mask_overlays(data_root: Path, scene_ids: list[str] | None = None):
    raw_dir = data_root / "raw"
    masks_dir = data_root / "masks"
    review_dir = data_root / "qc" / "mask_review"
    review_dir.mkdir(parents=True, exist_ok=True)

    default_scenes = [
        {
            "name": "assam_target_october_2024",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB.zip",
            "prefix": "RAF19OCT2024040821011100053SSANSTUC00GTDB",
            "role": "cloudy_target"
        },
        {
            "name": "assam_reference_december_2024",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB.zip",
            "prefix": "RAF06DEC2024041503011100053SSANSTUC00GTDB",
            "role": "clear_reference"
        },
        {
            "name": "chilika_target_august_2025",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF26AUG2025045241010600059SSANSTUC00GTDA.zip",
            "prefix": "RAF26AUG2025045241010600059SSANSTUC00GTDA",
            "role": "cloudy_target"
        },
        {
            "name": "chilika_reference_july_2025",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF09JUL2025044558010600059SSANSTUC00GTDA.zip",
            "prefix": "RAF09JUL2025044558010600059SSANSTUC00GTDA",
            "role": "clear_reference"
        },
        {
            "name": "chilika_january_2025_benchmark",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF08JAN2025041973010600058SSANSTUC00GTDC.zip",
            "prefix": "RAF08JAN2025041973010600058SSANSTUC00GTDC",
            "role": "clear_sky_benchmark"
        },
        {
            "name": "chilika_february_2025_benchmark",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF15FEB2025042512010600058SSANSTUC00GTDC.zip",
            "prefix": "RAF15FEB2025042512010600058SSANSTUC00GTDC",
            "role": "clear_sky_benchmark"
        }
    ]

    if scene_ids:
        scenes = [
            {
                "name": scene_id.lower(),
                "zip": raw_dir / f"ResourceSat-2A_LISS4-MX70_L2__{scene_id}.zip",
                "prefix": scene_id,
                "role": "candidate_pending_review",
            }
            for scene_id in scene_ids
        ]
    else:
        scenes = default_scenes

    summary_path = review_dir / "mask_review_summary.json"
    if summary_path.is_file():
        try:
            existing = json.loads(summary_path.read_text(encoding="utf-8"))
            summary = existing if isinstance(existing, dict) else {}
        except (OSError, json.JSONDecodeError):
            summary = {}
    else:
        summary = {}

    for sc in scenes:
        zp = sc["zip"]
        pfx = sc["prefix"]
        sc_name = sc["name"]

        if not zp.is_file():
            print(f"Skipping missing archive: {zp.name}")
            continue

        print(f"Generating review overlays for {sc_name} ({pfx})...")

        # Read bands at 32x decimation for full-scene overview
        bands = {}
        out_shape = None
        for b in [2, 3, 4]:
            vsi = f"/vsizip/{zp}/{pfx}/BAND{b}.tif"
            with rasterio.open(vsi) as src:
                out_shape = (src.height // 32, src.width // 32)
                bands[b] = src.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.bilinear)

        b2 = bands[2]  # Green
        b3 = bands[3]  # Red
        b4 = bands[4]  # NIR

        # Check if authoritative full-resolution mask exists on disk
        mask_tif = masks_dir / f"{pfx}.tif"
        mask_source = "heuristic_preview_pending_human_review"
        if mask_tif.is_file():
            mask_source = "heuristic_full_resolution_generated_by_generate_pair_masks.py"
            with rasterio.open(mask_tif) as msrc:
                mask = msrc.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.nearest)
        else:
            # Fallback heuristic mask if official mask not generated
            mask = np.full(b2.shape, 255, dtype=np.uint8)
            nodata = (b2 == 0) | (b3 == 0) | (b4 == 0)
            mask[nodata] = 5
            sat = (b2 >= 1020) & (b3 >= 1020) & (b4 >= 1020) & (~nodata)
            mask[sat] = 4
            vis_bright = (b2.astype(np.float32) + b3.astype(np.float32)) / 2.0
            thick_cloud = (vis_bright > 450) & (b4 > 400) & (~nodata) & (~sat)
            mask[thick_cloud] = 1
            clear_candidate = (vis_bright < 350) & (~nodata)
            mask[clear_candidate] = 0

        total_px = int(b2.size)
        nodata_px = int(np.sum(mask == 5))
        valid_px = total_px - nodata_px

        class_counts = {
            "0_valid_clear": int(np.sum(mask == 0)),
            "1_cloud": int(np.sum(mask == 1)),
            "2_shadow": int(np.sum(mask == 2)),
            "3_haze_or_unusable": int(np.sum(mask == 3)),
            "4_saturation": int(np.sum(mask == 4)),
            "5_nodata": nodata_px,
            "255_unknown_not_reviewed": int(np.sum(mask == 255))
        }

        fractions = {
            k: float(v / valid_px) if valid_px > 0 and not k.startswith("5") else float(v / total_px)
            for k, v in class_counts.items()
        }

        # Canonical Palette:
        # 0: Valid Clear -> Forest Green [34, 139, 34]
        # 1: Cloud -> Pure White [255, 255, 255]
        # 2: Shadow -> Dark Indigo [75, 0, 130]
        # 3: Haze / Unusable -> Deep Orange [255, 140, 0]
        # 4: Saturation -> Magenta [255, 0, 255]
        # 5: NoData / Invalid -> Black [0, 0, 0]
        # 255: Unknown / Ambiguous -> Goldenrod [220, 200, 40]
        color_mask = np.zeros((*mask.shape, 3), dtype=np.uint8)
        color_mask[mask == 0] = [34, 139, 34]
        color_mask[mask == 1] = [255, 255, 255]
        color_mask[mask == 2] = [75, 0, 130]
        color_mask[mask == 3] = [255, 140, 0]
        color_mask[mask == 4] = [255, 0, 255]
        color_mask[mask == 5] = [0, 0, 0]
        color_mask[mask == 255] = [220, 200, 40]

        # Contrast-stretch natural color RGB
        def stretch(arr):
            valid = arr[arr > 0]
            if len(valid) == 0:
                return np.zeros_like(arr, dtype=np.uint8)
            p2 = np.percentile(valid, 2)
            p98 = np.percentile(valid, 98)
            s = np.clip((arr - p2) / max(1e-5, p98 - p2), 0, 1) * 255.0
            s[arr == 0] = 0
            return s.astype(np.uint8)

        blue_proxy = np.clip(0.8 * b2.astype(np.float32) - 0.2 * b3.astype(np.float32), 0, 1023)
        rgb = np.stack([stretch(b3), stretch(b2), stretch(blue_proxy)], axis=-1)

        # Blend: 65% RGB + 35% Color Mask
        blend = (0.65 * rgb.astype(np.float32) + 0.35 * color_mask.astype(np.float32)).astype(np.uint8)
        blend[mask == 5] = 0  # Maintain crisp black border for nodata

        # Composite side-by-side: RGB | Authoritative Mask | Alpha Blend
        triptych = np.concatenate([rgb, color_mask, blend], axis=1)
        triptych_path = review_dir / f"{sc_name}_mask_review_triptych.png"
        Image.fromarray(triptych).save(triptych_path)

        # Save colorized mask as standalone PNG
        mask_path = review_dir / f"{sc_name}_colorized_mask.png"
        Image.fromarray(color_mask).save(mask_path)

        summary[sc_name] = {
            "scene_id": pfx,
            "role": sc["role"],
            "mask_source": mask_source,
            "total_pixels": total_px,
            "valid_pixels": valid_px,
            "valid_fraction": float(valid_px / total_px),
            "class_counts": class_counts,
            "class_fractions_over_valid": fractions,
            "cloud_fraction_over_valid": float(class_counts["1_cloud"] / max(1, valid_px)),
            "clear_fraction_over_valid": float(class_counts["0_valid_clear"] / max(1, valid_px)),
            "artifacts": {
                "triptych_overlay": str(triptych_path),
                "colorized_mask": str(mask_path)
            },
            "mask_provenance": mask_source,
            "status": "review_required_human_signoff"
        }

    out_json = review_dir / "mask_review_summary.json"
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(f"Mask review generation complete. Summary written to {out_json}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene-id", action="append", dest="scene_ids",
                        help="LISS-IV scene ID to render; repeat for a pair. Defaults to the historical review set.")
    args = parser.parse_args()
    root = os.getenv("CLOUDREMOVAL_DATA_ROOT")
    if not root:
        root = Path(__file__).resolve().parent.parent / "data" / "liss4-cloud-removal-data"
    else:
        root = Path(root)
    generate_mask_overlays(root, args.scene_ids)
