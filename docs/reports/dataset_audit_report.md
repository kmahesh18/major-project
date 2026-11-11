# Phase A Dataset Audit Report: Satellite Data Inventory & Discrepancy Audit

**Project:** Resourcesat-2A LISS-IV Multi-Temporal Optical Cloud Removal  
**Target Sensors:** Resourcesat-2A LISS-IV (MX70 L2), EOS-04 SAR (MRS L2B)  
**Audit Date:** 2026-10-12  
**Artifact Classification:** Technical Quality Assurance & Dataset Audit Report  
**Location:** [`docs/reports/dataset_audit_report.md`](file:///home/mahi/Documents/major-project/docs/reports/dataset_audit_report.md)

---

## Executive Summary

This report establishes the baseline inventory, cryptographic integrity, radiometric calibration, co-registration precision, and quality control (QC) status for all satellite data on disk within the repository-local data root (`data/liss4-cloud-removal-data/`). 

A total of nine raw satellite archives (six optical LISS-IV products and three EOS-04 SAR products) and four raster cloud masks were audited. All nine archives pass full cryptographic integrity checks (CRC-32 and SHA-256). However, deep discrepancy analysis across full-scene mask review logs and manifest definitions revealed **two critical scientific discrepancies** that invalidate the current training pipeline state:

1. **Chilika Lake Zero-Cloud Misclassification:** Both scenes in the Chilika Lake pair contain exactly 0 cloud pixels across all valid footprints, yet were incorrectly promoted to `ACCEPTED_FOR_TRAINING` and placed into the `train` split. Zero-cloud pairs provide zero cloudy supervision signal for reconstruction.
2. **Assam Floodplain Temporal Role Inversion:** The Assam Kaziranga pair suffered a role inversion due to an artificial temporal ordering constraint (`reference_time < target_time`). The October 19, 2024 scene (7.7% cloud) was erroneously assigned as the clear reference, while the December 06, 2024 scene (0.3% cloud) was assigned as the target input—placing actual clouds into the ground-truth reference.

Both discrepancies require immediate manifest reclassification and code relaxation before any model training or baseline evaluation is executed.

---

## 1. Raw Archive Inventory

All nine satellite archives reside in the repository-local root at `data/liss4-cloud-removal-data/raw/`. Each archive was validated against its recorded CRC-32 member checksums and verified via SHA-256 digests.

### 1.1 Resourcesat-2A LISS-IV Optical Products (MX70 L2)

All optical products correspond to standard Level-2 path/row multispectral acquisitions from the L4FX / MX70 sensor on board Resourcesat-2A.

| Scene ID | AOI | Acquisition Date | Size (bytes) | SHA-256 Digest | Integrity |
|---|---|---|---|---|---|
| `RAF01OCT2023035365011100053SSANSTUC00GTDB` | Assam Kaziranga | 2023-10-01 | 666,760,371 | `dfd8733b4ba9c7dfdb6b78168e5a113c8c1c7f77afeafca169b86f825d0cf42b` | **PASS** |
| `RAF19OCT2024040821011100053SSANSTUC00GTDB` | Assam Kaziranga | 2024-10-19 | 685,125,425 | `9eb568f5669bfe97380cf7bc66860d5bfa780d60d3d526fc18e192770289139a` | **PASS** |
| `RAF06DEC2024041503011100053SSANSTUC00GTDB` | Assam Kaziranga | 2024-12-06 | 591,620,569 | `e305e5d3faad1fc7864f7b497b0a7dbf2d9e036e5fe237077e68fa799ca9d96e` | **PASS** |
| `RAF18MAY2026049005011100053SSANSTUC00GTDB` | Assam Kaziranga | 2026-05-18 | 691,060,594 | `f0bcab479dbb89225dff38b486459c2f71c3570f7bbe9e5cb8984296f83e6726` | **PASS** |
| `RAF08JAN2025041973010600058SSANSTUC00GTDC` | Chilika Lake | 2025-01-08 | 581,583,002 | `6af6a4990d4c94ba1f8d1e05b59fb6c02c6f85e9e02d17987cff916f63d8db79` | **PASS** |
| `RAF15FEB2025042512010600058SSANSTUC00GTDC` | Chilika Lake | 2025-02-15 | 582,866,340 | `a20ae3e8432a5df1ff3e4eef6551b8c08fc455e4bf7dd2660d2cf39815d48729` | **PASS** |

### 1.2 EOS-04 SAR Products (Medium Resolution ScanSAR L2B)

All SAR acquisitions are dual-polarization (DH: HH+HV), descending pass (D), right-looking (R) geocoded products (L2B) from the ISRO EOS-04 C-band radar platform.

| Scene ID | AOI | Acquisition Date | Size (bytes) | SHA-256 Digest | Integrity |
|---|---|---|---|---|---|
| `E04_SAR_MRS_13OCT2023_286234959019_9177_STUC00ZTD_11421_7_DH_D_R_N26396_E092611` | Assam | 2023-10-13 | 1,213,041,559 | `bcf6c7fc7cade14c95d48df4db80351cd78cbaf7f78fb770bbbbf9f506f5fe26` | **PASS** |
| `E04_SAR_MRS_11DEC2024_346234856410_15602_STUC00ZTD_20662_7_DH_D_R_N26396_E092613` | Assam | 2024-12-11 | 1,210,935,030 | `6c38db4f273374ff9dea92b5e18006c69cbfc6b72663b5f3e8e66345645e2f2f` | **PASS** |
| `E04_SAR_MRS_22MAY2026_142234711525_23569_STUC00ZTD_32026_7_DH_D_R_N26396_E092607` | Assam | 2026-05-22 | 1,218,950,411 | `75176cca88954e83354ee037b2f4e4b800696eef3697763c8bee7240cb6bb1b5` | **PASS** |

---

## 2. Cloud Mask Inventory & Pixel Accounting

Pixel-level cloud and validity status is stored as single-band GeoTIFF masks in `data/liss4-cloud-removal-data/masks/`. Four scenes have generated and validated masks; two scenes remain unmasked.

### 2.1 GeoTIFF Mask Files on Disk

| Scene ID / Filename | Size (bytes) | Target Dimensions | Grid Match | Status |
|---|---|---|---|---|
| `RAF19OCT2024040821011100053SSANSTUC00GTDB.tif` | 2,903,172 | 16,477 × 18,116 | True | Validated |
| `RAF06DEC2024041503011100053SSANSTUC00GTDB.tif` | 1,142,914 | 16,480 × 18,098 | True | Validated |
| `RAF08JAN2025041973010600058SSANSTUC00GTDC.tif` | 906,388 | 16,490 × 19,451 | True | Validated |
| `RAF15FEB2025042512010600058SSANSTUC00GTDC.tif` | 883,212 | 16,234 × 18,062 | True | Validated |

> [!NOTE]
> Scenes `RAF01OCT2023035365011100053SSANSTUC00GTDB` and `RAF18MAY2026049005011100053SSANSTUC00GTDB` currently have **no cloud masks generated**. Their cloud status is classified as `unknown_not_reviewed`.

### 2.2 Mask Validation Evidence & Pixel Class Breakdown

Mask review and classification adheres to the standardized 8-class remote sensing protocol defined in [`qc/mask_review_validation_assam.json`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/qc/mask_review_validation_assam.json) and [`qc/mask_review_validation_chilika.json`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/qc/mask_review_validation_chilika.json):
- `Class 0`: Valid clear land/water
- `Class 1`: Cloud
- `Class 2`: Shadow
- `Class 3`: Haze / unusable
- `Class 4`: Radiometric saturation
- `Class 5`: Invalid / NoData border
- `Class 255`: Unknown / unreviewed

#### Quantitative Pixel Class Distribution

| Scene ID | AOI | Clear (Cl 0) | Cloud (Cl 1) | Saturation (Cl 4) | NoData (Cl 5) | Unknown (Cl 255) | Valid Cloud Fraction |
|---|---|---|---|---|---|---|---|
| `RAF19OCT2024` | Assam Kaziranga | 651,164 | 54,669 | 4 | 204,928 | 42,579 | **7.74%** |
| `RAF06DEC2024` | Assam Kaziranga | 742,076 | 2,447 | 0 | 205,624 | 4,221 | **0.33%** |
| `RAF08JAN2025` | Chilika Lake | 719,407 | **0** | 0 | 169,425 | 0 | **0.00%** |
| `RAF15FEB2025` | Chilika Lake | 741,300 | **0** | 0 | 200,780 | 0 | **0.00%** |

*Note: Valid Cloud Fraction is calculated strictly over confirmed target pixels:*
$$\text{Valid Cloud Fraction} = \frac{N_{\text{cloud}}}{N_{\text{clear}} + N_{\text{cloud}}}$$

---

## 3. Critical Quality Discrepancies

Detailed audit of the dataset gates and manifests identified two severe structural failures in how samples were vetted and constructed.

> [!WARNING]
> ### Discrepancy 1: Chilika Lake Zero-Cloud Misclassification
> 
> - **Observed State:** Both scenes in the Chilika Lake pair (`RAF08JAN2025` and `RAF15FEB2025`) contain **exactly 0 cloud pixels** ($N_{\text{cloud}} = 0$).
> - **Manifest Defect:** Despite having 0% cloud cover, the pair `chilika_lake_odisha_RAF08JAN2025_RAF15FEB2025` was assigned status `accepted` in [`pairs.jsonl`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/manifests/accepted_real_pipeline/pairs.jsonl) and allocated to the `train` split in [`split.json`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/manifests/accepted_real_pipeline/split.json).
> - **Scientific Consequence:** Supervised optical cloud removal learns the mapping:
>   $$f_\theta(\mathbf{x}_{\text{cloudy}}, \mathbf{x}_{\text{hist}}, \mathbf{x}_{\text{SAR}}) \to \mathbf{y}_{\text{clear}}$$
>   If the target image $\mathbf{x}_{\text{target}}$ is completely cloudless, the target $\mathbf{x}_{\text{cloudy}} \equiv \mathbf{y}_{\text{clear}}$. Training on such pairs turns the task into an identity reconstruction problem ($f(\mathbf{x}) \approx \mathbf{x}$), penalizing the network for hallucinating terrain under genuine clouds and preventing the model from learning cloud removal.
> - **Root Cause:** Quality Gate 6 (Co-registration) and Gate 5 (Clear Reference) passed with high marks (0.928 px residual, phase correlation peak 0.7203), but no gate verified that the target image had a minimum cloud threshold.
> - **Mandatory Resolution:** 
>   1. Reclassify `chilika_lake_odisha_RAF08JAN2025_RAF15FEB2025` as `REJECTED_FOR_CLOUD_REMOVAL` (reason: `zero_target_cloud_coverage`).
>   2. Retain the pair strictly as an auxiliary benchmark for co-registration and radiometric consistency, but exclude from training.

> [!WARNING]
> ### Discrepancy 2: Assam Kaziranga Floodplain Role Inversion
> 
> - **Observed State:** In the Assam Kaziranga pair:
>   - `RAF19OCT2024`: 54,669 cloud pixels (**7.74% cloudy**)
>   - `RAF06DEC2024`: 2,447 cloud pixels (**0.33% cloudy**)
> - **Manifest Defect:** In [`pairs.jsonl`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/manifests/accepted_real_pipeline/pairs.jsonl#L2), the pair is configured with:
>   $$\text{target\_scene\_id} = \text{RAF06DEC2024 (Clear)}, \quad \text{historical\_scene\_id} = \text{RAF19OCT2024 (Cloudy)}$$
> - **Scientific Consequence:** The model is being trained to predict the clean December image while using the cloudy October image as the clear reference ground truth. In loss computation:
>   $$\mathcal{L} = \|\hat{\mathbf{y}} - \mathbf{y}_{\text{ref}}\|_1$$
>   the model is penalized against genuine cloud reflections in October, forcing the network to predict clouds instead of removing them.
> - **Root Cause:** The data preparation pipeline in `data.py` enforced a hard constraint:
>   $$t_{\text{reference}} < t_{\text{target}}$$
>   Because October 19, 2024 chronologically precedes December 06, 2024, the pipeline artificially forced October to be the historical reference and December to be the target.
> - **Mandatory Resolution:**
>   1. Relax the temporal causality constraint in `data.py` to allow bi-directional multi-temporal references ($\Delta t = |t_{\text{ref}} - t_{\text{target}}| \le 180 \text{ days}$).
>   2. Invert roles in [`pairs.jsonl`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/manifests/accepted_real_pipeline/pairs.jsonl): set October 19, 2024 as `target_scene_id` (cloudy input) and December 06, 2024 as `historical_scene_id` (clear reference).

---

## 4. Radiometric Calibration & Physics Contract

All six LISS-IV scenes share uniform physical sensor characteristics verified from archive-internal `BAND_META.txt` and [`qc/liss4_radiometry_evidence.json`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/qc/liss4_radiometry_evidence.json).

### 4.1 Sensor and Spectral Band Parameters

The Resourcesat-2A L4FX multispectral camera operates at 10-bit radiometric resolution (1024 discrete digital numbers, stored in `uint16` containers) with 5.0-meter ground sampling distance (GSD).

| Band ID | Name | Spectral Range ($\mu\text{m}$) | Center Wavelength ($\mu\text{m}$) | $L_{\min}$ | $L_{\max}$ | Calibration Scale Factor $k$ | Units |
|---|---|---|---|---|---|---|---|
| **B2** | Green | 0.52 – 0.59 | 0.555 | 0.0 | 52.0 | $52.0 / 1024.0 = 0.05078125$ | $\text{mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})$ |
| **B3** | Red | 0.62 – 0.68 | 0.650 | 0.0 | 47.0 | $47.0 / 1024.0 = 0.0458984375$ | $\text{mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})$ |
| **B4** | NIR | 0.77 – 0.86 | 0.815 | 0.0 | 31.5 | $31.5 / 1024.0 = 0.03076171875$ | $\text{mW}/(\text{cm}^2 \cdot \text{sr} \cdot \mu\text{m})$ |

