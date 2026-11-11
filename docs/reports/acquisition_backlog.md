# Acquisition Backlog & Candidate Pair Ranking

**Project:** Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV  
**Date:** October 13, 2026  
**Status:** Phase 2B Re-Audit Complete — 118 catalogue scenes screened; 13 raw archives on disk (10 LISS-IV optical + 3 EOS-04 SAR); 0 accepted pairs; 1 unresolved pilot pair; 3 rejected pairs; split blocked; verified online HTTP 200 download alternatives identified

> **Current-Status Summary (October 13, 2026):**
> 1. **On-Disk Candidates:** 4 on-disk optical pairs evaluated against strict Gate 1–7 criteria. Result: **0 accepted**, **1 unresolved** (`assam_kaziranga_floodplain_RAF19OCT2024_RAF06DEC2024`, held pending human mask signoff via the generated 40-crop review package), and **3 rejected** (Chilika Jan/Feb 2025: zero target clouds; Chilika Monsoon Aug/Jul 2025: Gate 6 registration failure with 4 inliers, 0.008 ratio, 0.0171 phase peak; Assam Apr/Mar 2025: 30.9% reference cloud cover + Gate 6 failure with 5 inliers, 0.03 ratio, 0.0158 phase peak).
> 2. **Bhoonidhi Staging Probe:** Probing authenticated download endpoints confirmed persistent **HTTP 500 Internal Server Error** on the August–September 2024 batch (`RAF01AUG2024`, `RAF18SEP2024`, `RAF24SEP2024`, `RAF07AUG2024`), rendering former top candidates blocked upstream.
> 3. **Verified Online Alternatives:** Probing demonstrated that products outside the Aug–Sep 2024 batch are **HTTP 200 OK**: Assam Path 112 Jan/Mar 2026 (716.1 MB & 534.5 MB), Assam Path 111 Jan/Feb 2024 (720.7 MB & 588.0 MB), and Kerala June 2024 (643.6 MB).
> 4. **Split State:** `manifests/accepted_real_pipeline/split.json` is strictly `blocked` (0 accepted pairs). No model training is permitted.

---

## 1. Executive Summary

