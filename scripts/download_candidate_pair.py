#!/usr/bin/env python3
"""Download and verify a candidate LISS-IV cloudy/clear pair from Bhoonidhi.

Downloads raw ZIP archives for an explicitly selected pair, verifies archive
integrity (CRC-32), records SHA-256 hashes, and writes an audit receipt.
Existing archives are verified on disk without re-downloading.

Never logs credentials, tokens, or private responses.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.bhoonidhi import BhoonidhiClient, BhoonidhiError, BhoonidhiHTTPError, redact_catalogue_payload
from cloudremoval.preprocessing import sha256_file
from cloudremoval.settings import external_path, get_settings
from cloudremoval.data import write_artifact

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("download_pair")

COLLECTION_LISS4 = "ResourceSat-2A_LISS4-MX70_L2"


def verify_archive(path: Path) -> Dict[str, Any]:
    """Verify an existing archive on disk."""
    logger.info("Verifying existing archive: %s", path.name)
    digest = sha256_file(path)
    with zipfile.ZipFile(path) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise zipfile.BadZipFile(f"Corrupt entry {bad} in {path.name}")
        file_count = len(archive.infolist())
    return {
        "status": "existing_verified",
        "destination": str(path),
        "size_bytes": path.stat().st_size,
        "sha256": digest,
        "integrity_ok": True,
        "archive_file_count": file_count,
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def download_or_verify(
    client: BhoonidhiClient,
    product_id: str,
    collection: str,
    raw_dir: Path,
    max_bytes: int = 4 * 1024**3,
) -> Dict[str, Any]:
    """Download product if missing, or verify existing."""
    filename = f"{collection}__{product_id}.zip"
    destination = raw_dir / filename

    if destination.is_file():
        return verify_archive(destination)

    logger.info("Downloading %s from %s...", product_id, collection)
    result = client.download_product(
        product_id=product_id,
        collection=collection,
        destination=destination,
        max_bytes=max_bytes,
    )
    result["status"] = "downloaded"
    result["downloaded_at_utc"] = datetime.now(timezone.utc).isoformat()
    return result


def failure_result(product_id: str, collection: str, error: BaseException) -> Dict[str, Any]:
    """Return a secret-safe failure record suitable for an acquisition ledger."""
    result: Dict[str, Any] = {
        "product_id": product_id,
        "collection": collection,
        "status": "failed",
        "integrity_ok": False,
        "error_type": type(error).__name__,
        "error": "provider HTTP failure" if isinstance(error, BhoonidhiHTTPError) else "download or integrity verification failed",
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    if isinstance(error, BhoonidhiHTTPError):
        result["http_status"] = error.status_code
    return result


def not_attempted_result(product_id: str, collection: str, reason: str) -> Dict[str, Any]:
    return {
        "product_id": product_id,
        "collection": collection,
        "status": "not_attempted",
        "integrity_ok": False,
        "reason": reason,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-id", type=str, required=True,
                        help="Product ID for cloudy target scene")
    parser.add_argument("--reference-id", type=str, required=True,
                        help="Product ID for clear reference scene")
    parser.add_argument("--aoi", type=str, required=True,
                        help="AOI identifier (e.g., chilika_lake_odisha)")
    parser.add_argument("--collection", type=str, default=COLLECTION_LISS4,
                        help="STAC collection ID")
    parser.add_argument("--dry-run", action="store_true",
                        help="Plan only; do not download")
    args = parser.parse_args()
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", value) for value in
               (args.target_id, args.reference_id, args.aoi, args.collection)):
        parser.error("Product, AOI and collection identifiers must contain only letters, digits, underscores and hyphens")

    settings = get_settings()
    raw_dir = settings.data_root / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    plans_dir = settings.data_root / "catalogue" / "download_plans"
    plans_dir.mkdir(parents=True, exist_ok=True)

    receipt_path = plans_dir / f"{args.aoi}_{args.target_id[:15]}_{args.reference_id[:15]}.json"

    logger.info("=== Candidate Pair Acquisition ===")
    logger.info("AOI: %s", args.aoi)
    logger.info("Target:    %s", args.target_id)
    logger.info("Reference: %s", args.reference_id)

    if args.dry_run:
        logger.info("Dry-run mode: no downloads performed.")
        return 0

    client = BhoonidhiClient()

    # 1. Target. Write a failure receipt even when the provider rejects the
    # request, so catalogue availability is never confused with acquisition.
    try:
        target_res = download_or_verify(client, args.target_id, args.collection, raw_dir)
        logger.info("Target: %s (size: %.1f MB, SHA: %s...)",
                    target_res["status"], target_res["size_bytes"] / 1024**2, target_res["sha256"][:12])
    except (BhoonidhiError, OSError, zipfile.BadZipFile) as exc:
        target_res = failure_result(args.target_id, args.collection, exc)
        ref_res = not_attempted_result(args.reference_id, args.collection, "target acquisition failed")
        receipt = {
            "aoi": args.aoi,
            "collection": args.collection,
            "target_scene_id": args.target_id,
            "reference_scene_id": args.reference_id,
            "target_result": target_res,
            "reference_result": ref_res,
            "both_verified": False,
            "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        write_artifact(receipt_path, redact_catalogue_payload(receipt))
        logger.error("Target acquisition failed; failure receipt written to %s", receipt_path)
        return 2

    # 2. Reference
    try:
        ref_res = download_or_verify(client, args.reference_id, args.collection, raw_dir)
        logger.info("Reference: %s (size: %.1f MB, SHA: %s...)",
                    ref_res["status"], ref_res["size_bytes"] / 1024**2, ref_res["sha256"][:12])
    except (BhoonidhiError, OSError, zipfile.BadZipFile) as exc:
        ref_res = failure_result(args.reference_id, args.collection, exc)

    receipt = {
        "aoi": args.aoi,
        "collection": args.collection,
        "target_scene_id": args.target_id,
        "reference_scene_id": args.reference_id,
        "target_result": target_res,
        "reference_result": ref_res,
        "both_verified": target_res.get("integrity_ok", False) and ref_res.get("integrity_ok", False),
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    write_artifact(receipt_path, redact_catalogue_payload(receipt))
    logger.info("Download receipt written to %s", receipt_path)
    return 0 if receipt["both_verified"] else 2


if __name__ == "__main__":
    sys.exit(main())