### 4.2 Radiance Conversion Formula

Standard top-of-atmosphere spectral radiance $L_k$ for band $k$ is computed via:
$$L_k = L_{\min, k} + \left(\frac{\text{DN}_k}{2^{\text{BitsPerPixel}}}\right) \cdot (L_{\max, k} - L_{\min, k})$$

Since $L_{\min} = 0.0$ and $\text{BitsPerPixel} = 10$ across all bands:
$$L_k = \left(\frac{\text{DN}_k}{1024.0}\right) \cdot L_{\max, k}$$

For neural network modeling, inputs are normalized to the linear $[0, 1]$ interval preserving dynamic linearity:
$$x_{\text{norm}, k} = \frac{\text{DN}_k}{1023.0}$$

### 4.3 Processing Level and Map Projections

All optical scenes are Level-2 standard terrain-corrected products:
- **Processing Level:** `STD`
- **Resampling:** Cubic Convolution (`CC`)
- **DEM Correction:** `YES`
- **Datum:** `WGS_84`
- **Projections:**
  - Chilika Lake: `UTM Zone 45N` (`EPSG:32645`)
  - Assam Kaziranga: `UTM Zone 46N` (`EPSG:32646`)

---

## 5. Co-Registration Precision Evidence

Sub-pixel spatial co-registration between multi-temporal optical acquisitions is essential to avoid land-boundary hallucination during cloud reconstruction. Independent evaluations recorded in the QC archives provide rigorous quantitative validation:

