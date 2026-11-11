# SAR–Optical Compatibility Report: Cross-Modal Alignment & Multimodal Fusion Opportunities

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Date:** October 13, 2026  
**Status:** COMPLETE — All 24 SAR–Optical Combinations Evaluated; 100% Spatial Containment Established in Assam  
**Underlying Data:** `data/liss4-cloud-removal-data/qc/sar_optical_compatibility.json`

---

## 1. Executive Summary

A critical objective of this project is exploring multimodal SAR–optical fusion for cloud removal. While optical sensors cannot penetrate cloud cover, C-band Synthetic Aperture Radar (SAR) signals penetrate clouds, rain, and haze unimpeded, providing all-weather observations of surface dielectric properties, geometry, and roughness.

This report evaluates the cross-modal geometric compatibility, temporal alignment, radiometric calibration, and spatial containment between the **3 extracted EOS-04 SAR Level-2B products** and the **8 extracted Resourcesat-2A LISS-IV optical scenes**.

```
SAR–Optical Multimodal Metric Card:
├── Evaluated Cross-Modal Combinations: 24 pairings (3 SAR × 8 Optical)
├── Spatial Overlap in Assam Kaziranga: 100.0% of LISS-IV optical footprint contained within SAR swath
├── Grid Coordinate Systems:            Both in UTM Zone 46N (EPSG:32646)
├── Spatial Resolution Gap:             SAR at 10.0 m (MRS) vs. Optical at 5.0 m (LISS-IV) -> 2:1 ratio
├── Near-Coincident Multimodal Pairs:   3 pairs with temporal baseline ≤ 12 days
│   ├── Pair A: SAR 11-DEC-2024 <-> Optical 06-DEC-2024 (Δt = 5 days) — VIABLE
│   ├── Pair B: SAR 13-OCT-2023 <-> Optical 01-OCT-2023 (Δt = 12 days) — VIABLE
│   └── Pair C: SAR 22-MAY-2026 <-> Optical 18-MAY-2026 (Δt = 4 days) — VIABLE
└── Primary Validation Target Gap:      SAR 11-DEC-2024 <-> Optical 19-OCT-2024 (Δt = 53 days) — MARGINAL
```

---

## 2. Spatial Footprint & Geographic Containment Audit

All 3 EOS-04 SAR products were acquired in Medium Resolution ScanSAR (MRS) mode over the Assam Kaziranga Floodplain along descending passes. Both LISS-IV and EOS-04 products are projected natively onto the WGS 84 / UTM Zone 46N coordinate reference system (`EPSG:32646`).

### 2.1 Bounding Box Coordinates (UTM Zone 46N in Meters)

| Sensor & Scene ID | Min X (Easting) | Max X (Easting) | Min Y (Northing) | Max Y (Northing) | Total Area ($\text{km}^2$) |
|---|---|---|---|---|---|
| **EOS-04 SAR** (`11DEC2024`) | $360,000\text{ m}$ | $549,018\text{ m}$ | $2,811,582\text{ m}$ | $2,998,800\text{ m}$ | $\approx 35,385\text{ km}^2$ |
| **EOS-04 SAR** (`13OCT2023`) | $360,000\text{ m}$ | $549,018\text{ m}$ | $2,811,582\text{ m}$ | $2,998,800\text{ m}$ | $\approx 35,385\text{ km}^2$ |
| **EOS-04 SAR** (`22MAY2026`) | $360,000\text{ m}$ | $549,018\text{ m}$ | $2,809,782\text{ m}$ | $2,998,800\text{ m}$ | $\approx 35,725\text{ km}^2$ |
| **LISS-IV Optical** (`RAF06DEC2024`) | $448,150\text{ m}$ | $538,638\text{ m}$ | $2,884,567\text{ m}$ | $2,966,952\text{ m}$ | $\approx 7,458\text{ km}^2$ |
| **LISS-IV Optical** (`RAF19OCT2024`) | $448,058\text{ m}$ | $538,638\text{ m}$ | $2,884,567\text{ m}$ | $2,966,952\text{ m}$ | $\approx 7,466\text{ km}^2$ |

