#!/usr/bin/env python3
"""Repair local artifact paths after moving the repository data root.

This script never contacts Bhoonidhi and only edits JSON/JSONL records below
the configured project data root. Product identifiers, archive hashes, and
catalogue values are left untouched; only known local path fields are moved.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

repo_root = Path(__file__).resolve().parents[1]
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))

from cloudremoval.settings import PROJECT_DATA_ROOT, external_path, get_settings


LOCAL_PATH_KEYS = {
    "archive_path",
    "destination",
    "download_plan",
    "qc_report_path",
    "query_metadata_path",
    "response_path",
    "source_summary",
}


def relocate_path(value: str, data_root: Path, legacy_roots: tuple[Path, ...]) -> str:
    """Map one known local artifact path to the configured root."""
    source = Path(value).expanduser()
    if not source.is_absolute():
        return value
    resolved = source.resolve()
    target_root = data_root.resolve()
    if resolved == target_root or resolved.is_relative_to(target_root):
        return str(resolved)
    for old_root in legacy_roots:
        if resolved == old_root:
            return str(target_root)
        if resolved.is_relative_to(old_root):
            return str(target_root / resolved.relative_to(old_root))
    return value


def rewrite(
    value: Any,
    data_root: Path,
    legacy_roots: tuple[Path, ...],
    key: str | None = None,
) -> Any:
    if isinstance(value, dict):
        return {
            item_key: rewrite(item, data_root, legacy_roots, str(item_key))
            for item_key, item in value.items()
        }
    if isinstance(value, list):
        return [rewrite(item, data_root, legacy_roots, key) for item in value]
    if key in LOCAL_PATH_KEYS and isinstance(value, str):
        return relocate_path(value, data_root, legacy_roots)
    return value


def update_json(path: Path, data_root: Path, legacy_roots: tuple[Path, ...]) -> bool:
    original = json.loads(path.read_text(encoding="utf-8"))
    updated = rewrite(original, data_root, legacy_roots)
    if updated == original:
        return False
    path.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True


def update_jsonl(path: Path, data_root: Path, legacy_roots: tuple[Path, ...]) -> bool:
    lines = path.read_text(encoding="utf-8").splitlines()
    changed = False
    output: list[str] = []
    for line in lines:
        if not line.strip():
            output.append(line)
            continue
        original = json.loads(line)
        updated = rewrite(original, data_root, legacy_roots)
        changed = changed or updated != original
        output.append(json.dumps(updated, ensure_ascii=False))
    if changed:
        path.write_text("\n".join(output) + ("\n" if output else ""), encoding="utf-8")
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, help="Project data root; defaults to settings")
    parser.add_argument(
        "--legacy-root",
        type=Path,
        action="append",
        default=[],
        help="Previous data root to migrate; repeat for each known legacy root",
    )
    args = parser.parse_args()
    settings = get_settings()
    data_root = external_path(args.data_root or settings.data_root)
    if data_root != PROJECT_DATA_ROOT.resolve() and not data_root.is_relative_to(PROJECT_DATA_ROOT.resolve()):
        raise ValueError("Path relocation is restricted to the project data root")
    legacy_roots = tuple(path.expanduser().resolve() for path in args.legacy_root)

    changed: list[Path] = []
    for path in sorted(data_root.rglob("*.json")):
        if update_json(path, data_root, legacy_roots):
            changed.append(path)
    for path in sorted(data_root.rglob("*.jsonl")):
        if update_jsonl(path, data_root, legacy_roots):
            changed.append(path)

    receipt_path = data_root / "catalogue" / "download_plans" / "assam_kaziranga_floodplain.json"
    if receipt_path.is_file():
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        summary_path = Path(receipt["source_summary"])
        if summary_path.is_file():
            summary_hash = hashlib.sha256(summary_path.read_bytes()).hexdigest()
            if receipt.get("source_summary_sha256") != summary_hash:
                receipt["source_summary_sha256"] = summary_hash
                receipt["path_relocation_at_utc"] = datetime.now(timezone.utc).isoformat()
                receipt_path.write_text(
                    json.dumps(receipt, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                if receipt_path not in changed:
                    changed.append(receipt_path)

    print(f"Updated {len(changed)} artifact record(s) under {data_root}.")
    for path in changed:
        print(path.relative_to(data_root))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"Path relocation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