### 5.1 Chilika Lake Investigation Pair (`RAF08JAN2025` – `RAF15FEB2025`)
- **Evidence Path:** [`qc/chilika_pair_investigation/chilika_investigation_report.json`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/qc/chilika_pair_investigation/chilika_investigation_report.json)
- **Header Georeferencing Offset:** $\Delta x = -0.251\text{ px}$, $\Delta y = +0.040\text{ px}$ (raw shift $< 0.3\text{ px}$)
- **Raw Phase Correlation Response:** $0.7203$
- **ORB-RANSAC Alignment:**
  - Inlier feature matches: $652$
  - Mean residual error: **$0.928\text{ pixels}$ ($4.64\text{ m}$)**
  - Affine scale factor: $1.0008$
- **Spatial Overlap:** $99.0\%$

### 5.2 Assam Kaziranga Investigation Pair (`RAF19OCT2024` – `RAF06DEC2024`)
- **Evidence Path:** [`qc/close_pair_investigation/registration_precision_report.json`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/qc/close_pair_investigation/registration_precision_report.json)
- **Header Georeferencing Offset:** Unaligned header shows systematic bias: $\Delta x = +12.96\text{ px}$ ($64.78\text{ m}$), $\Delta y = -55.67\text{ px}$ ($-278.33\text{ m}$).
- **ORB-RANSAC Affine Coregistration:**
  - Total initial matches: $943$
  - Inlier feature count: $427$ (inlier ratio $45.28\%$)
  - Mean residual error: **$0.840\text{ pixels}$ ($4.20\text{ m}$)**
  - Residual phase correlation response: $0.4784$
