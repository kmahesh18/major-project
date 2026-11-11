# Dataset Gap Analysis: Strategic Roadmap for Independent Test Split & Multimodal Completeness

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Date:** October 13, 2026  
**Status:** Active gap — current strict QC blocks the historical two-way real split and the independent test group is still missing

---

## 1. Executive Summary

Following the safe extraction and inspection of 13 archives, strict QC reconciliation rejected the Phase-2 Assam fallback pair and the historical Chilika monsoon pair's current Gate 6 evidence. The historical Assam pilot remains unresolved pending human mask signoff, so the accepted manifest contains zero pairs and `split.json` is `blocked`; a publication-ready, leakage-free three-way split (**Train / Validation / Test**) still requires stronger accepted evidence and a third independent AOI.

```
Current Dataset Split State:
├── Active Training Split (Train): NONE — split manifest blocked
├── Unresolved Pilot Candidate:   Assam Kaziranga (Path 111, Row 053, UTM Zone 46N)
│                                  Pair: RAF19OCT2024 (7.27% cloud) + RAF06DEC2024 (0.33% cloud)
├── Rejected Current Candidate:    Chilika monsoon Gate 6 failure
├── Clear-Sky Diagnostic:          Chilika Lake Winter (Path 106, Row 058, UTM Zone 45N)
│                                  Pair: RAF08JAN2025 (0.0% cloud) + RAF15FEB2025 (0.0% cloud)
└── Test Split (Test):             MISSING — structural geographic gap and no active train/val split
```

---

## 2. The Test Split Dilemma & Spatial Leakage Constraint

### 2.1 Spatial Autocorrelation in Remote Sensing
In satellite remote sensing, neighboring pixels and overlapping scenes share identical topographical structures, soil mineralogy, river morphology, and micro-climatic patterns. Extracting non-overlapping patches from the same satellite scene or pairing scenes from the same orbital swath and placing them into both Train and Test creates severe **spatial leakage**, inflating evaluation metrics (PSNR, SSIM, SAM) by up to $8 - 15\text{ dB}$ over true out-of-distribution performance.

### 2.2 The Lineage of the Assam Optical Scenes
The Assam LISS-IV optical scenes in our possession include:
- `RAF01OCT2023035365011100053SSANSTUC00GTDB`
- `RAF19OCT2024040821011100053SSANSTUC00GTDB`
- `RAF06DEC2024041503011100053SSANSTUC00GTDB`
- `RAF18MAY2026049005011100053SSANSTUC00GTDB`
- `RAF29APR2025043549011100053SSANSTUC00GTDB`
- `RAF12MAR2025042867011100053SSANSTUC00GTDB`

share the **exact same orbital track**: **Path 111, Row 053, Sub-scene B**.

Because `RAF19OCT2024` and `RAF06DEC2024` form our primary **Validation Split**, pairing `RAF01OCT2023` or `RAF18MAY2026` and placing them into the **Test Split** would violate geographic independence. The test set would evaluate the exact same sandbars, river channels, and tree canopies used for validation model selection and hyperparameter tuning.

> [!IMPORTANT]
> **Defensible Three-Way Split Principle:**
> A truly defensible Test split **CANNOT** be created from existing Assam scenes. It requires satellite scenes from an independent third geographic Area of Interest (AOI) located in a completely different orbital Path and Row.

---

## 3. Targeted Acquisition Recommendations for Independent Test Split

To complete the 3-way split with zero spatial leakage, we recommend querying the Bhoonidhi open data portal for candidate Resourcesat-2A LISS-IV pairs in a third distinct geographic biome:

### Candidate AOI 1: Kerala Kochi Foothills & Coastal Plain (Recommended)
- **Orbital Parameters:** Path `100`, Row `067`
- **Projection:** WGS 84 / UTM Zone 43N (`EPSG:32643`)
- **Geographic Biome:** Tropical evergreen forests, rubber plantations, coastal backwaters, and intense orographic monsoon cloud decks.
- **Distance from Current AOIs:** $> 1,400\text{ km}$ from Chilika (UTM 45N); $> 2,200\text{ km}$ from Assam (UTM 46N).
- **Acquisition Target:**
  - One cloudy scene: Monsoon acquisition (June–September) with $15\% - 70\%$ cloud cover.
  - One clear reference: Post-monsoon or dry season acquisition (December–February) with $< 2\%$ cloud cover.
  - Revisit gap: $\le 60\text{ days}$ (e.g. 24 or 48 days).

### Candidate AOI 2: Indo-Gangetic Alluvial Plain (Varanasi / Patna)
- **Orbital Parameters:** Path `103`, Row `053`
- **Projection:** WGS 84 / UTM Zone 44N (`EPSG:32644`)
- **Geographic Biome:** Dense agricultural mosaic, alluvial river meanders, winter radiation fog / haze.

---

## 4. Resolution Plan for Unpaired On-Disk Scenes

We have 2 extracted optical scenes in Assam Kaziranga that currently lack a suitable temporal partner:

### 1. `RAF01OCT2023035365011100053SSANSTUC00GTDB` (Post-monsoon 2023, ~2.3% cloud)
- **Current Role:** `QC_PENDING`. Co-temporal with SAR `13OCT2023` (+12 days).
- **Acquisition Requirement to Pair:** A cloudy LISS-IV scene from Path 111, Row 53 acquired in August or September 2023 ($\le 48\text{ days}$ prior) with $> 10\%$ cloud.
- **Corpus Utilization:** If paired, could expand the Assam validation holding or multi-temporal time-series.

### 2. `RAF18MAY2026049005011100053SSANSTUC00GTDB` (Pre-monsoon 2026, ~21.6% cloud)
- **Current Role:** `QC_PENDING`. Co-temporal with SAR `22MAY2026` (+4 days).
- **Acquisition Requirement to Pair:** A clear LISS-IV reference scene from Path 111, Row 53 acquired in March or April 2026 ($\le 48\text{ days}$ prior) with $< 1\%$ cloud.

---

## 5. Multimodal SAR Alignment Gap

While all 3 EOS-04 SAR scenes cover Assam Kaziranga with 100% spatial containment:

1. **Clear Reference SAR Alignment is Excellent:**
   - Optical reference `RAF06DEC2024` has a near-coincident SAR scene `E04_SAR_11DEC2024` with only a **5-day gap**.
2. **Cloudy Target SAR Alignment is Sub-Optimal:**
   - Optical target `RAF19OCT2024` is separated from `E04_SAR_11DEC2024` by **53 days**. While land structures are stable, post-monsoon flood recession causes soil moisture and water boundary changes.
3. **Acquisition Goal for Publication-Grade Multimodal Target:**
   - Acquire a Sentinel-1 or EOS-04 SAR pass over Path 111 Row 53 within $\pm 6\text{ days}$ of October 19, 2024 (window: October 13–25, 2024).

---

## 6. Actionable Roadmap Summary

```
Immediate Next Steps:
1. Complete baseline modeling & pipeline validation using current 2-way split:
   - Train on Chilika Lake (Pair P01)
   - Validate on Assam Kaziranga (Pair P02)
   - Benchmark zero-reconstruction error on Chilika Winter (Pair P03)
2. Execute bounded Bhoonidhi catalogue search for:
   - Target AOI: Kerala Kochi (Path 100, Row 067)
   - Pair Criteria: Revisit ≤ 48 days, 1 cloudy (> 15%), 1 clear (< 2%)
3. Ingest and verify Kerala pair as the authoritative independent Test Split.
```
