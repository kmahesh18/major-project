"""Data contracts, manifest schemas, and validation utilities.

Implements strict evidence-preserving schemas for scenes, multimodal pairs,
and explicit rejection logs. Follows the non-negotiable research rules:
- Unknown fields remain unknown
- Rejections are recorded explicitly with clear rationale
- No leakage across train/val/test splits
"""

from __future__ import annotations

import json
import hashlib
import math
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from cloudremoval.settings import external_path


def write_artifact(path: Path, value: Any, *, jsonl: bool = False) -> None:
    """Atomic JSON/JSONL write, preserving the previous bytes by content hash."""
    path = external_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if jsonl:
        text = "".join(json.dumps(row, allow_nan=False) + "\n" for row in value)
    else:
        text = json.dumps(value, indent=2, allow_nan=False) + "\n"
    if path.exists():
        old = path.read_bytes()
        if old == text.encode():
            return
        history = path.parent / "history"
        history.mkdir(exist_ok=True)
        backup = history / f"{path.stem}-{hashlib.sha256(old).hexdigest()}{path.suffix}"
        if not backup.exists():
            with backup.open("xb") as stream:
                stream.write(old)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".artifact-")
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(text)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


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
    acquisition_source: Optional[str] = None
    collection: Optional[str] = None
    aoi: Optional[str] = None
    online: Optional[bool] = None
    license: Optional[str] = None
    dataset_type: str = "real_liss4"
    footprint: Optional[Dict[str, Any]] = None
    bbox: Optional[List[float]] = None
    crs: Optional[str] = None
    transform: Optional[List[float]] = None
    pixel_size_m: Optional[List[float]] = None
    dimensions: Optional[List[int]] = None
    bands: List[str] = field(default_factory=list)
    dtype: Optional[str] = None
    nodata: Optional[Any] = None
    scale: Optional[List[Optional[float]]] = None
    offset: Optional[List[Optional[float]]] = None
    units: Optional[List[Optional[str]]] = None
    valid_pixel_fraction: Optional[float] = None
    valid_pixel_fraction_method: Optional[str] = None
    cloud_mask_provenance: str = "unknown"
    cloud_status: str = "unknown"
    cloud_cover_percent: Optional[float] = None
    sha256: Optional[str] = None
    archive_path: Optional[str] = None
    raster_metadata: List[Dict[str, Any]] = field(default_factory=list)
    product_metadata: List[Dict[str, Any]] = field(default_factory=list)
    qc_report_path: Optional[str] = None
    radiometry_status: str = "unresolved"
    training_eligible: bool = False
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
    geometry_evidence: Dict[str, Any] = field(default_factory=dict)
    dataset_type: str = "real_liss4"
    status: str = "unresolved"  # "accepted", "rejected", "unresolved"
    rejection_reason: Optional[str] = None
    split: str = "unassigned"  # "train", "val", "test", "unassigned"
    target_mask_path: Optional[str] = None
    reference_mask_path: Optional[str] = None
    target_mask_provenance: str = "unknown"
    reference_mask_provenance: str = "unknown"
    target_valid_fraction: Optional[float] = None
    reference_valid_fraction: Optional[float] = None
    target_provenance: str = "unknown"
    reference_provenance: str = "unknown"
    registration_residual_pixels: Optional[float] = None
    registration_evidence_path: Optional[str] = None
    preprocessing_version: Optional[str] = None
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
    write_artifact(Path(path), [r.to_dict() if hasattr(r, "to_dict") else r for r in records], jsonl=True)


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


_KNOWN_VALUES = {None, "", "unknown", "unresolved", "unverified", "not_applicable"}
_REAL_DATASET = "real_liss4"
_SPLITS = {"train", "val", "test"}
_AUTHORITATIVE_RADIOMETRY = {
    "authoritative",
    "authoritative_product_metadata",
    "calibrated",
    "resolved_authoritative",
}


