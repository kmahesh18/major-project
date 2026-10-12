#!/usr/bin/env python3
"""Plan or download a small, explicitly selected Bhoonidhi shortlist.

The default action is a plan-only report. ``--download`` is required for any
network transfer. The input summary must come from the alternative-AOI audit
and contain the audit-generated online shortlist; this command never downloads
all catalogue results.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.bhoonidhi import BhoonidhiClient, BhoonidhiError, redact_catalogue_payload  # noqa: E402
from cloudremoval.preprocessing import sha256_file  # noqa: E402
from cloudremoval.settings import external_path, get_settings  # noqa: E402
from cloudremoval.data import write_artifact


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("download_bhoonidhi")


def load_summary(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"AOI summary not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("AOI summary must be a JSON object")
    shortlist = payload.get("suggested_archive_qc_shortlist")
    if not isinstance(shortlist, dict):
        raise ValueError("AOI summary has no audit-generated archive shortlist")
    return payload


def shortlist_records(summary: Dict[str, Any], max_products: int) -> List[Dict[str, Any]]:
    shortlist = summary["suggested_archive_qc_shortlist"]
    records: List[Dict[str, Any]] = []
    for item in shortlist.get("optical_products", []):
        product_id = item.get("product_id")
        if product_id:
            records.append(
                {
                    "product_id": str(product_id),
                    "collection": summary.get("liss_collection"),
                    "sensor_role": "target_or_historical_optical",
                    "datetime": item.get("datetime"),
                    "reason": item.get("reason"),
                }
            )
    for item in shortlist.get("sar_products", []):
        product_id = item.get("product_id")
        collection = item.get("collection")
        if product_id and collection:
            records.append(
                {
                    "product_id": str(product_id),
                    "collection": str(collection),
                    "sensor_role": "SAR_structural_context",
                    "datetime": item.get("datetime"),
                    "nearest_optical_product_id": item.get("nearest_optical_product_id"),
                    "temporal_gap_days_to_nearest_optical": item.get(
                        "temporal_gap_days_to_nearest_optical"
                    ),
                    "reason": item.get("reason"),
                }
            )
    if not records:
        raise ValueError("Audit shortlist contains no downloadable products")
    if not 1 <= max_products <= 6:
        raise ValueError("max-products must be between 1 and 6 for this QC milestone")
    selected = records[:max_products]
    seen = set()
    for record in selected:
        for key in ("collection", "product_id"):
            if not isinstance(record[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]+", record[key]):
                raise ValueError("Invalid shortlist identifier")
        identity = (record["collection"], record["product_id"])
        if identity in seen:
            raise ValueError("Duplicate shortlist entry")
        seen.add(identity)
        evidence = summary.get("collection_summaries", {}).get(record["collection"], {})
        source = next((item for item in evidence.get("records", [])
                       if item.get("product_id") == record["product_id"]), None)
        if source is None or source.get("online") is not True:
            raise ValueError("Shortlist entry lacks explicit Online=Y catalogue evidence")
        coverage = source.get("aoi_overlap", {}).get("intersection_fraction_of_first")
        if coverage is None or coverage < evidence.get("min_aoi_coverage_fraction", 0.8):
            raise ValueError("Shortlist entry does not meet the AOI coverage gate")
    return selected


def plan_path(summary_path: Path, summary: Dict[str, Any], settings_root: Path) -> Path:
    aoi_id = str(summary.get("aoi_id") or summary_path.parent.name or summary_path.stem)
    safe_id = "".join(character if character.isalnum() or character in "-_" else "_" for character in aoi_id)
    return settings_root / "catalogue" / "download_plans" / f"{safe_id}.json"


def write_receipt(path: Path, payload: Dict[str, Any]) -> None:
    write_artifact(path, redact_catalogue_payload(payload))


def verify_existing(path: Path, previous: Dict[str, Any]) -> Dict[str, Any]:
    """Verify bytes before reuse; mere file existence is insufficient."""
    digest = sha256_file(path)
    if previous.get("sha256") and digest != previous["sha256"]:
        raise ValueError("Existing archive checksum differs from its download receipt")
    with zipfile.ZipFile(path) as archive:
        if not archive.infolist() or archive.testzip() is not None:
            raise ValueError("Existing archive CRC check failed")
    return {"sha256": digest, "size_bytes": path.stat().st_size, "integrity_ok": True,
            "destination": str(path), "download_status": "existing_verified",
            "checksum_source": "local_sha256_not_provider_checksum"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, required=True, help="Audit-generated AOI summary JSON")
    parser.add_argument("--max-products", type=int, default=6)
    parser.add_argument("--download", action="store_true", help="Perform the selected downloads")
    parser.add_argument("--output-dir", type=Path, help="External raw-product directory")
    parser.add_argument("--max-bytes-per-product", type=int, default=4 * 1024**3)
    parser.add_argument("--receipt", type=Path, help="Separate receipt for a new shortlist; previous bytes are versioned")
    args = parser.parse_args()

    try:
        settings = get_settings()
        summary_path = external_path(args.summary)
        summary = load_summary(summary_path)
        records = shortlist_records(summary, args.max_products)
        plan = external_path(args.receipt or plan_path(args.summary, summary, settings.data_root))
        raw_dir = external_path(args.output_dir or settings.data_root / "raw")
        if args.max_bytes_per_product <= 0:
            raise ValueError("Byte budget must be positive")
        payload = {"source_summary": str(summary_path), "source_summary_sha256": sha256_file(summary_path),
                   "aoi_id": summary.get("aoi_id"), "download_performed": False,
                   "updated_at_utc": datetime.now(timezone.utc).isoformat(), "records": records}

        print(f"AOI: {summary.get('name', summary.get('aoi_id', 'unknown'))}")
        print(f"Selected products: {len(records)}")
        for record in records:
            print(
                f"  {record['sensor_role']}: {record['product_id']} "
                f"[{record['collection']}] {record.get('datetime') or 'unknown'}"
            )
        print(f"Plan: {plan}")

        if not args.download:
            draft = plan.with_suffix(".plan.json")
            write_receipt(draft, payload)
            print(f"Draft: {draft}")
            print("Plan-only mode; no archive downloaded.")
            return 0

        previous = json.loads(plan.read_text()) if plan.exists() else {}
        previous_by_id = {(r["collection"], r["product_id"]): r for r in previous.get("records", [])}
        client = None  # Existing archives can be verified with no authentication or network.
        for index, record in enumerate(records):
            filename = f"{record['collection']}__{record['product_id']}.zip"
            destination = external_path(raw_dir / filename)
            earlier = previous_by_id.get((record["collection"], record["product_id"]), {})
            try:
                if destination.exists():
                    result = verify_existing(destination, earlier)
                else:
                    if client is None:
                        client = BhoonidhiClient()
                    result = client.download_product(
                        record["product_id"], record["collection"], destination,
                        max_bytes=args.max_bytes_per_product,
                    )
                    result["download_status"] = "downloaded"
                records[index] = {**earlier, **record, **result}
            except (OSError, ValueError, BhoonidhiError, zipfile.BadZipFile):
                records[index] = {**earlier, **record, "download_status": "failed"}
                write_receipt(plan, payload)
                raise
            payload["download_performed"] = any(r.get("download_status") in {"downloaded", "existing_verified"} for r in records)
            write_receipt(plan, payload)
        print(f"Download plan receipt: {plan}")
        return 0
    except (OSError, ValueError, zipfile.BadZipFile, BhoonidhiError) as exc:
        logger.error("Download planning failed: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
