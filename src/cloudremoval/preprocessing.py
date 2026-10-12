"""Preprocessing and raster inspection utilities for LISS-IV and SAR imagery.

Handles archive integrity checking, raster metadata inspection via GDAL /vsizip/,
band identification, and metadata-only provenance reporting without loading full
rasters into memory.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import rasterio
from rasterio.enums import Resampling

logger = logging.getLogger(__name__)


def sha256_file(path: Union[str, Path], chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 digest of a file in streaming chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def _json_safe(val: Any) -> Any:
    """Convert numpy/rasterio objects to JSON-serializable primitives."""
    if val is None or isinstance(val, (str, int, bool)):
        return val
    if isinstance(val, float):
        return val if math.isfinite(val) else None
    if isinstance(val, (list, tuple)):
        return [_json_safe(x) for x in val]
    if isinstance(val, dict):
        return {str(k): _json_safe(v) for k, v in val.items()}
    if hasattr(val, "tolist"):
        return _json_safe(val.tolist())
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return str(val)


def _parse_metadata_lines(raw_text: str) -> Dict[str, Any]:
    """Parse simple product metadata without assigning physical meaning."""
    fields: Dict[str, Any] = {}
    for line in raw_text.splitlines():
        text = line.strip()
        if not text or text.startswith("#") or text.startswith("-"):
            continue
        match = re.match(r"^([^:=]+?)\s*[:=]\s*(.*?)\s*$", text)
        if not match:
            continue
        key = match.group(1).strip()
        value = match.group(2).strip()
        if not key or len(key) > 120:
            continue
        if len(value) > 1000:
            value = value[:1000] + "<truncated>"
        if key in fields:
            previous = fields[key]
            fields[key] = [*previous, value] if isinstance(previous, list) else [previous, value]
        else:
            fields[key] = value
    return fields


def _inspect_text_metadata(zf: zipfile.ZipFile) -> List[Dict[str, Any]]:
    """Read small authoritative sidecars while excluding large grids/images."""
    reports: List[Dict[str, Any]] = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        lower_name = info.filename.lower()
        basename = Path(info.filename).name.lower()
        if basename not in {"band_meta.txt", "acc_rep.txt"} and not lower_name.endswith(".meta"):
            continue
        if info.file_size > 2 * 1024 * 1024:
            continue
        try:
            raw = zf.read(info.filename)
            text = raw.decode("utf-8", errors="replace")
            reports.append(
                {
                    "member_name": info.filename,
                    "size_bytes": info.file_size,
                    "line_count": len(text.splitlines()),
                    "fields": _parse_metadata_lines(text),
                }
            )
        except Exception as exc:
            reports.append(
                {
                    "member_name": info.filename,
                    "size_bytes": info.file_size,
                    "status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    return reports


def inspect_raster_member(archive_path: Path, member_name: str) -> Dict[str, Any]:
    """Inspect GeoTIFF raster metadata inside an archive using GDAL /vsizip/."""
    vsipath = f"/vsizip/{archive_path.resolve()}/{member_name}"
    try:
        with rasterio.open(vsipath) as src:
            crs_wkt = src.crs.to_wkt() if src.crs else None
            crs_epsg = src.crs.to_epsg() if src.crs else None
            return {
                "member_name": member_name,
                "status": "ok",
                "width": src.width,
                "height": src.height,
                "count": src.count,
                "dtypes": _json_safe(src.dtypes),
                "crs": {
                    "epsg": crs_epsg,
                    "wkt": crs_wkt,
                    "string": str(src.crs) if src.crs else None,
                    "linear_units": src.crs.linear_units if src.crs and src.crs.is_projected else None,
                    "authority_status": "recognized" if crs_epsg else "unresolved_preserved_native_WKT",
                },
                "transform": _json_safe(tuple(src.transform)),
                "resolution": _json_safe(src.res),
                "bounds": {
                    "left": src.bounds.left,
                    "bottom": src.bounds.bottom,
                    "right": src.bounds.right,
                    "top": src.bounds.top,
                },
                "nodata": _json_safe(src.nodatavals),
                "tags": _json_safe(src.tags()),
                "descriptions": _json_safe(src.descriptions),
                "scales": _json_safe(src.scales),
                "offsets": _json_safe(src.offsets),
                "units": _json_safe(src.units),
                "radiometry_note": "GDAL scale/offset may be defaults; they do not establish physical calibration.",
                "valid_pixel_fraction": _sampled_valid_fraction(src),
            }
    except Exception as exc:
        return {
            "member_name": member_name,
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
        }


def _sampled_valid_fraction(src: rasterio.io.DatasetReader) -> Dict[str, Any]:
    """Estimate valid fraction only when a declared NoData value exists."""
    if src.nodata is None:
        return {
            "value": None,
            "status": "unknown_nodata_not_declared",
            "method": "not_computed",
        }
    try:
        sample_height = min(src.height, 512)
        sample_width = min(src.width, 512)
        sample = src.read(
            1,
            out_shape=(sample_height, sample_width),
            resampling=Resampling.nearest,
            masked=True,
        )
        masked = np.ma.getmaskarray(sample)
        return {
            "value": float((~masked).mean()),
            "status": "sampled",
            "method": "nearest_resampled_first_band",
            "sample_shape": [sample_height, sample_width],
        }
    except Exception as exc:
        return {
            "value": None,
            "status": f"error:{type(exc).__name__}",
            "method": "sampled_nearest_resampled_first_band",
        }


def identify_sensor_product(archive_name: str, members: List[str]) -> Tuple[str, str]:
    """Retain collection identity from downloader naming; generic files stay unknown."""
    collection = archive_name.split("__", 1)[0]
    if collection == "ResourceSat-2A_LISS4-MX70_L2":
        return "Resourcesat-2A LISS-IV", collection
    if collection.startswith("EOS-04_SAR-"):
        return "EOS-04 SAR", collection
    return "Unknown", "Unknown"


def product_image_footprint(metadata: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Use reported image corners, not the rectangular raster's padded extent."""
    for sidecar in sorted(metadata, key=lambda m: not m["member_name"].endswith("BAND_META.txt")):
        fields = sidecar.get("fields", {})
        try:
            corners = [[float(fields[f"Image{corner}Lon"]), float(fields[f"Image{corner}Lat"])]
                       for corner in ("UL", "UR", "LR", "LL")]
            if any(not (-180 <= lon <= 180 and -90 <= lat <= 90) for lon, lat in corners):
                continue
        except (KeyError, TypeError, ValueError):
            continue
        return {"geometry": {"type": "Polygon", "coordinates": [corners + [corners[0]]]},
                "crs": "EPSG:4326", "source_member": sidecar["member_name"],
                "interpretation": "reported_image_corner_polygon_not_valid_pixel_mask"}
    return None


