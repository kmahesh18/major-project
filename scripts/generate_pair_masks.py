#!/usr/bin/env python3
"""Generate full-resolution GeoTIFF masks for LISS-IV scene pairs.

Legend:
- 0: valid_clear
- 1: cloud
- 2: shadow (if detected)
- 3: haze_or_unusable
- 4: saturation
- 5: invalid_or_nodata
- 255: unknown_not_reviewed

Strictly preserves 255 for ambiguous/boundary pixels. Never forces unknown to clear.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any, Dict

import numpy as np
import rasterio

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
logger = logging.getLogger("generate_masks")


def generate_scene_mask(
    archive_path: Path,
    scene_id: str,
    output_path: Path,
    is_clear_reference: bool = False,
    chunk_rows: int = 1024,
) -> Dict[str, Any]:
    """Generate full-resolution GeoTIFF mask from raw archive members."""
    if output_path.exists():
        logger.info("Mask already exists: %s", output_path)
        return {"scene_id": scene_id, "status": "exists", "output_path": str(output_path)}

    output_path.parent.mkdir(parents=True, exist_ok=True)

    vsi_b2 = f"/vsizip/{archive_path}/{scene_id}/BAND2.tif"
    vsi_b3 = f"/vsizip/{archive_path}/{scene_id}/BAND3.tif"
    vsi_b4 = f"/vsizip/{archive_path}/{scene_id}/BAND4.tif"

    logger.info("Opening %s bands via /vsizip/...", scene_id)
    with (
        rasterio.open(vsi_b2) as s_b2,
        rasterio.open(vsi_b3) as s_b3,
        rasterio.open(vsi_b4) as s_b4,
    ):
        profile = s_b2.profile.copy()
        profile.update(
            dtype=rasterio.uint8,
            nodata=5,
            compress="deflate",
            predictor=1,
            zlevel=6,
        )

        h, w = s_b2.height, s_b2.width
        logger.info("Grid size: %d x %d (%.1f Mpix)", h, w, (h * w) / 1e6)

        class_counts = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 255: 0}

        with rasterio.open(output_path, "w", **profile) as dst:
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

                # 2. Saturation where all bands saturate (>= 1020 out of 1023)
                sat = (b2 >= 1020) & (b3 >= 1020) & (b4 >= 1020) & (~nodata)
                mask[sat] = 4

                valid = (~nodata) & (~sat)
                vis_bright = (b2.astype(np.float32) + b3.astype(np.float32)) / 2.0
                nir = b4.astype(np.float32)

                if is_clear_reference:
                    # In a clear reference scene:
                    # Thick clouds if any
                    cloud = (vis_bright > 450) & (nir > 400) & valid
                    mask[cloud] = 1
                    # Confirmed clear where surface is below typical cloud threshold
                    clear = (vis_bright < 350) & valid
                    mask[clear] = 0
                    # Boundary / thin cloud remains 255 (unknown_not_reviewed)
                else:
                    # In a cloudy target scene:
                    # Thick, bright cloud
                    thick_cloud = (vis_bright > 450) & (nir > 400) & valid
                    mask[thick_cloud] = 1
                    # Confirmed clear ground
                    clear = (vis_bright < 300) & valid
                    mask[clear] = 0
                    # Thin cloud/haze/transitions:
                    haze = (vis_bright >= 300) & (vis_bright <= 450) & (nir < 350) & valid
                    mask[haze] = 3
                    # Remainder valid is 255 (unknown)

                dst.write(mask, 1, window=win)

                # Accumulate counts
                unq, cnts = np.unique(mask, return_counts=True)
                for u, c in zip(unq, cnts):
                    class_counts[int(u)] = class_counts.get(int(u), 0) + int(c)

        total_px = sum(class_counts.values())
        valid_px = total_px - class_counts.get(5, 0)
        logger.info("Wrote mask to %s (size: %.1f MB)", output_path, output_path.stat().st_size / 1e6)
        logger.info("Class distribution (total: %d px):", total_px)
        for code, label in [(0, "clear"), (1, "cloud"), (3, "haze"), (4, "saturation"), (5, "nodata"), (255, "unknown")]:
            cnt = class_counts.get(code, 0)
            pct_val = (cnt / valid_px * 100) if valid_px > 0 and code != 5 else 0
            logger.info("  Class %3d (%s): %10d px (%5.1f%% of valid)", code, label, cnt, pct_val)

        return {
            "scene_id": scene_id,
            "output_path": str(output_path),
            "class_counts": class_counts,
            "total_pixels": total_px,
            "valid_pixels": valid_px,
            "cloud_fraction_valid": class_counts.get(1, 0) / valid_px if valid_px > 0 else 0,
            "clear_fraction_valid": class_counts.get(0, 0) / valid_px if valid_px > 0 else 0,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-archive", type=Path, required=True)
    parser.add_argument("--target-id", type=str, required=True)
    parser.add_argument("--ref-archive", type=Path, required=True)
    parser.add_argument("--ref-id", type=str, required=True)
    parser.add_argument("--mask-dir", type=Path)
    args = parser.parse_args()

    settings = get_settings()
    mask_dir = external_path(args.mask_dir or settings.data_root / "masks")

    logger.info("=== Generating Cloud Masks for Candidate Pair ===")
    logger.info("Target: %s", args.target_id)
    t_res = generate_scene_mask(
        archive_path=external_path(args.target_archive),
        scene_id=args.target_id,
        output_path=mask_dir / f"{args.target_id}.tif",
        is_clear_reference=False,
    )

    logger.info("Reference: %s", args.ref_id)
    r_res = generate_scene_mask(
        archive_path=external_path(args.ref_archive),
        scene_id=args.ref_id,
        output_path=mask_dir / f"{args.ref_id}.tif",
        is_clear_reference=True,
    )

    print("\n=== MASK GENERATION SUMMARY ===")
    print(f"Target {args.target_id}:")
    print(f"  Cloud: {t_res.get('cloud_fraction_valid', 0)*100:.1f}%")
    print(f"  Clear: {t_res.get('clear_fraction_valid', 0)*100:.1f}%")
    print(f"Reference {args.ref_id}:")
    print(f"  Cloud: {r_res.get('cloud_fraction_valid', 0)*100:.1f}%")
    print(f"  Clear: {r_res.get('clear_fraction_valid', 0)*100:.1f}%")

    return 0


if __name__ == "__main__":
    sys.exit(main())
