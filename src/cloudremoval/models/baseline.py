"""Residual U-Net baseline model for optical-only and multimodal cloud removal."""

from __future__ import annotations

from typing import Optional

import torch
import torch.nn as nn
import torch.nn.functional as F


class ResidualBlock(nn.Module):
    """Double convolution block with a residual shortcut."""

    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.conv1 = nn.Conv2d(in_channels, out_channels, kernel_size=3, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(out_channels)
        self.act1 = nn.GELU()

        self.conv2 = nn.Conv2d(out_channels, out_channels, kernel_size=3, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(out_channels)
        self.act2 = nn.GELU()

        if in_channels != out_channels:
            self.shortcut = nn.Sequential(
                nn.Conv2d(in_channels, out_channels, kernel_size=1, bias=False),
                nn.BatchNorm2d(out_channels),
            )
        else:
            self.shortcut = nn.Identity()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        res = self.shortcut(x)
        out = self.act1(self.bn1(self.conv1(x)))
        out = self.bn2(self.conv2(out))
        return self.act2(out + res)


class ResidualUNet(nn.Module):
    """Residual U-Net for satellite image cloud removal.
    
    Can operate in:
    1. Optical-only mode: optical (3) + mask (1) -> 4 input channels
    2. SAR-augmented mode: optical (3) + mask (1) + SAR (2) -> 6 input channels
    3. Full multimodal mode: optical (3) + mask (1) + SAR (2) + history (3) -> 9 channels
    
    Predicts residual delta: output = clamp(optical + delta, 0, 1) to naturally
    preserve clear background pixels.
    """

    def __init__(
        self,
        optical_channels: int = 3,
        use_cloud_mask: bool = True,
        use_sar: bool = False,
        sar_channels: int = 2,
        use_history: bool = False,
        history_channels: int = 3,
        base_features: int = 32,
    ):
        super().__init__()
        self.optical_channels = optical_channels
        self.use_cloud_mask = use_cloud_mask
        self.use_sar = use_sar
        self.use_history = use_history

        # Compute total input channels
        in_channels = optical_channels
        if use_cloud_mask:
            in_channels += 1
        if use_sar:
            in_channels += sar_channels
        if use_history:
            in_channels += history_channels

        self.in_channels = in_channels

        # Encoder
        self.enc1 = ResidualBlock(in_channels, base_features)
        self.pool1 = nn.MaxPool2d(2)

        self.enc2 = ResidualBlock(base_features, base_features * 2)
        self.pool2 = nn.MaxPool2d(2)

        self.enc3 = ResidualBlock(base_features * 2, base_features * 4)
        self.pool3 = nn.MaxPool2d(2)

        # Bottleneck
        self.bottleneck = ResidualBlock(base_features * 4, base_features * 8)

        # Decoder
        self.up3 = nn.ConvTranspose2d(base_features * 8, base_features * 4, kernel_size=2, stride=2)
        self.dec3 = ResidualBlock(base_features * 8, base_features * 4)

        self.up2 = nn.ConvTranspose2d(base_features * 4, base_features * 2, kernel_size=2, stride=2)
        self.dec2 = ResidualBlock(base_features * 4, base_features * 2)

        self.up1 = nn.ConvTranspose2d(base_features * 2, base_features, kernel_size=2, stride=2)
        self.dec1 = ResidualBlock(base_features * 2, base_features)

        # Output projection for delta
        self.out_conv = nn.Conv2d(base_features, optical_channels, kernel_size=3, padding=1)

    def forward(
        self,
        optical: torch.Tensor,
        cloud_mask: Optional[torch.Tensor] = None,
        sar: Optional[torch.Tensor] = None,
        history: Optional[torch.Tensor] = None,
    ) -> torch.Tensor:
        inputs = [optical]
        if self.use_cloud_mask:
            if cloud_mask is None:
                raise ValueError("cloud_mask is required when use_cloud_mask=True")
            inputs.append(cloud_mask)
        if self.use_sar:
            if sar is None:
                raise ValueError("sar is required when use_sar=True")
            inputs.append(sar)
        if self.use_history:
            if history is None:
                raise ValueError("history is required when use_history=True")
            inputs.append(history)

        x = torch.cat(inputs, dim=1)

        # Encoder with skip connections
        e1 = self.enc1(x)
        e2 = self.enc2(self.pool1(e1))
        e3 = self.enc3(self.pool2(e2))

        b = self.bottleneck(self.pool3(e3))

        # Decoder
        d3 = self.dec3(torch.cat([self.up3(b), e3], dim=1))
        d2 = self.dec2(torch.cat([self.up2(d3), e2], dim=1))
        d1 = self.dec1(torch.cat([self.up1(d2), e1], dim=1))

        delta = self.out_conv(d1)
        # Global residual: predict clear optical by adjusting cloudy input
        out = torch.clamp(optical + delta, 0.0, 1.0)
        return out
