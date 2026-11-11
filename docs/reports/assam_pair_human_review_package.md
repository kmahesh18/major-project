# Assam Kaziranga Optical Pair: Human Mask Review Package & Decision Checklist

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Candidate Pair:** `assam_kaziranga_floodplain_RAF19OCT2024_RAF06DEC2024`  
**Target Scene (Cloudy):** `RAF19OCT2024040821011100053SSANSTUC00GTDB` (2024-10-19)  
**Reference Scene (Clear):** `RAF06DEC2024041503011100053SSANSTUC00GTDB` (2024-12-06)  
**Review Status:** `PENDING_HUMAN_SIGNOFF` (Heuristic masks generated; awaiting documented sign-off)  
**Evidence Artifacts Directory:** `data/liss4-cloud-removal-data/qc/mask_review/assam_oct_dec_review/`  
**Manifest Record:** `data/liss4-cloud-removal-data/qc/mask_review/assam_oct_dec_review/assam_oct_dec_review_manifest.json`

---

## 1. Purpose & Protocol

In strict accordance with our non-negotiable rules:
> *“Do not label unknown cloud status as cloudy or clear. Never train on a sample until its target validity, cloud status, radiometry, spatial overlap, registration, and provenance have been assessed. Do not fabricate a human review, auto-approve a pair, or treat an algorithmic confidence score as human signoff.”*

This document provides the human-auditor review package and protocol for evaluating the heuristic full-resolution cloud and shadow masks generated for the October/December 2024 Assam candidate pair. Until this checklist is formally signed off by a human researcher or authorized reviewer, this pair **MUST REMAIN `UNRESOLVED`** and cannot be promoted to `ACCEPTED_FOR_TRAINING`.

---

## 2. Full-Resolution Region-of-Interest (ROI) Visual Evidence

Five representative $512 \times 512$ ($2.56\text{ km} \times 2.56\text{ km}$) regions of interest were extracted at native $5.0\text{ m}$ pixel resolution across diverse geographic and atmospheric domains in Assam Kaziranga.

### ROI 1: Dense Convective Cumulus Cloud Core
- **Geographic Location:** Southern forested foothills / wetland margin (`row=12032, col=7936`)
- **Atmospheric Conditions:** Opaque convective cumulonimbus core with optical thickness $> 95\%$ and sharp cloud shadow fringes.
- **Quantitative Metrics:**
  - Target Cloud Fraction: **84.46%** ($221,414$ pixels)
  - Target Clear Fraction: **13.25%**
  - Reference Validity under Target Clouds: **100.00%** ($221,414$ pixels are valid clear ground in December)
- **Review Artifacts:**
  - Quad Comparison: `data/liss4-cloud-removal-data/qc/mask_review/assam_oct_dec_review/roi_1_dense_cumulus_core_quad_comparison.png`
  - Target Cloud Overlay: `.../roi_1_dense_cumulus_core_oct_overlay.png`
  - Ground Truth Under Cloud: `.../roi_1_dense_cumulus_core_ground_truth_under_cloud.png`
- **Audit Question:** Do the white/opaque cloud contours accurately separate cloud tops from underlying vegetation without false positive leakage onto bright bare ground?

---

### ROI 2: Eastern Floodplain Cumulus over Agriculture and Water
- **Geographic Location:** Eastern alluvial floodplain and tea garden mosaic (`row=8448, col=14592`)
- **Atmospheric Conditions:** Scattered small-to-medium cumulus cells obscuring agricultural fields, roads, and alluvial water bodies.
- **Quantitative Metrics:**
  - Target Cloud Fraction: **53.64%** ($140,612$ pixels)
  - Target Clear Fraction: **46.36%**
  - Reference Validity under Target Clouds: **95.70%** ($134,565$ pixels clear; $4.30\%$ covered by localized light haze in December)
- **Review Artifacts:**
  - Quad Comparison: `.../roi_2_eastern_floodplain_clouds_quad_comparison.png`
  - Target Cloud Overlay: `.../roi_2_eastern_floodplain_clouds_oct_overlay.png`
  - Ground Truth Under Cloud: `.../roi_2_eastern_floodplain_clouds_ground_truth_under_cloud.png`
- **Audit Question:** Does the December reference provide clean, cloud-free supervision for the small isolated cloud patches? Are thin cloud margins captured or truncated?

---

### ROI 3: Kaziranga Forest Margin with Isolated Cloud Puffs
- **Geographic Location:** Kaziranga National Park core forest boundary (`row=13824, col=8192`)
- **Atmospheric Conditions:** Isolated small cumulus cloud puffs over dense semi-evergreen canopy with distinct southwest ground shadows.
- **Quantitative Metrics:**
  - Target Cloud Fraction: **30.12%** ($78,958$ pixels)
  - Target Shadow Fraction: **4.18%** ($10,958$ pixels)
  - Target Clear Fraction: **65.70%**
  - Reference Validity under Target Clouds: **100.00%**
