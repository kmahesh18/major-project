#!/usr/bin/env python3
"""Build an evidence-backed Phase-2 acquisition shortlist.

This consumes the existing bounded catalogue/quicklook screening outputs. It
does not query the network or download products. Quicklook cloud fractions are
screening evidence only; full-resolution QC remains mandatory after download.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

repo_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo_root / "src"))

from cloudremoval.data import write_artifact  # noqa: E402
from cloudremoval.settings import external_path, get_settings  # noqa: E402


COLLECTION = "ResourceSat-2A_LISS4-MX70_L2"


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def archive_name(product_id: str) -> str:
    return f"{COLLECTION}__{product_id}.zip"


def local_status(raw_dir: Path, target_id: str, reference_id: str) -> str:
    target = (raw_dir / archive_name(target_id)).is_file()
    reference = (raw_dir / archive_name(reference_id)).is_file()
    if target and reference:
        return "already_downloaded"
    if target or reference:
        return "partially_downloaded"
    return "missing_online_candidate"


def purpose(aoi: str) -> tuple[str, str, float]:
    if aoi == "kerala_kochi_foothills":
        return (
            "independent_test_candidate",
            "Adds the required third geographic AOI; keep held out from model tuning.",
            100.0,
        )
    if aoi == "chilika_lake_odisha":
        return (
            "same_train_aoi_expansion",
            "Adds a second cloudy/clear seasonal pair within the existing Chilika training lineage.",
            80.0,
        )
    if aoi == "assam_kaziranga_floodplain":
        return (
            "same_validation_aoi_expansion",
            "Adds a second candidate within the existing Assam validation lineage; not an independent test group.",
            60.0,
        )
    return "unclassified_candidate", "AOI requires review.", 20.0


def candidate_score(pair: dict[str, Any], status: str, purpose_base: float) -> float:
    target = float(pair.get("target_cloud_estimate") or 0.0)
    reference = float(pair.get("reference_cloud_estimate") or 1.0)
    gap = float(pair.get("temporal_gap_days") or 999.0)
    score = purpose_base + min(target, 1.0) * 30.0 + max(0.0, 1.0 - reference) * 10.0
    score += max(0.0, 20.0 - abs(gap - 48.0) / 2.0)
    if status == "missing_online_candidate":
        score += 5.0
    elif status == "partially_downloaded":
        score += 2.5
    else:
        score -= 5.0
    if pair.get("aoi") == "kerala_kochi_foothills":
        score -= 5.0  # terrain/DEM registration risk, retained explicitly
    return round(score, 3)


def build_plan(data_root: Path) -> dict[str, Any]:
    screening_path = data_root / "catalogue" / "cloud_screening_results.json"
    if not screening_path.is_file():
        raise FileNotFoundError(f"Quicklook screening report not found: {screening_path}")
    screening = load(screening_path)
    raw_dir = data_root / "raw"
    candidates: list[dict[str, Any]] = []
    for pair in screening.get("candidate_pairs", []):
        aoi = str(pair.get("aoi"))
        role, rationale, base = purpose(aoi)
        status = local_status(raw_dir, str(pair["target_scene_id"]), str(pair["reference_scene_id"]))
        target_id = str(pair["target_scene_id"])
        ref_id = str(pair["reference_scene_id"])
        candidates.append({
            "rank": None,
            "score": candidate_score(pair, status, base),
            "aoi": aoi,
            "purpose": role,
            "rationale": rationale,
            "target_scene_id": target_id,
            "reference_scene_id": ref_id,
            "target_date": pair.get("target_date"),
            "reference_date": pair.get("reference_date"),
            "temporal_gap_days": pair.get("temporal_gap_days"),
            "path": pair.get("path"),
            "row": pair.get("row"),
            "subscene_id": pair.get("subscene_id"),
            "quicklook_target_cloud_estimate": pair.get("target_cloud_estimate"),
            "quicklook_reference_cloud_estimate": pair.get("reference_cloud_estimate"),
            "quicklook_evidence": "screen_catalogue_clouds.py heuristic JPEG brightness screen; not a full-resolution mask",
            "catalogue_evidence": "saved Online=Y LISS-IV catalogue response; full product metadata remains to be verified",
            "local_download_status": status,
            "target_archive": archive_name(target_id),
            "reference_archive": archive_name(ref_id),
            "post_download_gates": [
                "archive CRC and SHA-256 receipt",
                "full-resolution band/radiometry/NoData inspection",
                "human-reviewed cloud/shadow/invalid mask",
                "reference contamination and target-cloud complementarity",
                "stable-feature registration residual and valid overlap",
                "temporal/land-change review",
            ],
            "status": "candidate_pending_full_resolution_qc",
        })
    candidates.sort(key=lambda item: (-item["score"], item["aoi"], item["target_scene_id"]))
    for rank, candidate in enumerate(candidates, start=1):
        candidate["rank"] = rank
    recommended: list[dict[str, Any]] = []
    # Select one candidate for each distinct scientific purpose. This avoids
    # spending the bounded first batch on two references for the same target.
    for requested_purpose in ("independent_test_candidate", "same_train_aoi_expansion"):
        first = next(
            (
                item
                for item in candidates
                if item["purpose"] == requested_purpose
                and item["local_download_status"] == "missing_online_candidate"
            ),
            None,
        )
        if first is not None:
            recommended.append(first)
    return {
        "report_type": "phase2_acquisition_shortlist",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_screening": str(screening_path),
        "source_screening_timestamp": screening.get("screening_timestamp"),
        "screening_limitations": [
            "Quicklook cloud estimates are not acceptance masks.",
            "Online=Y is catalogue availability evidence, not proof of a successful download.",
            "All candidate pairs remain pending until full-resolution QC passes.",
        ],
        "ranking_rule": "independent test AOI > same training AOI expansion > same validation AOI expansion; then target cloud fraction, clear-reference estimate, 48-day proximity, missing-download priority, with Kerala terrain risk recorded",
        "candidate_count": len(candidates),
        "recommended_downloads": [
            {
                "rank": item["rank"],
                "aoi": item["aoi"],
                "target_scene_id": item["target_scene_id"],
                "reference_scene_id": item["reference_scene_id"],
                "purpose": item["purpose"],
                "score": item["score"],
            }
            for item in recommended[:2]
        ],
        "candidates": candidates,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    settings = get_settings()
    parser.add_argument("--data-root", type=Path, default=settings.data_root)
    parser.add_argument("--output", type=Path, default=settings.qc_dir / "phase2_acquisition_shortlist.json")
    parser.add_argument("--markdown-output", type=Path, default=repo_root / "docs" / "reports" / "phase2_acquisition_plan.md")
    args = parser.parse_args()
    data_root = external_path(args.data_root)
    report = build_plan(data_root)
    output = external_path(args.output)
    write_artifact(output, report)
    markdown_lines = [
        "# Phase-2 Acquisition Shortlist",
        "",
        f"Generated: `{report['created_at_utc']}`",
        "",
        "This is a pre-download ranking from saved Online=Y catalogue evidence and quicklook screening. It is not pair acceptance.",
        "",
        "## Recommended bounded downloads",
        "",
        "| Rank | AOI | Target | Reference | Purpose | Score | Local status |",
        "|---:|---|---|---|---|---:|---|",
    ]
    for item in report["candidates"]:
        if item["rank"] <= 5:
            markdown_lines.append(
                f"| {item['rank']} | {item['aoi']} | `{item['target_scene_id']}` | `{item['reference_scene_id']}` | {item['purpose']} | {item['score']} | {item['local_download_status']} |"
            )
    markdown_lines += [
        "",
        "## Evidence and required follow-up",
        "",
        "- Quicklook cloud estimates are screening evidence only.",
        "- Every downloaded product must pass archive, full-resolution metadata, mask, reference, registration, temporal-risk, and provenance gates.",
        "- Kerala is the highest-value candidate because it can establish an independent third AOI, but terrain/DEM registration is an explicit risk.",
        "- Existing Assam and Chilika archives are not redownloaded.",
    ]
    markdown_output = args.markdown_output.expanduser().resolve()
    if not markdown_output.is_relative_to(repo_root):
        raise ValueError("Markdown report must remain inside the repository")
    markdown_output.parent.mkdir(parents=True, exist_ok=True)
    markdown_output.write_text("\n".join(markdown_lines) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "markdown_output": str(markdown_output),
        "candidate_count": report["candidate_count"],
        "recommended_downloads": report["recommended_downloads"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
