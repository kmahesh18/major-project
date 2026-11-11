# Dataset Readiness Review & Training-Readiness Decision

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Date:** October 13, 2026  
**Status:** BLOCKED — current strict QC has 0 accepted pairs; split remains strictly blocked; training is disabled

---

## 1. Executive Decision

> [!IMPORTANT]
> **Decision: DO NOT TRAIN**  
> All 4 on-disk optical candidate pairs have been systematically evaluated against Gates 1–7. The result is **0 accepted pairs**, **1 unresolved pilot pair** (`RAF19OCT2024` / `RAF06DEC2024`, pending human review checklist signoff), and **3 rejected pairs** (Chilika Jan/Feb 2025: zero target clouds; Chilika Monsoon Aug/Jul 2025: Gate 6 strict failure with 4 inliers, 0.008 ratio, 0.0171 phase peak; Assam Apr/Mar 2025: 30.9% reference cloud cover + Gate 6 failure with 5 inliers, 0.03 ratio, 0.0158 phase peak).
> The active split manifest (`manifests/accepted_real_pipeline/split.json`) reports `status: blocked` with reason `"No accepted real_liss4 pairs; unresolved/rejected records cannot enter a split."`. Training on unverified or rejected pairs is strictly prohibited.

```
Summary Metric Card:
├── Total Verified Raw Archives:     13 (10 LISS-IV optical + 3 EOS-04 SAR)
├── Total Storage:                   ~10.2 GB compressed; ~21.8 GB uncompressed
├── On-Disk Optical Candidate Pairs: 4 evaluated pairs
│   ├── Accepted:                    0 pairs (training eligibility: FALSE)
│   ├── Unresolved Pilot:            1 pair (Assam Oct/Dec 2024; human review package ready)
│   └── Formally Rejected:           3 pairs (Chilika 2025 benchmark, Chilika Monsoon 2025, Assam Spring 2025)
├── Active Split Status:             BLOCKED (exit code 2; split.json status: blocked)
├── Screened Catalogue Candidates:   118 scenes across 3 AOIs (8 candidate pairs identified)
├── Upstream Bhoonidhi Status:       Aug–Sep 2024 batch returns HTTP 500; alternatives confirmed HTTP 200 OK
├── Historical Patch Artifacts:      64 train + 32 val; retained for audit only, ineligible for training
└── Multimodal SAR Staging:          3 EOS-04 MRS archives extracted, coregistered, staged for auxiliary input
```

---

## 2. Complete Evidence Reconciliation Across All On-Disk Pairs

