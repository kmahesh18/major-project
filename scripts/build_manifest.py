#!/usr/bin/env python3
"""Join one AOI's catalogue to archive QC without guessing acquisition times or targets."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pyproj import Geod
from shapely.geometry import box, shape

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cloudremoval.data import PairRecord, RejectionRecord, SceneRecord, save_jsonl, validate_manifest, write_artifact
from cloudremoval.settings import external_path, get_settings

logger = logging.getLogger("build_manifest")
GEOD = Geod(ellps="WGS84")


def parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        # Unzoned sidecar times cannot silently become UTC.
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except ValueError:
        return None


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def scene_from_catalogue_feature(feature: dict, collection: str) -> SceneRecord:
    props = feature.get("properties") or {}
    acquired = parse_datetime(props.get("datetime"))
    optical = "LISS" in collection
    geometry = feature.get("geometry")
    bbox = None
    if geometry:
        polygon = shape(geometry)
        if polygon.is_valid and not polygon.is_empty:
            bbox = list(polygon.bounds)  # Provider bbox ordering can be non-STAC.
    return SceneRecord(
        scene_id=feature["id"], source_provider="ISRO/NRSC Bhoonidhi",
        sensor=str(props.get("Instrument") or "unknown"), product_type=collection,
        collection=collection, acquisition_timestamp=acquired.isoformat() if acquired else "unknown",
        acquisition_source="catalogue.properties.datetime; precision/as-reported",
        footprint=geometry, bbox=bbox,
        online={"Y": True, "N": False}.get(props.get("Online")),
        license=feature.get("license") or props.get("license"),
        cloud_status="unknown" if optical else "not_applicable",
        cloud_mask_provenance="unverified" if optical else "not_applicable",
        rejection_reason="Catalogue candidate: cloud/reference, radiometry and registration QC unresolved.",
    )


def merge_archive_qc(scene: SceneRecord, report: dict, path: Path) -> None:
    """Keep catalogue time/footprint; add every raster and sidecar with provenance."""
    scene.qc_report_path = str(path)
    scene.archive_path = report.get("archive_path")
    scene.sha256 = report.get("sha256")
    scene.raster_metadata = report.get("rasters", [])
    scene.product_metadata = report.get("metadata_text_files", [])
    scene.radiometry_status = report.get("radiometry_status", "unresolved")
    # Representative grid is labelled; full per-band metadata remains above.
    image_rasters = [r for r in scene.raster_metadata if r.get("status") == "ok"
                     and (Path(r["member_name"]).name.upper().startswith("BAND")
                          or Path(r["member_name"]).name.lower().startswith("imagery_"))]
    if image_rasters:
        first = sorted(image_rasters, key=lambda r: r["member_name"])[0]
        scene.crs = first.get("crs", {}).get("wkt")
        scene.transform = first.get("transform")
        scene.pixel_size_m = first.get("resolution") if first.get("crs", {}).get("linear_units") == "metre" else None
        scene.dimensions = [first["width"], first["height"]]
        scene.bands = [Path(r["member_name"]).name for r in sorted(image_rasters, key=lambda r: r["member_name"])]
        scene.dtype = first["dtypes"][0]
        scene.nodata = first.get("nodata")
        scene.scale, scene.offset, scene.units = first.get("scales"), first.get("offsets"), first.get("units")
        validity = first.get("valid_pixel_fraction", {})
        scene.valid_pixel_fraction = validity.get("value")
        scene.valid_pixel_fraction_method = validity.get("method")
    if report.get("integrity_ok") is not True or any(r.get("status") != "ok" for r in scene.raster_metadata):
        scene.status = "rejected"
        scene.rejection_reason = "Archive integrity or raster readability failed."
    elif "LISS" in (scene.collection or "") and report.get("has_cloud_mask_layer") is not True:
        scene.status = "rejected"
        scene.rejection_reason = "Rejected for real-cloud supervision: no verified cloud/target evidence; radiometry and registration unresolved."
    else:
        scene.status = "unresolved"
        scene.rejection_reason = "Archive intact; cloud/reference evidence, physical radiometry and residual registration unresolved."


def build_scenes_from_qc_and_catalogue(qc_dir: Path, catalogue_dir: Path):
    scenes: dict[str, SceneRecord] = {}
    for path in sorted(catalogue_dir.glob("*_all.json")):
        for feature in read_json(path).get("features", []):
            collection = feature.get("collection") or path.stem.removesuffix("_all")
            scene = scene_from_catalogue_feature(feature, collection)
            scene.aoi = catalogue_dir.name
            if scene.scene_id in scenes:
                raise ValueError("Duplicate product ID in the selected AOI catalogue")
            scenes[scene.scene_id] = scene
    if not scenes:
        raise ValueError("No catalogue scenes found for the selected AOI")
    for path in sorted(qc_dir.glob("product_inspection_*.json")):
        report = read_json(path)
        identity = Path(report.get("archive_name", "")).stem.split("__", 1)
        if len(identity) == 2 and identity[1] in scenes:
            scene = scenes[identity[1]]
            if identity[0] == scene.collection:
                merge_archive_qc(scene, report, path)
    rejections = [RejectionRecord(s.scene_id, "scene", "scene_qc_gate", s.rejection_reason)
                  for s in scenes.values() if s.status == "rejected"]
    return sorted(scenes.values(), key=lambda s: s.scene_id), rejections


def geometry_gate(target: SceneRecord, context: SceneRecord, aoi, minimum: float) -> dict | None:
    if not target.footprint or not context.footprint:
        return None
    first, second = shape(target.footprint), shape(context.footprint)
    if not first.is_valid or not second.is_valid or first.is_empty or second.is_empty:
        return None
    intersection = first.intersection(second).intersection(aoi)
    coverage = abs(GEOD.geometry_area_perimeter(intersection)[0]) / abs(GEOD.geometry_area_perimeter(aoi)[0])
    if coverage < minimum:
        return None
    return {"common_aoi_coverage_fraction": coverage, "method": "polygon_intersection_WGS84_geodesic_area",
            "pixel_registration_status": "unmeasured"}


def build_pairs(scenes, rejections, max_history_gap_days, max_sar_gap_days, *, aoi, aoi_id):
    """Earlier optical only; keep joint AOI coverage separate from registration."""
    dated = [(s, parse_datetime(s.acquisition_timestamp)) for s in scenes
             if s.online is True and s.status != "rejected"]
    dated = [(s, t) for s, t in dated if t is not None]
    optical = [(s, t) for s, t in dated if "LISS" in (s.collection or "")]
    pairs = []
    for target, target_dt in optical:
        choices = {"history": [], "sar": []}
        for context, timestamp in dated:
            role = "history" if "LISS" in (context.collection or "") else "sar"
            gap = (target_dt - timestamp).total_seconds() / 86400
            if role == "history" and not 0 < gap <= max_history_gap_days:
                continue
            if role == "sar" and abs(gap) > max_sar_gap_days:
                continue
            evidence = geometry_gate(target, context, aoi, 0.8)
            if evidence:
                choices[role].append((abs(gap), context.scene_id, evidence))
        selected = {role: min(items, key=lambda x: (x[0], x[1])) if items else None
                    for role, items in choices.items()}
        history, sar = selected["history"], selected["sar"]
        if not history and not sar:
            continue
        pairs.append(PairRecord(
            pair_id=f"{aoi_id}_{target.scene_id}", target_scene_id=target.scene_id, aoi=aoi_id,
            historical_scene_id=history[1] if history else None,
            sar_scene_id=sar[1] if sar else None,
            temporal_gap_days_history=history[0] if history else None,
            temporal_gap_days_sar=sar[0] if sar else None,
            geometry_evidence={role: value[2] for role, value in selected.items() if value},
            rejection_reason="Temporal/footprint candidates only; no verified clear target, radiometry or registration.",
        ))
    return pairs


def resolve_catalogue_dir(root: Path, aoi_id: str | None) -> Path:
    if (root / "alternative_aois").is_dir():
        if not aoi_id or Path(aoi_id).name != aoi_id or aoi_id in {".", ".."}:
            raise ValueError("Select one AOI with --aoi-id")
        root = root / "alternative_aois" / aoi_id
    elif aoi_id and root.name != aoi_id:
        raise ValueError("Catalogue directory does not match --aoi-id")
    if not root.is_dir():
        raise ValueError("Selected catalogue directory does not exist")
    return root


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qc-dir", type=Path)
    parser.add_argument("--catalogue-dir", type=Path)
    parser.add_argument("--aoi-id")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--max-history-gap-days", type=int, default=180)
    parser.add_argument("--max-sar-gap-days", type=int, default=30)
    args = parser.parse_args()
    settings = get_settings()
    catalogue = resolve_catalogue_dir(external_path(args.catalogue_dir or settings.catalogue_dir), args.aoi_id)
    summary = read_json(catalogue / "summary.json")
    out = external_path(args.output_dir or settings.manifests_dir / catalogue.name)
    scenes, rejections = build_scenes_from_qc_and_catalogue(external_path(args.qc_dir or settings.qc_dir), catalogue)
    previous_path = out / "scenes.jsonl"
    if previous_path.exists():
        previous = {row["scene_id"]: row for row in
                    (json.loads(line) for line in previous_path.read_text().splitlines() if line.strip())}
        for scene in scenes:
            earlier = previous.get(scene.scene_id, {})
            if earlier.get("status") == "rejected" and scene.status != "rejected":
                scene.status = "rejected"
                scene.rejection_reason = earlier.get("rejection_reason") or "Previous rejection requires a documented evidence review."
                rejections.append(RejectionRecord(scene.scene_id, "scene", "retained_previous_rejection", scene.rejection_reason))
    if args.max_history_gap_days <= 0 or args.max_sar_gap_days <= 0:
        raise ValueError("Temporal gap bounds must be positive")
    pairs = build_pairs(scenes, rejections, args.max_history_gap_days, args.max_sar_gap_days,
                        aoi=box(*summary["bbox"]), aoi_id=summary["aoi_id"])
    result = validate_manifest([s.to_dict() for s in scenes], [p.to_dict() for p in pairs])
    for name, records in (("scenes", scenes), ("pairs", pairs), ("rejections", rejections)):
        save_jsonl(records, out / f"{name}.jsonl")
    write_artifact(out / "manifest_summary.json", result)
    print(json.dumps(result, indent=2))
    print(f"Manifests: {out}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as exc:
        logger.error("Manifest build failed: %s", exc)
        sys.exit(1)