- **Review Artifacts:**
  - Quad Comparison: `.../roi_3_forest_margin_cloud_puffs_quad_comparison.png`
  - Ground Truth Under Cloud: `.../roi_3_forest_margin_cloud_puffs_ground_truth_under_cloud.png`
- **Audit Question:** Are the cloud shadow regions properly classified (Class 2 / Class 3) or excluded, preventing shadows from being treated as dark water/forest ground truth?

---

### ROI 4: Northern Agricultural Plains (ORB Alignment Verification Zone)
- **Geographic Location:** High-contrast rural settlement and road network north of Brahmaputra (`row=4100, col=7100`)
- **Atmospheric Conditions:** Completely cloud-free clear-sky in both October and December ($0.00\%$ cloud).
- **Quantitative Metrics:**
  - Target Cloud Fraction: **0.00%**
  - Reference Cloud Fraction: **0.00%**
  - RANSAC Tie-Point Density: $> 400$ keypoint matches
- **Review Artifacts:**
  - Quad Comparison: `.../roi_4_northern_plains_clear_alignment_quad_comparison.png`
  - Checkerboard Alignment: `data/liss4-cloud-removal-data/qc/close_pair_investigation/registration_checkerboard.png`
- **Audit Question:** Do static landscape features (canal intersections, roads, field corners) show perfect geometric continuity across the checkerboard boundary without shearing or double edges?

---

### ROI 5: Brahmaputra Braided River Channels and Sandbars
- **Geographic Location:** Main river channel braiding (`row=8000, col=8000`)
- **Atmospheric Conditions:** Completely cloud-free in both acquisitions ($0.00\%$ cloud).
- **Surface Dynamics:** Receding post-monsoon water levels between October 19 and December 6.
- **Review Artifacts:**
  - Quad Comparison: `.../roi_5_brahmaputra_river_sandbars_quad_comparison.png`
- **Audit Question:** Does the seasonal water-level drop expose new sandy shoals in December that were submerged in October? How should dynamic water boundaries be handled during loss computation?

---

## 3. Whole-Scene Mask vs. Reference Quantitative Analysis

Over the entire $16,477 \times 18,116$ raster grid:
1. **October Target Cloud Coverage:**
   - Class 1 (Cloud): $17,112,980$ pixels (**7.74% of valid data**)
   - Class 0 (Clear): $203,922,852$ pixels (**92.24% of valid data**)
   - Class 4 (Saturation): $1,125$ pixels
   - Class 255 (Unknown / Boundary buffer): $13,295,185$ pixels
2. **December Reference Ground Truth Under October Clouds:**
   - **99.29%** ($16,984,610$ pixels) are verified **Class 0 (Valid Clear Ground)** in December.
   - **0.19%** ($32,899$ pixels) overlap with clouds in December (automatically excluded by composite mask).
   - **0.25%** ($42,196$ pixels) fall on NoData borders.
   - **0.27%** ($46,959$ pixels) fall on conservative boundary unknown buffers.

---

## 4. Human Decision Checklist & Sign-Off Record

Before updating `status` from `unresolved` to `accepted`, the human auditor must inspect the 5 quad comparisons and complete this checklist:

| Check Item | Description | Evaluation Criteria | Auditor Finding |
|---|---|---|---|
| **Check 1: Cloud Boundary Precision** | Are thick cloud boundaries delineated accurately in ROIs 1, 2, 3? | Boundary error $\le 3$ pixels; no massive false over-expansion. | [ ] PASS  [ ] FAIL |
| **Check 2: Thin Haze Classification** | Are semitransparent cirrus fringes classified as cloud/haze (Class 1/3) or unknown (255)? | Must not be labeled as pure clear (Class 0). | [ ] PASS  [ ] FAIL |
| **Check 3: Cloud Shadow Exclusion** | Are distinct cloud shadows mapped to Class 2 or excluded from clear land? | Shadows must not contaminate ground truth. | [ ] PASS  [ ] FAIL |
| **Check 4: Reference Clarity** | Is December genuinely free of haze/cloud over the target cloudy regions? | Reference cloud under target cloud $\le 1\%$. | [ ] PASS  [ ] FAIL |
| **Check 5: Dynamic Water Awareness** | Are braided river sandbar changes isolated from terrestrial evaluation? | Water change patches masked or documented. | [ ] PASS  [ ] FAIL |
| **Check 6: Sub-Pixel Alignment** | Does checkerboard show seamless boundary transition in ROI 4? | Residual error $\le 1.0$ pixel ($5.0\text{ m}$). | [ ] PASS  [ ] FAIL |

### Sign-off Template:
```json
{
  "pair_id": "assam_kaziranga_floodplain_RAF19OCT2024_RAF06DEC2024",
  "review_date": "YYYY-MM-DD",
  "reviewer_role": "Remote Sensing Quality Auditor",
  "decision": "APPROVED | REJECTED | REVISION_REQUIRED",
  "notes": "Detailed reviewer observations and specific patch exclusion recommendations."
}
```

> [!IMPORTANT]
> Until signed off, `sample_gate_report_oct_dec.json` correctly reports `PENDING_HUMAN_REVIEW` and this pair remains excluded from active training.