- **Spatial Overlap:** $99.3\%$

---

## 6. Bhoonidhi Catalogue Status & Screening Capacity

To address the shortage of cloudy training pairs identified in the discrepancy audit, an audit of the NRSC Bhoonidhi Open Data catalogue was performed across three target Areas of Interest (AOIs).

| AOI Identifier | Geographical Region | Bounding Box [W, S, E, N] | Online LISS-IV Scenes | Online EOS-04 SAR Scenes | Total Online LISS-IV Available |
|---|---|---|---|---|---|
| `assam_kaziranga_floodplain` | Assam Kaziranga Floodplain | `[92.85, 26.35, 93.08, 26.58]` | 48 | 19 | 48 |
| `chilika_lake_odisha` | Chilika Lake Lagoon | `[85.15, 19.65, 85.38, 19.88]` | 39 | 19 | 39 |
| `kerala_kochi_foothills` | Kochi & Western Ghats Foothills | `[76.25, 9.85, 76.48, 10.08]` | 31 | 14 | 31 |
| **Total** | | | **118** | **52** | **118** |

### Catalogue Screening Bottleneck & Thumbnail Feasibility
- **CloudPercent Field Inutility:** The Bhoonidhi STAC metadata reports `CloudPercent: -NA-` across 100% of the 118 LISS-IV records. Catalogue querying cannot automatically isolate cloudy scenes.
- **Quicklook Availability:** Every online LISS-IV catalogue entry includes a publicly accessible JPEG quicklook asset (`~150 KB` per scene). Screening scenes by downloading thumbnails enables fast visual verification without downloading full `~600 MB` archives.