### 2.2 Mathematical Proof of Spatial Containment
$$\begin{aligned}
X_{min}^{SAR} (360,000) &\le X_{min}^{OPT} (448,058) \\
X_{max}^{SAR} (549,018) &\ge X_{max}^{OPT} (538,638) \\
Y_{min}^{SAR} (2,811,582) &\le Y_{min}^{OPT} (2,884,567) \\
Y_{max}^{SAR} (2,998,800) &\ge Y_{max}^{OPT} (2,966,952)
\end{aligned}$$

Because every corner of the LISS-IV optical sub-scene falls strictly inside the spatial bounds of the SAR swath:
$$\text{SpatialOverlap}(\text{Optical} \subset \text{SAR}) = \mathbf{100.0\%}$$
The optical sub-scene occupies approximately $21.07\%$ of the broader SAR ScanSAR coverage area, meaning every optical pixel in the Assam Kaziranga corpus has an exact spatial SAR counterpart on all 3 SAR acquisition dates.

---

## 3. Combinatorial SAR–Optical Evaluation (24 Pairs)

Every SAR archive was evaluated against all 8 optical scenes across both geographic areas.

| SAR Scene ID | Optical Scene ID | Region | $\Delta t$ (days) | Optical Overlap | SAR Overlap | Multimodal Disposition |
|---|---|---|---|---|---|---|
| `E04_SAR_11DEC2024` | `RAF06DEC2024` | Assam | **5** | **100.0%** | 21.07% | **VIABLE_MULTIMODAL_OPPORTUNITY** |
| `E04_SAR_11DEC2024` | `RAF19OCT2024` | Assam | **53** | **100.0%** | 21.09% | **MARGINAL_DIAGNOSTIC** (Sub-optimal gap) |
| `E04_SAR_11DEC2024` | `RAF01OCT2023` | Assam | 437 | 100.0% | 21.02% | `INCOMPATIBLE` (Excessive temporal gap) |
| `E04_SAR_11DEC2024` | `RAF18MAY2026` | Assam | 523 | 100.0% | 21.08% | `INCOMPATIBLE` (Excessive temporal gap) |
| `E04_SAR_11DEC2024` | Chilika Scenes (4) | Cross | 28 – 258 | 0.0% | 0.0% | `INCOMPATIBLE` (Different geographic regions) |
| `E04_SAR_13OCT2023` | `RAF01OCT2023` | Assam | **12** | **100.0%** | 21.02% | **VIABLE_MULTIMODAL_OPPORTUNITY** |
| `E04_SAR_13OCT2023` | `RAF06DEC2024` | Assam | 420 | 100.0% | 21.07% | `INCOMPATIBLE` (Excessive temporal gap) |
| `E04_SAR_13OCT2023` | `RAF19OCT2024` | Assam | 372 | 100.0% | 21.09% | `INCOMPATIBLE` (Excessive temporal gap) |
| `E04_SAR_13OCT2023` | `RAF18MAY2026` | Assam | 948 | 100.0% | 21.08% | `INCOMPATIBLE` (Excessive temporal gap) |
| `E04_SAR_13OCT2023` | Chilika Scenes (4) | Cross | 453 – 683 | 0.0% | 0.0% | `INCOMPATIBLE` (Different geographic regions) |
| `E04_SAR_22MAY2026` | `RAF18MAY2026` | Assam | **4** | **100.0%** | 20.88% | **VIABLE_MULTIMODAL_OPPORTUNITY** |
| `E04_SAR_22MAY2026` | `RAF06DEC2024` | Assam | 532 | 100.0% | 20.87% | `INCOMPATIBLE` (Excessive temporal gap) |
| `E04_SAR_22MAY2026` | `RAF19OCT2024` | Assam | 580 | 100.0% | 20.89% | `INCOMPATIBLE` (Excessive temporal gap) |
| `E04_SAR_22MAY2026` | `RAF01OCT2023` | Assam | 964 | 100.0% | 20.82% | `INCOMPATIBLE` (Excessive temporal gap) |
| `E04_SAR_22MAY2026` | Chilika Scenes (4) | Cross | 269 – 499 | 0.0% | 0.0% | `INCOMPATIBLE` (Different geographic regions) |

