#!/usr/bin/env python3
"""Create/validate manual LISS-IV mask-review tasks without fabricating labels.

Legend: 0 valid-clear, 1 cloud, 2 shadow, 3 haze/unusable, 4 saturation,
5 invalid/no-data, 255 unknown/not-reviewed. A missing mask remains pending.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cloudremoval.data import write_artifact
from cloudremoval.settings import external_path

LEGEND = {
    0: "valid_clear",
    1: "cloud",
    2: "shadow",
    3: "haze_or_unusable",
    4: "saturation",
    5: "invalid_or_nodata",
    255: "unknown_not_reviewed",
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspection", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mask-dir", type=Path)
    args = parser.parse_args()
    output = external_path(args.output)
    mask_dir = external_path(args.mask_dir) if args.mask_dir else None
    tasks = []
    for inspection_path in args.inspection:
        inspection_path = external_path(inspection_path)
        inspection = json.loads(inspection_path.read_text())
        sensor = str(inspection.get("sensor") or inspection.get("product_type") or "")
        if "LISS" not in sensor.upper():
            continue
        rasters = [row for row in inspection.get("rasters", []) if row.get("status") == "ok"]
        if not rasters:
            continue
        scene_id = inspection["archive_name"].split("__", 1)[-1].removesuffix(".zip")
        mask_path = mask_dir / f"{scene_id}.tif" if mask_dir else None
        task = {"scene_id": scene_id, "inspection": str(inspection_path), "mask_path": str(mask_path) if mask_path else None,
                "legend": LEGEND, "annotation_protocol": "review target quicklook against product metadata; label unknown rather than clear",
                "status": "pending", "valid_fraction": None, "class_counts": {}}
        if mask_path and mask_path.is_file():
            target = next((row for row in rasters if Path(row.get("member_name", "")).name.upper() == "BAND2.TIF"), rasters[0])
            with rasterio.open(mask_path) as mask:
                task["status"] = "validated"
                task["mask_shape"] = [mask.height, mask.width]
                task["target_shape"] = [target["height"], target["width"]]
                task["grid_match"] = (mask.width == target["width"] and mask.height == target["height"] and
                                        tuple(mask.transform) == tuple(target["transform"]) and
                                        str(mask.crs) == str(target["crs"].get("string")))
                scale = min(1.0, 1024 / max(mask.height, mask.width))
                values = mask.read(1, out_shape=(max(1, round(mask.height * scale)), max(1, round(mask.width * scale))), resampling=Resampling.nearest)
                unique, counts = np.unique(values, return_counts=True)
                task["class_counts"] = {str(int(key)): int(value) for key, value in zip(unique, counts)}
                task["valid_fraction"] = float(np.mean(values == 0))
                task["unknown_fraction"] = float(np.mean(values == 255))
                task["invalid_fraction"] = float(np.mean(values == 5))
                if not task["grid_match"] or any(int(key) not in LEGEND for key in unique):
                    task["status"] = "rejected"
                    task["reason"] = "Mask grid or class codes are incompatible"
        tasks.append(task)
    report = {"legend": LEGEND, "tasks": tasks,
              "status": "review_required" if any(t["status"] == "pending" for t in tasks) else "validated_or_rejected",
              "annotation_protocol": "Label only aligned target pixels; use 255 for unresolved pixels and 5 for confirmed invalid/no-data. Never convert unknown to clear or cloud."}
    write_artifact(output, report)
    print(json.dumps({"tasks": len(tasks), "pending": sum(t["status"] == "pending" for t in tasks), "output": str(output)}, indent=2))
    return 0 if tasks and all(t["status"] == "validated" for t in tasks) else 2


if __name__ == "__main__":
    raise SystemExit(main())