---

## 7. Status of Uninspected On-Disk Scenes

Two optical archives currently present on disk have undergone initial archive inspection but have not yet undergone cloud-mask generation or validation:

1. **`RAF01OCT2023035365011100053SSANSTUC00GTDB`**
   - **Acquisition Date:** 2023-10-01
   - **AOI:** Assam Kaziranga
   - **Archive Size:** 666,760,371 bytes
   - **Inspection Status:** Archive integrity passed, `ACC_REP.txt` and `BAND_META.txt` inspected.
   - **Mask Status:** **None generated.** Cloud status remains `unknown_not_reviewed`.
   - **Pairing Opportunity:** Can form a multi-temporal pair with `E04_SAR_MRS_13OCT2023` (temporal baseline $\Delta t = 12\text{ days}$).

2. **`RAF18MAY2026049005011100053SSANSTUC00GTDB`**
   - **Acquisition Date:** 2026-05-18
   - **AOI:** Assam Kaziranga
   - **Archive Size:** 691,060,594 bytes
   - **Inspection Status:** Archive integrity passed, tie-points inspected.
   - **Mask Status:** **None generated.** Cloud status remains `unknown_not_reviewed`.
   - **Pairing Opportunity:** Co-incident with `E04_SAR_MRS_22MAY2026` (temporal baseline $\Delta t = 4\text{ days}$).