### Pair 1: Assam Kaziranga Floodplain (`RAF19OCT2024` / `RAF06DEC2024`) — UNRESOLVED Pilot
- **Roles:** Target = `RAF19OCT2024` (7.7% cloud), Clear Reference = `RAF06DEC2024` (0.3% cloud).
- **Temporal Baseline:** 48 days (bidirectional reference supported by `src/cloudremoval/data.py`).
- **Spatial QC:** 99.3% spatial overlap ($7.20\text{ km}^2$), ORB RANSAC affine residual 0.84 px with **427 inliers** and **47.8% inlier ratio**.
- **Ground-Truth Supervision Validity:** **99.29%** ($16,984,610\text{ px}$) of October clouds fall directly on Class 0 (clear ground) in December. Only 0.71% ($120,782\text{ px}$) overlap December cloud/shadow.
- **Review Package:** Full review package generated in [`data/liss4-cloud-removal-data/qc/mask_review/assam_oct_dec_review/`](file:///home/mahi/Documents/major-project/data/liss4-cloud-removal-data/qc/mask_review/assam_oct_dec_review/) with 40 high-resolution PNG crops covering dense cumulus, agricultural fields, forest edges, and Brahmaputra sandbars.
- **Current Disposition:** Held as **UNRESOLVED** pending formal human signoff of the decision checklist in [`docs/reports/assam_pair_human_review_package.md`](file:///home/mahi/Documents/major-project/docs/reports/assam_pair_human_review_package.md). Not promoted to `accepted`.

### Pair 2: Chilika Lake Monsoon (`RAF26AUG2025` / `RAF09JUL2025`) — REJECTED (Gate 6)
- **Roles:** Target = `RAF26AUG2025` (80.4% cloud), Reference = `RAF09JUL2025` (1.0% cloud).
- **Reconciliation of Residual Discrepancy:** Earlier reports claimed a "1.134 px residual (PASS)". Re-audit revealed this was an artifact of fitting an unconstrained affine model to **only 4 inliers** (0.008 inlier ratio, 0.8%) with a near-zero phase correlation peak of $0.0171$.
- **Physical Root Cause:** Severe monsoon surface alteration. July 9 reflects pre-monsoon dry soil, whereas August 26 reflects complete monsoon waterlogging, submerged delta margins, and shifting lagoon spits under 80.4% cloud cover. Keypoint matching fails physically, not algorithmically.
- **Current Disposition:** Permanently **REJECTED** under Gate 6 (`ERR_REGISTRATION_INLIERS_BELOW_100`, `ERR_REGISTRATION_INLIER_RATIO_BELOW_40_PERCENT`, `ERR_REGISTRATION_PHASE_PEAK_BELOW_0_30`).

### Pair 3: Assam Kaziranga Spring (`RAF29APR2025` / `RAF12MAR2025`) — REJECTED (Gate 4 & Gate 6)
- **Roles:** Target = `RAF29APR2025` (97.1% cloud), Reference = `RAF12MAR2025` (**30.9% cloud**).
- **Gate Violations:**
  - Gate 4 (Cloud & Mask): Reference scene contains **30.9% cloud cover**, severely violating the clear-sky ground-truth requirement ($\le 5\%$).
  - Gate 6 (Registration): Only **5 RANSAC inliers** found (3.0% inlier ratio, peak 0.0158).
- **Current Disposition:** Formally **REJECTED** in `manifests/accepted_real_pipeline/pairs.jsonl` and recorded in `qc/candidate_qc_assam_apr_mar_2025.json`.

### Pair 4: Chilika Lake Winter Benchmark (`RAF08JAN2025` / `RAF15FEB2025`) — REJECTED (Diagnostic)
- **Roles:** Target = `RAF15FEB2025` (0.0% cloud), Reference = `RAF08JAN2025` (0.0% cloud).
- **Rejection Reason:** Zero target cloud coverage ($0.0\%$). Pair is physically incapable of training or evaluating cloud removal.
- **Current Disposition:** **REJECTED** for supervised cloud removal; retained as a clear-sky radiometric transfer benchmark only.

---

## 3. Experimental Configuration Readiness

### Configuration 1: Optical-Only Cloud Removal
- **Inputs:** Cloudy optical target ($I_{cloudy}$, Bands 2/3/4) + Binary cloud mask ($M_{cloud}$)
- **Supervision:** Clear optical reference ($I_{clear}$, Bands 2/3/4), masked to valid pixels
- **Status:** **BLOCKED_PENDING_QC**
- **Readiness:** 0 accepted training pairs. Split manifest is blocked. Patch extraction and training cannot proceed.

### Configuration 2: Multitemporal Optical Cloud Removal
- **Inputs:** Cloudy optical target + Temporally adjacent clear optical reference + Cloud mask
- **Supervision:** Clear optical reference
- **Status:** **BLOCKED_PENDING_QC**
- **Readiness:** Requires accepted target/reference pairs. Blocked by 0-accepted state.

### Configuration 3: Multimodal SAR–Optical Cloud Removal
- **Inputs:** Cloudy optical target + Co-temporal EOS-04 SAR (HH/HV backscatter) + Cloud mask
- **Supervision:** Clear optical reference
- **Status:** **DIAGNOSTIC / STAGED**
- **Readiness:** 3 EOS-04 MRS archives are extracted and spatial coregistration code is verified in `scripts/run_spatial_qc.py`. Cross-modal inputs are staged and ready once optical training pairs are cleared.

---

## 4. Path to Unblocking and Minimum Research Corpus

To transition from the current blocked state to an accepted research corpus:

```mermaid
flowchart TD
    A["Current State: 0 Accepted Pairs / Split Blocked"] --> B{"Action 1: Human Mask Signoff on Assam Oct/Dec 2024?"}
    B -- "If Approved" --> C["Assam Oct/Dec 2024 Promoted to Accepted (Pilot Val/Train)"]
    B -- "If Rejected" --> D["Assam Oct/Dec 2024 Formally Rejected"]
    
    A --> E["Action 2: Targeted Download of Online-Verified Pairs"]
    E --> F["Assam Path 112 Jan/Mar 2026 (Both HTTP 200 OK)"]
    E --> G["Assam Path 111 Jan/Feb 2024 (Both HTTP 200 OK)"]
    E --> H["Kerala June 2024 Target (HTTP 200 OK) + Ref Search"]
    
    F --> I["Execute Gates 1–7 Full-Resolution QC"]
    G --> I
    H --> I
    
    I --> J{"Passes All Gates?"}
    J -- "Yes" --> K["Multi-AOI Research Corpus Formed (Train / Val / Test)"]
    J -- "No" --> L["Rejected with Audit Receipts"]
```

1. **Step 1 (Human Mask Review):** User reviews the 40 PNG assets in `qc/mask_review/assam_oct_dec_review/` and signs off the checklist in `docs/reports/assam_pair_human_review_package.md`.
2. **Step 2 (Online Acquisition):** Download verified online candidates outside the HTTP 500 Aug–Sep batch (Priority 1: Assam Path 112 Jan/Mar 2026; Priority 2: Assam Path 111 Jan/Feb 2024).
3. **Step 3 (Full-Resolution QC):** Subject newly acquired archives to automated Gates 1–7 (archive CRC/SHA-256, band metadata, radiometry, cloud mask generation, ORB RANSAC registration, and temporal gap checks).
4. **Step 4 (Split Generation):** Once $\ge 2$ independent AOI groups pass all gates, re-run `split_manifest.py` to achieve `status: ready_for_training`.

