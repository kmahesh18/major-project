#!/usr/bin/env python3
"""Generate lightweight, reproducible visual previews for all 11 extracted scenes.

For Optical LISS-IV:
1. Natural-color proxy (R: Band 3, G: Band 2, B: 0.8*B2 - 0.2*B3)
2. Standard False-Color CIR (R: Band 4 NIR, G: Band 3 Red, B: Band 2 Green)
3. Full-scene mask overlay where authoritative masks exist

For SAR EOS-04 MRS Level-2B:
1. Dual-pol color composite (R: HH backscatter, G: HV backscatter, B: HH/HV ratio)
2. Single-channel grayscale backscatter maps (HH and HV)
3. Local Incidence Angle (LIA) map

All previews are contrast-stretched (2%–98% percentiles on valid pixels) and saved to
$CLOUDREMOVAL_DATA_ROOT/qc/visual_catalogue/.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import rasterio
from PIL import Image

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
logger = logging.getLogger("generate_catalogue")


def stretch_channel(arr: np.ndarray, mask: Optional[np.ndarray] = None) -> np.ndarray:
    """Apply 2%-98% percentile linear contrast stretch to [0, 255] uint8."""
    valid = arr[mask] if mask is not None else arr[arr > 0]
    if len(valid) == 0:
        return np.zeros_like(arr, dtype=np.uint8)
    p2 = np.percentile(valid, 2)
    p98 = np.percentile(valid, 98)
    if p98 <= p2:
        p98 = p2 + 1e-5
    stretched = np.clip((arr - p2) / (p98 - p2), 0.0, 1.0) * 255.0
    if mask is not None:
        stretched[~mask] = 0
    return stretched.astype(np.uint8)


def process_optical_scene(
    scene_dir: Path,
    out_dir: Path,
    masks_dir: Path,
    max_dim: int = 1024,
) -> Dict[str, Any]:
    """Generate optical visual previews."""
    scene_id = scene_dir.name
    logger.info("Processing optical scene: %s...", scene_id)

    b2_path = scene_dir / "BAND2.tif"
    b3_path = scene_dir / "BAND3.tif"
    b4_path = scene_dir / "BAND4.tif"

    if not (b2_path.is_file() and b3_path.is_file() and b4_path.is_file()):
        logger.warning("Missing required bands in %s", scene_dir)
        return {}

    with rasterio.open(b2_path) as s2, rasterio.open(b3_path) as s3, rasterio.open(b4_path) as s4:
        scale = max_dim / max(s2.height, s2.width)
        out_shape = (round(s2.height * scale), round(s2.width * scale))

        b2 = s2.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.bilinear).astype(np.float32)
        b3 = s3.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.bilinear).astype(np.float32)
        b4 = s4.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.bilinear).astype(np.float32)

    valid_mask = (b2 > 0) & (b3 > 0) & (b4 > 0)

    # 1. Natural Color Proxy: R=B3, G=B2, B=0.8*B2 - 0.2*B3
    blue_proxy = np.clip(0.8 * b2 - 0.2 * b3, 0, 1023)
    r_nat = stretch_channel(b3, valid_mask)
    g_nat = stretch_channel(b2, valid_mask)
    b_nat = stretch_channel(blue_proxy, valid_mask)
    rgb_nat = np.stack([r_nat, g_nat, b_nat], axis=-1)

    nat_file = out_dir / f"{scene_id}_natural_rgb.png"
    Image.fromarray(rgb_nat).save(nat_file)

    # 2. Standard False Color CIR: R=B4 (NIR), G=B3 (Red), B=B2 (Green)
    r_cir = stretch_channel(b4, valid_mask)
    g_cir = stretch_channel(b3, valid_mask)
    b_cir = stretch_channel(b2, valid_mask)
    rgb_cir = np.stack([r_cir, g_cir, b_cir], axis=-1)

    cir_file = out_dir / f"{scene_id}_cir_false_color.png"
    Image.fromarray(rgb_cir).save(cir_file)

    # 3. Check for official mask
    mask_file = masks_dir / f"{scene_id}.tif"
    overlay_file = None
    if mask_file.is_file():
        with rasterio.open(mask_file) as sm:
            m = sm.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.nearest)
        color_mask = np.zeros((*m.shape, 3), dtype=np.uint8)
        color_mask[m == 0] = [34, 139, 34]    # Clear: Forest Green
        color_mask[m == 1] = [255, 255, 255]  # Cloud: White
        color_mask[m == 2] = [75, 0, 130]     # Shadow: Dark Indigo
        color_mask[m == 3] = [255, 140, 0]    # Haze: Orange
        color_mask[m == 4] = [255, 0, 255]    # Saturation: Magenta
        color_mask[m == 5] = [0, 0, 0]        # NoData: Black
        color_mask[m == 255] = [220, 200, 40] # Unknown: Amber

        blend = (0.65 * rgb_nat.astype(np.float32) + 0.35 * color_mask.astype(np.float32)).astype(np.uint8)
        blend[m == 5] = 0

        triptych = np.concatenate([rgb_nat, color_mask, blend], axis=1)
        overlay_file = out_dir / f"{scene_id}_mask_triptych.png"
        Image.fromarray(triptych).save(overlay_file)

    return {
        "scene_id": scene_id,
        "sensor": "Resourcesat-2A LISS-IV",
        "product_type": "optical_liss4",
        "preview_dimensions": list(out_shape),
        "previews": {
            "natural_rgb": str(nat_file),
            "cir_false_color": str(cir_file),
            "mask_triptych": str(overlay_file) if overlay_file else None,
        },
        "stretch": "2%-98% percentile linear stretch on valid non-zero pixels",
        "band_combinations": {
            "natural_rgb": "R=Band3 (Red), G=Band2 (Green), B=Synthesized Blue Proxy (0.8*B2 - 0.2*B3)",
            "cir_false_color": "R=Band4 (NIR), G=Band3 (Red), B=Band2 (Green)",
        },
    }


def process_sar_scene(
    scene_dir: Path,
    out_dir: Path,
    max_dim: int = 1024,
) -> Dict[str, Any]:
    """Generate SAR dual-pol and auxiliary visual previews."""
    scene_id = scene_dir.name
    logger.info("Processing SAR scene: %s...", scene_id)

    hh_files = list(scene_dir.rglob("*imagery_HH*.tif")) or list(scene_dir.rglob("*HH*.tif"))
    hv_files = list(scene_dir.rglob("*imagery_HV*.tif")) or list(scene_dir.rglob("*HV*.tif"))
    lia_files = list(scene_dir.rglob("*_lia.tif"))

    if not (hh_files and hv_files):
        logger.warning("Missing SAR HH/HV bands in %s", scene_dir)
        return {}

    hh_path = hh_files[0]
    hv_path = hv_files[0]

    with rasterio.open(hh_path) as shh, rasterio.open(hv_path) as shv:
        scale = max_dim / max(shh.height, shh.width)
        out_shape = (round(shh.height * scale), round(shh.width * scale))

        hh_dn = shh.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.bilinear).astype(np.float32)
        hv_dn = shv.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.bilinear).astype(np.float32)

    valid_mask = (hh_dn > 0) & (hv_dn > 0)

    # Convert to sigma-nought in dB: sigma_dB = 20*log10(DN) - K_dB (approx K=50 dB)
    hh_db = np.zeros_like(hh_dn)
    hv_db = np.zeros_like(hv_dn)
    hh_db[valid_mask] = 20.0 * np.log10(np.maximum(hh_dn[valid_mask], 1e-3)) - 50.0
    hv_db[valid_mask] = 20.0 * np.log10(np.maximum(hv_dn[valid_mask], 1e-3)) - 50.0

    # Ratio HH / HV (dB difference: HH_dB - HV_dB)
    ratio_db = np.zeros_like(hh_dn)
    ratio_db[valid_mask] = hh_db[valid_mask] - hv_db[valid_mask]

    # Stretched components
    r_sar = stretch_channel(hh_db, valid_mask)
    g_sar = stretch_channel(hv_db, valid_mask)
    b_sar = stretch_channel(ratio_db, valid_mask)
    rgb_sar = np.stack([r_sar, g_sar, b_sar], axis=-1)

    dual_pol_file = out_dir / f"{scene_id}_dual_pol_rgb.png"
    Image.fromarray(rgb_sar).save(dual_pol_file)

    # Grayscale HH
    hh_gray = stretch_channel(hh_db, valid_mask)
    hh_file = out_dir / f"{scene_id}_hh_backscatter.png"
    Image.fromarray(hh_gray).save(hh_file)

    # Grayscale HV
    hv_gray = stretch_channel(hv_db, valid_mask)
    hv_file = out_dir / f"{scene_id}_hv_backscatter.png"
    Image.fromarray(hv_gray).save(hv_file)

    # LIA preview if available
    lia_file = None
    if lia_files:
        with rasterio.open(lia_files[0]) as slia:
            lia_arr = slia.read(1, out_shape=out_shape, resampling=rasterio.enums.Resampling.bilinear).astype(np.float32)
        lia_valid = lia_arr > 0
        lia_stretched = stretch_channel(lia_arr, lia_valid)
        lia_file = out_dir / f"{scene_id}_lia_incidence_angle.png"
        Image.fromarray(lia_stretched).save(lia_file)

    return {
        "scene_id": scene_id,
        "sensor": "EOS-04 SAR",
        "product_type": "sar_eos04_mrs_l2b",
        "preview_dimensions": list(out_shape),
        "previews": {
            "dual_pol_rgb": str(dual_pol_file),
            "hh_backscatter": str(hh_file),
            "hv_backscatter": str(hv_file),
            "lia_map": str(lia_file) if lia_file else None,
        },
        "stretch": "2%-98% percentile linear stretch on valid sigma-0 (dB) pixels",
        "band_combinations": {
            "dual_pol_rgb": "R=HH (sigma-0 dB), G=HV (sigma-0 dB), B=HH/HV cross-pol ratio (dB difference)",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extracted-dir", type=Path, help="Base directory containing extracted archives")
    parser.add_argument("--output-dir", type=Path, help="Directory to save visual catalogue previews")
    args = parser.parse_args()

    settings = get_settings()
    extracted_base = external_path(args.extracted_dir or settings.data_root / "extracted")
    out_dir = external_path(args.output_dir or settings.qc_dir / "visual_catalogue")
    masks_dir = external_path(settings.data_root / "masks")
    out_dir.mkdir(parents=True, exist_ok=True)

    scene_dirs = []
    for p in sorted(extracted_base.iterdir()):
        if p.is_dir():
            subdirs = [s for s in p.iterdir() if s.is_dir()]
            if subdirs:
                scene_dirs.extend(subdirs)
            else:
                scene_dirs.append(p)

    logger.info("Found %d extracted product directories to catalogue.", len(scene_dirs))
    catalogue = {}

    for sdir in scene_dirs:
        if "SAR" in sdir.name.upper() or any(sdir.glob("product.xml")):
            cat_entry = process_sar_scene(sdir, out_dir)
        else:
            cat_entry = process_optical_scene(sdir, out_dir, masks_dir)
        if cat_entry:
            catalogue[cat_entry["scene_id"]] = cat_entry

    index_file = out_dir / "visual_catalogue_index.json"
    with open(index_file, "w", encoding="utf-8") as f:
        json.dump(catalogue, f, indent=2)
    logger.info("Saved visual catalogue index: %s (%d scenes)", index_file, len(catalogue))

    print("\n" + "=" * 80)
    print("VISUAL SCENE CATALOGUE GENERATION SUMMARY")
    print("=" * 80)
    for sc_id, entry in catalogue.items():
        stype = entry["product_type"]
        prevs = len([v for v in entry["previews"].values() if v is not None])
        print(f"[{stype:<18}] {sc_id[:50]:<50} | {prevs} preview maps")
    print("=" * 80)

    return 0


if __name__ == "__main__":
    sys.exit(main())
