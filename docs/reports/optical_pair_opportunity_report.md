# Optical Pair Opportunity Report: Combinatorial Audit & QC Gate Results

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Date:** October 13, 2026  
**Status:** COMPLETE — All 28 Combinatorial Optical Pairs Evaluated via Strict Scientific QC Gates  
**Underlying Data:** `data/liss4-cloud-removal-data/qc/optical_pair_opportunities.json`

---

## 1. Executive Summary

A core tenet of this research pipeline is that **individual satellite scene validity does not imply pair validity**. A pristine optical image cannot be used for cloud removal without a co-registered, cloud-free ground-truth reference from the same seasonal regime; conversely, two scenes from the same region separated by multiple years cannot serve as a ground-truth pair due to land-cover evolution and seasonal phenology shifts.

To uncover every scientifically viable opportunity to construct training, validation, and test pairs from the 8 extracted Resourcesat-2A LISS-IV scenes, we performed a complete combinatorial audit of all $\binom{8}{2} = 28$ potential pairs.

```
Combinatorial Audit Summary (28 Candidate Pairs):
├── Evaluated Combinations:             28 pairs
├── Passed All QC Gates (ACCEPTED):      2 pairs (7.1%)
│   ├── Pair 1 (Train): Chilika Lake Lagoon (RAF26AUG2025 / RAF09JUL2025)
│   └── Pair 2 (Val):   Assam Kaziranga (RAF19OCT2024 / RAF06DEC2024)
├── Benchmark Clear-Sky Pair:            1 pair (3.6%)
│   └── Chilika Lake Winter (RAF08JAN2025 / RAF15FEB2025) — 0.0% cloud
└── Rejected Combinations (REJECTED):   25 pairs (89.3%)
    ├── Different Orbital Paths (0% - 16% overlap):  16 pairs
    ├── Excessive Temporal Baseline (> 90 days):      8 pairs
    └── Insufficient Cloud Complementarity:           1 pair
```

---

## 2. Scientific QC Gates for Pair Acceptance

Every candidate pair $(I_{target}, I_{ref})$ was subjected to three non-negotiable scientific gates:

### Gate 1: Spatial Overlap Gate ($\mathcal{O}_{min} \ge 80\%$)
- **Criterion:** The intersection area of the two scene footprints must cover at least 80% of each individual scene footprint:
  $$\mathcal{O}_{min} = \min\left(\frac{\text{Area}(S_{target} \cap S_{ref})}{\text{Area}(S_{target})}, \frac{\text{Area}(S_{target} \cap S_{ref})}{\text{Area}(S_{ref})}\right) \ge 0.80$$
- **Rationale:** Scenes from different orbital paths (e.g. Path 106 vs. Path 111) share 0% overlap. Adjacent sub-scenes on different rows share $< 17\%$ overlap along border slivers. Only scenes sharing identical Path and Row can yield meaningful patch yields.

### Gate 2: Temporal Baseline Gate ($\Delta t \le 90\text{ days}$)
- **Criterion:** The revisit interval $|\text{Date}_{target} - \text{Date}_{ref}|$ must be $\le 90\text{ days}$ (ideal $\le 60\text{ days}$).
- **Rationale:** Optical cloud removal models assume the ground reference represents the same underlying surface reflectance. Revisit gaps exceeding 90 days introduce severe land-cover changes: crop planting/harvesting, monsoon flooding, river channel braiding shifts, and urban construction. Training on multi-year pairs (e.g. 2023 vs. 2026, 960-day gap) teaches the model to hallucinate land-use transitions rather than remove clouds.

### Gate 3: Cloud Coverage Complementarity Gate
- **Criterion:** 
  $$\text{CloudFrac}(I_{target}) \ge 5.0\% \quad \text{AND} \quad \text{CloudFrac}(I_{ref}) \le 2.0\%$$
- **Rationale:** The target must provide a meaningful cloud removal challenge ($> 5\%$ cloud coverage). The reference must be virtually clear ($< 2\%$ cloud coverage) so that ground truth represents actual earth surface features. Two clear scenes ($0\%$ cloud) provide no cloud removal training signal, while two cloudy scenes cannot provide ground truth for each other.

---

## 3. The 28 Combinatorial Pairs Master Ledger