---

## 4. Radiometric Calibration & Scientific Processing Formulation

EOS-04 Level-2B products provide detected amplitude digital numbers ($DN$) stored as 16-bit unsigned integers. To feed these rasters into physical or learned models, they must be converted to physical radar backscatter.

### 4.1 Physical Backscatter Conversion Formula
From `EOS_04_Data_Products_Format_Document.txt` (Level-2B Processor Formulation):
$$\sigma^0\text{ [linear]} = \frac{DN^2}{K_{linear}} \cdot \sin(\theta_{LIA})$$

Expressed in decibels ($\text{dB}$):
$$\sigma^0\text{ [dB]} = 20 \log_{10}(DN) - K_{dB} + 10 \log_{10}(\sin(\theta_{LIA}))$$

Where:
- $DN$: Unsigned 16-bit raster value from `imagery_HH.tif` or `imagery_HV.tif`.
- $K_{dB} \approx 50.0\text{ dB}$: Nominal calibration constant recorded in processor metadata sidecars.
- $\theta_{LIA}$: Local Incidence Angle in degrees, extracted from the co-registered `_lia.tif` raster layer ($20^\circ \le \theta_{LIA} \le 50^\circ$).
- Valid swath mask: Pixels where `_mask.tif == 0` or $DN == 0$ represent NoData borders and must be masked as invalid.

### 4.2 Cross-Polarization Ratio
$$\text{Ratio}\text{ [dB]} = \sigma^0_{HH}\text{ [dB]} - \sigma^0_{HV}\text{ [dB]}$$
This ratio provides robust discrimination between volumetric scattering (vegetation canopy where cross-polarization is high) and specular surface scattering (calm water or bare silt where HH dominates and HV is near the noise floor).

---

## 5. Geometric Alignment & Grid Resampling Strategy

Because LISS-IV is sampled at $5.0\text{ m}$ pixel resolution and EOS-04 MRS is sampled at $10.0\text{ m}$ pixel resolution:

```
Spatial Resolution Hierarchy:
Optical LISS-IV:  [ 5.0 m x 5.0 m ] -> Matrix Size: 16,480 x 18,100
SAR EOS-04 MRS:   [ 10.0 m x 10.0 m ] -> Matrix Size: 18,722 x 18,902 (Swath-wide)
```

### 5.1 Harmonized Grid Options
1. **Target Optical Grid Super-Sampling (Recommended for Training):**
   - Resample the cropped SAR bounding box to the optical $5.0\text{ m}$ grid using **bilinear interpolation** for continuous backscatter rasters ($\sigma^0$) and **nearest-neighbor** for the valid mask.
   - Preserves native optical high-frequency textures while providing continuous SAR dielectric prior channels.
2. **Coarse Common Grid ($10.0\text{ m}$):**
   - Downsample optical $5.0\text{ m}$ to $10.0\text{ m}$ via area averaging. Useful for baseline resolution-matched experiments.

---

## 6. Scientific Protocol for Multimodal Model Conditioning

In accordance with our core non-negotiable rules:
> *“Use explicit modality flags; missing SAR/history must not be silently replaced with fabricated tensors.”*

When developing the multimodal diffusion architecture:
1. **Conditioning Channels:** The conditioning tensor will accept $[\text{Optical Cloudy (3ch)}, \text{Cloud Mask (1ch)}, \text{SAR HH (1ch)}, \text{SAR HV (1ch)}]$.
2. **Explicit Presence Indicator:** A binary modality presence vector $\mathbf{m} = [m_{opt}, m_{sar}] \in \{0, 1\}^2$ must accompany every patch batch.
3. **Dropout & Null Conditioning:** During training, randomly zero the SAR channels with probability $p = 0.2$ and set $m_{sar} = 0$, conditioning the model on learned null embeddings. This ensures the framework gracefully degrades to optical-only inference when SAR is unavailable, without fabricating false microwave signatures.
