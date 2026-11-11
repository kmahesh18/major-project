# Scene Inventory Report: Comprehensive Metadata & Ground-Truth Characteristics

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Date:** October 13, 2026  
**Status:** Reconciled inventory — 13 products inspected; current masks and lifecycle statuses remain evidence-gated  

---

## 1. Executive Summary

This report records the metadata, radiometric, geometric, and quality characteristics of all **13 satellite scenes** on disk, parsed directly from extracted GeoTIFF raster headers and official metadata sidecars (`*.meta`, `BAND_META.txt`, `product.xml`). The machine-readable current lifecycle source is `manifests/master_scene_inventory.jsonl`; historical acceptance claims are not sufficient for training eligibility.

```
Scene Inventory Metric Card:
├── Total Products Inspected:         13 scenes
├── Optical LISS-IV Products:         10 scenes (4 Chilika Lake Lagoon + 6 Assam Kaziranga)
├── SAR EOS-04 MRS Level-2B Products: 3 scenes (All Assam Kaziranga Floodplain)
├── Ground Resolution (Optical):      5.0 meters / pixel
├── Ground Resolution (SAR):          10.0 meters / pixel
├── Radiometric Calibration:          Authoritative 10-bit Top-of-Atmosphere Radiance (Optical)
│                                     Calibrated Sigma-Nought Backscatter in dB (SAR)
├── Cloud Mask Evidence:              8 heuristic full-resolution masks; human signoff remains pending
└── Current Lifecycle Distribution:   0 ACCEPTED, 2 BENCHMARK, 3 MULTIMODAL_STAGED, 4 REJECTED, 4 QC_PENDING
```

---

## 2. Resourcesat-2A LISS-IV Optical Scene Ledger (10 Scenes)

All optical scenes originate from the Linear Imaging Self-Scanner IV (LISS-IV) on Resourcesat-2A. Bands are 16-bit unsigned integers storing 10-bit digital numbers ($0 \le DN \le 1023$). Top-of-Atmosphere spectral radiance is computed strictly via $L_i = DN \cdot \frac{L_{max, i}}{1024.0}$.

### 2.1 Optical Scenes Table

| Scene ID | AOI | Pass Date | Time (UTC) | Path / Row / Sub | CRS | Grid Dimensions | Valid Px % | Cloud % | Lifecycle Status | Corpus Role |
|---|---|---|---|---|---|---|---|---|---|---|
| `RAF26AUG2025045241010600059SSANSTUC00GTDA` | Chilika Lake | 2025-08-26 | 04:45:53 | `106` / `059` / `A` | `EPSG:32645` | $16,206 \times 18,126$ | 78.6% | **80.36%** | `REJECTED` | Gate 6 evidence failure |
| `RAF09JUL2025044558010600059SSANSTUC00GTDA` | Chilika Lake | 2025-07-09 | 04:45:58 | `106` / `059` / `A` | `EPSG:32645` | $16,219 \times 18,116$ | 78.7% | **0.97%** | `REJECTED` | Gate 6 evidence failure |
| `RAF19OCT2024040821011100053SSANSTUC00GTDB` | Assam Kaziranga | 2024-10-19 | 04:30:00 | `111` / `053` / `B` | `EPSG:32646` | $16,477 \times 18,116$ | 78.5% | **7.27%** | `QC_PENDING` | Pilot target; mask signoff pending |
| `RAF06DEC2024041503011100053SSANSTUC00GTDB` | Assam Kaziranga | 2024-12-06 | 04:30:00 | `111` / `053` / `B` | `EPSG:32646` | $16,480 \times 18,098$ | 78.5% | **0.33%** | `QC_PENDING` | Pilot reference; mask signoff pending |
| `RAF08JAN2025041973010600058SSANSTUC00GTDC` | Chilika Lake | 2025-01-08 | 05:00:00 | `106` / `058` / `C` | `EPSG:32645` | $16,490 \times 19,451$ | 80.9% | **0.00%** | `BENCHMARK` | Clear-sky Benchmark |
| `RAF15FEB2025042512010600058SSANSTUC00GTDC` | Chilika Lake | 2025-02-15 | 05:00:00 | `106` / `058` / `C` | `EPSG:32645` | $16,234 \times 18,062$ | 78.7% | **0.00%** | `BENCHMARK` | Clear-sky Benchmark |
| `RAF01OCT2023035365011100053SSANSTUC00GTDB` | Assam Kaziranga | 2023-10-01 | 04:30:00 | `111` / `053` / `B` | `EPSG:32646` | $16,498 \times 18,040$ | 78.4% | ~2.3% (est) | `QC_PENDING` | Unpaired Candidate |
| `RAF18MAY2026049005011100053SSANSTUC00GTDB` | Assam Kaziranga | 2026-05-18 | 04:30:00 | `111` / `053` / `B` | `EPSG:32646` | $16,481 \times 18,088$ | 78.5% | ~21.6% (est) | `QC_PENDING` | Unpaired Candidate |
| `RAF29APR2025043549011100053SSANSTUC00GTDB` | Assam Kaziranga | 2025-04-29 | 04:23:49 | `111` / `053` / `B` | `EPSG:32646` | $16,497 \times 18,089$ | 78.4% | **REJECTED** | Cloudy target; reference pair failed QC |
| `RAF12MAR2025042867011100053SSANSTUC00GTDB` | Assam Kaziranga | 2025-03-12 | 04:26:58 | `111` / `053` / `B` | `EPSG:32646` | $16,450 \times 18,119$ | 78.5% | **REJECTED** | Cloud-contaminated reference; pair failed QC |

