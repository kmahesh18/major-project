"""Loss functions for satellite image cloud removal and reconstruction."""

from __future__ import annotations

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


def ssim(
    img1: torch.Tensor,
    img2: torch.Tensor,
    window_size: int = 11,
    c1: float = 0.01**2,
    c2: float = 0.03**2,
) -> torch.Tensor:
    """Compute SSIM for batches of images [B, C, H, W]."""
    channels = img1.shape[1]
    window = gaussian_window(window_size).to(img1.device)
    window = window.expand(channels, 1, window_size, window_size)

    mu1 = F.conv2d(img1, window, padding=window_size // 2, groups=channels)
    mu2 = F.conv2d(img2, window, padding=window_size // 2, groups=channels)

    mu1_sq = mu1.pow(2)
    mu2_sq = mu2.pow(2)
    mu1_mu2 = mu1 * mu2

    sigma1_sq = F.conv2d(img1 * img1, window, padding=window_size // 2, groups=channels) - mu1_sq
    sigma2_sq = F.conv2d(img2 * img2, window, padding=window_size // 2, groups=channels) - mu2_sq
    sigma12 = F.conv2d(img1 * img2, window, padding=window_size // 2, groups=channels) - mu1_mu2

    ssim_map = ((2 * mu1_mu2 + c1) * (2 * sigma12 + c2)) / (
        (mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2)
    )
    return ssim_map.mean()


class CloudRemovalLoss(nn.Module):
    """Composite reconstruction loss with optional cloud region weighting and SSIM."""

    def __init__(
        self,
        cloud_weight: float = 0.7,
        ssim_weight: float = 0.2,
    ):
        super().__init__()
        self.cloud_weight = cloud_weight
        self.ssim_weight = ssim_weight

    def forward(
        self,
        pred: torch.Tensor,
        target: torch.Tensor,
        cloud_mask: Optional[torch.Tensor] = None,
    ) -> torch.Tensor:
        if cloud_mask is not None and self.cloud_weight > 0.0:
            # Broadcast mask if needed
            if cloud_mask.shape[1] != pred.shape[1]:
                mask = cloud_mask.expand_as(pred)
            else:
                mask = cloud_mask

            l1_diff = torch.abs(pred - target)
            mask_sum = mask.sum()
            inv_mask_sum = (1.0 - mask).sum()

            if mask_sum > 0 and inv_mask_sum > 0:
                loss_cloud = (l1_diff * mask).sum() / (mask_sum + 1e-8)
                loss_clear = (l1_diff * (1.0 - mask)).sum() / (inv_mask_sum + 1e-8)
                l1_loss = self.cloud_weight * loss_cloud + (1.0 - self.cloud_weight) * loss_clear
            else:
                l1_loss = l1_diff.mean()
        else:
            l1_loss = F.l1_loss(pred, target)

        if self.ssim_weight > 0.0:
            ssim_val = ssim(pred, target)
            loss_ssim = 1.0 - ssim_val
            total_loss = (1.0 - self.ssim_weight) * l1_loss + self.ssim_weight * loss_ssim
        else:
            total_loss = l1_loss

        return total_loss
