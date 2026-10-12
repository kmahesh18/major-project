"""Loss functions for satellite image cloud removal and reconstruction."""

from __future__ import annotations

import math
from typing import Optional

import torch
import torch.nn as nn
import torch.nn.functional as F


def gaussian_window(window_size: int, sigma: float = 1.5) -> torch.Tensor:
    coords = torch.arange(window_size, dtype=torch.float32) - window_size // 2
    g = torch.exp(-(coords**2) / (2 * sigma**2))
    g = g / g.sum()
    window = g.unsqueeze(1) @ g.unsqueeze(0)
    return window.unsqueeze(0).unsqueeze(0)


def binary_pixel_mask(mask: torch.Tensor, image: torch.Tensor, name: str) -> torch.Tensor:
    """Validate one common binary spatial mask for all optical bands."""
    if mask.ndim == 3:
        mask = mask.unsqueeze(1)
    expected = (image.shape[0], 1, *image.shape[2:])
    if tuple(mask.shape) != expected:
        raise ValueError(f"{name} must have shape {expected}, got {tuple(mask.shape)}")
    if not torch.isfinite(mask).all() or not ((mask == 0) | (mask == 1)).all():
        raise ValueError(f"{name} must contain finite binary values")
    return mask.to(device=image.device, dtype=torch.bool)


def valid_reconstruction(
    pred: torch.Tensor, target: torch.Tensor, valid_mask: Optional[torch.Tensor],
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Reject bad valid pixels; remove invalid values *before* arithmetic."""
    if pred.ndim != 4 or pred.shape != target.shape or any(size == 0 for size in pred.shape):
        raise ValueError("pred and target must have equal nonempty [B,C,H,W] shapes")
    if pred.device != target.device or not pred.is_floating_point() or not target.is_floating_point():
        raise ValueError("pred and target must be floating tensors on the same device")
    valid = (torch.ones_like(pred[:, :1], dtype=torch.bool) if valid_mask is None
             else binary_pixel_mask(valid_mask, pred, "valid_mask"))
    if not valid.any():
        raise ValueError("No valid target pixels")
    expanded = valid.expand_as(pred)
    if not torch.isfinite(pred[expanded]).all() or not torch.isfinite(target[expanded]).all():
        raise ValueError("Prediction/target contains nonfinite values at valid pixels")
    return torch.where(expanded, pred, 0.0), torch.where(expanded, target, 0.0), valid


def ssim_components(
    img1: torch.Tensor,
    img2: torch.Tensor,
    valid_mask: Optional[torch.Tensor] = None,
    window_size: int = 11,
    data_range: float = 1.0,
) -> tuple[torch.Tensor, int]:
    """SSIM sum/count over fully valid, unpadded Gaussian windows only.

    Count includes channels. No complete window means no SSIM observation,
    rather than a perfect score from a zero-filled invalid image.
    """
    img1, img2, valid = valid_reconstruction(img1, img2, valid_mask)
    if window_size <= 0 or window_size % 2 == 0 or not math.isfinite(data_range) or data_range <= 0:
        raise ValueError("SSIM needs an odd positive window and positive finite data_range")
    if min(img1.shape[2:]) < window_size:
        return img1.sum() * 0.0, 0
    channels = img1.shape[1]
    window = gaussian_window(window_size).to(device=img1.device, dtype=img1.dtype)
    window = window.expand(channels, 1, window_size, window_size)
    eligible = F.avg_pool2d(valid.to(img1.dtype), window_size, stride=1) == 1
    eligible = eligible.expand(-1, channels, -1, -1)
    count = int(eligible.sum())
    if not count:
        return img1.sum() * 0.0, 0
    mu1 = F.conv2d(img1, window, groups=channels)
    mu2 = F.conv2d(img2, window, groups=channels)

    mu1_sq = mu1.pow(2)
    mu2_sq = mu2.pow(2)
    mu1_mu2 = mu1 * mu2

    sigma1_sq = (F.conv2d(img1 * img1, window, groups=channels) - mu1_sq).clamp_min(0)
    sigma2_sq = (F.conv2d(img2 * img2, window, groups=channels) - mu2_sq).clamp_min(0)
    sigma12 = F.conv2d(img1 * img2, window, groups=channels) - mu1_mu2
    c1, c2 = (0.01 * data_range) ** 2, (0.03 * data_range) ** 2

    ssim_map = ((2 * mu1_mu2 + c1) * (2 * sigma12 + c2)) / (
        (mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2)
    )
    return ssim_map[eligible].sum(), count


def ssim(img1: torch.Tensor, img2: torch.Tensor, valid_mask=None, *, data_range=1.0) -> Optional[torch.Tensor]:
    total, count = ssim_components(img1, img2, valid_mask, data_range=data_range)
    return total / count if count else None


class CloudRemovalLoss(nn.Module):
    """Composite reconstruction loss with optional cloud region weighting and SSIM."""

    def __init__(
        self,
        cloud_weight: float = 0.7,
        ssim_weight: float = 0.2,
    ):
        super().__init__()
        if not 0 <= cloud_weight <= 1 or not 0 <= ssim_weight <= 1:
            raise ValueError("Loss weights must be in [0, 1]")
        self.cloud_weight = cloud_weight
        self.ssim_weight = ssim_weight

    def forward(
        self,
        pred: torch.Tensor,
        target: torch.Tensor,
        cloud_mask: Optional[torch.Tensor] = None,
        valid_mask: Optional[torch.Tensor] = None,
    ) -> torch.Tensor:
        pred, target, valid = valid_reconstruction(pred, target, valid_mask)
        expanded = valid.expand_as(pred)
        l1_diff = torch.abs(pred - target)
        l1_loss = l1_diff[expanded].mean()
        if cloud_mask is not None:
            cloud = binary_pixel_mask(cloud_mask, pred, "cloud_mask")
            cloudy, clear = (cloud & valid).expand_as(pred), (~cloud & valid).expand_as(pred)
            if self.cloud_weight > 0 and cloudy.any() and clear.any():
                l1_loss = (self.cloud_weight * l1_diff[cloudy].mean()
                           + (1 - self.cloud_weight) * l1_diff[clear].mean())
        if self.ssim_weight > 0.0:
            ssim_val = ssim(pred, target, valid)
            if ssim_val is not None:
                return (1 - self.ssim_weight) * l1_loss + self.ssim_weight * (1 - ssim_val)
        # Sparse valid regions have no SSIM observation: retain full L1 weight.
        return l1_loss
