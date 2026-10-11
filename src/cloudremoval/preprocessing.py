"""Preprocessing and raster inspection utilities for LISS-IV and SAR imagery.

Handles archive integrity checking, raster metadata inspection via GDAL /vsizip/,
band identification, and metadata-only provenance reporting without loading full
rasters into memory.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import rasterio
from rasterio.crs import CRS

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
            }
    except Exception as exc:
        return {
            "member_name": member_name,
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
        }


def identify_sensor_product(archive_name: str, members: List[str]) -> Tuple[str, str]:
    """Identify sensor and product type from archive filename and members."""
    lower_name = archive_name.lower()
    if "liss4" in lower_name or "liss-iv" in lower_name or any("band2" in m.lower() for m in members):
        sensor = "Resourcesat-2A LISS-IV" if "rs2a" in lower_name or "raf" in lower_name else "LISS-IV"
        product = "L2"
        return sensor, product
    elif "sar" in lower_name or "eos-04" in lower_name or any("imagery_hh" in m.lower() for m in members):
        sensor = "EOS-04 SAR"
        product = "MRS L2B"
        return sensor, product
    return "Unknown", "Unknown"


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

    # 3. Cloud mask check
    has_cloud_mask = any(
        any(k in r["member_name"].lower() for k in ("cloud", "mask", "cmask", "fmask"))
        for r in rasters
        if "sar" not in sensor.lower()  # Exclude SAR valid-data masks
    )

    # 4. Checksum
    checksum = sha256_file(path) if compute_hash else None

    # 5. Band summary
    band_roles: Dict[str, str] = {}
    for r in rasters:
        mname = r["member_name"].lower()
        if "band2" in mname:
            band_roles[r["member_name"]] = "Green (520-590 nm)"
        elif "band3" in mname:
            band_roles[r["member_name"]] = "Red (620-680 nm)"
        elif "band4" in mname:
            band_roles[r["member_name"]] = "NIR (770-860 nm)"
        elif "imagery_hh" in mname:
            band_roles[r["member_name"]] = "SAR HH Co-polarization"
        elif "imagery_hv" in mname:
            band_roles[r["member_name"]] = "SAR HV Cross-polarization"
        elif "mask" in mname:
            band_roles[r["member_name"]] = "SAR Valid Data Mask"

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
        "raster_count": len(rasters),
        "has_cloud_mask_layer": has_cloud_mask,
        "cloud_status": "unknown" if not has_cloud_mask else "masked",
        "band_roles": band_roles,
        "rasters": rasters,
        "inspected_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    return report
