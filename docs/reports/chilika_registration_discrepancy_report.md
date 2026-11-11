# Chilika Monsoon Optical Pair: Registration Discrepancy & Gate 6 Failure Audit

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Candidate Pair ID:** `chilika_lake_odisha_RAF26AUG2025_RAF09JUL2025`  
**Target Scene:** `RAF26AUG2025045241010600059SSANSTUC00GTDA` (2025-08-26, Peak Monsoon)  
**Reference Scene:** `RAF09JUL2025044558010600059SSANSTUC00GTDA` (2025-07-09, Monsoon Pre-break)  
**Report Date:** October 13, 2026  
**Final Status:** **`REJECTED` (Gate 6 Spatial Co-Registration Failure Confirmed)**  
**Evidence Artifacts:**
- `data/liss4-cloud-removal-data/qc/candidate_qc_chilika_monsoon_2025.json`
- `data/liss4-cloud-removal-data/qc/registration_evaluation_chilika_2025.json`
- `data/liss4-cloud-removal-data/qc/sample_gate_report_chilika.json`

---

## 1. Executive Summary

Earlier project summaries reported that the Chilika 2025 Monsoon pair achieved valid spatial registration with a mean residual of $1.134\text{ pixels}$, suggesting that the pair was eligible for training. However, the subsequent strict quality-control audit rejected the pair under Gate 6 (`ERR_REGISTRATION_INLIERS_BELOW_100`, `ERR_REGISTRATION_INLIER_RATIO_BELOW_40_PERCENT`, `ERR_REGISTRATION_PHASE_PEAK_BELOW_0_30`).

This investigation reconciles this discrepancy using direct empirical inspection of raster headers, ground features, cloud distributions, and keypoint matching dynamics.

```
Reconciliation Findings Card:
├── Prior Claimed Residual:       1.134 pixels (Appeared to pass Gate 6 threshold of ≤ 1.5 px)
├── Underlying RANSAC Inliers:    ONLY 4 INLIERS out of 488 ORB matches
├── Inlier Ratio:                 0.008 (0.8% vs. mandatory ≥ 40.0% threshold)
├── Phase Correlation Peak:       0.0171 (vs. mandatory > 0.30 threshold)
├── Header Georeference Shift:    dx = 316.0 px (1,580 m), dy = -29.0 px (-145 m)
├── Target Cloud Coverage:        80.36% (Extensive convective cloud obscuration)
├── Primary Cause of Failure:     Physical scene content (clouds, water bodies, agricultural monsoon inundation)
└── Final QC Disposition:         CONFIRMED REJECTED (Do not lower thresholds or force registration)
```

---

## 2. Origin of the Historical Discrepancy

The earlier claim that Chilika passed co-registration arose from an **incomplete, unconstrained single-metric check**:
1. An early script ran ORB feature detection and RANSAC affine fitting on an unmasked center window.
2. The RANSAC estimator returned `mean_residual_pixels = 1.134`.
3. An automated gate checker evaluated only the condition $\text{residual} \le 1.50\text{ px}$ and marked the gate as passed.
4. It completely ignored that an affine partial 2D transform requires 4 parameters ($2 \times 2$ similarity) and full affine requires 6 parameters. Fitting a transformation to **only 4 inlier points** is mathematically degenerate—an over-determined system with zero residual degrees of freedom that gives a trivial, meaningless low in-sample residual.

When the rigorous, conjunctive Gate 6 criteria were enforced:
$$\text{Inliers} \ge 100 \quad \land \quad \text{InlierRatio} \ge 0.40 \quad \land \quad \text{Residual} \le 1.50\text{ px} \quad \land \quad \text{PhasePeak} > 0.30$$
The pair failed decisively on three out of four criteria.

---

## 3. Systematic Investigation of Potential Root Causes

We systematically evaluated six potential hypotheses for the failure:

### Hypothesis 1: Coordinate Reference System (CRS) or Grid Mismatch
- **Target (`RAF26AUG2025`):** WGS 84 / UTM Zone 45N (`EPSG:32645`), Origin $(270843.94, 2191932.50)$, Grid $5.000\text{ m} \times 5.000\text{ m}$.
- **Reference (`RAF09JUL2025`):** WGS 84 / UTM Zone 45N (`EPSG:32645`), Origin $(269263.94, 2192077.50)$, Grid $5.000\text{ m} \times 5.000\text{ m}$.
- **Finding:** Both products share the identical projection, datum, pixel dimensions, and orientation. The $316.0\text{ px}$ ($1,580\text{ m}$) easting shift is standard NRSC sub-scene framing variance. **Hypothesis Disproven.**

### Hypothesis 2: Implementation Defect in Window Extraction
- **Center Window:** In `evaluate_pair_registration.py`, the center window was selected at geographic midpoint $(E = 315343, N = 2151457)$.
- **Finding:** In August, this geographic window is **$99.99\%$ covered by clouds and cloud shadows** ($3.66\text{M}$ cloud pixels, 188 clear pixels). Attempting feature matching between cloud tops in August and water/land in July guarantees zero valid inliers. **Implementation limitation confirmed for unmasked centering, but does not explain the broader failure.**

### Hypothesis 3: Feature Matching on Mutually Clear Land Windows
To test whether the failure was solely due to the center window location, we identified all mutually clear pixels across the entire $16,206 \times 18,126$ scene:
- A large contiguous cluster of mutually clear pixels exists in the northeastern agricultural plain (centered at $E = 342046, N = 2167290$, rows $0 - 8640$, cols $6176 - 18016$).
- We extracted a $1024 \times 1024$ ($5.12\text{ km} \times 5.12\text{ km}$) window strictly over this mutually clear terrestrial region and re-ran ORB detection (5,000 features) and phase correlation:
  - Total ORB matches: 638 matches.
  - RANSAC Inliers: **5 inliers** (Inlier ratio: **0.008**).
  - Phase correlation peak: **0.0190** (Shift: $266.0\text{ px}, -0.47\text{ px}$).
- **Finding:** Even on the clearest terrestrial land region in the scene, feature matching fails completely. **Hypothesis Confirmed: Land features themselves cannot be matched.**

### Hypothesis 4: Environmental & Seasonal Land-Cover Dynamics
Why do clear terrestrial features fail to match between July 9 and August 26?
1. **Monsoon Hydrology:** July 9 represents the very beginning of the southwest monsoon in coastal Odisha (dry bare soil, fallow agricultural fields). By August 26, peak monsoon has delivered $> 400\text{ mm}$ of precipitation:
   - Lowland rice paddies are completely submerged under standing water (specular NIR absorption).
   - Ephemeral streams and drainage channels change width and course.
   - Soil moisture drastically alters spectral reflectance in Bands 2, 3, and 4.
2. **Lagoon Boundary Instability:** Chilika Lake water levels rise by $> 1.5\text{ m}$ during the monsoon, shifting shoreline boundaries by hundreds of meters across gently sloping mudflats and coastal sandspits.
3. **Finding:** The ground surface has undergone severe physical land-cover and hydrological transformation between July and August, rendering optical keypoint descriptors non-stationary.

---

## 4. Scientific Conclusion & Operational Decision

1. **Rejection is Permanent and Valid:** The rejection of `chilika_lake_odisha_RAF26AUG2025_RAF09JUL2025` is not an artifact of an overly strict algorithm; it is a direct consequence of physical ground changes and 80.4% cloud contamination.
2. **No Lowering of Thresholds:** We will **not** reduce the required inlier threshold (e.g., accepting 4 inliers) or force an affine transform onto unaligned images. Training a diffusion model or U-Net on a pair with $1.5\text{ km}$ georeferencing bias or false tie points would teach the network to introduce severe hallucinated spatial artifacts.
3. **Corpus Role:** Both archives (`RAF26AUG2025` and `RAF09JUL2025`) remain safely stored in the raw repository, but the pair is marked **`REJECTED`** in `pairs.jsonl` and cannot enter the training split.
