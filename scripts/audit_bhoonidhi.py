#!/usr/bin/env python3
"""Run a bounded, secret-safe Bhoonidhi audit over alternative AOIs.

The audit intentionally separates two catalogue queries for every collection:

* an unfiltered query, which establishes the catalogue total; and
* an ``Online = Y`` query, which establishes the downloadable subset.

It does not download products. It persists sanitized catalogue responses,
query metadata, and a comparison report so that only a small, justified
shortlist is downloaded after catalogue evidence has been reviewed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import yaml
from pyproj import Geod
from shapely.geometry import box, shape
from shapely.geometry.base import BaseGeometry

# Ensure package is importable when the script is run from the repository.
repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.bhoonidhi import (  # noqa: E402
    COLLECTION_LISS4_RS2A,
    COLLECTIONS_SAR_EOS04,
    BhoonidhiAuthError,
    BhoonidhiClient,
    BhoonidhiError,
    parse_cloud_status,
    redact_catalogue_payload,
)
from cloudremoval.settings import external_path, get_settings  # noqa: E402
from cloudremoval.data import write_artifact


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("audit_bhoonidhi")


DEFAULT_CONFIG = repo_root / "configs" / "alternative_aois.yaml"
DEFAULT_MAX_PAGES = 25
DEFAULT_LIMIT = 500


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: Any) -> None:
    """Write JSON after recursively removing tokens and signed URL queries."""
    write_artifact(path, redact_catalogue_payload(value))


def load_config(path: Path) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Load and validate the public AOI/audit configuration."""
    if not path.is_file():
        raise FileNotFoundError(f"AOI configuration not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    audit = raw.get("audit") or {}
    aois = raw.get("aois") or []
    if not isinstance(aois, list) or not aois:
        raise ValueError("AOI configuration must contain a non-empty 'aois' list")

    for aoi in aois:
        if not isinstance(aoi, dict):
            raise ValueError("Each AOI entry must be a mapping")
        aoi_id = str(aoi.get("id", "")).strip()
        bbox = aoi.get("bbox")
        if not aoi_id or Path(aoi_id).name != aoi_id or aoi_id in {".", ".."} or not isinstance(bbox, list) or len(bbox) != 4:
            raise ValueError(f"AOI requires id and four-coordinate bbox: {aoi}")
        bbox_float = [float(v) for v in bbox]
        if not (bbox_float[0] < bbox_float[2] and bbox_float[1] < bbox_float[3]):
            raise ValueError(f"Invalid AOI bbox for {aoi_id}: {bbox_float}")
        aoi["id"] = aoi_id
        aoi["bbox"] = bbox_float

    audit.setdefault("start_date", "2023-10-01")
    audit.setdefault("end_date", "2026-10-03")
    audit.setdefault("max_pages_per_chunk", DEFAULT_MAX_PAGES)
    audit.setdefault("limit_per_page", DEFAULT_LIMIT)
    audit.setdefault("max_reference_gap_days", 180)
    audit.setdefault("max_sar_gap_days", 30)
    audit.setdefault("min_exact_overlap_fraction", 0.80)
    audit.setdefault("min_aoi_coverage_fraction", 0.80)
    audit.setdefault("liss_collection", COLLECTION_LISS4_RS2A)
    audit.setdefault("sar_collections", list(COLLECTIONS_SAR_EOS04))
    audit["max_pages_per_chunk"] = max(1, int(audit["max_pages_per_chunk"]))
    audit["limit_per_page"] = max(1, min(int(audit["limit_per_page"]), 500))
    audit["max_reference_gap_days"] = max(1, int(audit["max_reference_gap_days"]))
    audit["max_sar_gap_days"] = max(1, int(audit["max_sar_gap_days"]))
    audit["min_exact_overlap_fraction"] = float(audit["min_exact_overlap_fraction"])
    audit["min_aoi_coverage_fraction"] = float(audit["min_aoi_coverage_fraction"])
    if not 0.0 < audit["min_exact_overlap_fraction"] <= 1.0:
        raise ValueError("min_exact_overlap_fraction must be in (0, 1]")
    if not 0.0 < audit["min_aoi_coverage_fraction"] <= 1.0:
        raise ValueError("min_aoi_coverage_fraction must be in (0, 1]")
    return audit, aois


def select_aois(aois: List[Dict[str, Any]], requested: Optional[str]) -> List[Dict[str, Any]]:
    if not requested or requested.lower() == "all":
        return aois
    requested_ids = {part.strip() for part in requested.split(",") if part.strip()}
    selected = [aoi for aoi in aois if aoi["id"] in requested_ids]
    missing = requested_ids - {aoi["id"] for aoi in selected}
    if missing:
        raise ValueError(f"Unknown AOI id(s): {', '.join(sorted(missing))}")
    return selected


def parse_datetime(value: Any) -> Optional[datetime]:
    """Parse catalogue timestamps without assigning meaning to missing dates."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) == 10:
        text = f"{text}T00:00:00Z"
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        # A few catalogue fields use a space-separated timestamp.
        try:
            parsed = datetime.fromisoformat(text.replace(" ", "T", 1).replace("Z", "+00:00"))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def feature_datetime(feature: Dict[str, Any]) -> Optional[datetime]:
    properties = feature.get("properties") or {}
    for key in ("datetime", "Imaging_Date", "Dumping_Date", "acquired"):
        parsed = parse_datetime(properties.get(key))
        if parsed is not None:
            return parsed
    return None


def feature_online(feature: Dict[str, Any]) -> bool:
    properties = feature.get("properties") or {}
    value = properties.get("Online", properties.get("online"))
    return str(value).strip().upper() == "Y"


def feature_geometry(feature: Dict[str, Any]) -> Optional[BaseGeometry]:
    try:
        geometry = feature.get("geometry")
        if geometry:
            result = shape(geometry)
        elif feature.get("bbox") and len(feature["bbox"]) == 4:
            result = box(*[float(v) for v in feature["bbox"]])
        else:
            return None
        if not result.is_valid:
            result = result.buffer(0)
        return result if not result.is_empty else None
    except (TypeError, ValueError, AttributeError):
        return None


def exact_overlap(
    first: Optional[BaseGeometry], second: Optional[BaseGeometry]
) -> Dict[str, Any]:
    """Measure exact geometry intersection fractions when both geometries exist."""
    if first is None or second is None:
        return {
            "status": "unknown",
            "intersection_fraction_of_first": None,
            "intersection_fraction_of_second": None,
        }
    try:
        intersection = first.intersection(second)
        if intersection.is_empty:
            return {
                "status": "no_intersection",
                "intersection_fraction_of_first": 0.0,
                "intersection_fraction_of_second": 0.0,
            }
        geod = Geod(ellps="WGS84")
        first_area = abs(geod.geometry_area_perimeter(first)[0])
        second_area = abs(geod.geometry_area_perimeter(second)[0])
        intersection_area = abs(geod.geometry_area_perimeter(intersection)[0])
        return {
            "status": "intersects",
            "intersection_fraction_of_first": (
                intersection_area / first_area if first_area > 0 else None
            ),
            "intersection_fraction_of_second": (
                intersection_area / second_area if second_area > 0 else None
            ),
        }
    except Exception as exc:
        return {"status": f"error:{type(exc).__name__}", "intersection_fraction_of_first": None, "intersection_fraction_of_second": None}


def catalogue_properties(feature: Dict[str, Any]) -> Dict[str, Any]:
    """Retain explicit catalogue metadata without inventing raster metadata."""
    properties = feature.get("properties") or {}
    keys = (
        "Path",
        "Row",
        "Subscene_ID",
        "Platform",
        "Instrument",
        "Mode",
        "Coverage",
        "Producer",
        "Quality",
        "ItemStatus",
        "Online",
        "Polarization",
        "Polarisation",
        "Look_Direction",
        "Node",
        "Processing_Level",
        "Product_Type",
        "cloud_cover",
        "cloud_coverage",
        "cloud_fraction",
        "CloudCover",
        "eo:cloud_cover",
        "CloudPercent",
        "cloud_status",
    )
    selected = {key: properties[key] for key in keys if key in properties}
    projection = {
        key: properties[key]
        for key in (
            "proj:epsg",
            "proj:shape",
            "proj:transform",
            "proj:resolution",
            "proj:nodata",
            "raster:bands",
        )
        if key in properties
    }
    return {
        "catalogue_properties": selected,
        "projection_metadata_if_present": projection,
        "asset_keys": sorted((feature.get("assets") or {}).keys()),
        "raster_metadata_status": (
            "partially_present_in_catalogue"
            if projection
            else "not_present_in_catalogue_requires_archive_inspection"
        ),
        "radiometry_status": "unknown_requires_authoritative_product_metadata",
        "band_identity_status": "unknown_requires_authoritative_product_metadata",
        "nodata_status": (
            "reported_in_catalogue_projection_metadata"
            if "proj:nodata" in projection
            else "unknown_requires_archive_inspection"
        ),
    }


def summarize_feature(
    feature: Dict[str, Any],
    collection: str,
    aoi_geometry: BaseGeometry,
) -> Dict[str, Any]:
    properties = feature.get("properties") or {}
    acquired = feature_datetime(feature)
    cloud_status, cloud_percent = parse_cloud_status(properties)
    geometry = feature_geometry(feature)
    overlap = exact_overlap(aoi_geometry, geometry)
    return {
        "product_id": feature.get("id"),
        "collection": collection,
        "product_type": collection,
        "acquisition_datetime": acquired.isoformat() if acquired else None,
        "online": feature_online(feature),
        "cloud_status": cloud_status,
        "cloud_percent": cloud_percent,
        "quality_field": properties.get("Quality"),
        "item_status": properties.get("ItemStatus"),
        "bbox": feature.get("bbox"),
        "geometry": redact_catalogue_payload(feature.get("geometry")),
        "aoi_overlap": overlap,
        **catalogue_properties(feature),
    }


def record_pairs(
    features: List[Dict[str, Any]],
    collection: str,
    max_gap_days: int,
    min_overlap: float,
    aoi_geometry: BaseGeometry,
    min_aoi_coverage: float,
    require_online: bool = False,
) -> List[Dict[str, Any]]:
    """Build temporal/spatial candidate pairs without asserting target validity."""
    records: List[Dict[str, Any]] = []
    for index, first in enumerate(features):
        first_dt = feature_datetime(first)
        first_geometry = feature_geometry(first)
        if first_dt is None or (require_online and not feature_online(first)):
            continue
        for second in features[index + 1 :]:
            second_dt = feature_datetime(second)
            second_geometry = feature_geometry(second)
            if second_dt is None or (require_online and not feature_online(second)):
                continue
            gap_days = abs((second_dt - first_dt).total_seconds()) / 86400.0
            if gap_days <= 0.0 or gap_days > max_gap_days:
                continue
            overlap = exact_overlap(first_geometry, second_geometry)
            aoi_first = exact_overlap(aoi_geometry, first_geometry)
            aoi_second = exact_overlap(aoi_geometry, second_geometry)
            if (
                (aoi_first["intersection_fraction_of_first"] or 0.0) < min_aoi_coverage
                or (aoi_second["intersection_fraction_of_first"] or 0.0) < min_aoi_coverage
            ):
                continue
            pair_fractions = [
                fraction
                for fraction in (
                    overlap["intersection_fraction_of_first"],
                    overlap["intersection_fraction_of_second"],
                )
                if fraction is not None
            ]
            pair_overlap = min(pair_fractions) if pair_fractions else None
            if pair_overlap is None or pair_overlap < min_overlap:
                continue
            first_props = first.get("properties") or {}
            second_props = second.get("properties") or {}
            first_cloud, _ = parse_cloud_status(first_props)
            second_cloud, _ = parse_cloud_status(second_props)
            records.append(
                {
                    "pair_id": "optical-" + hashlib.sha256((collection + "|" + "|".join(sorted([first["id"], second["id"]]))).encode()).hexdigest()[:20],
                    "status": "pair_pending",
                    "collection": collection,
                    "first_product_id": first.get("id"),
                    "second_product_id": second.get("id"),
                    "first_datetime": first_dt.isoformat(),
                    "second_datetime": second_dt.isoformat(),
                    "temporal_gap_days": round(gap_days, 3),
                    "both_online": feature_online(first) and feature_online(second),
                    "exact_scene_overlap": overlap,
                    "first_aoi_overlap": aoi_first,
                    "second_aoi_overlap": aoi_second,
                    "first_cloud_status": first_cloud,
                    "second_cloud_status": second_cloud,
                    "reference_evidence_status": (
                        "catalogue_only_no_verified_clear_reference"
                    ),
                }
            )
    records.sort(
        key=lambda item: (
            not item["both_online"],
            item["temporal_gap_days"],
            -(item["exact_scene_overlap"].get("intersection_fraction_of_first") or 0.0),
        )
    )
    return records


def rank_reference_pairs(summary: dict) -> list[dict]:
    """Reproducible shortlist priority, not an estimate of reference correctness."""
    records = {row["product_id"]: row for row in summary["collection_summaries"][summary["liss_collection"]]["records"]}
    for pair in summary["candidate_online_optical_reference_pairs"]:
        evidence = [records[pair[key]] for key in ("first_product_id", "second_product_id")]
        pair["metadata_completeness_count"] = sum(sum(row.get(key) is not None for key in ("acquisition_datetime", "geometry", "quality_field")) for row in evidence)
        pair["verified_cloud_reference_suitability"] = False
        pair["ranking_rule"] = "online; verified cloud/reference evidence (none); temporal gap ascending; shared scene overlap descending; metadata completeness descending"
    return sorted(summary["candidate_online_optical_reference_pairs"], key=lambda p: (
        p["temporal_gap_days"], -min(p["exact_scene_overlap"]["intersection_fraction_of_first"], p["exact_scene_overlap"]["intersection_fraction_of_second"]),
        -p["metadata_completeness_count"], p["pair_id"]))


def summarize_collection(
    collection: str,
    all_response: Dict[str, Any],
    online_response: Dict[str, Any],
    aoi_geometry: BaseGeometry,
    min_aoi_coverage: float,
) -> Dict[str, Any]:
    all_features = all_response.get("features") or []
    online_features = online_response.get("features") or []
    online_ids = {feature.get("id") for feature in online_features}
    records = [summarize_feature(feature, collection, aoi_geometry) for feature in all_features]
    online_count_from_all = sum(1 for feature in all_features if feature_online(feature))
    full_aoi_records = [
        record
        for record in records
        if (record["aoi_overlap"].get("intersection_fraction_of_first") or 0.0)
        >= min_aoi_coverage
    ]
    return {
        "collection": collection,
        "total_results": len(all_features) if not all_response.get("audit", {}).get("error") else None,
        "query_status": "error" if all_response.get("audit", {}).get("error") else "returned",
        "source_audit": all_response.get("audit", {}),
        "online_results_from_unfiltered_query": online_count_from_all,
        "online_results_from_filtered_query": len(online_features),
        "min_aoi_coverage_fraction": min_aoi_coverage,
        "results_covering_minimum_aoi": len(full_aoi_records),
        "online_results_covering_minimum_aoi": sum(
            1 for record in full_aoi_records if record["online"]
        ),
        "online_ids_missing_from_unfiltered_query": sorted(
            str(product_id) for product_id in online_ids - {feature.get("id") for feature in all_features}
        ),
        "cloud_status_counts": dict(Counter(record["cloud_status"] for record in records)),
        "quality_values": sorted(
            {str(record["quality_field"]) for record in records if record["quality_field"] is not None}
        ),
        "records": records,
    }


def choose_shortlist(
    optical_features: List[Dict[str, Any]],
    sar_features: List[Dict[str, Any]],
    aoi_geometry: BaseGeometry,
    min_aoi_coverage: float,
    max_items: int = 3,
) -> Dict[str, Any]:
    """Suggest a small archive-QC shortlist; never download automatically."""
    optical_candidates = sorted(
        (
            feature
            for feature in optical_features
            if feature_online(feature)
            and (
                exact_overlap(aoi_geometry, feature_geometry(feature))[
                    "intersection_fraction_of_first"
                ]
                or 0.0
            )
            >= min_aoi_coverage
        ),
        key=lambda feature: feature_datetime(feature) or datetime.max.replace(tzinfo=timezone.utc),
    )
    if len(optical_candidates) <= max_items:
        optical_online = optical_candidates
    else:
        positions = [
            round(index * (len(optical_candidates) - 1) / max(max_items - 1, 1))
            for index in range(max_items)
        ]
        optical_online = [optical_candidates[int(position)] for position in positions]

    sar_candidates = sorted(
        (
            feature
            for feature in sar_features
            if feature_online(feature)
            and (
                exact_overlap(aoi_geometry, feature_geometry(feature))[
                    "intersection_fraction_of_first"
                ]
                or 0.0
            )
            >= min_aoi_coverage
        ),
        key=lambda feature: feature_datetime(feature) or datetime.max.replace(tzinfo=timezone.utc),
    )
    selected_sar: List[Tuple[Dict[str, Any], str, float]] = []
    used_sar_ids: set[str] = set()
    for optical in optical_online:
        optical_dt = feature_datetime(optical)
        if optical_dt is None:
            continue
        available = [
            sar
            for sar in sar_candidates
            if sar.get("id") not in used_sar_ids and feature_datetime(sar) is not None
        ]
        if not available:
            break
        nearest = min(
            available,
            key=lambda sar: abs(
                (feature_datetime(sar) - optical_dt).total_seconds()  # type: ignore[operator]
            ),
        )
        nearest_dt = feature_datetime(nearest)
        assert nearest_dt is not None
        gap_days = abs((nearest_dt - optical_dt).total_seconds()) / 86400.0
        selected_sar.append((nearest, optical.get("id"), gap_days))
        used_sar_ids.add(nearest.get("id"))
        if len(selected_sar) >= max_items:
            break

    return {
        "download_performed": False,
        "selection_rule": (
            "online products with minimum AOI coverage; distribute optical dates and select"
            " the nearest available SAR scene for each selected optical scene"
        ),
        "optical_products": [
            {
                "product_id": feature.get("id"),
                "datetime": feature_datetime(feature).isoformat() if feature_datetime(feature) else None,
                "reason": "candidate LISS-IV archive for cloud/radiometry/grid inspection",
            }
            for feature in optical_online[:max_items]
        ],
        "sar_products": [
            {
                "product_id": feature.get("id"),
                "collection": (feature.get("collection") or (feature.get("properties") or {}).get("collection")),
                "datetime": feature_datetime(feature).isoformat() if feature_datetime(feature) else None,
                "nearest_optical_product_id": optical_id,
                "temporal_gap_days_to_nearest_optical": round(gap_days, 3),
                "reason": "candidate EOS-04 archive for overlap, calibration and registration inspection",
            }
            for feature, optical_id, gap_days in selected_sar
        ],
    }


def audit_aoi(
    client: BhoonidhiClient,
    audit: Dict[str, Any],
    aoi: Dict[str, Any],
    output_dir: Path,
    reuse_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    aoi_id = aoi["id"]
    aoi_geometry = box(*aoi["bbox"])
    collections = [audit["liss_collection"], *audit["sar_collections"]]
    aoi_dir = output_dir / "alternative_aois" / aoi_id
    aoi_dir.mkdir(parents=True, exist_ok=True)
    responses: Dict[str, Dict[str, Dict[str, Any]]] = {}
    query_metadata: List[Dict[str, Any]] = []

    for collection in collections:
        responses[collection] = {}
        for query_kind, online_only in (("all", False), ("online", True)):
            logger.info(
                "AOI %s: querying %s (%s metadata)",
                aoi_id,
                collection,
                query_kind,
            )
            if reuse_dir:
                source = reuse_dir / "alternative_aois" / aoi_id / f"{collection}_{query_kind}.json"
                response = json.loads(source.read_text())
                response.setdefault("audit", {})["reused_from"] = str(source)
                response["audit"]["legacy_empty_search_caveat"] = "Older zero-count responses may have swallowed HTTP 404; not verified absence."
            else:
                try:
                    response = client.search_collection(
                        collections=[collection], bbox=aoi["bbox"], start_date=str(audit["start_date"]),
                        end_date=str(audit["end_date"]), max_pages=int(audit["max_pages_per_chunk"]),
                        limit=int(audit["limit_per_page"]), online_only=online_only,
                    )
                except BhoonidhiError as exc:
                    response = {"features": [], "audit": {"error": type(exc).__name__,
                                "http_status": getattr(exc, "status_code", None), "complete": False}}
            responses[collection][query_kind] = response
            response_path = aoi_dir / f"{collection}_{query_kind}.json"
            write_json(response_path, response)
            query_metadata.append(
                {
                    "collection": collection,
                    "query_kind": query_kind,
                    "online_only": online_only,
                    "bbox": aoi["bbox"],
                    "start_date": audit["start_date"],
                    "end_date": audit["end_date"],
                    "response_path": str(response_path),
                    "response_audit": response.get("audit", {}),
                }
            )

    optical_all = responses[audit["liss_collection"]]["all"].get("features") or []
    sar_all: List[Dict[str, Any]] = []
    collection_summaries: Dict[str, Any] = {}
    for collection in collections:
        collection_summaries[collection] = summarize_collection(
            collection,
            responses[collection]["all"],
            responses[collection]["online"],
            aoi_geometry,
            float(audit["min_aoi_coverage_fraction"]),
        )
        if collection != audit["liss_collection"]:
            sar_all.extend(responses[collection]["all"].get("features") or [])

    optical_pairs = record_pairs(
        optical_all,
        audit["liss_collection"],
        int(audit["max_reference_gap_days"]),
        float(audit["min_exact_overlap_fraction"]),
        aoi_geometry,
        float(audit["min_aoi_coverage_fraction"]),
        require_online=False,
    )
    optical_online_pairs = record_pairs(
        optical_all,
        audit["liss_collection"],
        int(audit["max_reference_gap_days"]),
        float(audit["min_exact_overlap_fraction"]),
        aoi_geometry,
        float(audit["min_aoi_coverage_fraction"]),
        require_online=True,
    )
    sar_pairs: List[Dict[str, Any]] = []
    for sar_collection in audit["sar_collections"]:
        sar_features = responses[sar_collection]["all"].get("features") or []
        for optical in optical_all:
            optical_dt = feature_datetime(optical)
            optical_geometry = feature_geometry(optical)
            if optical_dt is None:
                continue
            for sar in sar_features:
                sar_dt = feature_datetime(sar)
                if sar_dt is None:
                    continue
                gap_days = abs((sar_dt - optical_dt).total_seconds()) / 86400.0
                sar_geometry = feature_geometry(sar)
                overlap = exact_overlap(optical_geometry, sar_geometry)
                optical_aoi_overlap = exact_overlap(aoi_geometry, optical_geometry)
                sar_aoi_overlap = exact_overlap(aoi_geometry, sar_geometry)
                if gap_days > int(audit["max_sar_gap_days"]):
                    continue
                if (
                    (optical_aoi_overlap["intersection_fraction_of_first"] or 0.0)
                    < float(audit["min_aoi_coverage_fraction"])
                    or (sar_aoi_overlap["intersection_fraction_of_first"] or 0.0)
                    < float(audit["min_aoi_coverage_fraction"])
                ):
                    continue
                if (overlap["intersection_fraction_of_first"] or 0.0) < float(
                    audit["min_exact_overlap_fraction"]
                ):
                    continue
                sar_pairs.append(
                    {
                        "optical_product_id": optical.get("id"),
                        "sar_product_id": sar.get("id"),
                        "sar_collection": sar_collection,
                        "optical_datetime": optical_dt.isoformat(),
                        "sar_datetime": sar_dt.isoformat(),
                        "temporal_gap_days": round(gap_days, 3),
                        "both_online": feature_online(optical) and feature_online(sar),
                        "exact_scene_overlap": overlap,
                        "optical_aoi_overlap": optical_aoi_overlap,
                        "sar_aoi_overlap": sar_aoi_overlap,
                        "optical_cloud_status": parse_cloud_status(
                            optical.get("properties") or {}
                        )[0],
                        "sar_role": "structural_context_only_not_optical_ground_truth",
                    }
                )
    sar_pairs.sort(key=lambda item: (not item["both_online"], item["temporal_gap_days"]))

    online_optical = [feature for feature in optical_all if feature_online(feature)]
    online_sar = [feature for feature in sar_all if feature_online(feature)]
    all_cloud_statuses = [
        parse_cloud_status(feature.get("properties") or {})[0] for feature in optical_all
    ]
    known_cloud_count = sum(status != "unknown" for status in all_cloud_statuses)
    summary = {
        "aoi_id": aoi_id,
        "name": aoi.get("name", aoi_id),
        "priority": aoi.get("priority"),
        "bbox": aoi["bbox"],
        "liss_collection": audit["liss_collection"],
        "audit_window": {
            "start_date": audit["start_date"],
            "end_date": audit["end_date"],
            "max_pages_per_chunk": audit["max_pages_per_chunk"],
            "limit_per_page": audit["limit_per_page"],
        },
        "collection_summaries": collection_summaries,
        "candidate_optical_reference_pairs": optical_pairs,
        "candidate_online_optical_reference_pairs": optical_online_pairs,
        "candidate_optical_sar_pairs": sar_pairs,
        "cloud_evidence": {
            "known_status_records": known_cloud_count,
            "unknown_status_records": len(all_cloud_statuses) - known_cloud_count,
            "interpretation": (
                "Catalogue evidence is insufficient to label a target cloudy or clear."
            ),
        },
        "clear_reference_evidence": {
            "verified_clear_references": 0,
            "interpretation": (
                "Temporal proximity and geometry do not establish a clear reference; archive and"
                " authoritative quality evidence are required."
            ),
        },
        "spatial_registration_evidence": {
            "catalogue_geometry_candidate_pairs": len(optical_online_pairs),
            "raster_registration_status": (
                "not_measured_requires_archive_level_residual_registration_QC"
            ),
            "interpretation": (
                "Exact catalogue footprint overlap is a shortlist gate, not proof of pixel"
                " registration or co-registration quality."
            ),
        },
        "land_cover_change_evidence": {
            "status": "not_measured_from_catalogue",
            "interpretation": (
                "Context risks are planning notes only; seasonal flooding, terrain and land-cover"
                " change must be assessed after archive inspection and temporal analysis."
            ),
        },
        "context_risks": aoi.get("context_risks", []),
        "context_evidence_status": aoi.get("context_evidence_status", "planning_context_only"),
        "radiometry_and_band_evidence": (
            "Catalogue records do not establish physical units, band calibration, NoData, CRS or"
            " resolution for the archive. Inspect a justified shortlist before training."
        ),
        "suggested_archive_qc_shortlist": {"optical_products": [], "sar_products": []},
        "query_metadata_path": str(aoi_dir / "query_metadata.json"),
        "audited_at_utc": utc_now(),
    }
    ranked = rank_reference_pairs(summary)
    summary["ranked_optical_pairs"] = ranked
    if ranked:
        best = ranked[0]
        summary["suggested_archive_qc_shortlist"] = {
            "selection_rule": "Highest-ranked close temporal optical pair for archive inspection; cloud/reference suitability unverified",
            "pair_id": best["pair_id"],
            "optical_products": [{"product_id": best[f"{role}_product_id"], "datetime": best[f"{role}_datetime"],
                                  "reason": f"Inspect close optical pair {best['pair_id']}, gap {best['temporal_gap_days']} days"}
                                 for role in ("first", "second")], "sar_products": []}
    csv_path = aoi_dir / "ranked_optical_pairs.csv"
    with csv_path.open("w", newline="") as stream:
        fields = ["pair_id", "first_product_id", "second_product_id", "temporal_gap_days", "both_online", "status", "verified_cloud_reference_suitability", "metadata_completeness_count"]
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ranked)
    write_json(aoi_dir / "query_metadata.json", {"queries": query_metadata})
    write_json(aoi_dir / "summary.json", summary)
    return summary


def rank_aois(summaries: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Rank catalogue suitability while keeping real-data gates explicit."""
    ranked: List[Dict[str, Any]] = []
    for summary in summaries:
        liss = summary["collection_summaries"].get(
            summary.get("liss_collection", COLLECTION_LISS4_RS2A), {}
        )
        optical_online = int(liss.get("online_results_covering_minimum_aoi", 0))
        min_aoi_coverage = float(liss.get("min_aoi_coverage_fraction", 0.8))
        optical_dates = {
            record.get("acquisition_datetime")
            for record in liss.get("records", [])
            if record.get("online")
            and record.get("acquisition_datetime")
            and (
                record.get("aoi_overlap", {}).get("intersection_fraction_of_first") or 0.0
            )
            >= min_aoi_coverage
        }
        sar_online = sum(
            int(details.get("online_results_covering_minimum_aoi", 0))
            for collection, details in summary["collection_summaries"].items()
            if collection != COLLECTION_LISS4_RS2A
        )
        online_reference_pairs = len(summary.get("candidate_online_optical_reference_pairs", []))
        online_sar_pairs = sum(
            1 for pair in summary.get("candidate_optical_sar_pairs", []) if pair.get("both_online")
        )
        known_cloud = int(summary["cloud_evidence"]["known_status_records"])
        score = (
            optical_online * 0.20
            + len(optical_dates) * 0.50
            + online_reference_pairs * 0.05
            + sar_online * 0.02
            + online_sar_pairs * 0.05
            + known_cloud * 10.0
        )
        ranked.append(
            {
                "aoi_id": summary["aoi_id"],
                "name": summary["name"],
                "catalogue_priority_score": round(score, 3),
                "score_components": {
                    "online_liss_results": optical_online,
                    "distinct_online_liss_dates": len(optical_dates),
                    "online_liss_reference_pairs": online_reference_pairs,
                    "online_sar_results": sar_online,
                    "online_optical_sar_pairs": online_sar_pairs,
                    "known_cloud_status_records": known_cloud,
                },
                "real_cloud_acceptance": (
                    "not_eligible_without_verified_cloud_mask_or_reproducible_annotation"
                    if known_cloud == 0
                    else "requires_archive_and_reference_QC"
                ),
            }
        )
    ranked.sort(key=lambda item: (-item["catalogue_priority_score"], item["aoi_id"]))
    return {
        "ranked_aois": ranked,
        "recommended_real_cloud_aoi": None,
        "recommendation": (
            "No AOI is accepted as a real-cloud supervised benchmark from catalogue evidence alone."
            " Use the highest-ranked AOI only as the next small archive-QC candidate, while keeping"
            " public-proxy and synthetic results separate."
        ),
        "next_archive_qc_candidate": ranked[0]["aoi_id"] if ranked else None,
    }


def print_dry_run(audit: Dict[str, Any], aois: List[Dict[str, Any]]) -> None:
    collections = [audit["liss_collection"], *audit["sar_collections"]]
    query_series = len(aois) * len(collections) * 2
    logger.info("Dry run: %d AOIs, %d collections, %d query series", len(aois), len(collections), query_series)
    for aoi in aois:
        print(
            f"AOI {aoi['id']}: bbox={aoi['bbox']} period={audit['start_date']}..{audit['end_date']} "
            f"collections={len(collections)} all+online queries={len(collections) * 2}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--aoi", help="AOI id, comma-separated ids, or 'all' (default: all)")
    parser.add_argument("--output-dir", type=Path, help="Catalogue output directory")
    parser.add_argument("--max-pages", type=int, help="Override max pages per date chunk")
    parser.add_argument("--limit", type=int, help="Override STAC page limit, capped at 500")
    parser.add_argument("--start", help="Override start date (YYYY-MM-DD or RFC3339)")
    parser.add_argument("--end", help="Override end date (YYYY-MM-DD or RFC3339)")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print query plan without API access")
    parser.add_argument("--reuse-catalogue", type=Path, help="Re-rank saved responses without network; preserve their original query times")
    args = parser.parse_args()

    try:
        audit, configured_aois = load_config(args.config)
        if args.max_pages is not None:
            audit["max_pages_per_chunk"] = max(1, args.max_pages)
        if args.limit is not None:
            audit["limit_per_page"] = max(1, min(args.limit, 500))
        if args.start:
            audit["start_date"] = args.start
        if args.end:
            audit["end_date"] = args.end
        aois = select_aois(configured_aois, args.aoi)
        if args.dry_run:
            print_dry_run(audit, aois)
            return 0

        settings = get_settings()
        output_dir = external_path(args.output_dir or settings.catalogue_dir / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
        client = BhoonidhiClient()
        # Authenticate once before the 24 bounded query series. If credentials
        # are invalid, stop rather than repeatedly consuming auth rate limits.
        if not args.reuse_catalogue:
            client.auth.get_access_token()

        summaries: List[Dict[str, Any]] = []
        for aoi in aois:
            summaries.append(audit_aoi(client, audit, aoi, output_dir,
                                       external_path(args.reuse_catalogue) if args.reuse_catalogue else None))

        comparison = {
            "audit": audit,
            "aois": summaries,
            "ranking": rank_aois(summaries),
            "audited_at_utc": utc_now(),
            "secret_handling": "catalogue payloads sanitized; credentials and authorization headers are not persisted",
        }
        report_path = output_dir / "alternative_aoi_audit_report.json"
        write_json(report_path, comparison)
        ranking = comparison["ranking"]
        print("Alternative AOI catalogue audit complete.")
        print(f"AOIs audited: {len(summaries)}")
        print(f"Real-cloud recommendation: {ranking['recommended_real_cloud_aoi']}")
        print(f"Next archive-QC candidate: {ranking['next_archive_qc_candidate']}")
        print(f"Report: {report_path}")
        return 0
    except BhoonidhiAuthError as exc:
        logger.error("Bhoonidhi authentication failed: %s", exc)
        return 1
    except BhoonidhiError as exc:
        logger.error("Bhoonidhi audit failed: %s", exc)
        return 1
    except (OSError, ValueError, yaml.YAMLError) as exc:
        logger.error("Audit configuration or output failure: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
