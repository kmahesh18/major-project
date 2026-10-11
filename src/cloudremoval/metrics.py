"""Evaluation metrics for cloud removal and optical reconstruction."""

from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import torch


def compute_metrics(
    pred: torch.Tensor,
    target: torch.Tensor,
    cloud_mask: Optional[torch.Tensor] = None,
    max_val: float = 1.0,
) -> Dict[str, float]:
    """Compute comprehensive reconstruction metrics: MAE, RMSE, PSNR, SAM, and masked region variants."""
    with torch.no_grad():
        p = pred.detach().cpu().float()
        t = target.detach().cpu().float()

        # Global metrics
        mae = float(torch.mean(torch.abs(p - t)))
        mse = float(torch.mean((p - t) ** 2))
        rmse = float(np.sqrt(max(mse, 1e-12)))
        psnr = float(10.0 * np.log10((max_val**2) / max(mse, 1e-12)))

        # Spectral Angle Mapper (SAM) across channels
        # p, t shape [B, C, H, W]
        dot_product = (p * t).sum(dim=1)
        norm_p = torch.norm(p, dim=1)
        norm_t = torch.norm(t, dim=1)
        denom = torch.clamp(norm_p * norm_t, min=1e-8)
        cos_theta = torch.clamp(dot_product / denom, -1.0, 1.0)
        sam_rad = torch.acos(cos_theta).mean()
        sam_deg = float(sam_rad * (180.0 / np.pi))

        metrics: Dict[str, float] = {
            "mae": round(mae, 5),
            "rmse": round(rmse, 5),
            "psnr": round(psnr, 2),
            "sam_deg": round(sam_deg, 2),
        }

        # Masked region metrics
        if cloud_mask is not None:
            m = cloud_mask.detach().cpu().float()
            if m.shape[1] != p.shape[1]:
                m = m.expand_as(p)

            cloud_pixels = m > 0.5
            clear_pixels = m <= 0.5

            if cloud_pixels.any():
                mae_cloud = float(torch.abs(p[cloud_pixels] - t[cloud_pixels]).mean())
                mse_cloud = float(((p[cloud_pixels] - t[cloud_pixels]) ** 2).mean())
                psnr_cloud = float(10.0 * np.log10((max_val**2) / max(mse_cloud, 1e-12)))
                metrics["mae_cloud"] = round(mae_cloud, 5)
                metrics["psnr_cloud"] = round(psnr_cloud, 2)

            if clear_pixels.any():
                mae_clear = float(torch.abs(p[clear_pixels] - t[clear_pixels]).mean())
                mse_clear = float(((p[clear_pixels] - t[clear_pixels]) ** 2).mean())
                psnr_clear = float(10.0 * np.log10((max_val**2) / max(mse_clear, 1e-12)))
                metrics["mae_clear"] = round(mae_clear, 5)
                metrics["psnr_clear"] = round(psnr_clear, 2)

        return metrics