def inspect_product_archive(
    archive_path: Union[str, Path],
    compute_hash: bool = True,
) -> Dict[str, Any]:
    """Comprehensive inspection of a downloaded satellite product ZIP archive.
    
    Verifies:
    1. ZIP archive integrity via testzip()
    2. Member inventory and sizes
    3. GeoTIFF raster metadata (CRS, bounds, resolution, dtypes, nodata)
    4. Cloud mask layer presence/absence
    5. SHA-256 archive checksum
    """
    path = Path(archive_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Archive not found: {path}")

    # 1. Integrity check
    zip_ok = False
    members_info: List[Dict[str, Any]] = []
    metadata_text: List[Dict[str, Any]] = []
    corrupt_file: Optional[str] = None
    try:
        with zipfile.ZipFile(path, "r") as zf:
            corrupt_file = zf.testzip()
            zip_ok = corrupt_file is None
            for info in zf.infolist():
                members_info.append({
                    "name": info.filename,
                    "is_dir": info.is_dir(),
                    "file_size": info.file_size,
                    "compress_size": info.compress_size,
                    "crc32": f"{info.CRC:08x}",
                })
            metadata_text = _inspect_text_metadata(zf)
    except Exception as exc:
        return {
            "archive_path": str(path),
            "archive_name": path.name,
            "integrity_status": "corrupt",
            "error": f"ZipFile error: {exc}",
        }

    member_names = [m["name"] for m in members_info if not m["is_dir"]]
    sensor, product_type = identify_sensor_product(path.name, member_names)

    # 2. Inspect all raster members
    raster_members = [
        m for m in member_names if m.lower().endswith((".tif", ".tiff"))
    ]
    rasters = []
    for r in raster_members:
        rasters.append(inspect_raster_member(path, r))

    # 3. Product sidecar metadata. These fields are retained as evidence; no
    # conversion to physical units is performed here.
    # 4. Cloud mask check
    mask_candidates = [r["member_name"] for r in rasters
                       if any(k in r["member_name"].lower() for k in ("cloud", "mask", "fmask"))]

    # 5. Checksum
    checksum = sha256_file(path) if compute_hash else None

    # 6. Band summary. Keep filename/channel identifiers separate from
    # spectral-role claims; authoritative wavelength mapping is not inferred.
    band_roles: Dict[str, str] = {}
    for r in rasters:
        mname = r["member_name"].lower()
        basename = Path(mname).name
        if re.search(r"band[234]\.tif$", basename):
            band_roles[r["member_name"]] = f"LISS filename identifier: {basename[:-4]}"
        elif "imagery_hh" in mname:
            band_roles[r["member_name"]] = "SAR filename identifier: HH"
        elif "imagery_hv" in mname:
            band_roles[r["member_name"]] = "SAR filename identifier: HV"
        elif "mask" in mname:
            band_roles[r["member_name"]] = "mask filename identifier"

    report = {
        "archive_path": str(path),
        "archive_name": path.name,
        "archive_size_bytes": path.stat().st_size,
        "archive_size_mb": round(path.stat().st_size / (1024 * 1024), 2),
        "sha256": checksum,
        "integrity_ok": zip_ok,
        "corrupt_member": corrupt_file,
        "sensor": sensor,
        "product_type": product_type,
        "total_members": len(members_info),
        "members": members_info,
        "raster_count": len(rasters),
        "has_cloud_mask_layer": None,
        "mask_filename_candidates": mask_candidates,
        "cloud_mask_provenance": "unverified_candidates" if mask_candidates else "no_named_mask_found",
        "cloud_status": "not_applicable" if "SAR" in sensor else "unknown",
        "image_footprint": product_image_footprint(metadata_text),
        "band_identity_status": "filename_identifiers_only_authoritative_mapping_unresolved",
        "radiometry_status": "unknown_requires_authoritative_product_metadata",
        "metadata_text_files": metadata_text,
        "band_roles": band_roles,
        "rasters": rasters,
        "inspected_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    return report
