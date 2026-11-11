#!/usr/bin/env python3
"""Screen Bhoonidhi LISS-IV quicklook thumbnails for cloud presence.

Fetches lightweight JPEG quicklooks (~150 KB each) from Bhoonidhi's public
thumbnail URLs and estimates cloud coverage using simple spectral brightness
analysis. This pre-screens candidate scenes *before* downloading multi-GB
ZIP archives.

Usage:
    uv run python scripts/screen_catalogue_clouds.py \
        --catalogue data/liss4-cloud-removal-data/catalogue/alternative_aois \
        --output data/liss4-cloud-removal-data/catalogue/cloud_screening_results.json

Never downloads full raster archives. Never stores credentials.
"""
from __future__ import annotations

import argparse
import io
import json
import ssl
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cloudremoval.settings import external_path

# Screening parameters
BRIGHTNESS_CLOUD_THRESHOLD = 200  # DN in 8-bit JPEG (conservative for bright cloud)
BRIGHTNESS_HAZE_THRESHOLD = 160   # DN for haze/thin cloud
MIN_CLOUD_FRACTION_CLOUDY = 0.05  # 5% to label as "likely_cloudy"
MAX_CLOUD_FRACTION_CLEAR = 0.02   # 2% to label as "likely_clear"
FETCH_INTERVAL_SECONDS = 0.5      # Rate limiting
FETCH_TIMEOUT_SECONDS = 15


def fetch_thumbnail(url: str, cache_path: Optional[Path] = None) -> Optional[bytes]:
    """Fetch a JPEG thumbnail from Bhoonidhi, with disk cache support."""
    if cache_path is not None and cache_path.is_file():
        return cache_path.read_bytes()

    # Normalize double slashes in URL path (preserve https://)
    import re
    norm_url = re.sub(r"(?<!:)//+", "/", url)

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = Request(norm_url, headers={"User-Agent": "Mozilla/5.0 (research-pipeline)"})
    try:
        with urlopen(req, context=ctx, timeout=FETCH_TIMEOUT_SECONDS) as resp:
            data = resp.read()
            if cache_path is not None and data:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(data)
            return data
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        print(f"  Warning: failed to fetch {norm_url}: {exc}")
        return None



def estimate_cloud_fraction(jpeg_bytes: bytes) -> Dict[str, Any]:
    """Estimate cloud fraction from a quicklook JPEG using brightness analysis.

    Returns a dictionary with estimated cloud metrics. This is a rough screening
    tool — not a definitive cloud mask. Uses PIL for JPEG decoding.
    """
    from PIL import Image

    img = Image.open(io.BytesIO(jpeg_bytes)).convert("RGB")
    arr = np.array(img, dtype=np.float32)

    # Compute per-pixel brightness (mean across RGB channels)
    brightness = arr.mean(axis=2)

    # Identify border/nodata pixels (very dark or exactly black)
    valid_mask = brightness > 5.0
    valid_count = int(valid_mask.sum())

    if valid_count < 100:
        return {
            "status": "insufficient_valid_pixels",
            "valid_pixel_count": valid_count,
            "cloud_fraction_estimate": None,
            "haze_fraction_estimate": None,
            "mean_brightness": None,
        }

    valid_brightness = brightness[valid_mask]

    # Cloud pixels: very bright (typically white/bright grey in quicklook)
    cloud_pixels = int((valid_brightness >= BRIGHTNESS_CLOUD_THRESHOLD).sum())
    cloud_fraction = cloud_pixels / valid_count

    # Haze pixels: moderately bright (thin cloud, haze)
    haze_pixels = int((valid_brightness >= BRIGHTNESS_HAZE_THRESHOLD).sum()) - cloud_pixels
    haze_fraction = haze_pixels / valid_count

    # Overall brightness statistics
    mean_brightness = float(valid_brightness.mean())
    std_brightness = float(valid_brightness.std())
    p95_brightness = float(np.percentile(valid_brightness, 95))

    # Classification
    total_cloud_like = cloud_fraction + haze_fraction * 0.5
    if total_cloud_like >= MIN_CLOUD_FRACTION_CLOUDY:
        cloud_label = "likely_cloudy"
    elif total_cloud_like <= MAX_CLOUD_FRACTION_CLEAR:
        cloud_label = "likely_clear"
    else:
        cloud_label = "uncertain"

    return {
        "status": "screened",
        "valid_pixel_count": valid_count,
        "total_pixels": int(brightness.size),
        "cloud_fraction_estimate": round(cloud_fraction, 4),
        "haze_fraction_estimate": round(haze_fraction, 4),
        "cloud_label": cloud_label,
        "mean_brightness": round(mean_brightness, 2),
        "std_brightness": round(std_brightness, 2),
        "p95_brightness": round(p95_brightness, 2),
        "image_size": list(img.size),
    }


