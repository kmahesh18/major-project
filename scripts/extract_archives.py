#!/usr/bin/env python3
"""Safely and idempotently extract satellite product archives (LISS-IV and SAR).

Enforces:
1. Path-traversal and symlink security checks prior to extraction.
2. Pre-flight available disk space validation.
3. Archive integrity testing (testzip).
4. Isolated destination per archive: $CLOUDREMOVAL_DATA_ROOT/extracted/<archive_stem>/.
5. Idempotent execution (skips already extracted and verified members).
6. Extraction provenance receipts recorded in $CLOUDREMOVAL_DATA_ROOT/qc/extraction_receipts/.
7. Original archives preserved unchanged.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.preprocessing import sha256_file
from cloudremoval.settings import external_path, get_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("extract_archives")


def audit_zip_safety(zf: zipfile.ZipFile, archive_name: str) -> Tuple[bool, List[str]]:
    """Audit zip archive for path traversal, symlinks, or suspicious entries."""
    errors = []
    for info in zf.infolist():
        fn = info.filename
        if fn.startswith(("/", "\\")) or ".." in fn.replace("\\", "/").split("/"):
            errors.append(f"Directory traversal entry detected: {fn}")
        mode = info.external_attr >> 16
        if mode & 0o120000 == 0o120000:
            errors.append(f"Symlink entry detected: {fn}")
    return len(errors) == 0, errors


def check_disk_space(target_dir: Path, required_bytes: int, safety_margin_bytes: int = 5 * 1024**3) -> bool:
    """Verify target filesystem has sufficient available space."""
    target_dir.mkdir(parents=True, exist_ok=True)
    total, used, free = shutil.disk_usage(target_dir)
    needed = required_bytes + safety_margin_bytes
    if free < needed:
        logger.error(
            "Insufficient disk space on %s! Required: %.2f GB (incl. margin), Available: %.2f GB",
            target_dir, needed / 1e9, free / 1e9
        )
        return False
    logger.info(
        "Disk space check PASS: Required: %.2f GB, Available: %.2f GB on %s",
        needed / 1e9, free / 1e9, target_dir
    )
    return True


def extract_single_archive(
    archive_path: Path,
    dest_dir: Path,
    receipt_dir: Path,
    dry_run: bool = False,
    force: bool = False,
) -> Dict[str, Any]:
    """Safely and idempotently extract a single zip archive."""
    archive_name = archive_path.name
    archive_stem = archive_path.stem
    target_folder = dest_dir / archive_stem
    receipt_file = receipt_dir / f"{archive_stem}.json"

    logger.info("Processing archive: %s (%.1f MB)", archive_name, archive_path.stat().st_size / 1e6)

    # 1. Verify zip integrity via testzip
    with zipfile.ZipFile(archive_path, "r") as zf:
        corrupt = zf.testzip()
        if corrupt is not None:
            raise zipfile.BadZipFile(f"Corrupt member {corrupt} in {archive_name}")

        # 2. Security audit
        safe, errors = audit_zip_safety(zf, archive_name)
        if not safe:
            raise ValueError(f"Security audit failed for {archive_name}: {errors}")

        infolist = zf.infolist()
        total_uncompressed = sum(info.file_size for info in infolist)
        total_members = len(infolist)
        file_members = [info for info in infolist if not info.is_dir()]

        # 3. Check idempotency: if receipt exists and all extracted files exist with matching sizes
        if not force and receipt_file.is_file() and target_folder.is_dir():
            try:
                prev_receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
                if prev_receipt.get("status") == "success":
                    all_present = True
                    for info in file_members:
                        extracted_file = target_folder / info.filename
                        if not extracted_file.is_file() or extracted_file.stat().st_size != info.file_size:
                            all_present = False
                            break
                    if all_present:
                        logger.info("Archive %s is already extracted and verified. Skipping.", archive_name)
                        return prev_receipt
            except Exception as e:
                logger.warning("Error reading previous receipt for %s: %s. Re-extracting.", archive_name, e)

        if dry_run:
            logger.info("[DRY-RUN] Would extract %d members (%.1f MB) to %s",
                        total_members, total_uncompressed / 1e6, target_folder)
            return {
                "archive_name": archive_name,
                "status": "dry_run_ready",
                "total_members": total_members,
                "total_uncompressed_bytes": total_uncompressed,
                "destination": str(target_folder),
            }

        # 4. Extract safely
        target_folder.mkdir(parents=True, exist_ok=True)
        extracted_files = []
        for info in infolist:
            zf.extract(info, path=target_folder)
            extracted_path = target_folder / info.filename
            if not info.is_dir():
                extracted_files.append({
                    "name": info.filename,
                    "extracted_path": str(extracted_path),
                    "size_bytes": extracted_path.stat().st_size,
                    "crc32": f"{info.CRC:08x}",
                })

    # 5. Compute archive sha256
    digest = sha256_file(archive_path)

    receipt = {
        "archive_name": archive_name,
        "archive_stem": archive_stem,
        "archive_path": str(archive_path),
        "archive_sha256": digest,
        "archive_size_bytes": archive_path.stat().st_size,
        "destination_dir": str(target_folder),
        "status": "success",
        "extracted_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_members": total_members,
        "file_count": len(extracted_files),
        "total_uncompressed_bytes": total_uncompressed,
        "files": extracted_files,
    }

    receipt_dir.mkdir(parents=True, exist_ok=True)
    with open(receipt_file, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)

    logger.info("Successfully extracted %s -> %s (receipt: %s)", archive_name, target_folder, receipt_file.name)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Audit and plan only; do not extract")
    parser.add_argument("--force", action="store_true", help="Force re-extraction of existing archives")
    parser.add_argument("--raw-dir", type=Path, help="Directory containing raw ZIP archives")
    parser.add_argument("--dest-dir", type=Path, help="Base destination directory for extracted archives")
    args = parser.parse_args()

    settings = get_settings()
    raw_dir = external_path(args.raw_dir or settings.raw_dir)
    dest_dir = external_path(args.dest_dir or settings.data_root / "extracted")
    receipt_dir = external_path(settings.qc_dir / "extraction_receipts")

    dest_dir.mkdir(parents=True, exist_ok=True)
    receipt_dir.mkdir(parents=True, exist_ok=True)

    archives = sorted(raw_dir.glob("*.zip"))
    if not archives:
        logger.error("No ZIP archives found in %s", raw_dir)
        return 1

    logger.info("Found %d archives in %s to extract.", len(archives), raw_dir)

    # Calculate total required uncompressed size
    total_uncompressed = 0
    for arch in archives:
        with zipfile.ZipFile(arch, "r") as zf:
            total_uncompressed += sum(info.file_size for info in zf.infolist())

    logger.info("Total uncompressed size of all %d archives: %.2f GB", len(archives), total_uncompressed / 1e9)

    # Pre-flight disk space check
    if not args.dry_run and not check_disk_space(dest_dir, total_uncompressed):
        return 1

    results = []
    for arch in archives:
        res = extract_single_archive(
            archive_path=arch,
            dest_dir=dest_dir,
            receipt_dir=receipt_dir,
            dry_run=args.dry_run,
            force=args.force,
        )
        results.append(res)

    print("\n" + "=" * 80)
    print("EXTRACTION SUMMARY")
    print("=" * 80)
    for r in results:
        status = r.get("status", "unknown")
        name = r.get("archive_name", "")
        members = r.get("total_members", 0)
        uncomp_mb = r.get("total_uncompressed_bytes", 0) / 1e6
        print(f"[{status.upper():<10}] {name[:60]:<60} | {members:2d} members | {uncomp_mb:7.1f} MB")
    print("=" * 80)

    return 0


if __name__ == "__main__":
    sys.exit(main())
