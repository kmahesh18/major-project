# Assam Kaziranga Optical Pair: Comprehensive QC Verification Report

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Candidate Pair ID:** `assam_kaziranga_floodplain_RAF19OCT2024_RAF06DEC2024`  
**Target Scene:** `RAF19OCT2024040821011100053SSANSTUC00GTDB` (Cloudy Target)  
**Reference Scene:** `RAF06DEC2024041503011100053SSANSTUC00GTDB` (Clear Ground Truth)  
**Report Date:** October 13, 2026  
**Final QC Gate Evaluation:** **`UNRESOLVED` (Pending Human Mask Sign-off)**  
**Underlying Machine Receipt:** `data/liss4-cloud-removal-data/qc/sample_gate_report_oct_dec.json`

---

## 1. Executive Summary

This report establishes the complete quality-control verification of the primary Assam Kaziranga candidate pair against the 9 mathematical gates mandated in the project specification.

```
Assam Kaziranga Pair QC Ledger:
├── Archive Integrity (Gate 1):          PASS (Both CRC-32 tested OK; SHA-256 verified)
├── Metadata & Semantics (Gate 2):       PASS (10-bit integer, Bands 2/3/4, UTM Zone 46N)
├── Radiometric Calibration (Gate 3):    PASS (Authoritative Lmin=0, Lmax=52.0/47.0/31.5, Saturation 0.00%)
├── Cloud Mask Provenance (Gate 4):      PENDING_HUMAN_REVIEW (Full-res GeoTIFF exists; awaiting auditor signoff)
├── Cloud Coverage Thresholds (Gate 5):  PASS (Target: 7.74% cloud; Reference: 0.33% cloud; Ref valid under cloud: 99.29%)
├── Spatial Co-Registration (Gate 6):    PASS (427 RANSAC inliers, 0.453 ratio, 0.840 px residual, 99.3% overlap)
├── Temporal Baseline (Gate 7):          PASS (48 days gap; post-monsoon retreat window)
├── Licensing & Provenance (Gate 8):     PASS (Bhoonidhi Open Data; traceable path 111 row 53 sub B)
└── Overall Pair Disposition:            UNRESOLVED (Training Blocked until Human Sign-off Recorded)
```

---

## 2. Mathematical Gate Audit

### Gate 1: Archive Integrity
- **Target Archive:** `ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB.zip` (685,125,425 bytes)
  - SHA-256: `9eb568f5669bfe97380cf7bc66860d5bfa780d60d3d526fc18e192770289139a`
  - CRC-32 Test: All 12 member files passed internal CRC verification.
- **Reference Archive:** `ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB.zip` (591,620,569 bytes)
  - SHA-256: `e305e5d3faad1fc7864f7b497b0a7dbf2d9e036e5fe237077e68fa799ca9d96e`
  - CRC-32 Test: All 12 member files passed internal CRC verification.
- **Disposition:** **PASS**

---

### Gate 2: Product Metadata & Band Semantics
- **Sensor:** Resourcesat-2A (IRS-R2A) Linear Imaging Self-Scanner IV (LISS-IV / L4FX).
- **Processing Level:** Level-2 (Standard Geo-referenced product, cubic convolution resampling).
- **Bands Present:** Band 2 (Green, $0.52 - 0.59\text{ }\mu\text{m}$), Band 3 (Red, $0.62 - 0.68\text{ }\mu\text{m}$), Band 4 (NIR, $0.77 - 0.86\text{ }\mu\text{m}$).
- **Spatial Resolution:** Exactly $5.000\text{ m} \times 5.000\text{ m}$ pixel spacing.
- **Coordinate Reference System:** Projected onto WGS 84 / UTM Zone 46N (`EPSG:32646`).
- **Disposition:** **PASS**

---

### Gate 3: Physical Radiometric Calibration
- **Quantization:** 10-bit stored as 16-bit unsigned integer ($0 \le DN \le 1023$).
- **Conversion Equation to TOA Spectral Radiance:**
  $$L_i = DN_i \cdot \frac{L_{max, i}}{1024.0} \quad \left[\frac{\text{mW}}{\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m}}\right]$$
- **Sensor Coefficients:**
  - Band 2 (Green): $L_{min} = 0.0$, $L_{max} = 52.0$, Scale $= 0.05078125$
  - Band 3 (Red): $L_{min} = 0.0$, $L_{max} = 47.0$, Scale $= 0.0458984375$
  - Band 4 (NIR): $L_{min} = 0.0$, $L_{max} = 31.5$, Scale $= 0.03076171875$
