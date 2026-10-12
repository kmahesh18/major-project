#!/usr/bin/env python3
"""Fit train-scene-only normalization after the real-data evidence gate passes."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cloudremoval.data import load_jsonl, validate_real_split, write_artifact
from cloudremoval.preprocessing import sha256_file
from cloudremoval.settings import external_path, get_settings


def archive_member(archive: Path, member: str) -> str:
    return f"/vsizip/{archive.resolve()}/{member}"


def data_path(value: str, data_root: Path) -> Path:
    path = Path(value)
    return external_path(path if path.is_absolute() else data_root / path)


def calibration(scene: dict, member: str) -> tuple[float, float, str]:
    status = str(scene.get("radiometry_status", "")).lower()
    if status not in {"authoritative", "authoritative_product_metadata", "calibrated", "resolved_authoritative"}:
        raise ValueError(f"Scene {scene.get('scene_id')} has no authoritative radiometry decision")
    row = next((item for item in scene.get("raster_metadata", []) if item.get("member_name") == member), None)
    if not row:
        raise ValueError(f"Band {member} is absent from scene raster metadata")
    scales, offsets, units = row.get("scales"), row.get("offsets"), row.get("units")
    if not isinstance(scales, list) or not isinstance(offsets, list) or not scales or not offsets:
        raise ValueError(f"Band {member} lacks explicit scale/offset")
    unit = units[0] if isinstance(units, list) and units else None
    try:
        scale, offset = float(scales[0]), float(offsets[0])
    except (TypeError, ValueError):
        raise ValueError(f"Band {member} has nonnumeric scale/offset") from None
    if not np.isfinite([scale, offset]).all() or scale == 0 or not unit:
        raise ValueError(f"Band {member} lacks finite calibration and units")
    return scale, offset, str(unit)


def read_target_mask(path: Path, window: Window, shape: tuple[int, int]) -> np.ndarray:
    with rasterio.open(path) as src:
        if src.width < window.col_off + window.width or src.height < window.row_off + window.height:
            raise ValueError(f"Target mask does not cover requested window: {path}")
        return src.read(1, window=window, out_shape=shape).astype(np.uint8)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--scenes", type=Path, required=True)
    parser.add_argument("--band-map", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sample-size", type=int, default=1024)
    args = parser.parse_args()
    if args.sample_size <= 0:
        raise ValueError("sample-size must be positive")
    settings = get_settings()
    split_path = external_path(args.split)
    scenes_path = external_path(args.scenes)
    split = json.loads(split_path.read_text(encoding="utf-8"))
    scenes = load_jsonl(scenes_path)
    gate = validate_real_split(split, scenes)
    if not gate["ready"]:
        raise ValueError("Real-data evidence gate failed: " + " | ".join(gate["errors"][:12]))
    scene_by_id = {row["scene_id"]: row for row in scenes}
    band_map = json.loads(external_path(args.band_map).read_text(encoding="utf-8"))
    sums = np.zeros(3, dtype=np.float64)
    squares = np.zeros(3, dtype=np.float64)
    counts = np.zeros(3, dtype=np.float64)
    train_pairs = [pair for pair in split["accepted_pairs"] if pair.get("split") == "train"]
    if not train_pairs:
        raise ValueError("No train pairs are present after split validation")
    calibration_units: dict[str, list[str]] = {}
    for pair in train_pairs:
        scene = scene_by_id[pair["target_scene_id"]]
        members = band_map.get(pair["target_scene_id"])
        if not isinstance(members, list) or len(members) != 3 or len(set(members)) != 3:
            raise ValueError(f"Explicit unique three-band order is required for {pair['pair_id']}")
        mask_path = data_path(pair["target_mask_path"], settings.data_root)
        if not mask_path.is_file():
            raise ValueError(f"Target mask is missing for {pair['pair_id']}")
        archive = external_path(Path(scene["archive_path"]))
        with rasterio.open(archive_member(archive, members[0])) as first:
            height, width = first.height, first.width
            h, w = min(height, args.sample_size), min(width, args.sample_size)
            window = Window((width - w) // 2, (height - h) // 2, w, h)
            arrays = []
            units: list[str] = []
            for member in members:
                with rasterio.open(archive_member(archive, member)) as src:
                    if (src.width, src.height, tuple(src.transform), str(src.crs)) != (first.width, first.height, tuple(first.transform), str(first.crs)):
                        raise ValueError(f"Target bands are not on one grid for {pair['pair_id']}")
                    scale, offset, unit = calibration(scene, member)
                    values = src.read(1, window=window, masked=True).astype(np.float64)
                    arrays.append(np.asarray(values.filled(np.nan)) * scale + offset)
                    units.append(unit)
            calibration_units[scene["scene_id"]] = units
        stack = np.stack(arrays)
        mask = read_target_mask(mask_path, window, (h, w))
        usable = np.isin(mask, [0, 1, 2, 3, 4])[None, ...] & np.isfinite(stack)
        for channel in range(3):
            values = stack[channel][usable[channel]]
            if values.size:
                sums[channel] += values.sum()
                squares[channel] += np.square(values).sum()
                counts[channel] += values.size
    if np.any(counts <= 0):
        raise ValueError("No finite, mask-approved training pixels contributed statistics")
    mean = sums / counts
    std = np.sqrt(np.maximum(squares / counts - np.square(mean), 1e-12))
    report = {
        "status": "ready",
        "source_split": str(split_path),
        "source_split_sha256": sha256_file(split_path),
        "train_pair_ids": [pair["pair_id"] for pair in train_pairs],
        "mean": mean.tolist(),
        "std": std.tolist(),
        "count": counts.tolist(),
        "units_by_scene": calibration_units,
        "normalization": "calibrated_value -> clip((value - mean) / (3*std) + 0.5, 0, 1); train scenes only",
        "mask_policy": "target mask classes 0..4 contribute; class 5 and 255 are excluded",
    }
    write_artifact(external_path(args.output), report)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
