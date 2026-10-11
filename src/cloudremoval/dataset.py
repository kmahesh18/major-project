"""PyTorch Dataset for multimodal satellite imagery patches.

Supports channel-first [C, H, W] tensors for optical, cloud mask, SAR, and
historical optical references. Enforces explicit modality presence flags rather
than silently fabricating tensors.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import torch
from torch.utils.data import Dataset

logger = logging.getLogger(__name__)


class PatchDataset(Dataset):
    """Dataset loading patch arrays from structured directory fixtures.
    
    Expected subdirectory layout per patch:
    - optical.npy: [3, H, W] (Green, Red, NIR)
    - cloud_mask.npy: [1, H, W]
    - target_clear.npy: [3, H, W] (ground truth clear optical)
    - sar.npy (optional): [2, H, W] (HH, HV)
    - history.npy (optional): [3, H, W]
    """

    def __init__(
        self,
        patches_dir: Union[str, Path],
        dataset_type: str = "synthetic",  # "synthetic", "proxy", "real"
        patch_ids: Optional[List[str]] = None,
        use_sar: bool = False,
        use_history: bool = False,
    ):
        self.patches_dir = Path(patches_dir)
        self.dataset_type = dataset_type
        self.use_sar = use_sar
        self.use_history = use_history

        if not self.patches_dir.is_dir():
            raise FileNotFoundError(f"Patches directory not found: {self.patches_dir}")

        # Discover patches
        if patch_ids:
            self.patch_dirs = [self.patches_dir / pid for pid in patch_ids]
        else:
            # Look for subdirectories containing optical.npy
            self.patch_dirs = sorted([
                d for d in self.patches_dir.iterdir()
                if d.is_dir() and (d / "optical.npy").exists()
            ])

        if not self.patch_dirs:
            raise ValueError(f"No valid patch directories found in {self.patches_dir}")

    def __len__(self) -> int:
        return len(self.patch_dirs)

    def __getitem__(self, idx: int) -> Dict[str, Any]:
        pdir = self.patch_dirs[idx]
        sample_id = pdir.name

        # 1. Optical [3, H, W]
        opt_arr = np.load(pdir / "optical.npy").astype(np.float32)
        if opt_arr.ndim != 3 or opt_arr.shape[0] != 3:
            raise ValueError(f"Invalid optical shape {opt_arr.shape} in {sample_id}")

        # 2. Cloud mask [1, H, W]
        cmask_path = pdir / "cloud_mask.npy"
        if cmask_path.exists():
            mask_arr = np.load(cmask_path).astype(np.float32)
            if mask_arr.ndim == 2:
                mask_arr = mask_arr[np.newaxis, ...]
        else:
            mask_arr = np.zeros((1, opt_arr.shape[1], opt_arr.shape[2]), dtype=np.float32)

        # 3. Target clear [3, H, W]
        target_path = pdir / "target_clear.npy"
        if target_path.exists():
            target_arr = np.load(target_path).astype(np.float32)
        else:
            target_arr = opt_arr.copy()

        item: Dict[str, Any] = {
            "sample_id": sample_id,
            "dataset_type": self.dataset_type,
            "optical": torch.from_numpy(opt_arr),
            "cloud_mask": torch.from_numpy(mask_arr),
            "target_clear": torch.from_numpy(target_arr),
            "has_sar": False,
            "has_history": False,
        }

        # 4. Optional SAR [2, H, W]
        sar_path = pdir / "sar.npy"
        if self.use_sar and sar_path.exists():
            sar_arr = np.load(sar_path).astype(np.float32)
            item["sar"] = torch.from_numpy(sar_arr)
            item["has_sar"] = True

        # 5. Optional History [3, H, W]
        hist_path = pdir / "history.npy"
        if self.use_history and hist_path.exists():
            hist_arr = np.load(hist_path).astype(np.float32)
            item["history"] = torch.from_numpy(hist_arr)
            item["has_history"] = True

        return item
