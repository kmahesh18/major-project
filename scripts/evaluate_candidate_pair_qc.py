#!/usr/bin/env python3
"""Evaluate a downloaded optical pair against the repository's QC gates.

This report combines existing evidence only: download receipts, extracted
product inspections, mask-review tasks, and registration measurements. It
never promotes a pair to training from heuristic masks or registration alone.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.data import write_artifact
from cloudremoval.settings import external_path


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def inspection_gate(target: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    required_bands = {"BAND2", "BAND3", "BAND4"}
    target_bands = set(target.get("rasters", {}))
    reference_bands = set(reference.get("rasters", {}))
    target_cal = set(target.get("radiometry_calibration", {}))
    reference_cal = set(reference.get("radiometry_calibration", {}))
    passed = (
        target.get("product_type") == "optical_liss4"
        and reference.get("product_type") == "optical_liss4"
        and required_bands <= target_bands
        and required_bands <= reference_bands
        and required_bands <= target_cal
        and required_bands <= reference_cal
    )
    return {
        "status": "PASS" if passed else "FAIL",
        "required_bands": sorted(required_bands),
        "target_bands": sorted(target_bands),
        "reference_bands": sorted(reference_bands),
        "reason": None if passed else "Missing LISS-IV product type, BAND2/BAND3/BAND4, or calibration evidence",
    }


def radiometry_gate(target: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    required = ("Lmin", "Lmax", "scale_to_radiance", "bit_depth", "max_dn")
    missing = []
    for role, inspection in (("target", target), ("reference", reference)):
        for band in ("BAND2", "BAND3", "BAND4"):
            calibration = inspection.get("radiometry_calibration", {}).get(band, {})
            for field in required:
                if field not in calibration:
                    missing.append(f"{role}.{band}.{field}")
    return {
        "status": "PASS" if not missing else "FAIL",
        "missing_fields": missing,
        "reason": None if not missing else "Radiometry calibration fields are incomplete",
    }


def mask_stats(mask_report: dict[str, Any], scene_id: str) -> dict[str, Any]:
    task = next((row for row in mask_report.get("tasks", []) if row.get("scene_id") == scene_id), None)
    if not task:
        return {"status": "MISSING", "scene_id": scene_id, "reason": "No mask-review task"}
    counts = {int(key): int(value) for key, value in task.get("class_counts", {}).items()}
    denominator = sum(counts.get(code, 0) for code in (0, 1, 2, 3, 4))
    cloud_fraction = ((counts.get(1, 0) + counts.get(3, 0)) / denominator) if denominator else None
    return {
        "scene_id": scene_id,
        "status": task.get("status", "unknown"),
        "human_review_status": task.get("human_review_status", "unknown"),
        "mask_source": task.get("mask_source"),
        "class_counts": {str(key): value for key, value in sorted(counts.items())},
        "cloud_fraction_gate_denominator": cloud_fraction,
        "grid_match": task.get("grid_match"),
    }


def cloud_gate(target_mask: dict[str, Any], reference_mask: dict[str, Any]) -> dict[str, Any]:
    target_fraction = target_mask.get("cloud_fraction_gate_denominator")
    reference_fraction = reference_mask.get("cloud_fraction_gate_denominator")
    failures = []
    if target_fraction is None or target_fraction < 0.05:
        failures.append("ERR_TARGET_CLOUD_FRACTION_BELOW_5_PERCENT")
    if reference_fraction is None or reference_fraction > 0.02:
        failures.append("ERR_CLOUD_CONTAMINATED_REFERENCE")
    if target_mask.get("human_review_status") != "approved" or reference_mask.get("human_review_status") != "approved":
        failures.append("ERR_MASK_HUMAN_REVIEW_PENDING")
    return {
        "status": "PASS" if not failures else "FAIL",
        "target_cloud_fraction": target_fraction,
        "reference_cloud_fraction": reference_fraction,
        "failure_reasons": failures,
    }


def temporal_gate(target: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    target_date = parse_date(target.get("date_of_pass"))
    reference_date = parse_date(reference.get("date_of_pass"))
    gap_days = abs((target_date - reference_date).days) if target_date and reference_date else None
    return {
        "status": "PASS" if gap_days is not None and gap_days <= 90 else "FAIL",
        "target_date": target.get("date_of_pass"),
        "reference_date": reference.get("date_of_pass"),
        "gap_days": gap_days,
        "preferred_gap_days": 60,
        "hard_cutoff_days": 90,
        "reason": None if gap_days is not None and gap_days <= 90 else "Acquisition dates are missing or exceed the 90-day hard cutoff",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-inspection", type=Path, required=True)
    parser.add_argument("--reference-inspection", type=Path, required=True)
    parser.add_argument("--mask-review", type=Path, required=True)
    parser.add_argument("--registration", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--aoi", required=True)
    args = parser.parse_args()

    target = read_json(external_path(args.target_inspection))
    reference = read_json(external_path(args.reference_inspection))
    mask_report = read_json(external_path(args.mask_review))
    registration = read_json(external_path(args.registration))
    receipt = read_json(external_path(args.receipt))

    target_id = str(target.get("scene_id"))
    reference_id = str(reference.get("scene_id"))
    target_mask = mask_stats(mask_report, target_id)
    reference_mask = mask_stats(mask_report, reference_id)
    cloud = cloud_gate(target_mask, reference_mask)
    registration_failures = list(registration.get("gate_6_failure_reasons", []))
    registration_status = registration.get("gate_6_status", "UNKNOWN")
    integrity_ok = bool(receipt.get("both_verified")) and all(
        bool(receipt.get(key, {}).get("integrity_ok")) for key in ("target_result", "reference_result")
    )
    archive_gate = {
        "status": "PASS" if integrity_ok else "FAIL",
        "target_sha256": receipt.get("target_result", {}).get("sha256"),
        "reference_sha256": receipt.get("reference_result", {}).get("sha256"),
        "reason": None if integrity_ok else "Download receipt does not prove both local archives are intact",
    }
    temporal = temporal_gate(target, reference)
    gates = {
        "archive_integrity": archive_gate,
        "product_metadata": inspection_gate(target, reference),
        "radiometry": radiometry_gate(target, reference),
        "cloud_and_mask": cloud,
        "registration": {
            "status": "PASS" if registration_status == "PASS" else "FAIL",
            "failure_reasons": registration_failures,
            "evidence": registration,
        },
        "temporal": temporal,
        "provenance": {
            "status": "PASS" if receipt.get("collection") == "ResourceSat-2A_LISS4-MX70_L2" else "FAIL",
            "collection": receipt.get("collection"),
            "aoi": args.aoi,
        },
    }

    hard_failures = []
    for gate_name in ("archive_integrity", "product_metadata", "radiometry", "cloud_and_mask", "registration", "temporal", "provenance"):
        if gates[gate_name].get("status") == "FAIL":
            reasons = gates[gate_name].get("failure_reasons") or [gates[gate_name].get("reason") or f"{gate_name}_failed"]
            hard_failures.extend(str(reason) for reason in reasons if reason)
    all_human_reviewed = target_mask.get("human_review_status") == "approved" and reference_mask.get("human_review_status") == "approved"
    final_status = "REJECTED" if hard_failures else ("ACCEPTED_FOR_TRAINING" if all_human_reviewed else "PENDING_HUMAN_REVIEW")
    report = {
        "pair_id": f"{target_id}_{reference_id}",
        "aoi": args.aoi,
        "target_scene_id": target_id,
        "reference_scene_id": reference_id,
        "generated_at_utc": datetime.now().astimezone().isoformat(),
        "gates": gates,
        "final_status": final_status,
        "failure_reasons": sorted(set(hard_failures)),
        "training_eligibility": final_status == "ACCEPTED_FOR_TRAINING",
        "evidence": {
            "target_inspection": str(external_path(args.target_inspection)),
            "reference_inspection": str(external_path(args.reference_inspection)),
            "mask_review": str(external_path(args.mask_review)),
            "registration": str(external_path(args.registration)),
            "receipt": str(external_path(args.receipt)),
        },
    }
    output = external_path(args.output)
    write_artifact(output, report)
    print(json.dumps({"final_status": final_status, "failure_reasons": report["failure_reasons"], "output": str(output)}, indent=2))
    return 0 if final_status in {"ACCEPTED_FOR_TRAINING", "PENDING_HUMAN_REVIEW"} else 2


if __name__ == "__main__":
    raise SystemExit(main())
