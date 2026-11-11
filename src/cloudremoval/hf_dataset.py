"""HuggingFace dataset adapter for Akash-LISS4-CR public-proxy LISS-IV tiles.

Loads real LISS-IV 256×256 tiles (cloudy/clear pairs) with cloud opacity masks,
Sentinel-1 VV/VH SAR, and DEM/hillshade from the published Akash-LISS4-CR dataset
(ICVGIP 2026).

IMPORTANT: This is a public-proxy dataset. It uses Sentinel-1 SAR, not EOS-04/RISAT.
All metrics and results must be labeled as "proxy" per project rules (AGENTS.md).
"""

from __future__ import annotations

import io
import logging
from typing import Any, Dict, List, Optional, Union

import numpy as np
import torch
import torch.nn.functional as F
from torch.utils.data import Dataset

logger = logging.getLogger(__name__)

HF_DATASET_ID = "khamirdesai/Akash-LISS4-CR"
TILE_SIZE = 256
OPTICAL_BANDS = 3  # Green, Red, NIR
SAR_BANDS = 2  # VV, VH (Sentinel-1)

# Default fast-loading shard endpoints
DEFAULT_SHARDS = {
    "train": "hf://datasets/khamirdesai/Akash-LISS4-CR/data/curated/train/train-00000.parquet",
    "validation": "hf://datasets/khamirdesai/Akash-LISS4-CR/data/curated/validation/validation-00166.parquet",
    "benchmark": "hf://datasets/khamirdesai/Akash-LISS4-CR/data/benchmark/test-00000-of-00024.parquet",
}


def _decode_npy_bytes(raw: bytes) -> np.ndarray:
    """Decode numpy array from raw bytes (npy format stored in parquet)."""
    return np.load(io.BytesIO(raw))


def _normalize_optical(arr: np.ndarray, scale: float = 1023.0) -> np.ndarray:
    """Normalize 10-bit uint16 LISS-IV DN values to [0, 1] float32."""
    out = arr.astype(np.float32) / scale
    return np.clip(out, 0.0, 1.0)


def _normalize_alpha(arr: np.ndarray) -> np.ndarray:
    """Normalize cloud opacity mask to [0, 1] float32."""
    arr = arr.astype(np.float32)
    if arr.max() > 1.0:
        arr = arr / (65535.0 if arr.max() > 255.0 else 255.0)
    return np.clip(arr, 0.0, 1.0)


def _normalize_radar(arr: np.ndarray) -> np.ndarray:
    """Normalize SAR backscatter array to [0, 1] float32."""
    arr = arr.astype(np.float32)
    if arr.max() > 1.0:
        arr = arr / 65535.0
    return np.clip(arr, 0.0, 1.0)


