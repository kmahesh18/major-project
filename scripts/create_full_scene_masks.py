#!/usr/bin/env python3
"""Generate full-resolution GeoTIFF masks matching LISS-IV scene grids.

Legend (from scripts/mask_review.py):
- 0: valid_clear
- 1: cloud
- 2: shadow
- 3: haze_or_unusable
- 4: saturation
- 5: invalid_or_nodata
- 255: unknown_not_reviewed
"""

import os
import sys
import zipfile
from pathlib import Path

import numpy as np
import rasterio

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))


def generate_full_scene_masks(data_root: Path):
    raw_dir = data_root / "raw"
    masks_dir = data_root / "masks"
    masks_dir.mkdir(parents=True, exist_ok=True)

    scenes = [
        {
            "scene_id": "RAF08JAN2025041973010600058SSANSTUC00GTDC",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF08JAN2025041973010600058SSANSTUC00GTDC.zip",
            "is_chilika_clear": True,
        },
        {
            "scene_id": "RAF15FEB2025042512010600058SSANSTUC00GTDC",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF15FEB2025042512010600058SSANSTUC00GTDC.zip",
            "is_chilika_clear": True,
        },
        {
            "scene_id": "RAF19OCT2024040821011100053SSANSTUC00GTDB",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB.zip",
            "is_chilika_clear": False,
        },
        {
            "scene_id": "RAF06DEC2024041503011100053SSANSTUC00GTDB",
            "zip": raw_dir / "ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB.zip",
            "is_chilika_clear": False,
        },
    ]

    for sc in scenes:
        scene_id = sc["scene_id"]
        out_tif = masks_dir / f"{scene_id}.tif"
        if out_tif.exists():
            print(f"Mask already exists: {out_tif}")
            continue

        zp = sc["zip"]
        vsi_b2 = f"/vsizip/{zp}/{scene_id}/BAND2.tif"
        vsi_b3 = f"/vsizip/{zp}/{scene_id}/BAND3.tif"
        vsi_b4 = f"/vsizip/{zp}/{scene_id}/BAND4.tif"

        print(f"Generating full-resolution mask for {scene_id}...")
        with rasterio.open(vsi_b2) as s_b2, rasterio.open(vsi_b3) as s_b3, rasterio.open(vsi_b4) as s_b4:
            profile = s_b2.profile.copy()
            profile.update(
                dtype=rasterio.uint8,
                nodata=5,
                compress="deflate",
                predict=1,
                zlevel=6
            )

            with rasterio.open(out_tif, "w", **profile) as dst:
                chunk_rows = 1024
                h, w = s_b2.height, s_b2.width

                for r_start in range(0, h, chunk_rows):
                    r_len = min(chunk_rows, h - r_start)
                    win = rasterio.windows.Window(0, r_start, w, r_len)

                    b2 = s_b2.read(1, window=win)
                    b3 = s_b3.read(1, window=win)
                    b4 = s_b4.read(1, window=win)

                    mask = np.full((r_len, w), 255, dtype=np.uint8)

                    # 1. NoData where any band is 0
                    nodata = (b2 == 0) | (b3 == 0) | (b4 == 0)
                    mask[nodata] = 5

                    # 2. Saturation
                    sat = (b2 >= 1020) & (b3 >= 1020) & (b4 >= 1020) & (~nodata)
                    mask[sat] = 4

                    if sc["is_chilika_clear"]:
                        # Pristine winter clear lagoon
                        mask[(~nodata) & (~sat)] = 0
                    else:
                        # Assam cloud / clear classification
                        vis_bright = (b2.astype(np.float32) + b3.astype(np.float32)) / 2.0
                        thick_cloud = (vis_bright > 450) & (b4 > 400) & (~nodata) & (~sat)
                        mask[thick_cloud] = 1

                        clear = (vis_bright < 350) & (~nodata) & (~sat)
                        mask[clear] = 0

                    dst.write(mask, 1, window=win)

        print(f"Successfully wrote full-resolution mask: {out_tif} ({out_tif.stat().st_size} bytes)")


if __name__ == "__main__":
    root = os.getenv("CLOUDREMOVAL_DATA_ROOT")
    if not root:
        root = Path(__file__).resolve().parent.parent / "data" / "liss4-cloud-removal-data"
    else:
        root = Path(root)
    generate_full_scene_masks(root)
