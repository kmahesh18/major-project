"""Streaming, valid-target-only reconstruction metrics with JSON-safe results."""
from __future__ import annotations

import math
from typing import Any

import torch

from cloudremoval.losses import binary_pixel_mask, ssim_components, valid_reconstruction


def metric_definitions() -> dict[str, dict[str, Any]]:
    return {
        "mae": {"description": "Absolute error summed over valid scalar values / valid scalar count.",
                "direction": "lower_is_better"},
        "rmse": {"description": "Square root of pooled valid-pixel mean squared error.",
                 "direction": "lower_is_better"},
        "psnr": {"description": "10 log10(data_range^2 / pooled MSE); default data_range=1.",
                 "perfect_reconstruction": "null with status positive_infinity_perfect_reconstruction",
                 "direction": "higher_is_better"},
        "ssim": {"description": "Gaussian 11x11, sigma=1.5, no padding; only wholly valid windows, averaged over channels/windows.",
                 "no_valid_window": None, "direction": "higher_is_better"},
        "sam_deg": {"description": "Opt-in mean angle in degrees over nonzero valid spectral vectors.",
                    "requirement": "Verified band identity and comparable calibrated values, not per-band shifted normalization.",
                    "direction": "lower_is_better"},
        "cloud_fraction": {"description": "Cloud-labelled valid pixels / all valid pixels."},
        "aggregation": {"description": "Pooled pixel/window sums, independent of batch size; no averaging of rounded batch metrics."},
        "accuracy": {"reported": False, "reason": "Continuous-image regression is not classification."},
    }


def _psnr(mse: float | None, data_range: float) -> tuple[float | None, str]:
    if mse is None:
        return None, "no_valid_pixels"
    if mse == 0:
        return None, "positive_infinity_perfect_reconstruction"
    return round(10 * math.log10(data_range**2 / mse), 4), "finite"


def _angles(pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    p = pred.permute(0, 2, 3, 1)[mask[:, 0]]
    t = target.permute(0, 2, 3, 1)[mask[:, 0]]
    pn, tn = torch.linalg.vector_norm(p, dim=1), torch.linalg.vector_norm(t, dim=1)
    keep = (pn > 0) & (tn > 0)
    cosine = (p[keep] * t[keep]).sum(dim=1) / (pn[keep] * tn[keep])
    return torch.rad2deg(torch.acos(cosine.clamp(-1, 1)))


class MetricAccumulator:
    """Bounded-memory pooled evaluation; SAM is disabled unless explicitly justified."""

    def __init__(self, max_val: float = 1.0, *, compute_sam: bool = False):
        if not math.isfinite(max_val) or max_val <= 0:
            raise ValueError("Metric data range must be positive and finite")
        self.max_val, self.compute_sam = max_val, compute_sam
        self.regions: dict[str, dict[str, float | int]] = {}
        self.bands: list[dict[str, float | int]] = []
        self.ssim_sum, self.ssim_count = 0.0, 0
        self.has_cloud: bool | None = None

    def _add(self, totals: dict, p, t, mask, *, spectral: bool = False) -> None:
        values = (p - t)[mask.expand_as(p)]
        for key, value in (("absolute", float(values.abs().sum())), ("squared", float(values.square().sum())),
                           ("count", values.numel()), ("pixels", int(mask.sum()))):
            totals[key] = totals.get(key, 0) + value
        if spectral and self.compute_sam and p.shape[1] > 1:
            angles = _angles(p, t, mask)
            totals["angle_sum"] = totals.get("angle_sum", 0.0) + float(angles.sum())
            totals["angle_count"] = totals.get("angle_count", 0) + angles.numel()

    @torch.no_grad()
    def update(self, pred, target, cloud_mask=None, valid_mask=None) -> None:
        p, t, valid = valid_reconstruction(pred.detach().cpu().double(), target.detach().cpu().double(),
                                            None if valid_mask is None else valid_mask.detach().cpu())
        has_cloud = cloud_mask is not None
        if self.has_cloud is not None and self.has_cloud != has_cloud:
            raise ValueError("All metric batches must use the same cloud-mask contract")
        if self.bands and len(self.bands) != p.shape[1]:
            raise ValueError("Band count changed between metric batches")
        cloud = binary_pixel_mask(cloud_mask.detach().cpu(), p, "cloud_mask") if has_cloud else None
        self.has_cloud = has_cloud
        self._add(self.regions.setdefault("", {}), p, t, valid, spectral=True)
        if cloud is not None:
            self._add(self.regions.setdefault("cloud", {}), p, t, valid & cloud, spectral=True)
            self._add(self.regions.setdefault("clear", {}), p, t, valid & ~cloud, spectral=True)
        if not self.bands:
            self.bands = [{} for _ in range(p.shape[1])]
        for band, totals in enumerate(self.bands):
            self._add(totals, p[:, band:band+1], t[:, band:band+1], valid)
        total, count = ssim_components(p, t, valid, data_range=self.max_val)
        self.ssim_sum += float(total)
        self.ssim_count += count

    def _result(self, totals: dict, *, spectral: bool) -> dict:
        count = totals.get("count", 0)
        mse = totals["squared"] / count if count else None
        psnr, status = _psnr(mse, self.max_val)
        result = {
            "mae": round(totals["absolute"] / count, 6) if count else None,
            "rmse": round(math.sqrt(mse), 6) if mse is not None else None,
            "psnr": psnr, "psnr_status": status, "pixels": totals.get("pixels", 0),
        }
        if spectral:
            angle_count = totals.get("angle_count", 0)
            result["sam_deg"] = round(totals["angle_sum"] / angle_count, 4) if angle_count else None
            result["sam_pixels"] = angle_count
        return result

    def compute(self) -> dict[str, Any]:
        if not self.regions:
            raise ValueError("No metric batches supplied")
        result = self._result(self.regions[""], spectral=True)
        for name, totals in self.regions.items():
            if name:
                result.update({f"{key}_{name}": value for key, value in self._result(totals, spectral=True).items()})
        for band, totals in enumerate(self.bands):
            result.update({f"{key}_band_{band}": value for key, value in self._result(totals, spectral=False).items()})
        result.update(ssim=round(self.ssim_sum / self.ssim_count, 6) if self.ssim_count else None,
                      ssim_windows=self.ssim_count, data_range=self.max_val,
                      sam_status="requested_on_calibrated_spectral_values" if self.compute_sam else "not_requested_requires_spectral_evidence")
        if self.has_cloud:
            result["cloud_fraction"] = round(self.regions["cloud"]["pixels"] / result["pixels"], 6)
        return result


def compute_metrics(pred, target, cloud_mask=None, max_val=1.0, valid_mask=None, *, compute_sam=False) -> dict[str, Any]:
    accumulator = MetricAccumulator(max_val, compute_sam=compute_sam)
    accumulator.update(pred, target, cloud_mask, valid_mask)
    return accumulator.compute()
