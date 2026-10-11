"""Data contracts, manifest schemas, and validation utilities.

Implements strict evidence-preserving schemas for scenes, multimodal pairs,
and explicit rejection logs. Follows the non-negotiable research rules:
- Unknown fields remain unknown
- Rejections are recorded explicitly with clear rationale
- No leakage across train/val/test splits
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


class ManifestValidationError(ValueError):
    """Raised when manifest validation fails."""


@dataclass
class SceneRecord:
    """Standardized record for an optical or SAR satellite scene."""

    scene_id: str
    source_provider: str
    sensor: str
    product_type: str
    acquisition_timestamp: str
    footprint: Optional[Dict[str, Any]] = None
    bbox: Optional[List[float]] = None
    crs: Optional[str] = None
    transform: Optional[List[float]] = None
    pixel_size_m: Optional[List[float]] = None
    bands: List[str] = field(default_factory=list)
    dtype: Optional[str] = None
    nodata: Optional[Any] = None
    cloud_mask_provenance: str = "unknown"
    cloud_status: str = "unknown"
    cloud_cover_percent: Optional[float] = None
    sha256: Optional[str] = None
    archive_path: Optional[str] = None
    status: str = "unresolved"  # "accepted", "rejected", "unresolved"
    rejection_reason: Optional[str] = None
    created_at_utc: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PairRecord:
    """Multimodal pair / triplet candidate for cloud removal."""

    pair_id: str
    target_scene_id: str
    sar_scene_id: Optional[str] = None
    historical_scene_id: Optional[str] = None
    aoi: str = "unknown"
    temporal_gap_days_sar: Optional[float] = None
    temporal_gap_days_history: Optional[float] = None
    spatial_overlap_fraction: Optional[float] = None
    registration_method: Optional[str] = None
    registration_score: Optional[float] = None
    status: str = "unresolved"  # "accepted", "rejected", "unresolved"
    rejection_reason: Optional[str] = None
    split: str = "unassigned"  # "train", "val", "test", "unassigned"
    created_at_utc: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RejectionRecord:
    """Explicit record of why a scene or pair cannot be used for supervised training."""

    entity_id: str
    entity_type: str  # "scene" or "pair"
    rejection_category: str
    rejection_reason: str
    details: Dict[str, Any] = field(default_factory=dict)
    timestamp_utc: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def save_jsonl(records: List[Union[Dict[str, Any], Any]], path: Union[str, Path]) -> None:
    """Save records to a JSON Lines file."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        for r in records:
            d = r.to_dict() if hasattr(r, "to_dict") else r
            f.write(json.dumps(d, ensure_ascii=False) + "\n")


def load_jsonl(path: Union[str, Path]) -> List[Dict[str, Any]]:
    """Load records from a JSON Lines file."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Manifest file not found: {p}")
    records = []
    with open(p, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def validate_manifest(
    scenes: List[Dict[str, Any]],
    pairs: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Validate manifest integrity and reference correctness."""
    scene_ids = set()
    for s in scenes:
        sid = s.get("scene_id")
        if not sid:
            raise ManifestValidationError("Scene record missing scene_id")
        if sid in scene_ids:
            raise ManifestValidationError(f"Duplicate scene_id: {sid}")
        scene_ids.add(sid)

    pair_ids = set()
    dangling_refs = []
    for p in pairs:
        pid = p.get("pair_id")
        if not pid:
            raise ManifestValidationError("Pair record missing pair_id")
        if pid in pair_ids:
            raise ManifestValidationError(f"Duplicate pair_id: {pid}")
        pair_ids.add(pid)

        # Check references
        for role, key in [
            ("target", "target_scene_id"),
            ("sar", "sar_scene_id"),
            ("historical", "historical_scene_id"),
        ]:
            ref = p.get(key)
            if ref and ref not in scene_ids:
                dangling_refs.append((pid, role, ref))

    if dangling_refs:
        raise ManifestValidationError(
            f"Dangling references found in pairs: {dangling_refs}"
        )

    return {
        "total_scenes": len(scenes),
        "total_pairs": len(pairs),
        "accepted_scenes": sum(1 for s in scenes if s.get("status") == "accepted"),
        "rejected_scenes": sum(1 for s in scenes if s.get("status") == "rejected"),
        "unresolved_scenes": sum(1 for s in scenes if s.get("status") == "unresolved"),
        "accepted_pairs": sum(1 for p in pairs if p.get("status") == "accepted"),
        "rejected_pairs": sum(1 for p in pairs if p.get("status") == "rejected"),
        "unresolved_pairs": sum(1 for p in pairs if p.get("status") == "unresolved"),
    }