def _known(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip().lower() not in _KNOWN_VALUES
    return True


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _utc_timestamp(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def validate_real_pair(
    pair: Dict[str, Any],
    scenes: Dict[str, Dict[str, Any]],
    *,
    require_split: bool = False,
    minimum_overlap: float = 0.8,
    max_temporal_gap_days: float = 90.0,
) -> List[str]:
    """Return every evidence failure that prevents real supervised training.

    This is deliberately stricter than a manifest shape check. A pair becomes
    trainable only after both optical scenes, masks, radiometry, target role,
    and independent registration evidence have been accepted explicitly.
    """
    errors: List[str] = []
    pair_id = str(pair.get("pair_id") or "<missing-pair-id>")
    if pair.get("dataset_type") != _REAL_DATASET:
        errors.append("dataset_type must be real_liss4")
    if pair.get("status") != "accepted":
        errors.append("pair status is not accepted")

    target_id = pair.get("target_scene_id")
    reference_id = pair.get("historical_scene_id")
    if not target_id:
        errors.append("target_scene_id is missing")
    if not reference_id:
        errors.append("historical_scene_id is required as an explicit clear-reference role")
    if target_id and reference_id and target_id == reference_id:
        errors.append("target and historical reference must be different scenes")
    target = scenes.get(str(target_id)) if target_id else None
    reference = scenes.get(str(reference_id)) if reference_id else None
    if target is None:
        errors.append("target scene is missing from the scene manifest")
    if reference is None:
        errors.append("historical reference scene is missing from the scene manifest")

    def check_scene(scene: Optional[Dict[str, Any]], role: str) -> None:
        if scene is None:
            return
        if scene.get("dataset_type") != _REAL_DATASET:
            errors.append(f"{role} scene dataset_type is not real_liss4")
        if scene.get("status") != "accepted":
            errors.append(f"{role} scene status is not accepted")
        if scene.get("training_eligible") is not True:
            errors.append(f"{role} scene is not training_eligible")
        if scene.get("online") is not True:
            errors.append(f"{role} scene lacks explicit Online=Y evidence")
        for field_name in ("archive_path", "sha256", "qc_report_path", "crs", "transform", "dimensions", "bands", "dtype", "scale", "offset", "units"):
            value = scene.get(field_name)
            if not _known(value) or (field_name in {"dimensions", "bands", "scale", "offset", "units"} and not value):
                errors.append(f"{role} scene field {field_name} is unresolved")
        for field_name in ("scale", "offset"):
            values = scene.get(field_name)
            if not isinstance(values, list) or not values or not all(_finite(item) for item in values):
                errors.append(f"{role} scene field {field_name} lacks finite values")
        units = scene.get("units")
        if not isinstance(units, list) or not units or not all(_known(item) for item in units):
            errors.append(f"{role} scene units are unresolved")
        if not scene.get("raster_metadata"):
            errors.append(f"{role} scene raster metadata is missing")
        if str(scene.get("radiometry_status", "")).strip().lower() not in _AUTHORITATIVE_RADIOMETRY:
            errors.append(f"{role} scene radiometry is not authoritative")
        if not _known(scene.get("cloud_mask_provenance")):
            errors.append(f"{role} scene cloud-mask provenance is unresolved")

    check_scene(target, "target")
    check_scene(reference, "reference")

    target_time = _utc_timestamp(target.get("acquisition_timestamp")) if target else None
    reference_time = _utc_timestamp(reference.get("acquisition_timestamp")) if reference else None
    if target_time is None:
        errors.append("target acquisition timestamp is unresolved")
    if reference_time is None:
        errors.append("reference acquisition timestamp is unresolved")
    if target_time and reference_time:
        gap_days = abs((target_time - reference_time).total_seconds()) / 86400.0
        if gap_days > max_temporal_gap_days:
            errors.append(
                f"temporal gap ({gap_days:.1f} days) exceeds maximum "
                f"({max_temporal_gap_days} days)"
            )
        if gap_days < 0.01:
            errors.append("target and reference appear to be the same acquisition")

    for field_name in ("target_mask_path", "reference_mask_path", "registration_method", "registration_evidence_path", "preprocessing_version"):
        if not _known(pair.get(field_name)):
            errors.append(f"pair field {field_name} is unresolved")
    for field_name in ("target_mask_provenance", "reference_mask_provenance", "target_provenance", "reference_provenance"):
        if not _known(pair.get(field_name)):
            errors.append(f"pair field {field_name} is unresolved")
    if _known(pair.get("reference_provenance")) and "clear" not in str(pair["reference_provenance"]).lower():
        errors.append("reference_provenance does not explicitly establish a clear reference")
    if _known(pair.get("reference_mask_provenance")) and "clear" not in str(pair["reference_mask_provenance"]).lower():
        errors.append("reference_mask_provenance does not explicitly establish a clear mask")

    for field_name in ("target_valid_fraction", "reference_valid_fraction"):
        value = pair.get(field_name)
        if not _finite(value) or not 0.0 < float(value) <= 1.0:
            errors.append(f"{field_name} must be a fraction in (0, 1]")
    for field_name in ("spatial_overlap_fraction", "registration_score", "registration_residual_pixels"):
        if not _finite(pair.get(field_name)):
            errors.append(f"{field_name} must be a finite measured value")
    if _finite(pair.get("spatial_overlap_fraction")) and float(pair["spatial_overlap_fraction"]) < minimum_overlap:
        errors.append(f"spatial_overlap_fraction is below {minimum_overlap}")
    if _finite(pair.get("registration_residual_pixels")) and float(pair["registration_residual_pixels"]) < 0:
        errors.append("registration_residual_pixels cannot be negative")
    if _known(pair.get("registration_method")) and "exploratory" in str(pair["registration_method"]).lower():
        errors.append("exploratory registration cannot establish an accepted pair")

    if pair.get("sar_scene_id"):
        sar = scenes.get(str(pair["sar_scene_id"]))
        if sar is None:
            errors.append("SAR scene is missing from the scene manifest")
        else:
            if sar.get("status") != "accepted" or sar.get("training_eligible") is not True:
                errors.append("optional SAR context is not independently accepted")
    if require_split and pair.get("split") not in _SPLITS:
        errors.append("pair split must be train, val, or test")
    return errors


def validate_real_split(
    split: Dict[str, Any],
    scenes: List[Dict[str, Any]],
    *,
    require_all_splits: bool = True,
) -> Dict[str, Any]:
    """Validate a split report and detect cross-split scene/AOI lineage."""
    scene_by_id = {str(scene.get("scene_id")): scene for scene in scenes if scene.get("scene_id")}
    errors: List[str] = []
    if split.get("status") != "ready_for_training":
        errors.append("split status is not ready_for_training")
    pairs = split.get("accepted_pairs")
    if not isinstance(pairs, list) or not pairs:
        errors.append("split has no accepted_pairs")
        pairs = []
    split_owner: Dict[str, str] = {}
    for pair in pairs:
        pair_id = str(pair.get("pair_id") or "<missing-pair-id>")
        errors.extend(f"{pair_id}: {reason}" for reason in validate_real_pair(pair, scene_by_id, require_split=True))
        split_name = pair.get("split")
        lineage = {
            "aoi": pair.get("aoi"),
            "target": pair.get("target_scene_id"),
            "reference": pair.get("historical_scene_id"),
            "sar": pair.get("sar_scene_id"),
        }
        for role, identity in lineage.items():
            if not identity:
                continue
            key = f"{role}:{identity}"
            previous = split_owner.setdefault(key, str(split_name))
            if previous != str(split_name):
                errors.append(f"lineage {key} appears in splits {previous} and {split_name}")
    split_counts = {name: sum(pair.get("split") == name for pair in pairs) for name in _SPLITS}
    if split.get("pilot"):
        for req in ("train", "val"):
            if split_counts.get(req, 0) == 0:
                errors.append(f"pilot split {req} is empty")
    elif require_all_splits:
        errors.extend(f"split {name} is empty" for name, count in split_counts.items() if count == 0)
    return {
        "ready": not errors,
        "errors": sorted(set(errors)),
        "pair_count": len(pairs),
        "split_counts": split_counts,
    }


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

        if p.get("status") == "accepted":
            required = {
                "target_scene_id": p.get("target_scene_id"),
                "target_mask_path": p.get("target_mask_path"),
                "reference_provenance": p.get("reference_provenance"),
                "registration_method": p.get("registration_method"),
                "registration_score": p.get("registration_score"),
                "split": p.get("split"),
                "preprocessing_version": p.get("preprocessing_version"),
            }
            if any(value in (None, "", "unknown", "unassigned") for value in required.values()):
                raise ManifestValidationError(f"Accepted pair is missing evidence fields: {pid}")
            if p.get("dataset_type") == _REAL_DATASET:
                gate_errors = validate_real_pair(p, {s["scene_id"]: s for s in scenes})
                if gate_errors:
                    raise ManifestValidationError(
                        f"Accepted real pair failed evidence gate {pid}: {'; '.join(gate_errors)}"
                    )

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
