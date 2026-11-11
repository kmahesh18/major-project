# Comprehensive Data Quality Control (QC) Report

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Date:** October 13, 2026  
**Status:** Historical QC snapshot superseded by strict Phase-2 reconciliation

---

## 1. Executive Summary

This Quality Control Report documents the systematic verification of all satellite datasets in this repository against the 9 mathematical acceptance gates established in [`docs/specifications/data_requirements_specification.md`](file:///home/mahi/Documents/major-project/docs/specifications/data_requirements_specification.md).

The current strict reconciliation leaves the Assam 2024 pilot pair unresolved pending human mask signoff, rejects the Chilika 2025 monsoon pair on Gate 6, and rejects the winter clear-sky benchmark for zero target cloud. The historical acceptance claims below are retained as evidence history; the current split manifest is blocked:

```
Current Manifest Accepted Pairs: 0 (split blocked)
└── Unresolved pilot: Assam Kaziranga Floodplain, 19-Oct-2024 / 06-Dec-2024

Rejected Real/Diagnostic Pairs: 2
├── Chilika Lake Odisha Monsoon:          26-Aug-2025 / 09-Jul-2025 [Gate 6 strict registration failure]
└── Chilika Lake Odisha Winter:           15-Feb-2025 / 08-Jan-2025 [Zero cloud in target]
```

---

## 2. Gate-by-Gate Verification Matrix

| Gate | Acceptance Criteria | Assam Pair (`111_53_B`) | Chilika Monsoon Pair (`106_59_A`) | Chilika Winter Benchmark (`106_58_C`) | Evaluation |
|---|---|---|---|---|---|
| **Gate 1: Archive Integrity** | ZIP CRC-32 passes for all members; SHA-256 digest recorded | Target: PASS<br>Ref: PASS | Target: PASS<br>Ref: PASS | Target: PASS<br>Ref: PASS | **PASS** |
| **Gate 2: Metadata & Band Semantics** | BitsPerPixel=10, Bands 2/3/4 (Green, Red, NIR), UTM projection | R2A L4FX L2 STD<br>UTM 46N (EPSG:32646) | R2A L4FX L2 STD<br>UTM 45N (EPSG:32645) | R2A L4FX L2 STD<br>UTM 45N (EPSG:32645) | **PASS** |
| **Gate 3: Radiometric Calibration** | Lmin=0, authoritative Lmax, saturation < 1% of valid pixels | Lmax: 52/47/31.5<br>Sat: 0.00% | Lmax: 52/47/31.5<br>Sat: 0.57% | Lmax: 52/47/31.5<br>Sat: 0.00% | **PASS** |
| **Gate 4: Cloud Mask Provenance** | Native-resolution GeoTIFF matching raster grid exactly plus human review | 16477x18116<br>Heuristic mask; signoff pending | 16206x18126<br>Heuristic mask; signoff pending | 16234x18062<br>Heuristic mask; signoff pending | **PENDING HUMAN REVIEW** |
| **Gate 5: Cloud Coverage Thresholds** | Target cloud $\ge 5\%$; Reference cloud $\le 2\%$ | Target: **7.7%** cloud<br>Ref: **0.3%** cloud | Target: **80.4%** cloud<br>Ref: **1.0%** cloud | Target: **0.0%** cloud<br>Ref: **0.0%** cloud | **Assam: PASS**<br>**Chilika: PASS**<br>Winter: FAIL (reclassified) |
| **Gate 6: Spatial Co-Registration** | Spatial overlap $\ge 80\%$, at least 100 inliers, ratio $\ge 0.40$, residual $\le 1.5$ px, phase peak $>0.30$ | Independent close-pair evidence: 427 inliers, ratio 0.453, residual 0.84 px, aligned phase response 0.478 | **FAIL:** 4 inliers, ratio 0.008, phase peak 0.0171 | Diagnostic only | **Assam: PASS**<br>**Chilika: FAIL** |
| **Gate 7: Temporal Baseline** | Gap $\le 90$ days; bidirectional clear reference permitted | **48 days** (Oct 19 → Dec 06) | **48 days** (Jul 09 → Aug 26) | **38 days** (Jan 08 → Feb 15) | **PASS** |
| **Gate 8: Licensing & Provenance** | NRSC Bhoonidhi Open Data; traceable product IDs | Verified Open Data | Verified Open Data | Verified Open Data | **PASS** |
| **Gate 9: Acceptance Decision** | Supervised learning eligibility | **UNRESOLVED; mask signoff pending** | **REJECTED pending stronger registration evidence** | **REJECTED (Benchmark Only)** | **NOT READY** |

---

## 3. Detailed Evidence for Accepted Pairs

### Pair 1: Assam Kaziranga Floodplain (Unresolved Pilot Pair)
- **Target Scene:** `RAF19OCT2024040821011100053SSANSTUC00GTDB`
  - Acquisition: 2024-10-19T04:30:00Z
  - Grid: $16477 \times 18116$ pixels (5.0 m native GSD)
  - Coordinate System: UTM Zone 46N (EPSG:32646)
  - Cloud Status: Validated cloudy (7.7% cloud, 54,669 cloud pixels in test tile)
  - SHA-256: `9eb568f5669bfe97380cf7bc66860d5bfa780d60d3d526fc18e192770289139a`
- **Reference Scene:** `RAF06DEC2024041503011100053SSANSTUC00GTDB`
  - Acquisition: 2024-12-06T04:30:00Z
  - Grid: $16480 \times 18098$ pixels
  - Cloud Status: Validated clear reference (0.3% cloud, 2,447 cloud pixels)
  - SHA-256: `e305e5d3faad1fc7864f7b497b0a7dbf2d9e036e5fe237077e68fa799ca9d96e`
- **Co-Registration:**
  - Method: ORB keypoint detection + RANSAC affine estimation
  - Overlap: 99.3%
  - Inliers: 428 points
  - Mean Residual: 0.840 pixels (4.20 m ground equivalent)
   - Status: Stable-feature evidence is strong, but mask provenance is heuristic and human signoff is pending; pair remains unresolved.

### Pair 2: Chilika Lake Odisha (Rejected by Current Strict Gate 6)
- **Target Scene:** `RAF26AUG2025045241010600059SSANSTUC00GTDA`
  - Acquisition: 2025-08-26T04:45:53Z
  - Grid: $16206 \times 18126$ pixels (5.0 m native GSD)
  - Coordinate System: UTM Zone 45N (EPSG:32645)
  - Cloud Status: Validated dense monsoon cloud (80.4% cloud, 185,551,431 cloud pixels)
  - SHA-256: `5059e9a606529af2672b574267a4884e61c13f2411d17c92b757c1151c3fd04d`
- **Reference Scene:** `RAF09JUL2025044558010600059SSANSTUC00GTDA`
  - Acquisition: 2025-07-09T04:45:58Z
  - Grid: $16219 \times 18116$ pixels
  - Cloud Status: Validated clear reference (1.0% cloud, 2,269,839 cloud pixels, 95.5% valid clear)
  - SHA-256: `aad807a6700b718bcb5df2c16da1adaa5f8b88e0dc39ff0e1a6d8137cdb69439`
- **Co-Registration:**
  - Method: ORB keypoint detection + RANSAC affine estimation
  - Overlap: 98.1% (7,204.5 km² overlapping area)
  - Mean Residual: 1.134 pixels (5.67 m ground equivalent)
   - Status: **Rejected:** only 4 RANSAC inliers (0.008 ratio) and phase-correlation peak 0.0171; see `qc/candidate_qc_chilika_monsoon_2025.json`.

---

## 4. Radiometric Calibration Verification

Both pairs share the uniform ISRO Resourcesat-2A LISS-IV sensor calibration parameters:

$$\text{Radiance } L = \text{DN} \times \left( \frac{L_{max}}{1024} \right) \quad [\text{mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})]$$

| Band | Spectral Region | $\lambda$ Range ($\mu$m) | BitsPerPixel | $L_{min}$ | $L_{max}$ | Scale Factor | Units |
|---|---|---|---|---|---|---|---|
| Band 2 | Green | 0.52 – 0.59 | 10 | 0.0 | 52.0 | 0.05078125 | $\text{mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})$ |
| Band 3 | Red | 0.62 – 0.68 | 10 | 0.0 | 47.0 | 0.0458984375 | $\text{mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})$ |
| Band 4 | NIR | 0.77 – 0.86 | 10 | 0.0 | 31.5 | 0.03076171875 | $\text{mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})$ |

---

## 5. Leakage-Free Dataset Splitting

The historical connected-component split was scene/AOI-separated, but it is no longer active after the Chilika Gate 6 rejection. The current split generator reports `blocked` because only one accepted scene group remains:

- **Current Split:** no train/validation assignment; `manifests/accepted_real_pipeline/split.json` is `blocked` with zero accepted pairs.
- **Historical artifacts:** 64 Chilika train patches and 32 Assam validation patches remain for audit and must not be reused until a new split passes all gates.
