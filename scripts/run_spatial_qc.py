#!/usr/bin/env python3
"""Measure footprint overlap and exploratory native-pixel translation diagnostics.

This command operates only on a bounded download plan and its archive-QC
reports. It does not create training patches or accept a sample. SAR is
resampled only as contextual data onto a deliberately documented optical
target grid; its original resolution remains in the report.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import re
import sys
from datetime import datetime
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import rasterio
from pyproj import CRS, Transformer
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window, from_bounds
from rasterio.features import geometry_mask
from shapely.geometry import Polygon, box, mapping, shape
from shapely.ops import transform as transform_geometry

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.geo import measure_phase_correlation  # noqa: E402
from cloudremoval.settings import external_path  # noqa: E402


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("run_spatial_qc")


@dataclass(frozen=True)
class RasterSource:
    product_id: str
    collection: str
    archive_path: Path
    member_name: str
    sensor_role: str
    width: int
    height: int
    crs: str
    transform: Tuple[float, ...]
    bounds: Tuple[float, float, float, float]
    resolution: Tuple[float, float]
    nodata: Optional[float]
    image_footprint: Optional[Dict[str, Any]] = None


def load_json(path: Path) -> Dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return value


def temporal_gap_days(first: Any, second: Any) -> Optional[float]:
    if not first or not second:
        return None
    try:
        first_dt = datetime.fromisoformat(str(first).replace("Z", "+00:00"))
        second_dt = datetime.fromisoformat(str(second).replace("Z", "+00:00"))
        return round(abs((second_dt - first_dt).total_seconds()) / 86400.0, 3)
    except ValueError:
        return None


def report_product_id(report: Dict[str, Any]) -> Optional[str]:
    name = str(report.get("archive_name") or "")
    stem = Path(name).stem
    return stem.split("__", 1)[-1] if stem else None


def select_member(report: Dict[str, Any], sensor_role: str) -> str:
    rasters = [r for r in report.get("rasters", []) if r.get("status") == "ok"]
    if not rasters:
        raise ValueError(f"No readable raster members in {report.get('archive_name')}")
    names = [str(r["member_name"]) for r in rasters]
    if sensor_role == "optical":
        preferred = sorted(
            name for name in names if re.search(r"/BAND\d+\.tif$", name, re.IGNORECASE)
        )
        if preferred:
            return preferred[0]
    if sensor_role == "sar":
        preferred = [name for name in names if name.lower().endswith("imagery_hh.tif")]
        if preferred:
            return preferred[0]
    raise ValueError("Expected optical band or SAR HH imagery is missing")


def open_source(record: Dict[str, Any], report: Dict[str, Any], sensor_role: str) -> RasterSource:
    member_name = select_member(report, sensor_role)
    archive_path = external_path(Path(str(report["archive_path"])))
    if report.get("integrity_ok") is not True or report.get("sha256") != record.get("sha256"):
        raise ValueError("QC integrity/checksum does not match download receipt")
    if archive_path != external_path(Path(record["destination"])):
        raise ValueError("QC archive path does not match receipt")
    vsipath = f"/vsizip/{archive_path}/{member_name}"
    with rasterio.open(vsipath) as src:
        if src.crs is None:
            raise ValueError(f"Raster has no CRS: {member_name}")
        return RasterSource(
            product_id=str(record["product_id"]),
            collection=str(record["collection"]),
            archive_path=archive_path,
            member_name=member_name,
            sensor_role=sensor_role,
            width=src.width,
            height=src.height,
            crs=src.crs.to_string(),
            transform=tuple(src.transform),
            bounds=(src.bounds.left, src.bounds.bottom, src.bounds.right, src.bounds.top),
            resolution=(float(src.res[0]), float(src.res[1])),
            nodata=float(src.nodata) if src.nodata is not None else None,
            image_footprint=report.get("image_footprint"),
        )


def source_geometry(source: RasterSource, target_crs: str) -> Any:
    if source.image_footprint:
        polygon = shape(source.image_footprint["geometry"])
        crs = source.image_footprint["crs"]
    else:
        affine = Affine(*source.transform[:6])
        polygon = Polygon([affine * point for point in ((0, 0), (source.width, 0),
                            (source.width, source.height), (0, source.height))])
        crs = source.crs
    if not polygon.is_valid or polygon.is_empty:
        raise ValueError("Invalid source footprint")
    # Densify the declared boundary before changing CRS; do not intersect envelopes.
    polygon = polygon.segmentize(max(polygon.bounds[2] - polygon.bounds[0], polygon.bounds[3] - polygon.bounds[1]) / 64)
    return transform_geometry(Transformer.from_crs(crs, target_crs, always_xy=True).transform, polygon)


def overlap_report(first: RasterSource, second: RasterSource, aoi_bbox=None) -> Dict[str, Any]:
    target_crs = first.crs
    crs = CRS.from_user_input(target_crs)
    if not crs.is_projected or not all(a.unit_name == "metre" for a in crs.axis_info):
        raise ValueError("Diagnostic target CRS must be projected in metres")
    first_geom = source_geometry(first, target_crs)
    second_geom = source_geometry(second, target_crs)
    intersection = first_geom.intersection(second_geom)
    joint = intersection
    aoi = None
    if aoi_bbox is not None:
        aoi = transform_geometry(Transformer.from_crs(4326, target_crs, always_xy=True).transform,
                                 box(*aoi_bbox).segmentize(0.01))
        joint = intersection.intersection(aoi)
    if joint.is_empty:
        return {
            "status": "no_intersection",
            "intersection_bounds": None,
            "fraction_of_first": 0.0,
            "fraction_of_second": 0.0,
        }
    area = float(intersection.area)
    return {
        "status": "intersects",
        "intersection_bounds": [float(v) for v in joint.bounds],
        "intersection_geometry": mapping(joint),
        "common_aoi_fraction": float(joint.area / aoi.area) if aoi is not None else None,
        "method": "densified_polygon_intersection_in_native_target_CRS",
        "footprint_basis": ["reported_image_corners" if s.image_footprint else "raster_extent_only" for s in (first, second)],
        "fraction_of_first": area / float(first_geom.area),
        "fraction_of_second": area / float(second_geom.area),
    }


def target_grid(target: RasterSource, intersection_bounds: List[float]) -> Dict[str, Any]:
    target_transform = Affine(*target.transform[:6])
    if target_transform.b or target_transform.d:
        raise ValueError("Rotated target grids require a separately reviewed rectification")
    raw_window = from_bounds(*intersection_bounds, transform=target_transform)
    left = max(0, math.ceil(raw_window.col_off))
    top = max(0, math.ceil(raw_window.row_off))
    right = min(target.width, math.floor(raw_window.col_off + raw_window.width))
    bottom = min(target.height, math.floor(raw_window.row_off + raw_window.height))
    if right <= left or bottom <= top:
        raise ValueError("Intersection has no complete target-grid pixels")
    window = Window(left, top, right - left, bottom - top)
    if window.width < 1 or window.height < 1:
        raise ValueError("Exact intersection does not contain a target pixel")
    transform = rasterio.windows.transform(window, target_transform)
    return {
        "crs": target.crs,
        "transform": list(transform),
        "width": int(window.width),
        "height": int(window.height),
        "resolution_m": [float(abs(transform.a)), float(abs(transform.e))],
        "target_window": [window.col_off, window.row_off, window.width, window.height],
        "source_target_resolution_m": list(target.resolution),
        "source_context_resolution_m": None,
    }


def read_on_grid(
    source: RasterSource,
    grid: Dict[str, Any],
    window: Window,
    resampling: Resampling,
) -> np.ndarray:
    vsipath = f"/vsizip/{source.archive_path}/{source.member_name}"
    destination_transform = Affine(*grid["transform"][:6])
    with rasterio.open(vsipath) as src:
        with WarpedVRT(
            src,
            crs=grid["crs"],
            transform=destination_transform,
            width=grid["width"],
            height=grid["height"],
            resampling=resampling,
            src_nodata=src.nodata,
            nodata=np.nan,
            dtype="float32",
        ) as vrt:
            array = vrt.read(
                1,
                window=window,
                masked=True,
            )
    return np.asarray(array.filled(np.nan), dtype=np.float32)


def registration_result(
    target: RasterSource,
    context: RasterSource,
    sample_size: int,
    overlap: Dict[str, Any],
) -> Dict[str, Any]:
    if overlap["status"] != "intersects":
        return {"status": "no_intersection"}
    grid = target_grid(target, overlap["intersection_bounds"])
    grid["source_context_resolution_m"] = list(context.resolution)
    diagnostics = []
    size = min(sample_size, grid["width"], grid["height"])
    for fraction in (0.25, 0.5, 0.75):
        window = Window(int((grid["width"] - size) * fraction),
                        int((grid["height"] - size) * fraction), size, size)
        target_array = read_on_grid(target, grid, window, Resampling.nearest)
        context_array = read_on_grid(context, grid, window, Resampling.bilinear)
        window_transform = rasterio.windows.transform(window, Affine(*grid["transform"][:6]))
        inside = geometry_mask([overlap["intersection_geometry"]], target_array.shape,
                               window_transform, invert=True)
        finite = np.isfinite(target_array) & np.isfinite(context_array) & inside
        diagnostic = {"window": [window.col_off, window.row_off, size, size],
                      "finite_common_fraction": float(finite.mean()),
                      "target_valid_fraction": None if target.nodata is None else float(np.isfinite(target_array).mean()),
                      "validity_note": "finite pixels are not verified cloud-free/valid optical pixels"}
        if not finite.all():
            diagnostic.update(status="unresolved_incomplete_window", peak_correlation=None)
        else:
            result = measure_phase_correlation(target_array, context_array, max_shift_pixels=32)
            diagnostic.update(status=result.status, peak_correlation=result.peak_correlation,
                              correction_yx_pixels=[result.dy_pixels, result.dx_pixels] if result.confidence_pass else None)
        diagnostics.append(diagnostic)
    return {
        "status": "unresolved_exploratory_translation_only",
        "residual_registration_measured": False,
        "windows": diagnostics,
        "common_grid": grid,
        "resampling": {
            "target": "nearest_native_target_pixels",
            "context": "bilinear_continuous_values_diagnostic_only",
            "context_note": "SAR remains lower-resolution context; uncalibrated DN, no gained spatial detail",
            "categorical_masks": "not_available; nearest_required_when_verified",
        },
        "interpretation": (
            "Raw-intensity phase correlation is exploratory, especially across SAR/optical. "
            "No stable-feature residuals, cloud/valid masks or authoritative CRS resolution yet; "
            "native WKT is retained. No sample is accepted by this diagnostic."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-plan", type=Path, required=True)
    parser.add_argument("--qc-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sample-size", type=int, default=512)
    args = parser.parse_args()
    if not 64 <= args.sample_size <= 1024:
        raise ValueError("sample-size must be between 64 and 1024")

    args.download_plan, args.qc_dir, args.output = map(external_path, (args.download_plan, args.qc_dir, args.output))
    plan = load_json(args.download_plan)
    summary = load_json(external_path(Path(plan["source_summary"])))
    records = plan.get("records") or []
    reports: Dict[str, Dict[str, Any]] = {}
    for report_path in sorted(args.qc_dir.glob("product_inspection_*.json")):
        report = load_json(report_path)
        product_id = report_product_id(report)
        if product_id:
            reports[product_id] = report

    optical_records = [r for r in records if r.get("sensor_role") == "target_or_historical_optical"]
    sar_records = [r for r in records if r.get("sensor_role") == "SAR_structural_context"]
    if not optical_records:
        raise ValueError("Download plan contains no selected optical records")
    sources: Dict[str, RasterSource] = {}
    for record in [*optical_records, *sar_records]:
        product_id = str(record["product_id"])
        if product_id not in reports:
            raise ValueError(f"No QC report found for selected product: {product_id}")
        role = "optical" if record.get("sensor_role") == "target_or_historical_optical" else "sar"
        sources[product_id] = open_source(record, reports[product_id], role)

    pairs: List[Dict[str, Any]] = []
    ordered_optical = sorted(
        optical_records,
        key=lambda record: str(record.get("datetime") or ""),
    )
    for first_record, second_record in zip(ordered_optical, ordered_optical[1:]):
        first = sources[str(first_record["product_id"])]
        second = sources[str(second_record["product_id"])]
        overlap = overlap_report(first, second, summary["bbox"])
        pair = {
            "pair_type": "optical_temporal_context",
            "first_product_id": first.product_id,
            "second_product_id": second.product_id,
            "first_datetime": first_record.get("datetime"),
            "second_datetime": second_record.get("datetime"),
            "temporal_gap_days": temporal_gap_days(
                first_record.get("datetime"), second_record.get("datetime")
            ),
            "exact_overlap": overlap,
            "registration": registration_result(first, second, args.sample_size, overlap),
            "target_validity_status": "unresolved_cloud_and_reference_evidence",
            "historical_reference_status": "unverified; distributed_QC_dates_not_a_supervised_temporal_pair",
        }
        pairs.append(pair)

    for record in sar_records:
        optical_id = record.get("nearest_optical_product_id")
        if not optical_id or str(optical_id) not in sources:
            continue
        first = sources[str(optical_id)]
        second = sources[str(record["product_id"])]
        overlap = overlap_report(first, second, summary["bbox"])
        pairs.append(
            {
                "pair_type": "optical_sar_context",
                "optical_product_id": first.product_id,
                "sar_product_id": second.product_id,
                "optical_datetime": next(
                    (r.get("datetime") for r in optical_records if r.get("product_id") == first.product_id),
                    None,
                ),
                "sar_datetime": record.get("datetime"),
                "temporal_gap_days": record.get("temporal_gap_days_to_nearest_optical"),
                "exact_overlap": overlap,
                "registration": registration_result(first, second, args.sample_size, overlap),
                "sar_original_resolution_m": list(second.resolution),
                "sar_role": "structural_context_only_not_optical_ground_truth",
            }
        )

    output = {
        "download_plan": str(args.download_plan.resolve()),
        "sample_size": args.sample_size,
        "source_count": len(sources),
        "sources": [asdict(source) | {"archive_path": str(source.archive_path)} for source in sources.values()],
        "pairs": pairs,
        "acceptance": {
            "accepted_pairs": 0,
            "status": "diagnostic_only_no_supervised_sample_accepted",
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Spatial QC report: {args.output}")
    print(f"Sources inspected: {len(sources)}")
    print(f"Pairs inspected: {len(pairs)}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, rasterio.errors.RasterioError) as exc:
        logger.error("Spatial QC failed: %s", exc)
        raise SystemExit(1)