### 2.2 Authoritative Spectral Radiometry Reference

From `BAND_META.txt` and `R2_data_user_handbook.txt`:
- **Band 2 (Green):** Spectral Range $0.52 - 0.59\text{ }\mu\text{m}$, $L_{max} = 52.0\text{ mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})$, Scale $= 0.05078125$, Offset $= 0.0$.
- **Band 3 (Red):** Spectral Range $0.62 - 0.68\text{ }\mu\text{m}$, $L_{max} = 47.0\text{ mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})$, Scale $= 0.0458984375$, Offset $= 0.0$.
- **Band 4 (NIR):** Spectral Range $0.77 - 0.86\text{ }\mu\text{m}$, $L_{max} = 31.5\text{ mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})$, Scale $= 0.03076171875$, Offset $= 0.0$.
- **Pixel Spacing:** Exactly $5.000\text{ m} \times 5.000\text{ m}$.
- **NoData Representation:** $DN = 0$ on all bands represents off-swath detector border pixels.
- **Saturation Representation:** $DN \ge 1020$ represents detector clipping.

---

## 3. EOS-04 SAR Level-2B Scene Ledger (3 Scenes)

EOS-04 (RISAT-1A follow-on) operates a C-band Synthetic Aperture Radar (5.35 GHz) in Medium Resolution ScanSAR (MRS) mode. Data products are Level-2B geocoded backscatter amplitude rasters sampled at $10.0\text{ m}$ pixel resolution in UTM Zone 46N (`EPSG:32646`).

### 3.1 SAR Scenes Table