---

## 8. Current Manifest State & Remediation Matrix

The active manifest files in `manifests/accepted_real_pipeline/` are out of sync with physical and scientific reality.

### 8.1 Active Manifest Audit

| Manifest File | File Path | Current Status | Defect Description | Required Action |
|---|---|---|---|---|
| `scenes.jsonl` | [`manifests/.../scenes.jsonl`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/manifests/accepted_real_pipeline/scenes.jsonl) | 4 scenes accepted, `training_eligible: true` | Chilika scenes marked `training_eligible: true` despite having 0 clouds. October Assam marked `cloud_status: clear` despite 7.7% cloud. | Update cloud status and training eligibility per scene. |
| `pairs.jsonl` | [`manifests/.../pairs.jsonl`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/manifests/accepted_real_pipeline/pairs.jsonl) | 2 pairs accepted | Chilika accepted for training; Assam inverted (clear target, cloudy ref). | Invert Assam target/ref roles; reclassify Chilika to benchmark only. |
| `split.json` | [`manifests/.../split.json`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/manifests/accepted_real_pipeline/split.json) | 2-way pilot split: Chilika (`train`), Assam (`val`) | The sole training pair has 0% cloud cover. Zero cloudy training samples exist! | Reconfigure split once candidate pairs are screened. |

---

## 9. Corrective Action Plan & Conclusions

The Phase A dataset audit confirms that while physical rasters, metadata, and cryptographic checksums are intact and authoritative, the dataset manifests cannot be used for cloud-removal model training without the following four remediation steps:

1. **Reclassify Chilika Lake Pair:**
   - Change `chilika_lake_odisha_RAF08JAN2025_RAF15FEB2025` status in `pairs.jsonl` from `accepted` to `rejected_for_training`.
   - Set rejection reason to `zero_target_cloud_coverage`.
   - Retain scene rasters exclusively for clear-sky registration and radiometric benchmarking.
2. **Invert Assam Kaziranga Pair Roles:**
   - Update `data.py` to support bi-directional temporal reference matching ($|t_{\text{target}} - t_{\text{ref}}| \le 180\text{ days}$).
   - Set `target_scene_id = RAF19OCT2024` (7.7% cloud input) and `historical_scene_id = RAF06DEC2024` (0.3% clear reference ground truth).
3. **Screen Uninspected On-Disk Scenes:**
   - Generate and validate cloud masks for `RAF01OCT2023` and `RAF18MAY2026`.
   - Determine if either scene contains genuine cloud coverage to construct additional real LISS-IV pairs.
4. **Catalogue Expansion via Quicklooks:**
   - Utilize the 118 identified online Bhoonidhi LISS-IV scenes.
   - Execute an automated quicklook thumbnail screening workflow across Assam and Kerala AOIs to locate genuinely cloudy scenes with paired clear references before downloading full-volume archives.