- **Saturation Audit:** Pixels with $DN \ge 1020$ account for $0.0005\%$ of valid pixels ($< 1\%$ limit).
- **Disposition:** **PASS**

---

### Gate 4: Cloud Mask Provenance & Grid Alignment
- **Native Masks:** Full-resolution GeoTIFF masks exist on disk:
  - `data/liss4-cloud-removal-data/masks/RAF19OCT2024040821011100053SSANSTUC00GTDB.tif` ($16,477 \times 18,116$)
  - `data/liss4-cloud-removal-data/masks/RAF06DEC2024041503011100053SSANSTUC00GTDB.tif` ($16,480 \times 18,098$)
- **Grid Conformance:** Dimension, transform, and projection match Band 2/3/4 rasters exactly.
- **Classification Legend:** 0=Clear, 1=Cloud, 2=Shadow, 3=Haze, 4=Saturation, 5=NoData, 255=Unknown.
- **Provenance Status:** Generated via automated physical thresholding pipeline; **human auditor signoff is pending**.
- **Disposition:** **PENDING_HUMAN_REVIEW** (Blocks training eligibility)

---

### Gate 5: Cloud Coverage Thresholds & Reference Validity
- **Cloudy Target (`RAF19OCT2024`):**
  - Cloud Fraction over Valid Pixels: **7.74%** ($17,112,980$ pixels $\ge 5.0\%$ gate).
  - Clear Land/Water Fraction: **92.24%** ($203,922,852$ pixels).
- **Clear Ground Truth Reference (`RAF06DEC2024`):**
  - Cloud Contamination over Valid Pixels: **0.33%** ($764,794$ pixels $\le 2.0\%$ gate).
  - Clear Land/Water Fraction: **99.64%** ($231,907,705$ pixels).
- **Ground Truth Availability Directly Under Target Clouds:**
  - Of the $17.11\text{M}$ October cloudy pixels in the overlap area:
    - **99.29%** ($16,984,610$ pixels) are verified Clear (Class 0) in December.
    - **0.19%** ($32,899$ pixels) are clouds in December.
    - **0.25%** ($42,196$ pixels) are NoData border.
    - **0.27%** ($46,959$ pixels) are unknown boundary buffers.
- **Disposition:** **PASS**

---

### Gate 6: Spatial Co-Registration & Overlap
- **Footprint Overlap:** **99.30%** mutual geographic intersection ($7,420.7\text{ km}^2$).
- **Rigid Co-Registration Analysis (Northern Plains Terrestrial Window):**
  - Header Georeference Bias: $dx = 12.96\text{ px}$ ($64.8\text{ m}$), $dy = -55.67\text{ px}$ ($-278.3\text{ m}$).
  - Total ORB Matches: 943 matches.
  - RANSAC Inlier Count: **427 inliers** ($\ge 100$ gate).
  - Inlier Ratio: **0.453** ($45.3\% \ge 40\%$ gate).
  - Mean Residual Error: **0.840 pixels** ($4.20\text{ m} \le 1.50\text{ px}$ gate).
  - Aligned Phase Correlation Peak: **0.478** ($> 0.30$ gate).
- **Sub-Pixel Precision:** Rigid affine compensation achieves $0.84\text{ px}$ precision, verified via checkerboard visual alignment.
- **Disposition:** **PASS**

---

### Gate 7: Temporal Baseline
- **Acquisition Dates:** 2024-10-19 to 2024-12-06.
- **Temporal Gap:** Exactly **48 days** ($\le 60\text{ days}$ preferred limit; $\le 90\text{ days}$ hard cutoff).
- **Phenological Assessment:** Post-monsoon retreat window; vegetation canopy remains intact; river water levels gradually recede.
- **Disposition:** **PASS**

---

### Gate 8: Licensing & Provenance
- **Data Source:** Official NRSC/ISRO Bhoonidhi Open Data repository.
- **Lineage:** Path `111`, Row `053`, Sub-scene `B`.
- **License Terms:** Open Data for research use with citation.
- **Disposition:** **PASS**

---

### Gate 9: Acceptance Decision
- **Operational Status:** **`UNRESOLVED`**
- **Blocking Reason:** `ERR_MASK_HUMAN_REVIEW_PENDING`
- **Path to Acceptance:** Once the human auditor completes the review checklist in `docs/reports/assam_pair_human_review_package.md`, this pair can be promoted to `ACCEPTED_FOR_TRAINING`.
