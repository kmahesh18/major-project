"""Proxy dataset loader for public datasets such as SEN12MS-CR and SEN12MS-CR-TS.

Ensures strict separation between real LISS-IV data, synthetic smoke fixtures,
and public benchmark proxy datasets (e.g. Sentinel-1 SAR and Sentinel-2 optical).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import torch
from torch.utils.data import Dataset

logger = logging.getLogger(__name__)


class ProxyCRDataset(Dataset):
    """Proxy dataset loader conforming to the PatchDataset multimodal contract.
    
    Loads paired cloudy optical, cloud mask (e.g., s2cloudless or difference mask),
    clear optical target, and optional Sentinel-1 SAR (VV, VH).
    """

    def __init__(
        self,
        data_dir: Union[str, Path],
        split: str = "train",
        use_sar: bool = False,
        use_history: bool = False,
        bands: Tuple[int, ...] = (1, 2, 3),  # Corresponds to Green, Red, NIR or B2, B3, B4/B8
    ):
        self.data_dir = Path(data_dir)
        self.split = split
        self.use_sar = use_sar
        self.use_history = use_history
        self.bands = bands
        self.dataset_type = "public_proxy"

        if not self.data_dir.is_dir():
            raise FileNotFoundError(f"Proxy dataset directory not found: {self.data_dir}")

        # Scan for sample files or directories
        self.samples = sorted([
            p for p in self.data_dir.iterdir()
            if p.is_dir() and (p / "optical.npy").exists()
        ])

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> Dict[str, Any]:
        sdir = self.samples[idx]
        sample_id = sdir.name

        opt_arr = np.load(sdir / "optical.npy").astype(np.float32)
        mask_arr = np.load(sdir / "cloud_mask.npy").astype(np.float32)
        target_arr = np.load(sdir / "target_clear.npy").astype(np.float32)

        if mask_arr.ndim == 2:
            mask_arr = mask_arr[np.newaxis, ...]

        item: Dict[str, Any] = {
            "sample_id": sample_id,
            "dataset_type": self.dataset_type,
            "optical": torch.from_numpy(opt_arr),
            "cloud_mask": torch.from_numpy(mask_arr),
            "target_clear": torch.from_numpy(target_arr),
            "valid_mask": torch.ones((1, opt_arr.shape[1], opt_arr.shape[2]), dtype=torch.float32),
            "has_sar": False,
            "has_history": False,
        }

        sar_path = sdir / "sar.npy"
        if self.use_sar and sar_path.exists():
            item["sar"] = torch.from_numpy(np.load(sar_path).astype(np.float32))
            item["has_sar"] = True

        hist_path = sdir / "history.npy"
        if self.use_history and hist_path.exists():
            item["history"] = torch.from_numpy(np.load(hist_path).astype(np.float32))
            item["has_history"] = True

        return item