def screen_aoi(aoi_dir: Path, cache_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Screen all LISS-IV scenes for a single AOI."""
    liss4_file = aoi_dir / "ResourceSat-2A_LISS4-MX70_L2_online.json"
    if not liss4_file.exists():
        return {"aoi": aoi_dir.name, "error": "no online LISS-IV catalogue file"}

    catalogue = json.loads(liss4_file.read_text())
    features = catalogue.get("features", [])

    results = []
    for i, feat in enumerate(features):
        scene_id = feat.get("id", "unknown")
        props = feat.get("properties", {})
        assets = feat.get("assets", {})

        thumbnail_url = assets.get("thumbnail", {}).get("href")
        if not thumbnail_url:
            results.append({
                "scene_id": scene_id,
                "datetime": props.get("datetime"),
                "screening": {"status": "no_thumbnail_url"},
            })
            continue

        cache_path = (cache_dir / f"{scene_id}.jpg") if cache_dir else None
        was_cached = cache_path.is_file() if cache_path else False

        print(f"  [{i+1}/{len(features)}] Screening {scene_id}{' (cached)' if was_cached else ''}...")
        jpeg_data = fetch_thumbnail(thumbnail_url, cache_path=cache_path)

        if jpeg_data is None:
            results.append({
                "scene_id": scene_id,
                "datetime": props.get("datetime"),
                "screening": {"status": "fetch_failed"},
            })
        else:
            screening = estimate_cloud_fraction(jpeg_data)
            results.append({
                "scene_id": scene_id,
                "datetime": props.get("datetime"),
                "imaging_date": props.get("Imaging_Date"),
                "path": props.get("Path"),
                "row": props.get("Row"),
                "subscene_id": props.get("Subscene_ID"),
                "online": props.get("Online"),
                "thumbnail_url": thumbnail_url,
                "thumbnail_bytes": len(jpeg_data),
                "screening": screening,
            })

        if not was_cached:
            time.sleep(FETCH_INTERVAL_SECONDS)


    # Summarize
    screened = [r for r in results if r.get("screening", {}).get("status") == "screened"]
    cloudy = [r for r in screened if r["screening"]["cloud_label"] == "likely_cloudy"]
    clear = [r for r in screened if r["screening"]["cloud_label"] == "likely_clear"]
    uncertain = [r for r in screened if r["screening"]["cloud_label"] == "uncertain"]

    return {
        "aoi": aoi_dir.name,
        "total_scenes": len(features),
        "screened": len(screened),
        "likely_cloudy": len(cloudy),
        "likely_clear": len(clear),
        "uncertain": len(uncertain),
        "fetch_failed": len([r for r in results if r.get("screening", {}).get("status") == "fetch_failed"]),
        "scenes": results,
    }


def identify_candidate_pairs(
    aoi_results: Dict[str, Any],
    max_temporal_gap_days: float = 90.0,
    min_target_cloud: float = 0.05,
    max_reference_cloud: float = 0.02,
) -> List[Dict[str, Any]]:
    """Identify candidate cloudy/clear pairs from screening results."""
    screened = [
        r for r in aoi_results.get("scenes", [])
        if r.get("screening", {}).get("status") == "screened"
    ]

    # Parse dates
    for r in screened:
        dt_str = r.get("imaging_date") or r.get("datetime")
        if dt_str:
            try:
                r["_parsed_date"] = datetime.fromisoformat(
                    dt_str.replace("Z", "+00:00").replace(" 00:00:00", "T00:00:00+00:00")
                )
            except (ValueError, TypeError):
                r["_parsed_date"] = None
        else:
            r["_parsed_date"] = None

    cloudy_candidates = [
        r for r in screened
        if r["screening"]["cloud_label"] == "likely_cloudy"
        and r["screening"]["cloud_fraction_estimate"] >= min_target_cloud
    ]
    clear_candidates = [
        r for r in screened
        if r["screening"]["cloud_label"] == "likely_clear"
        and (r["screening"]["cloud_fraction_estimate"] or 0) <= max_reference_cloud
    ]

    pairs = []
    for cloudy in cloudy_candidates:
        if cloudy.get("_parsed_date") is None:
            continue
        for clear in clear_candidates:
            if clear.get("_parsed_date") is None:
                continue
            # Same path/row/subscene for compatible footprints
            if (cloudy.get("path") != clear.get("path") or
                cloudy.get("row") != clear.get("row") or
                cloudy.get("subscene_id") != clear.get("subscene_id")):
                continue
            gap = abs((cloudy["_parsed_date"] - clear["_parsed_date"]).days)
            if gap > max_temporal_gap_days or gap < 1:
                continue
            pairs.append({
                "target_scene_id": cloudy["scene_id"],
                "reference_scene_id": clear["scene_id"],
                "target_date": str(cloudy["_parsed_date"].date()),
                "reference_date": str(clear["_parsed_date"].date()),
                "temporal_gap_days": gap,
                "target_cloud_estimate": cloudy["screening"]["cloud_fraction_estimate"],
                "reference_cloud_estimate": clear["screening"]["cloud_fraction_estimate"],
                "path": cloudy.get("path"),
                "row": cloudy.get("row"),
                "subscene_id": cloudy.get("subscene_id"),
                "aoi": aoi_results["aoi"],
            })


    # Sort by cloud fraction (higher = more useful for training) then by smaller gap
    pairs.sort(key=lambda p: (-p["target_cloud_estimate"], p["temporal_gap_days"]))
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, required=True,
                        help="Directory containing per-AOI catalogue subdirectories")
    parser.add_argument("--output", type=Path, required=True,
                        help="Output JSON file for screening results")
    parser.add_argument("--cache-dir", type=Path, default=Path("data/liss4-cloud-removal-data/catalogue/thumbnails"),
                        help="Directory to cache fetched JPEG thumbnails")
    parser.add_argument("--aoi", type=str, default=None,
                        help="Screen only a specific AOI subdirectory name")
    args = parser.parse_args()

    catalogue_dir = external_path(args.catalogue)
    if not catalogue_dir.is_dir():
        raise FileNotFoundError(f"Catalogue directory not found: {catalogue_dir}")

    output_path = external_path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cache_dir = external_path(args.cache_dir) if args.cache_dir else None
    if cache_dir:
        cache_dir.mkdir(parents=True, exist_ok=True)

    all_results = []
    all_candidate_pairs = []

    aoi_dirs = sorted(catalogue_dir.iterdir())
    if args.aoi:
        aoi_dirs = [d for d in aoi_dirs if d.name == args.aoi]

    for aoi_dir in aoi_dirs:
        if not aoi_dir.is_dir():
            continue
        print(f"\nScreening AOI: {aoi_dir.name}")
        aoi_result = screen_aoi(aoi_dir, cache_dir=cache_dir)

        all_results.append(aoi_result)

        candidate_pairs = identify_candidate_pairs(aoi_result)
        all_candidate_pairs.extend(candidate_pairs)

        print(f"  Summary: {aoi_result['screened']} screened, "
              f"{aoi_result['likely_cloudy']} likely cloudy, "
              f"{aoi_result['likely_clear']} likely clear, "
              f"{aoi_result['uncertain']} uncertain")
        if candidate_pairs:
            print(f"  Found {len(candidate_pairs)} candidate cloud-removal pairs")

    report = {
        "screening_timestamp": datetime.now(timezone.utc).isoformat(),
        "screening_parameters": {
            "brightness_cloud_threshold": BRIGHTNESS_CLOUD_THRESHOLD,
            "brightness_haze_threshold": BRIGHTNESS_HAZE_THRESHOLD,
            "min_cloud_fraction_cloudy": MIN_CLOUD_FRACTION_CLOUDY,
            "max_cloud_fraction_clear": MAX_CLOUD_FRACTION_CLEAR,
        },
        "aoi_results": all_results,
        "candidate_pairs": all_candidate_pairs,
        "total_candidate_pairs": len(all_candidate_pairs),
        "note": "Cloud estimates from 150KB quicklook thumbnails are approximate. "
                "Actual cloud coverage must be verified from full-resolution rasters.",
    }

    output_path.write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(f"\nResults saved to {output_path}")
    print(f"Total candidate cloud-removal pairs identified: {len(all_candidate_pairs)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