Bhoonidhi STAC metadata reports `CloudPercent: -NA-` for all Resourcesat-2A LISS-IV products, making metadata-based cloud filtering impossible. To solve this without downloading hundreds of multi-gigabyte archives, an automated quicklook thumbnail screening pipeline ([`scripts/screen_catalogue_clouds.py`](file:///home/mahi/Documents/major-project/scripts/screen_catalogue_clouds.py)) was executed across 118 online LISS-IV products.

```
Total Scenes Screened: 118
├── Assam Kaziranga Floodplain:  48 scenes (21 likely cloudy, 25 likely clear, 2 uncertain)
├── Chilika Lake Odisha:         39 scenes (13 likely cloudy, 25 likely clear, 1 uncertain)
└── Kerala Kochi Foothills:      31 scenes ( 3 likely cloudy, 25 likely clear, 3 uncertain)

Total Candidate Cloud-Removal Pairs Identified: 8 pairs across 3 independent AOIs
On-Disk Evaluated Pairs: 4 pairs (0 accepted, 1 unresolved, 3 rejected)
Bhoonidhi Download Servicing: Aug–Sep 2024 batch offline (HTTP 500); other windows online (HTTP 200)
```

---

## 2. Complete Candidate Pair Inventory & Staging Status

All identified candidate pairs share identical orbital path, row, and subscene identifiers (ensuring spatial footprint alignment), satisfy temporal baseline $\le 90$ days (exactly 48-day revisit baseline, two 24-day repeat cycles), have estimated target cloud fraction $\ge 5\%$, and clear reference targets.

| Rank | AOI | Footprint (P/R/S) | Target Scene ID (Cloudy) | Target Date | Est. Cloud % | Reference Scene ID (Clear) | Ref Date | Ref Cloud % | Gap | Bhoonidhi Server Status | Disposition / Action |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **1** | **Assam Kaziranga** | `112_53_A` | `RAF12MAR2026048053011200053SSANSTUC00GTDA` | 2026-03-12 | **19.8%** | `RAF23JAN2026047371011200053SSANSTUC00GTDA` | 2026-01-23 | **0.0%** | **48 d** | **BOTH HTTP 200 OK (716 MB / 535 MB)** | **Top Priority Acquisition** (Clean seasonal contrast, independent path) |
| **2** | **Assam Kaziranga** | `111_53_B` | `RAF22FEB2024037411011100053SSANSTUC00GTDB` | 2024-02-22 | **8.8%** | `RAF05JAN2024036730011100053SSANSTUC00GTDB` | 2024-01-05 | **0.0%** | **48 d** | **BOTH HTTP 200 OK (721 MB / 588 MB)** | **High Priority Acquisition** (Dry winter ground truth, stable floodplain) |
| **3** | **Kerala Foothills** | `100_67_A` | `RAF14JUN2024038936010000067SSANSTUC00GTDA` | 2024-06-14 | **~15%** | *TBD (Catalogue search for matching clear pass)* | — | — | — | **Target HTTP 200 OK (643.6 MB)** | **Third AOI Anchor** (Target confirmed accessible; pair search required) |
| 4 | Assam Kaziranga | `111_53_B` | `RAF19OCT2024040821011100053SSANSTUC00GTDB` | 2024-10-19 | 7.7% | `RAF06DEC2024041503011100053SSANSTUC00GTDB` | 2024-12-06 | 0.3% | 48 d | **ON DISK (EXTRACTED)** | **UNRESOLVED Pilot** (99.29% reference validity; review package ready) |
| 5 | Chilika Lake | `106_59_A` | `RAF26AUG2025045241010600059SSANSTUC00GTDA` | 2025-08-26 | 80.4% | `RAF09JUL2025044558010600059SSANSTUC00GTDA` | 2025-07-09 | 1.0% | 48 d | **ON DISK (EXTRACTED)** | **REJECTED** (Gate 6 failure: 4 inliers, ratio 0.008, phase peak 0.0171) |
| 6 | Assam Kaziranga | `111_53_B` | `RAF29APR2025043549011100053SSANSTUC00GTDB` | 2025-04-29 | 97.1% | `RAF12MAR2025042867011100053SSANSTUC00GTDB` | 2025-03-12 | 30.9% | 48 d | **ON DISK (EXTRACTED)** | **REJECTED** (30.9% ref cloud; Gate 6 failure: 5 inliers, ratio 0.03) |
| 7 | Chilika Lake | `106_59_A` | `RAF08JAN2025041973010600058SSANSTUC00GTDC` | 2025-01-08 | 0.0% | `RAF15FEB2025042512010600058SSANSTUC00GTDC` | 2025-02-15 | 0.0% | 38 d | **ON DISK (EXTRACTED)** | **REJECTED** (Zero cloud; clear-sky diagnostic only) |
| 8 | Chilika Lake | `106_59_A` | `RAF24SEP2024040466010600059SSANSTUC00GTDA` | 2024-09-24 | 21.8% | `RAF07AUG2024039784010600059SSANSTUC00GTDA` | 2024-08-07 | 0.0% | 48 d | **HTTP 500 SERVER ERROR** | **Blocked upstream** (Archive offline on Bhoonidhi servlet) |
| 9 | Kerala Foothills | `100_67_A` | `RAF01AUG2024039700010000067SSANSTUC00GTDA` | 2024-08-01 | 7.6% | `RAF18SEP2024040382010000067SSANSTUC00GTDA` | 2024-09-18 | 0.1% | 48 d | **HTTP 500 SERVER ERROR** | **Blocked upstream** (Archive offline on Bhoonidhi servlet) |

---

## 3. On-Disk Data vs. Catalogue Candidates

### Current On-Disk Archives (13 total: 10 LISS-IV optical + 3 EOS-04 SAR)

1. **Assam Pair 2024 (`RAF19OCT2024` / `RAF06DEC2024`) — UNRESOLVED Pilot**:
   - Target: `RAF19OCT2024040821011100053SSANSTUC00GTDB` (7.7% cloud verified in native GeoTIFF mask)
   - Reference: `RAF06DEC2024041503011100053SSANSTUC00GTDB` (0.3% cloud verified in native GeoTIFF mask)
   - Temporal baseline: 48 days
   - Spatial overlap: 99.3%, ORB RANSAC residual 0.84 px (427 inliers, 47.8% inlier ratio)
   - Cloud under reference: **99.29%** ($16,984,610\text{ px}$) of October clouds fall directly on valid clear ground in December
   - **Current Status: UNRESOLVED**; review package generated with 40 full-resolution ROI assets in `qc/mask_review/assam_oct_dec_review/`. Awaiting explicit human signoff.

2. **Chilika Monsoon Pair 2025 (`RAF26AUG2025` / `RAF09JUL2025`) — REJECTED**:
   - Target: `RAF26AUG2025045241010600059SSANSTUC00GTDA` (80.4% cloud)
   - Reference: `RAF09JUL2025044558010600059SSANSTUC00GTDA` (1.0% cloud)
   - **Rejection Reason:** Gate 6 strict failure (only 4 inliers, 0.008 inlier ratio, 0.0171 phase correlation peak). Root-cause analysis demonstrated that extreme monsoon waterlogging and shifted sandbars prevent reliable rigid keypoint matching.

3. **Assam Spring Pair 2025 (`RAF29APR2025` / `RAF12MAR2025`) — REJECTED**:
   - Target: `RAF29APR2025043549011100053SSANSTUC00GTDB` (97.1% cloud)
   - Reference: `RAF12MAR2025042867011100053SSANSTUC00GTDB` (**30.9% cloud**)
   - **Rejection Reason:** Severe reference cloud contamination (violates Gate 4 $\le 5\%$ clear threshold) and Gate 6 registration failure (5 inliers, 0.03 inlier ratio, 0.0158 phase peak).

4. **Chilika Winter Pair 2025 (`RAF08JAN2025` / `RAF15FEB2025`) — REJECTED**:
   - Target: `RAF15FEB2025042512010600058SSANSTUC00GTDC` (0.0% cloud)
   - Reference: `RAF08JAN2025041973010600058SSANSTUC00GTDC` (0.0% cloud)
   - **Rejection Reason:** Zero target cloud coverage; retained purely as a clear-sky radiometric transfer benchmark.

5. **Unpaired On-Disk Scenes**:
   - `RAF01OCT2023035365011100053SSANSTUC00GTDB` (Assam, 2.3% cloud, 18.9% haze)
   - `RAF18MAY2026049005011100053SSANSTUC00GTDB` (Assam, 21.6% cloud, 42.3% haze)

6. **Multimodal EOS-04 SAR Archives**:
   - `E04_SAR_MRS_11DEC2024_346234856410_15602` (Co-temporal with Assam Dec 2024 optical: 5-day delta)
   - `E04_SAR_MRS_13OCT2023_286234959019_9177_` (Co-temporal with Assam Oct 2023 optical: 12-day delta)
   - `E04_SAR_MRS_22MAY2026_142234711525_23569` (Co-temporal with Assam May 2026 optical: 4-day delta)

---

## 4. Prioritized Acquisition Strategy

To resolve the blocked dataset state and build a 3-AOI research corpus with independent splits:

### Priority 1: Assam Kaziranga Path 112 Row 053 Sub A (Jan / Mar 2026)
- **Target:** `RAF12MAR2026048053011200053SSANSTUC00GTDA` (19.8% cloud, 716.1 MB, **HTTP 200 OK**)
- **Reference:** `RAF23JAN2026047371011200053SSANSTUC00GTDA` (0.0% cloud, 534.5 MB, **HTTP 200 OK**)
- **Revisit Gap:** Exactly 48 days (2 orbits)
- **Scientific Rationale:** Completely independent orbital path (Path 112 vs existing Path 111 scenes), ensuring genuine geometric independence. High contrast cloud vs clear dry-season ground truth.

### Priority 2: Assam Kaziranga Path 111 Row 053 Sub B (Jan / Feb 2024)
- **Target:** `RAF22FEB2024037411011100053SSANSTUC00GTDB` (8.8% cloud, 720.7 MB, **HTTP 200 OK**)
- **Reference:** `RAF05JAN2024036730011100053SSANSTUC00GTDB` (0.0% cloud, 588.0 MB, **HTTP 200 OK**)
- **Revisit Gap:** Exactly 48 days (2 orbits)
- **Scientific Rationale:** Winter dry season over Kaziranga floodplain; minimal flood inundation ensures high-confidence ORB feature matching and sub-pixel registration.

### Priority 3: Kerala Kochi Foothills (June 2024 Target Search)
- **Target:** `RAF14JUN2024038936010000067SSANSTUC00GTDA` (643.6 MB, **HTTP 200 OK**)
- **Reference:** Search Bhoonidhi catalogue for matching Path 100 Row 067 Sub A clear-sky scene within $\le 90$ days.
- **Scientific Rationale:** Essential for establishing an independent third-AOI test set representing tropical Western Ghats topography and cloud regimes.

---

## 5. Pre-Flight Download Specification (Online Verified Products)

```json
{
  "batch_name": "priority_online_verified_expansion",
  "verification_probe": "HTTP 200 OK confirmed with valid Content-Length",
  "optical_products": [
    {
      "product_id": "RAF12MAR2026048053011200053SSANSTUC00GTDA",
      "collection": "ResourceSat-2A_LISS4-MX70_L2",
      "aoi": "assam_kaziranga_floodplain",
      "role": "cloudy_target",
      "size_mb": 716.1,
      "http_status": 200
    },
    {
      "product_id": "RAF23JAN2026047371011200053SSANSTUC00GTDA",
      "collection": "ResourceSat-2A_LISS4-MX70_L2",
      "aoi": "assam_kaziranga_floodplain",
      "role": "clear_reference",
      "size_mb": 534.5,
      "http_status": 200
    },
    {
      "product_id": "RAF22FEB2024037411011100053SSANSTUC00GTDB",
      "collection": "ResourceSat-2A_LISS4-MX70_L2",
      "aoi": "assam_kaziranga_floodplain",
      "role": "cloudy_target",
      "size_mb": 720.7,
      "http_status": 200
    },
    {
      "product_id": "RAF05JAN2024036730011100053SSANSTUC00GTDB",
      "collection": "ResourceSat-2A_LISS4-MX70_L2",
      "aoi": "assam_kaziranga_floodplain",
      "role": "clear_reference",
      "size_mb": 588.0,
      "http_status": 200
    }
  ]
}
```
