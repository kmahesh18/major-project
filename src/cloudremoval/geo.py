"""Geospatial utilities for common grid definition, footprint intersection,
and phase-correlation registration measurement.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np

logger = logging.getLogger(__name__)

EPSILON = 1e-12
REGISTRATION_PEAK_THRESHOLD = 0.25


@dataclass(frozen=True)
class CommonGrid:
    """Definition of a common raster grid for multimodal alignment."""

    crs: str
    left: float
    bottom: float
    right: float
    top: float
    resolution_x: float
    resolution_y: float
    width: int
    height: int

    @property
    def bounds(self) -> Tuple[float, float, float, float]:
        return (self.left, self.bottom, self.right, self.top)

    @property
    def transform(self) -> Tuple[float, float, float, float, float, float]:
        return (
            self.resolution_x,
            0.0,
            self.left,
            0.0,
            -self.resolution_y,
            self.top,
        )


@dataclass(frozen=True)
class RegistrationResult:
    """Outcome of phase-correlation translation measurement."""

    dy_pixels: Optional[int]
    dx_pixels: Optional[int]
    peak_correlation: Optional[float]
    confidence_pass: bool
    status: str
    shift_meters: Optional[Tuple[float, float]] = None


def intersect_bounds(
    b1: Tuple[float, float, float, float],
    b2: Tuple[float, float, float, float],
) -> Optional[Tuple[float, float, float, float]]:
    """Compute rectangular intersection of two bounding boxes (left, bottom, right, top)."""
    l1, b1_val, r1, t1 = b1
    l2, b2_val, r2, t2 = b2

    left = max(l1, l2)
    bottom = max(b1_val, b2_val)
    right = min(r1, r2)
    top = min(t1, t2)

    if left >= right or bottom >= top:
        return None
    return (left, bottom, right, top)


def create_common_grid(
    intersection_bounds: Tuple[float, float, float, float],
    crs: str,
    resolution: float = 5.0,
) -> CommonGrid:
    """Create a regular grid snapped to integer multiples of resolution."""
    left, bottom, right, top = intersection_bounds

    # Snap bounds to resolution
    snapped_left = np.floor(left / resolution) * resolution
    snapped_right = np.ceil(right / resolution) * resolution
    snapped_bottom = np.floor(bottom / resolution) * resolution
    snapped_top = np.ceil(top / resolution) * resolution

    width = int(round((snapped_right - snapped_left) / resolution))
    height = int(round((snapped_top - snapped_bottom) / resolution))

    return CommonGrid(
        crs=crs,
        left=float(snapped_left),
        bottom=float(snapped_bottom),
        right=float(snapped_right),
        top=float(snapped_top),
        resolution_x=float(resolution),
        resolution_y=float(resolution),
        width=width,
        height=height,
    )


def measure_phase_correlation(
    reference: np.ndarray,
    moving: np.ndarray,
    max_shift_pixels: Optional[int] = None,
    threshold: float = REGISTRATION_PEAK_THRESHOLD,
    pixel_size_m: float = 5.0,
) -> RegistrationResult:
    """Estimate integer translation shift and peak correlation via 2D FFT phase correlation.
    
    A peak below `threshold` (default 0.25) indicates poor or unverified registration.
    """
    ref = np.asarray(reference, dtype=np.float64)
    mov = np.asarray(moving, dtype=np.float64)

    if ref.ndim != 2 or mov.ndim != 2:
        raise ValueError(f"Arrays must be 2D, got ref={ref.shape}, mov={mov.shape}")
    if ref.shape != mov.shape:
        raise ValueError(f"Array shapes must match: ref={ref.shape} vs mov={mov.shape}")
    if min(ref.shape) < 4 or not np.isfinite(ref).all() or not np.isfinite(mov).all():
        raise ValueError("Registration needs finite arrays of at least 4x4 pixels")

    ref_std = float(np.std(ref))
    mov_std = float(np.std(mov))
    if ref_std <= EPSILON or mov_std <= EPSILON:
        return RegistrationResult(
            dy_pixels=None,
            dx_pixels=None,
            peak_correlation=None,
            confidence_pass=False,
            status="degenerate_zero_variance",
        )

    # Apply 2D Hann window to mitigate spectral edge artifacts
    h, w = ref.shape
    window = np.outer(np.hanning(h), np.hanning(w))

    ref_fft = np.fft.fft2((ref - np.mean(ref)) * window)
    mov_fft = np.fft.fft2((mov - np.mean(mov)) * window)

    cross_power = ref_fft * np.conj(mov_fft)
    mag = np.abs(cross_power)
    correlation = np.fft.ifft2(cross_power / np.maximum(mag, EPSILON)).real

    peak_idx = np.unravel_index(np.argmax(correlation), correlation.shape)
    dy, dx = int(peak_idx[0]), int(peak_idx[1])

    if dy > h // 2:
        dy -= h
    if dx > w // 2:
        dx -= w

    # ref * conj(moving) already yields the correction to apply to moving.
    peak = float(correlation[peak_idx])

    if max_shift_pixels is not None and (abs(dy) > max_shift_pixels or abs(dx) > max_shift_pixels):
        return RegistrationResult(
            dy_pixels=None,
            dx_pixels=None,
            peak_correlation=peak,
            confidence_pass=False,
            status="shift_exceeds_max_bound",
            shift_meters=None,
        )

    confidence = peak >= threshold
    status = "translation_estimated" if confidence else "unreliable_correlation_below_threshold"

    return RegistrationResult(
        dy_pixels=dy,
        dx_pixels=dx,
        peak_correlation=peak,
        confidence_pass=confidence,
        status=status,
        shift_meters=(dy * pixel_size_m, dx * pixel_size_m),
    )
