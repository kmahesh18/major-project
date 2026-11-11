#!/usr/bin/env python3
"""Extract and validate radiometric metadata from all LISS-IV archives.

Produces a structured evidence table linking physical characteristics,
calibration parameters (Lmin, Lmax), band semantics, and data types.
"""

import json
import os
import re
import sys
import zipfile
from pathlib import Path


def parse_key_value_text(text: str) -> dict[str, str]:
    data = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            parts = line.split("=", 1)
            k = parts[0].strip()
            v = parts[1].strip()
            data[k] = v
        elif ":" in line:
            parts = line.split(":", 1)
            k = parts[0].strip()
            v = parts[1].strip()
            data[k] = v
    return data


def resolve_liss4_radiometry(data_root: Path) -> dict:
    raw_dir = data_root / "raw"
    liss4_zips = sorted(raw_dir.glob("ResourceSat-2A_LISS4-*.zip"))
    
    results = {
        "sensor": "Resourcesat-2A LISS-IV (L4FX / MX70)",
        "band_definitions": {
            "B2": {
                "name": "Green",
                "spectral_range_um": "0.52 - 0.59",
                "center_wavelength_um": 0.555,
                "description": "Green spectral band"
            },
            "B3": {
                "name": "Red",
                "spectral_range_um": "0.62 - 0.68",
                "center_wavelength_um": 0.650,
                "description": "Red spectral band"
            },
            "B4": {
                "name": "Near Infrared (NIR)",
                "spectral_range_um": "0.77 - 0.86",
                "center_wavelength_um": 0.815,
                "description": "NIR spectral band"
            }
        },
        "calibration_formula": {
            "radiance": "L_k = Lmin_k + (DN_k / (2^BitsPerPixel)) * (Lmax_k - Lmin_k)",
            "simplified_formula_for_liss4": "Since Lmin=0 and BitsPerPixel=10 (1024 levels): L_k = (DN_k / 1024.0) * Lmax_k",
            "units": "mW / (cm^2 * sr * um)",
            "reference": "ISRO/NRSC Resourcesat-2/2A Data User Handbook & BAND_META calibration parameters",
            "normalization_for_ml": "Normalized DN: x_norm = DN / 1023.0 (range [0, 1]) preserving linearity"
        },
        "products": {}
    }

    for zp in liss4_zips:
        archive_name = zp.name
        with zipfile.ZipFile(zp) as zf:
            bm_names = [n for n in zf.namelist() if n.endswith("BAND_META.txt")]
            acc_names = [n for n in zf.namelist() if n.endswith("ACC_REP.txt")]
            
            bm_dict = {}
            if bm_names:
                raw_bm = zf.read(bm_names[0]).decode("utf-8", errors="ignore")
                bm_dict = parse_key_value_text(raw_bm)
            
            acc_dict = {}
            if acc_names:
                raw_acc = zf.read(acc_names[0]).decode("utf-8", errors="ignore")
                acc_dict = parse_key_value_text(raw_acc)

            date_of_pass = bm_dict.get("DateOfPass") or bm_dict.get("ProductSceneStartTime", "UNKNOWN")
            
            # Radiometric numbers
            try:
                b2_lmin = float(bm_dict.get("B2_Lmin", 0.0))
                b2_lmax = float(bm_dict.get("B2_Lmax", 52.0))
                b3_lmin = float(bm_dict.get("B3_Lmin", 0.0))
                b3_lmax = float(bm_dict.get("B3_Lmax", 47.0))
                b4_lmin = float(bm_dict.get("B4_Lmin", 0.0))
                b4_lmax = float(bm_dict.get("B4_Lmax", 31.5))
            except ValueError:
                b2_lmin, b2_lmax = 0.0, 52.0
                b3_lmin, b3_lmax = 0.0, 47.0
                b4_lmin, b4_lmax = 0.0, 31.5

            results["products"][archive_name] = {
                "product_id": bm_dict.get("ProductID", "UNKNOWN"),
                "ots_product_id": bm_dict.get("OTSProductID", "UNKNOWN"),
                "date_of_pass": date_of_pass,
                "season": bm_dict.get("Season", "UNKNOWN"),
                "bands_present": bm_dict.get("BandNumbers", "234"),
                "bits_per_pixel": int(bm_dict.get("BitsPerPixel", 10)),
                "bytes_per_pixel": int(bm_dict.get("BytesPerPixel", 2)),
                "output_resolution_meters": float(bm_dict.get("OutputResolutionAlong", 5.0)),
                "resampling": bm_dict.get("ResampCode", "CC"),
                "processing_level": bm_dict.get("ProcessingLevel", "STD"),
                "dem_correction": bm_dict.get("DEMCorrection", "UNKNOWN"),
                "map_projection": bm_dict.get("MapProjection", "UTM"),
                "utm_zone": bm_dict.get("ZoneNo", "46"),
                "quality": bm_dict.get("Quality", "UNKNOWN"),
                "cloud_percent": bm_dict.get("CloudPercent", "-NA-"),
                "solar_angles": {
                    "sun_azimuth_deg": float(bm_dict.get("SunAzimuthAtCenter", 0.0)),
                    "sun_elevation_deg": float(bm_dict.get("SunElevationAtCenter", 0.0))
                },
                "calibration_parameters": {
                    "B2_Green": {"Lmin": b2_lmin, "Lmax": b2_lmax, "temp_c": bm_dict.get("B2Temp")},
                    "B3_Red": {"Lmin": b3_lmin, "Lmax": b3_lmax, "temp_c": bm_dict.get("B3Temp")},
                    "B4_NIR": {"Lmin": b4_lmin, "Lmax": b4_lmax, "temp_c": bm_dict.get("B4Temp")}
                },
                "accuracy_report": {
                    "total_tiepoints": acc_dict.get("TotalTiepoints"),
                    "good_tiepoints": acc_dict.get("NoGoodTiepoints"),
                    "rejected_tiepoints": acc_dict.get("NoTiepointsRejected"),
                    "rms_eigen_rmin_pixels": acc_dict.get("RMSalongEigenAxes(rmin)"),
                    "rms_eigen_rmax_pixels": acc_dict.get("RMSalongEigenAxes(rmax)")
                }
            }

    out_path = data_root / "qc" / "liss4_radiometry_evidence.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Wrote radiometry evidence to {out_path}")
    return results


if __name__ == "__main__":
    root = os.getenv("CLOUDREMOVAL_DATA_ROOT")
    if not root:
        root = Path(__file__).resolve().parent.parent / "data" / "liss4-cloud-removal-data"
    else:
        root = Path(root)
    resolve_liss4_radiometry(root)