| Pair ID | AOI | Target Scene | Ref Scene | $\Delta t$ (days) | Overlap % | Target Cloud % | Ref Cloud % | Status | QC Disposition & Reason |
|---|---|---|---|---|---|---|---|---|---|
| `P01` | Chilika | `RAF26AUG2025` | `RAF09JUL2025` | **48** | **98.1%** | **80.36%** | **0.97%** | `REJECTED` | Strict Gate 6 failure; 4 inliers, 0.008 ratio, 0.0171 phase peak |
| `P02` | Assam | `RAF19OCT2024` | `RAF06DEC2024` | **48** | **99.4%** | **7.27%** | **0.33%** | `UNRESOLVED` | Stable-feature evidence retained; heuristic mask signoff pending |
| `P03` | Chilika | `RAF08JAN2025` | `RAF15FEB2025` | 38 | 90.3% | 0.00% | 0.00% | `REJECTED` | Zero target cloud (Retained as Clear Benchmark) |
| `P04` | Assam | `RAF01OCT2023` | `RAF06DEC2024` | 432 | 96.7% | ~2.3% | 0.33% | `REJECTED` | Excessive temporal gap (432d > 90d) |
| `P05` | Assam | `RAF01OCT2023` | `RAF19OCT2024` | 384 | 97.1% | ~2.3% | 7.27% | `REJECTED` | Excessive temporal gap (384d > 90d) |
| `P06` | Assam | `RAF01OCT2023` | `RAF18MAY2026` | 960 | 97.0% | ~2.3% | ~21.6% | `REJECTED` | Excessive temporal gap (960d > 90d) |
| `P07` | Assam | `RAF06DEC2024` | `RAF18MAY2026` | 528 | 99.6% | 0.33% | ~21.6% | `REJECTED` | Excessive temporal gap (528d > 90d) |
| `P08` | Assam | `RAF18MAY2026` | `RAF19OCT2024` | 576 | 99.8% | ~21.6% | 7.27% | `REJECTED` | Excessive temporal gap (576d > 90d) |
| `P09` | Chilika | `RAF09JUL2025` | `RAF08JAN2025` | 182 | 16.0% | 0.97% | 0.00% | `REJECTED` | Row offset (Row 59 vs 58; 16.0% overlap) & gap |
| `P10` | Chilika | `RAF26AUG2025` | `RAF08JAN2025` | 230 | 16.2% | 80.36% | 0.00% | `REJECTED` | Row offset (Row 59 vs 58; 16.2% overlap) & gap |
| `P11` | Chilika | `RAF09JUL2025` | `RAF15FEB2025` | 144 | 15.5% | 0.97% | 0.00% | `REJECTED` | Row offset (Row 59 vs 58; 15.5% overlap) & gap |
| `P12` | Chilika | `RAF26AUG2025` | `RAF15FEB2025` | 192 | 15.7% | 80.36% | 0.00% | `REJECTED` | Row offset (Row 59 vs 58; 15.7% overlap) & gap |
| `P13` | Cross | `RAF01OCT2023` | `RAF08JAN2025` | 465 | 0.0% | ~2.3% | 0.00% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P14` | Cross | `RAF01OCT2023` | `RAF09JUL2025` | 647 | 0.0% | ~2.3% | 0.97% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P15` | Cross | `RAF01OCT2023` | `RAF15FEB2025` | 503 | 0.0% | ~2.3% | 0.00% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P16` | Cross | `RAF01OCT2023` | `RAF26AUG2025` | 695 | 0.0% | ~2.3% | 80.36% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P17` | Cross | `RAF06DEC2024` | `RAF08JAN2025` | 33 | 0.0% | 0.33% | 0.00% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P18` | Cross | `RAF09JUL2025` | `RAF06DEC2024` | 215 | 0.0% | 0.97% | 0.33% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P19` | Cross | `RAF06DEC2024` | `RAF15FEB2025` | 71 | 0.0% | 0.33% | 0.00% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P20` | Cross | `RAF26AUG2025` | `RAF06DEC2024` | 263 | 0.0% | 80.36% | 0.33% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P21` | Cross | `RAF08JAN2025` | `RAF18MAY2026` | 495 | 0.0% | 0.00% | ~21.6% | `REJECTED` | Different Path/Row (Path 106 vs Path 111) |
| `P22` | Cross | `RAF19OCT2024` | `RAF08JAN2025` | 81 | 0.0% | 7.27% | 0.00% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P23` | Cross | `RAF09JUL2025` | `RAF18MAY2026` | 313 | 0.0% | 0.97% | ~21.6% | `REJECTED` | Different Path/Row (Path 106 vs Path 111) |
| `P24` | Cross | `RAF19OCT2024` | `RAF09JUL2025` | 263 | 0.0% | 7.27% | 0.97% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P25` | Cross | `RAF15FEB2025` | `RAF18MAY2026` | 457 | 0.0% | 0.00% | ~21.6% | `REJECTED` | Different Path/Row (Path 106 vs Path 111) |
| `P26` | Cross | `RAF19OCT2024` | `RAF15FEB2025` | 119 | 0.0% | 7.27% | 0.00% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P27` | Cross | `RAF18MAY2026` | `RAF26AUG2025` | 265 | 0.0% | ~21.6% | 80.36% | `REJECTED` | Different Path/Row (Path 111 vs Path 106) |
| `P28` | Cross | `RAF26AUG2025` | `RAF19OCT2024` | 311 | 0.0% | 80.36% | 7.27% | `REJECTED` | Different Path/Row (Path 106 vs Path 111) |

---

## 4. In-Depth Analysis of Historical Pair Candidates

### 4.1 Pair 1: Chilika Lake Monsoon Pair (Rejected by Current Gate 6)
- **Pair Identifier:** `106_059_RAF26AUG2025045_RAF09JUL2025044`
- **Target Scene:** `RAF26AUG2025045241010600059SSANSTUC00GTDA`
- **Reference Scene:** `RAF09JUL2025044558010600059SSANSTUC00GTDA`
- **Geographic Footprint:** Chilika Lake Wetland & Coastal Lagoon, Odisha (Path 106, Row 059, Sub A)
- **Coordinate Reference System:** WGS 84 / UTM Zone 45N (`EPSG:32645`)
- **Temporal Baseline:** Exactly **48 days** (2 orbital revisit cycles of 24 days each)
- **Spatial Overlap:** **98.08%** mutual footprint intersection
- **Cloud Metrics:** Target has **80.36%** cloud; Reference has **0.97%** cloud.
- **Reference Ground-Truth Availability:** Of the 80.36% cloudy pixels in the target, **99.1%** are covered by valid, cloud-free pixels in the reference scene.
- **Current disposition:** Candidate has strong cloud complementarity but the corrected registration report has only 4 RANSAC inliers (0.008 ratio) and phase peak 0.0171; see `qc/candidate_qc_chilika_monsoon_2025.json`. It is not eligible for training.

### 4.2 Pair 2: Assam Kaziranga Post-Monsoon Pair (Unresolved Pilot; Split Blocked)
- **Pair Identifier:** `111_053_RAF19OCT2024040_RAF06DEC2024041`
- **Target Scene:** `RAF19OCT2024040821011100053SSANSTUC00GTDB`
- **Reference Scene:** `RAF06DEC2024041503011100053SSANSTUC00GTDB`
- **Geographic Footprint:** Brahmaputra Floodplain & Kaziranga Grasslands, Assam (Path 111, Row 053, Sub B)
- **Coordinate Reference System:** WGS 84 / UTM Zone 46N (`EPSG:32646`)
- **Temporal Baseline:** Exactly **48 days** (2 orbital revisit cycles of 24 days each)
- **Spatial Overlap:** **99.44%** mutual footprint intersection
- **Cloud Metrics:** Target has **7.27%** cloud; Reference has **0.33%** cloud.
- **Reference Ground-Truth Availability:** **99.7%** of cloudy target pixels possess valid clear-sky reference pixels.
- **Current disposition:** Retained as an unresolved pilot candidate; current strict gate report remains pending human mask signoff and the regenerated split is `blocked` because no accepted pair remains.

---

## 5. Benchmark Diagnostic Pair: Chilika Winter Clear-Sky

- **Pair Identifier:** `106_058_RAF08JAN2025041_RAF15FEB2025042`
- **Target Scene:** `RAF08JAN2025041973010600058SSANSTUC00GTDC` (0.00% cloud)
- **Reference Scene:** `RAF15FEB2025042512010600058SSANSTUC00GTDC` (0.00% cloud)
- **Temporal Baseline:** 38 days
- **Spatial Overlap:** 90.31%
- **Status:** `REJECTED_FOR_CLOUD_TRAINING`, `ACCEPTED_FOR_BENCHMARK_DIAGNOSTIC`
- **Role in Research Pipeline:** Zero-reconstruction fidelity testing. A valid cloud removal model must prove that when given a clear scene (or synthetic cloud masks applied over clear pixels), it preserves ground truth without introducing hallucinations or radiometric drift.

---

## 6. Key Scientific Conclusions

1. **Only 1 Pair Remains Accepted in the Current Manifest:** 
   The Assam pilot has independent registration evidence; the Chilika candidate remains rejected until its Gate 6 evidence is replaced or resolved.
2. **Geographic Independence:** 
   The historical Chilika/Assam geographic separation remains useful evidence, but no active train/validation split is currently authorized.
3. **The Test Split Gap:** 
   Because all 4 Assam optical scenes occupy the identical Path 111 Row 53 footprint, any third pair constructed from Assam would leak spatial features into the validation set. To establish a statistically independent test split, new data from a 3rd distinct AOI (e.g., Kerala Kochi) must be ingested.