class AkashLISS4Dataset(Dataset):
    """PyTorch Dataset wrapping Akash-LISS4-CR proxy tiles.

    Supports bounded shard downloads via `data_files`.
    """

    DATASET_TYPE = "proxy"

    def __init__(
        self,
        split: str = "train",
        data_files: Optional[Union[str, List[str]]] = None,
        max_samples: Optional[int] = None,
        use_sar: bool = False,
        use_cloud_mask: bool = True,
        use_history: bool = False,
        cloud_classes: Optional[list[str]] = None,
        reflectance_scale: float = 1023.0,
    ):
        from datasets import load_dataset

        self.split = split
        self.use_sar = use_sar
        self.use_cloud_mask = use_cloud_mask
        self.use_history = use_history
        self.reflectance_scale = reflectance_scale

        if data_files is None:
            data_files = DEFAULT_SHARDS.get(split, DEFAULT_SHARDS["train"])

        logger.info("Loading Akash-LISS4-CR proxy split=%s from %s", split, data_files)
        self._hf_ds = load_dataset("parquet", data_files=data_files)["train"]

        if cloud_classes:
            self._hf_ds = self._hf_ds.filter(lambda row: row.get("cloud_class") in cloud_classes)
            logger.info("Filtered to cloud_classes=%s: %d tiles", cloud_classes, len(self._hf_ds))

        if max_samples and max_samples < len(self._hf_ds):
            self._hf_ds = self._hf_ds.select(range(max_samples))
            logger.info("Subsampled to %d tiles", max_samples)

        logger.info("Dataset initialized: %d tiles ready", len(self._hf_ds))

    def __len__(self) -> int:
        return len(self._hf_ds)

    def __getitem__(self, idx: int) -> Dict[str, Any]:
        row = self._hf_ds[idx]

        # Decode optical
        cloudy_key = "cloudy"
        clear_key = "target" if "target" in row else "clear"

        cloudy_raw = _decode_npy_bytes(row[cloudy_key])
        clear_raw = _decode_npy_bytes(row[clear_key])

        cloudy = _normalize_optical(cloudy_raw, self.reflectance_scale)
        clear = _normalize_optical(clear_raw, self.reflectance_scale)

        if cloudy.ndim == 3 and cloudy.shape[2] in (3, 4):
            cloudy = np.transpose(cloudy, (2, 0, 1))
            clear = np.transpose(clear, (2, 0, 1))

        c_tensor = torch.from_numpy(cloudy)
        t_tensor = torch.from_numpy(clear)

        item: Dict[str, Any] = {
            "sample_id": f"{row.get('pair_id', idx)}_{row.get('y', 0)}_{row.get('x', 0)}",
            "dataset_type": self.DATASET_TYPE,
            "optical": c_tensor,
            "target_clear": t_tensor,
            "valid_mask": torch.ones((1, TILE_SIZE, TILE_SIZE), dtype=torch.float32),
            "has_sar": False,
            "has_history": False,
            "cloud_class": row.get("cloud_class", "moderate"),
            "location": row.get("location", "unknown"),
        }

        # Decode cloud mask
        alpha_key = "cloud_opacity" if "cloud_opacity" in row else "alpha"
        if self.use_cloud_mask and alpha_key in row and row[alpha_key] is not None:
            alpha_raw = _decode_npy_bytes(row[alpha_key])
            alpha = _normalize_alpha(alpha_raw)
            if alpha.ndim == 2:
                alpha = alpha[np.newaxis, ...]
            # Binarize threshold > 0.1 for cloud flag
            cmask = (alpha > 0.1).astype(np.float32)
            item["cloud_mask"] = torch.from_numpy(cmask)
            item["cloud_opacity"] = torch.from_numpy(alpha)
        else:
            item["cloud_mask"] = torch.zeros((1, TILE_SIZE, TILE_SIZE), dtype=torch.float32)

        # Decode SAR
        if self.use_sar and "radar" in row and row["radar"] is not None:
            try:
                radar_raw = _decode_npy_bytes(row["radar"])
                radar = _normalize_radar(radar_raw)
                radar_t = torch.from_numpy(radar)
                if radar_t.ndim == 2:
                    radar_t = radar_t.unsqueeze(0)
                if radar_t.shape[-2:] != (TILE_SIZE, TILE_SIZE):
                    radar_t = F.interpolate(
                        radar_t.unsqueeze(0),
                        size=(TILE_SIZE, TILE_SIZE),
                        mode="bilinear",
                        align_corners=False,
                    ).squeeze(0)
                item["sar"] = radar_t
                item["has_sar"] = True
            except Exception as e:
                logger.warning("SAR decode warning for %d: %s", idx, e)

        # Multi-temporal history
        if self.use_history:
            # Clear reference acts as multi-temporal baseline
            item["history"] = t_tensor
            item["has_history"] = True

        return item


def create_proxy_dataloaders(
    batch_size: int = 8,
    max_train: Optional[int] = 512,
    max_val: Optional[int] = 128,
    use_sar: bool = True,
    use_history: bool = False,
    num_workers: int = 0,
) -> tuple:
    from torch.utils.data import DataLoader

    train_ds = AkashLISS4Dataset(
        split="train",
        max_samples=max_train,
        use_sar=use_sar,
        use_history=use_history,
    )

    val_ds = AkashLISS4Dataset(
        split="validation",
        max_samples=max_val,
        use_sar=use_sar,
        use_history=use_history,
    )

    train_loader = DataLoader(
        train_ds,
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
        pin_memory=False,
        drop_last=True,
    )

    val_loader = DataLoader(
        val_ds,
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=False,
    )

    return train_loader, val_loader, train_ds, val_ds
