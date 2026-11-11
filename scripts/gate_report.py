#!/usr/bin/env python3
"""Build evidence-derived gate reports for the current optical pair ledger.

This replaces the former hard-coded historical PASS report. Missing evidence
or pending human review remains pending; it is never promoted to training.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root / "src"))

from cloudremoval.data import write_artifact


def read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    return value if isinstance(value, dict) else {}


def find_mask_task(summary: dict[str, Any], scene_id: str) -> dict[str, Any]:
    return next((value for value in summary.values() if value.get("scene_id") == scene_id), {})


def mask_gate(mask_summary: dict[str, Any], target_id: str, reference_id: str) -> dict[str, Any]:
    target = find_mask_task(mask_summary, target_id)
    reference = find_mask_task(mask_summary, reference_id)
    if not target or not reference:
        return {"status": "FAIL", "failure_reasons": ["ERR_MASK_EVIDENCE_MISSING"]}
    pending = target.get("status") == "review_required_human_signoff" or reference.get("status") == "review_required_human_signoff"
    return {
        "status": "PENDING_HUMAN_REVIEW" if pending else "PASS",
        "target_cloud_fraction": target.get("cloud_fraction_over_valid"),
        "reference_cloud_fraction": reference.get("cloud_fraction_over_valid"),
        "target_mask_source": target.get("mask_provenance"),
        "reference_mask_source": reference.get("mask_provenance"),
        "failure_reasons": ["ERR_MASK_HUMAN_REVIEW_PENDING"] if pending else [],
    }


def registration_gate(registration: dict[str, Any], overlap_override: float | None = None) -> dict[str, Any]:
    if not registration:
        return {"status": "FAIL", "failure_reasons": ["ERR_REGISTRATION_EVIDENCE_MISSING"]}
    if registration.get("gate_6_status") in {"PASS", "FAIL"}:
        status = registration["gate_6_status"]
        return {
            "status": status,
            "failure_reasons": list(registration.get("gate_6_failure_reasons", [])),
            "evidence": registration,
        }
    fit = registration.get("ransac_affine_fit", {})
    aligned = registration.get("aligned_verification", {})
    overlap = registration.get("spatial_overlap", {}).get("overlap_target_fraction", overlap_override or 0.0)
    inliers = fit.get("inlier_count", 0)
    total = fit.get("total_orb_matches", 0)
    ratio = (inliers / total) if total else 0.0
    residual = fit.get("mean_residual_error_pixels", float("inf"))
    phase = aligned.get("residual_phase_correlation_response", 0.0)
    failures = []
    if overlap < 0.80:
        failures.append("ERR_REGISTRATION_OVERLAP_BELOW_80_PERCENT")
    if inliers < 100:
        failures.append("ERR_REGISTRATION_INLIERS_BELOW_100")
    if ratio < 0.40:
        failures.append("ERR_REGISTRATION_INLIER_RATIO_BELOW_40_PERCENT")
    if residual > 1.50:
        failures.append("ERR_REGISTRATION_RESIDUAL_EXCEEDED_1_50_PIXELS")
    if phase <= 0.30:
        failures.append("ERR_REGISTRATION_PHASE_PEAK_BELOW_0_30")
    return {
        "status": "PASS" if not failures else "FAIL",
        "failure_reasons": failures,
        "evidence": {
            "overlap_target_fraction": overlap,
            "inliers": inliers,
            "inlier_ratio": ratio,
            "mean_residual_pixels": residual,
            "phase_correlation_peak": phase,
            "source": registration,
        },
    }


def integrity_gate(receipt: dict[str, Any]) -> dict[str, Any]:
    if receipt.get("both_verified") is True:
        return {"status": "PASS", "failure_reasons": []}
    records = receipt.get("records", [])
    if records and all(record.get("integrity_ok") is True for record in records):
        return {"status": "PASS", "failure_reasons": []}
    return {"status": "FAIL", "failure_reasons": ["ERR_ARCHIVE_INTEGRITY_EVIDENCE_MISSING_OR_FAILED"]}


def metadata_gate(target: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    required = {"BAND2", "BAND3", "BAND4"}
    target_bands = set(target.get("rasters", {}))
    reference_bands = set(reference.get("rasters", {}))
    failures = []
    for role, inspection, bands in (("target", target, target_bands), ("reference", reference, reference_bands)):
        if inspection.get("product_type") != "optical_liss4":
            failures.append(f"ERR_{role.upper()}_NOT_LISS4_OPTICAL")
        if not required <= bands:
            failures.append(f"ERR_{role.upper()}_BANDS_INCOMPLETE")
    return {"status": "PASS" if not failures else "FAIL", "failure_reasons": failures,
            "target_bands": sorted(target_bands), "reference_bands": sorted(reference_bands)}


def radiometry_gate(target: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    required = {"Lmin", "Lmax", "scale_to_radiance", "bit_depth", "max_dn"}
    failures = []
    for role, inspection in (("target", target), ("reference", reference)):
        calibration = inspection.get("radiometry_calibration", {})
        for band in ("BAND2", "BAND3", "BAND4"):
            if not required <= set(calibration.get(band, {})):
                failures.append(f"ERR_{role.upper()}_{band}_RADIOMETRY_INCOMPLETE")
    return {"status": "PASS" if not failures else "FAIL", "failure_reasons": failures}


def temporal_gate(target: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    dates = []
    for inspection in (target, reference):
        value = inspection.get("date_of_pass")
        parsed = None
        for fmt in ("%d-%b-%Y", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(value, fmt)
                break
            except (TypeError, ValueError):
                continue
        dates.append(parsed)
    gap = abs((dates[0] - dates[1]).days) if all(dates) else None
    failures = [] if gap is not None and gap <= 90 else ["ERR_TEMPORAL_GAP_MISSING_OR_OVER_90_DAYS"]
    return {"status": "PASS" if not failures else "FAIL", "gap_days": gap, "failure_reasons": failures}


def pair_report(data_root: Path, spec: dict[str, Any], mask_summary: dict[str, Any]) -> dict[str, Any]:
    qc = data_root / "qc"
    target_id = spec["target_scene_id"]
    reference_id = spec["reference_scene_id"]
    target_inspection = read_json(qc / "extracted_inspections" / f"{target_id}.json")
    reference_inspection = read_json(qc / "extracted_inspections" / f"{reference_id}.json")
    receipt = read_json(data_root / spec["receipt"])
    collection = receipt.get("collection") or next(
        (record.get("collection") for record in receipt.get("records", []) if record.get("collection")),
        None,
    )
    gates = {
        "archive_integrity": integrity_gate(receipt),
        "product_metadata": metadata_gate(target_inspection, reference_inspection),
        "radiometry": radiometry_gate(target_inspection, reference_inspection),
        "cloud_mask": mask_gate(mask_summary, target_id, reference_id),
        "registration": registration_gate(read_json(qc / spec["registration"]), spec.get("overlap")),
        "temporal": temporal_gate(target_inspection, reference_inspection),
        "provenance": {"status": "PASS" if collection == "ResourceSat-2A_LISS4-MX70_L2" else "FAIL",
                       "collection": collection},
    }
    failures = []
    pending = []
    for name, gate in gates.items():
        if gate.get("status") == "FAIL":
            failures.extend(gate.get("failure_reasons", [f"{name}_failed"]))
        elif gate.get("status", "").startswith("PENDING"):
            pending.extend(gate.get("failure_reasons", [f"{name}_pending"]))
    final_status = "REJECTED" if failures else ("PENDING_HUMAN_REVIEW" if pending else "ACCEPTED_FOR_TRAINING")
    return {
        "pair_id": spec["pair_id"],
        "aoi": spec["aoi"],
        "target_scene_id": target_id,
        "reference_scene_id": reference_id,
        "generated_at_utc": datetime.now().astimezone().isoformat(),
        "gates": gates,
        "final_status": final_status,
        "failure_reasons": sorted(set(failures)),
        "pending_reasons": sorted(set(pending)),
        "training_eligibility": final_status == "ACCEPTED_FOR_TRAINING",
    }


def evaluate_gate_report(data_root: Path) -> dict[str, Any]:
    qc = data_root / "qc"
    mask_summary = read_json(qc / "mask_review" / "mask_review_summary.json")
    specs = [
        {
            "pair_id": "assam_kaziranga_floodplain_RAF19OCT2024_RAF06DEC2024",
            "aoi": "assam_kaziranga_floodplain",
            "target_scene_id": "RAF19OCT2024040821011100053SSANSTUC00GTDB",
            "reference_scene_id": "RAF06DEC2024041503011100053SSANSTUC00GTDB",
            "gap_days": 48,
            "overlap": 0.993,
            "receipt": "catalogue/download_plans/assam_close_pair.json",
            "registration": "close_pair_investigation/registration_precision_report.json",
            "output": "sample_gate_report_oct_dec.json",
        },
        {
            "pair_id": "chilika_lake_odisha_RAF26AUG2025_RAF09JUL2025",
            "aoi": "chilika_lake_odisha",
            "target_scene_id": "RAF26AUG2025045241010600059SSANSTUC00GTDA",
            "reference_scene_id": "RAF09JUL2025044558010600059SSANSTUC00GTDA",
            "gap_days": 48,
            "receipt": "catalogue/download_plans/chilika_lake_odisha_RAF26AUG2025045_RAF09JUL2025044.json",
            "registration": "registration_evaluation_chilika_2025.json",
            "output": "sample_gate_report_chilika.json",
        },
    ]
    reports = {}
    for spec in specs:
        report = pair_report(data_root, spec, mask_summary)
        reports[spec["pair_id"]] = report
        write_artifact(qc / spec["output"], report)

    candidate = read_json(qc / "candidate_qc_assam_apr_mar_2025.json")
    if candidate:
        write_artifact(qc / "sample_gate_report_assam_apr_mar_2025.json", candidate)
        reports[candidate.get("pair_id", "assam_apr_mar_2025")] = candidate
    return reports


if __name__ == "__main__":
    root = Path(os.getenv("CLOUDREMOVAL_DATA_ROOT", repo_root / "data" / "liss4-cloud-removal-data"))
    reports = evaluate_gate_report(root)
    print(json.dumps({key: value["final_status"] for key, value in reports.items()}, indent=2))