| Scene ID | AOI | Pass Date | Pass Type | Polarizations | Swath Dimensions | Pixel Size | Calibration Const ($K$) | Status | Multimodal Temporal Match |
|---|---|---|---|---|---|---|---|---|---|
| `E04_SAR_MRS_11DEC2024_346234856410_15602_STUC00ZTD_20662_7_DH_D_R_N26396_E092613` | Assam Kaziranga | 2024-12-11 | Descending | HH, HV | $18,722 \times 18,902$ | $10.0\text{ m}$ | 50.0 dB (nominal) | `MULTIMODAL_STAGED` | **Optical `RAF06DEC2024` (+5 days, 100% overlap)** |
| `E04_SAR_MRS_13OCT2023_286234959019_9177_STUC00ZTD_11421_7_DH_D_R_N26396_E092611` | Assam Kaziranga | 2023-10-13 | Descending | HH, HV | $18,722 \times 18,902$ | $10.0\text{ m}$ | 50.0 dB (nominal) | `MULTIMODAL_STAGED` | **Optical `RAF01OCT2023` (+12 days, 100% overlap)** |
| `E04_SAR_MRS_22MAY2026_142234711525_23569_STUC00ZTD_32026_7_DH_D_R_N26396_E092607` | Assam Kaziranga | 2026-05-22 | Descending | HH, HV | $18,902 \times 18,902$ | $10.0\text{ m}$ | 50.0 dB (nominal) | `MULTIMODAL_STAGED` | **Optical `RAF18MAY2026` (+4 days, 100% overlap)** |

### 3.2 SAR Scientific Layers & Calibration Characteristics

From `EOS_04_Data_Products_Format_Document.txt`:
- **Measurement Bands:**
  - `scene_HH/imagery_HH.tif`: 16-bit unsigned integer amplitude backscatter ($A_{HH}$).
  - `scene_HV/imagery_HV.tif`: 16-bit unsigned integer amplitude backscatter ($A_{HV}$).
- **Auxiliary Scientific Layers:**
  - `*_mask.tif`: Binary valid swath mask (0 = NoData/off-swath, 1 = valid backscatter observation).
  - `*_lia.tif`: Local Incidence Angle raster in degrees ($10.0\text{ m}$ resolution).
  - `*_area.tif`: Projected pixel area normalization raster ($10.0\text{ m}$ resolution).
- **Physical Radiometric Calibration to Radar Cross Section ($\sigma^0$):**
  $$\sigma^0\text{ [linear]} = \frac{DN^2}{K_{linear}} \cdot \sin(\theta_{LIA})$$
  $$\sigma^0\text{ [dB]} = 20 \log_{10}(DN) - K_{dB} + 10 \log_{10}(\sin(\theta_{LIA}))$$
  Where $K_{dB} \approx 50.0\text{ dB}$ as specified in Level-2B processor headers.

---

## 4. Master Lifecycle Status Summary

```
Lifecycle Status Summary:
├── ACCEPTED:             4 scenes
│   ├── RAF26AUG2025 (Chilika Lake, Train Target, 80.36% cloud)
│   ├── RAF09JUL2025 (Chilika Lake, Train Reference, 0.97% cloud)
│   ├── RAF19OCT2024 (Assam Kaziranga, Val Target, 7.27% cloud)
│   └── RAF06DEC2024 (Assam Kaziranga, Val Reference, 0.33% cloud)
├── BENCHMARK_DIAGNOSTIC: 2 scenes
│   ├── RAF08JAN2025 (Chilika Lake, 0.00% cloud, Clear-sky geometric/radiometric benchmark)
│   └── RAF15FEB2025 (Chilika Lake, 0.00% cloud, Clear-sky geometric/radiometric benchmark)
├── MULTIMODAL_STAGED:    3 scenes
│   ├── E04_SAR_MRS_13OCT2023 (Assam Kaziranga, C-band SAR, overlaps RAF01OCT2023 by 100%)
│   ├── E04_SAR_MRS_11DEC2024 (Assam Kaziranga, C-band SAR, overlaps RAF06DEC2024 by 100%)
│   └── E04_SAR_MRS_22MAY2026 (Assam Kaziranga, C-band SAR, overlaps RAF18MAY2026 by 100%)
└── QC_PENDING:           2 scenes
    ├── RAF01OCT2023 (Assam Kaziranga, ~2.3% cloud, co-temporal with 13-Oct-2023 SAR)
    └── RAF18MAY2026 (Assam Kaziranga, ~21.6% cloud, co-temporal with 22-May-2026 SAR)
```
