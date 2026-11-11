#!/usr/bin/env python3
"""Extract real-LISS-IV patches only after every evidence gate passes."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject
from rasterio.windows import Window, transform as window_transform

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cloudremoval.data import load_jsonl, validate_real_split, write_artifact
from cloudremoval.preprocessing import sha256_file
from cloudremoval.settings import external_path, get_settings


KNOWN_INPUT_CLASSES = (0, 1, 2, 3, 4)
INVALID_CLASSES = (5, 255)


def archive_member(archive: Path, member: str) -> str:
    return f"/vsizip/{archive.resolve()}/{member}"


def data_path(root: Path, value: str) -> Path:
    path = Path(value)
    return external_path(path if path.is_absolute() else root / path)


def calibration(scene: dict, member: str) -> tuple[float, float, str]:
    status = str(scene.get("radiometry_status", "")).lower()
    if status not in {"authoritative", "authoritative_product_metadata", "calibrated", "resolved_authoritative"}:
        raise ValueError(f"Scene {scene.get('scene_id')} has no authoritative radiometry decision")
    row = next((item for item in scene.get("raster_metadata", []) if item.get("member_name") == member), None)
    if not row:
        raise ValueError(f"Band {member} is absent from scene raster metadata")
    scales, offsets, units = row.get("scales"), row.get("offsets"), row.get("units")
    unit = units[0] if isinstance(units, list) and units else None
    if not isinstance(scales, list) or not isinstance(offsets, list) or not scales or not offsets or not unit:
        raise ValueError(f"Band {member} lacks explicit calibration and units")
    scale, offset = float(scales[0]), float(offsets[0])
    if not np.isfinite([scale, offset]).all() or scale == 0:
        raise ValueError(f"Band {member} has invalid calibration")
    return scale, offset, str(unit)


def read_mask_window(src, shape: tuple[int, int], dst_transform, dst_crs, window: Window | None = None) -> np.ndarray:
    destination = np.full(shape, 255, dtype=np.uint8)
    if window is not None and src.crs == dst_crs and tuple(src.transform) == tuple(dst_transform):
        return src.read(1, window=window, out_shape=shape, resampling=Resampling.nearest).astype(np.uint8)
    bounds = rasterio.transform.array_bounds(shape[0], shape[1], dst_transform)
    ref_window = rasterio.windows.from_bounds(*bounds, transform=src.transform)
    c0 = max(0, int(np.floor(ref_window.col_off)))
    r0 = max(0, int(np.floor(ref_window.row_off)))
    c1 = min(src.width, int(np.ceil(ref_window.col_off + ref_window.width)))
    r1 = min(src.height, int(np.ceil(ref_window.row_off + ref_window.height)))
    if c1 > c0 and r1 > r0:
        sub_w = Window(c0, r0, c1 - c0, r1 - r0)
        sub_tr = rasterio.windows.transform(sub_w, src.transform)
        sub_data = src.read(1, window=sub_w).astype(np.uint8)
        reproject(
            source=sub_data,
            destination=destination,
            src_transform=sub_tr,
            src_crs=src.crs,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            resampling=Resampling.nearest,
            src_nodata=src.nodata,
            dst_nodata=255,
        )
    return destination


def read_calibrated(src, window: Window, scale: float, offset: float) -> np.ndarray:
    values = src.read(1, window=window, masked=True).astype(np.float32)
    return np.asarray(values.filled(np.nan), dtype=np.float32) * scale + offset


def read_reference_reprojected(
    src,
    dst_shape: tuple[int, int],
    dst_transform,
    dst_crs,
    scale: float,
    offset: float,
) -> np.ndarray:
    bounds = rasterio.transform.array_bounds(dst_shape[0], dst_shape[1], dst_transform)
    ref_window = rasterio.windows.from_bounds(*bounds, transform=src.transform)
    c0 = max(0, int(np.floor(ref_window.col_off)))
    r0 = max(0, int(np.floor(ref_window.row_off)))
    c1 = min(src.width, int(np.ceil(ref_window.col_off + ref_window.width)))
    r1 = min(src.height, int(np.ceil(ref_window.row_off + ref_window.height)))
    destination = np.full(dst_shape, np.nan, dtype=np.float32)
    if c1 > c0 and r1 > r0:
        sub_w = Window(c0, r0, c1 - c0, r1 - r0)
        sub_tr = rasterio.windows.transform(sub_w, src.transform)
        values = src.read(1, window=sub_w, masked=True).astype(np.float32)
        sub_data = np.asarray(values.filled(np.nan), dtype=np.float32)
        reproject(
            source=sub_data,
            destination=destination,
            src_transform=sub_tr,
            src_crs=src.crs,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            resampling=Resampling.bilinear,
            src_nodata=src.nodata,
            dst_nodata=np.nan,
        )
    return destination * scale + offset


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--scenes", type=Path, required=True)
    parser.add_argument("--band-map", type=Path, required=True)
    parser.add_argument("--stats", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split-name", choices=["train", "val", "test"], required=True)
    parser.add_argument("--patch-size", type=int, default=128)
    parser.add_argument("--stride", type=int, default=128)
    parser.add_argument("--min-valid-fraction", type=float, default=0.25)
    parser.add_argument("--max-patches", type=int)
    args = parser.parse_args()
    if args.patch_size <= 0 or args.stride <= 0 or not 0 < args.min_valid_fraction <= 1:
        raise ValueError("patch-size/stride must be positive and min-valid-fraction must be in (0,1]")
    settings = get_settings()
    split_path = external_path(args.split)
    split = json.loads(split_path.read_text(encoding="utf-8"))
    scenes = load_jsonl(external_path(args.scenes))
    gate = validate_real_split(split, scenes)
    if not gate["ready"]:
        raise ValueError("Real-data evidence gate failed: " + " | ".join(gate["errors"][:12]))
    stats_path = external_path(args.stats)
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    if stats.get("status") != "ready" or len(stats.get("mean", [])) != 3 or len(stats.get("std", [])) != 3:
        raise ValueError("Normalization statistics are not a complete ready report")
    if not all(np.isfinite(stats[key]).all() and np.all(np.asarray(stats[key]) > 0) for key in ("std",)):
        raise ValueError("Normalization statistics contain invalid standard deviations")
    scene_by_id = {row["scene_id"]: row for row in scenes}
    band_map = json.loads(external_path(args.band_map).read_text(encoding="utf-8"))
    root = external_path(args.output_dir)
    root.mkdir(parents=True, exist_ok=True)
    written = 0
    for pair in split["accepted_pairs"]:
        if pair.get("split") != args.split_name:
            continue
        target = scene_by_id[pair["target_scene_id"]]
        reference = scene_by_id[pair["historical_scene_id"]]
        members = band_map.get(pair["target_scene_id"])
        reference_members = band_map.get(pair["historical_scene_id"])
        if not isinstance(members, list) or not isinstance(reference_members, list) or len(members) != 3 or len(reference_members) != 3:
            raise ValueError(f"Explicit three-band order missing for pair {pair['pair_id']}")
        target_mask = data_path(settings.data_root, pair["target_mask_path"])
        reference_mask = data_path(settings.data_root, pair["reference_mask_path"])
        if not target_mask.is_file() or not reference_mask.is_file():
            raise ValueError(f"Mask files missing for accepted pair {pair['pair_id']}")
        target_archive = external_path(Path(target["archive_path"]))
        reference_archive = external_path(Path(reference["archive_path"]))
        tgt_calibs = [calibration(target, m) for m in members]
        ref_calibs = [calibration(reference, m) for m in reference_members]
        with (
            rasterio.open(archive_member(target_archive, members[0])) as first,
            rasterio.open(archive_member(target_archive, members[1])) as tgt_m1,
            rasterio.open(archive_member(target_archive, members[2])) as tgt_m2,
            rasterio.open(archive_member(reference_archive, reference_members[0])) as ref_m0,
            rasterio.open(archive_member(reference_archive, reference_members[1])) as ref_m1,
            rasterio.open(archive_member(reference_archive, reference_members[2])) as ref_m2,
            rasterio.open(target_mask) as tgt_mask_src,
            rasterio.open(reference_mask) as ref_mask_src,
        ):
            tgt_srcs = [first, tgt_m1, tgt_m2]
            ref_srcs = [ref_m0, ref_m1, ref_m2]
            windows = [Window(x, y, args.patch_size, args.patch_size)
                       for y in range(0, first.height - args.patch_size + 1, args.stride)
                       for x in range(0, first.width - args.patch_size + 1, args.stride)]
            for number, window in enumerate(windows):
                dst_transform = window_transform(window, first.transform)
                optical = [
                    read_calibrated(tgt_srcs[ch], window, tgt_calibs[ch][0], tgt_calibs[ch][1])
                    for ch in range(3)
                ]
                reference_array = [
                    read_reference_reprojected(
                        ref_srcs[ch],
                        (args.patch_size, args.patch_size),
                        dst_transform,
                        first.crs,
                        ref_calibs[ch][0],
                        ref_calibs[ch][1],
                    )
                    for ch in range(3)
                ]
                target_mask_array = read_mask_window(tgt_mask_src, (args.patch_size, args.patch_size), dst_transform, first.crs, window)
                reference_mask_array = read_mask_window(ref_mask_src, (args.patch_size, args.patch_size), dst_transform, first.crs)
                target_stack, reference_stack = np.stack(optical), np.stack(reference_array)
                valid = (reference_mask_array == 0) & np.isin(target_mask_array, KNOWN_INPUT_CLASSES)
                valid &= np.isfinite(target_stack).all(axis=0) & np.isfinite(reference_stack).all(axis=0)
                if float(valid.mean()) < args.min_valid_fraction:
                    continue
                norm_optical, norm_reference = [], []
                for channel, (opt, ref) in enumerate(zip(target_stack, reference_stack)):
                    mean, std = float(stats["mean"][channel]), float(stats["std"][channel])
                    norm_opt = np.clip((opt - mean) / (3.0 * std) + 0.5, 0.0, 1.0)
                    norm_ref = np.clip((ref - mean) / (3.0 * std) + 0.5, 0.0, 1.0)
                    norm_optical.append(np.nan_to_num(norm_opt, nan=0.0))
                    norm_reference.append(np.nan_to_num(norm_ref, nan=0.0))
                patch_id = f"{pair['pair_id']}_{args.split_name}_{number:06d}"
                patch = root / patch_id
                if patch.exists():
                    raise FileExistsError(f"Refusing to overwrite patch {patch}")
                patch.mkdir()
                np.save(patch / "optical.npy", np.stack(norm_optical).astype(np.float32))
                np.save(patch / "target_clear.npy", np.stack(norm_reference).astype(np.float32))
                np.save(patch / "cloud_mask.npy", np.isin(target_mask_array, [1, 2, 3, 4]).astype(np.float32)[None])
                np.save(patch / "valid_mask.npy", valid.astype(np.float32)[None])
                write_artifact(patch / "metadata.json", {
                    "sample_id": patch_id, "pair_id": pair["pair_id"], "dataset_type": "real_liss4",
                    "split": args.split_name, "target_scene_id": pair["target_scene_id"],
                    "reference_scene_id": pair["historical_scene_id"], "preprocessing_version": "real-patches-v2",
                    "normalization": stats["normalization"], "normalization_source_sha256": sha256_file(stats_path),
                    "target_transform": list(dst_transform), "target_crs": str(first.crs),
                    "valid_fraction": float(valid.mean()), "mask_classes": {"cloud": [1, 2, 3, 4], "invalid": list(INVALID_CLASSES)},
                })
                written += 1
                if args.max_patches and written >= args.max_patches:
                    break
            if args.max_patches and written >= args.max_patches:
                break
        if args.max_patches and written >= args.max_patches:
            break
    if written == 0:
        raise ValueError(f"No valid patches extracted for split {args.split_name}")
    write_artifact(root / "dataset_metadata.json", {
        "dataset_type": "real_liss4", "training_eligible": True,
        "target_provenance": "accepted clear LISS-IV reference; see per-patch metadata",
        "normalization": stats["normalization"], "split": args.split_name, "patch_count": written,
        "source_split_sha256": sha256_file(split_path),
    })
    print(f"Extracted {written} real_liss4 patches into {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
