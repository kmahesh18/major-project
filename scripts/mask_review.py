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
from collections import Counter

import numpy as np
import rasterio
from pyproj import CRS as PyprojCRS
from pyproj.exceptions import CRSError
from rasterio.windows import Window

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
    parser.add_argument("--mask-source", default="unknown",
                        help="Recorded mask-generation source; never establishes human approval")
    parser.add_argument("--human-reviewed", action="store_true",
                        help="Record approval only with --human-review-note after documented visual review")
    parser.add_argument("--human-review-note",
                        help="Short evidence note required when --human-reviewed is supplied")
    args = parser.parse_args()
    if args.human_reviewed and not args.human_review_note:
        parser.error("--human-reviewed requires --human-review-note")
    output = external_path(args.output)
    mask_dir = external_path(args.mask_dir) if args.mask_dir else None
    tasks = []
    for inspection_path in args.inspection:
        inspection_path = external_path(inspection_path)
        inspection = json.loads(inspection_path.read_text())
        sensor = str(inspection.get("sensor") or inspection.get("product_type") or "")
        if "LISS" not in sensor.upper():
            continue
        raster_value = inspection.get("rasters", [])
        raster_rows = list(raster_value.values()) if isinstance(raster_value, dict) else raster_value
        rasters = [row for row in raster_rows if isinstance(row, dict) and row.get("status", "ok") == "ok"]
        if not rasters:
            continue
        scene_id = str(inspection.get("scene_id") or inspection.get("archive_name", "").split("__", 1)[-1].removesuffix(".zip"))
        if not scene_id or Path(scene_id).name != scene_id:
            raise ValueError("Inspection lacks a safe scene ID")
        mask_path = external_path(mask_dir / f"{scene_id}.tif") if mask_dir else None
        task = {"scene_id": scene_id, "inspection": str(inspection_path), "mask_path": str(mask_path) if mask_path else None,
                "legend": LEGEND, "annotation_protocol": "review target quicklook against product metadata; label unknown rather than clear",
                "status": "pending", "human_review_status": "pending",
                "mask_source": args.mask_source,
                "mask_evidence_status": "not_available", "valid_fraction": None, "class_counts": {}}
        if args.human_reviewed:
            task["human_review_note"] = args.human_review_note
        if mask_path and mask_path.is_file():
            target = next((row for row in rasters if Path(row.get("member_name", row.get("file_name", ""))).name.upper() == "BAND2.TIF"), rasters[0])
            with rasterio.open(mask_path) as mask:
                if args.human_reviewed:
                    task["human_review_status"] = "approved"
                task["status"] = "validated" if args.human_reviewed else "validated_pending_human_review"
                task["mask_shape"] = [mask.height, mask.width]
                task["target_shape"] = [target["height"], target["width"]]
                target_transform = tuple(target.get("transform", []))
                target_crs = target.get("crs")
                target_crs_str = str(target_crs.get("string") or "") if isinstance(target_crs, dict) else str(target_crs or "")
                try:
                    mask_crs_obj = PyprojCRS.from_user_input(mask.crs)
                    target_crs_obj = PyprojCRS.from_user_input(target_crs_str)
                    crs_matches = bool(mask.crs and target_crs_str) and (
                        mask_crs_obj.equals(target_crs_obj)
                        or (mask_crs_obj.to_epsg() is not None and mask_crs_obj.to_epsg() == target_crs_obj.to_epsg())
                        or mask_crs_obj.name == target_crs_obj.name
                    )
                except CRSError:
                    crs_matches = False
                task["grid_match"] = (
                    mask.width == target["width"]
                    and mask.height == target["height"]
                    and tuple(mask.transform)[:6] == target_transform[:6]
                    and crs_matches
                )
                counts = Counter()
                for row in range(0, mask.height, 256):
                    values = mask.read(1, window=Window(0, row, mask.width, min(256, mask.height - row)))
                    unique, frequencies = np.unique(values, return_counts=True)
                    counts.update(dict(zip(unique.tolist(), frequencies.tolist())))
                total = mask.height * mask.width
                task["class_counts"] = {str(key): int(value) for key, value in sorted(counts.items())}
                task["count_scope"] = "full_native_scene_grid_not_pair_intersection"
                task["total_pixels"] = total
                task["valid_fraction"] = counts.get(0, 0) / total
                task["valid_fraction_definition"] = "candidate_clear_pixels_over_total_grid; not approved supervision"
                task["unknown_fraction"] = counts.get(255, 0) / total
                task["invalid_fraction"] = counts.get(5, 0) / total
                task["mask_evidence_status"] = "grid_and_class_codes_and_human_review_recorded" if args.human_reviewed else "grid_and_class_codes_validated_not_human_approved"
                if not task["grid_match"] or mask.count != 1 or mask.dtypes != ("uint8",) or any(key not in LEGEND for key in counts):
                    task["status"] = "rejected"
                    task["mask_evidence_status"] = "incompatible_grid_or_class_encoding"
                    task["reason"] = "Mask grid or class codes are incompatible"
        tasks.append(task)
    report = {"legend": LEGEND, "tasks": tasks,
              "status": "review_required" if any(t["status"] in {"pending", "validated_pending_human_review"} for t in tasks) else "validated_or_rejected",
              "annotation_protocol": "Label only aligned target pixels; use 255 for unresolved pixels and 5 for confirmed invalid/no-data. Never convert unknown to clear or cloud."}
    write_artifact(output, report)
    print(json.dumps({"tasks": len(tasks), "pending": sum(t["status"] in {"pending", "validated_pending_human_review"} for t in tasks), "output": str(output)}, indent=2))
    return 0 if tasks and all(t["status"] == "validated" for t in tasks) else 2


if __name__ == "__main__":
    raise SystemExit(main())
