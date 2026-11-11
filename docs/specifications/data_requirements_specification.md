# Data Requirements Specification (Phase B)
**Defensible Scientific Acceptance Criteria for Multi-Temporal SAR–Optical Cloud Removal Using Resourcesat-2A LISS-IV Imagery**

- **Document Version:** 1.0.0
- **Status:** APPROVED / BASELINE SPECIFICATION
- **Target Sensor:** Resourcesat-2A LISS-IV (L4FX, MX70)
- **Enhancement Modality:** EOS-04 SAR (Medium Resolution ScanSAR, MRS)
- **System Objective:** Grounded Multi-Temporal Cloud Removal Pipeline
- **Applicable Standards:** CEOS-ARD / NRSC Bhoonidhi Open Data Standards

---

## 1. Sensor & Product Specification

This specification governs the ingestion and qualification of primary optical observations from the Resourcesat-2A mission operated by the Indian Space Research Organisation (ISRO) / National Remote Sensing Centre (NRSC).

### 1.1 Sensor Payload & Geometry

| Parameter | Authoritative Value | Verification Reference |
| :--- | :--- | :--- |
| **Spacecraft Platform** | Resourcesat-2A (IRS-R2A) | NRSC Satellite User Handbook |
| **Sensor Instrument** | Linear Imaging Self-Scanning Sensor IV (LISS-IV / L4FX) | ISRO R2A Sensor Specs |
| **Operating Mode** | Mono / Multispectral 70 km Swath Mode (MX70) | Product Metadata `Mode=MX` |
| **Product Level** | Level-2 (L2 - Standard Ortho/Georeferenced Product) | `ProductLevel=L2` |
| **Nominal Spatial Resolution** | 5.8 m nadir ground sampling distance (GSD) | Sensor Optical Design |
| **Product Pixel Spacing** | 5.0 m × 5.0 m (standard resampled square grid) | GeoTIFF PixelScale |
| **Map Projection & Datum** | Universal Transverse Mercator (UTM), WGS84 Datum | GeoTIFF GeoKeyDirectoryTag |
| **Resampling Kernel** | Cubic Convolution (CC) | Product Generation Sidecar |
| **Radiometric Quantization** | 10-bit unsigned integer ($DN \in [0, 1023]$), stored as `uint16` | GeoTIFF SampleFormat / BitsPerPixel |

### 1.2 Spectral Bands & Calibrated Radiometry

The LISS-IV instrument acquires imagery across three spectral bands in the visible and near-infrared (VNIR) spectrum:

| Band Index | Band Identifier | Wavelength Range ($\mu\text{m}$) | Band Name / Spectral Region | Nominal Saturation Radiance ($L_{max}$) |
| :---: | :---: | :---: | :---: | :---: |
| **1** | Band 2 (B2) | $0.52 - 0.59$ | Green | Variable by season/metadata ($\sim 52.0\text{ mW}/(\text{cm}^2\cdot\text{sr}\cdot\mu\text{m})$) |
| **2** | Band 3 (B3) | $0.62 - 0.68$ | Red | Variable by season/metadata ($\sim 47.0\text{ mW}/(\text{cm}^2\cdot\text{sr}\cdot\mu\text{m})$) |
| **3** | Band 4 (B4) | $0.77 - 0.86$ | Near-Infrared (NIR) | Variable by season/metadata ($\sim 31.5\text{ mW}/(\text{cm}^2\cdot\text{sr}\cdot\mu\text{m})$) |

> [!IMPORTANT]
> Raw digital numbers ($DN$) must be calibrated to Top-Of-Atmosphere (TOA) spectral radiance prior to normalization and feature extraction. Authoritative calibration parameters must be parsed directly from the product metadata (`BAND_META.txt` / `leader.xml`).

For all LISS-IV bands, the minimum detectable radiance offset is defined as $L_{min} = 0.0$. TOA spectral radiance $L_b$ for band $b$ is computed as:

$$L_b = DN_b \times \left(\frac{L_{max, b}}{1024.0}\right) \quad \left[\text{mW}/(\text{cm}^2\cdot\text{sr}\cdot\mu\text{m})\right]$$

---

## 2. Multimodal SAR Specification (Optional Enhancement)

To enable cloud penetration under thick convective cloud cover where optical transmission is zero, the reconstruction pipeline supports structural and dielectric backscatter guidance from ISRO's EOS-04 (RISAT-1A) mission.

### 2.1 Sensor Payload & Product Parameters

| Parameter | Requirement / Specification |
| :--- | :--- |
| **Spacecraft Platform** | EOS-04 (Earth Observation Satellite-04 / RISAT-1A) |
| **Instrument Type** | Active Microwave Synthetic Aperture Radar (C-Band, $\lambda \approx 5.54\text{ cm}$, $f_0 = 5.405\text{ GHz}$) |
| **Operating Mode** | Medium Resolution ScanSAR (MRS) Mode |
| **Product Processing Level** | Level-2B (L2B - Terrain-corrected / Geocoded Orthorectified Ground Range) |
| **Polarimetric Channels** | Dual-polarization: $\text{HH} + \text{HV}$ |
| **Spatial Resolution / GSD** | $\sim 25\text{ m}$ nominal spatial resolution (grid resampled to target 5.0 m LISS-IV grid via bilinear/spline) |
| **Calibrated Radiometry** | Calibrated Backscatter Coefficient $\sigma^0$ (Sigma-Nought in dB or linear scale) |
| **Radiometric Units** | $\sigma^0 = 10 \cdot \log_{10}(DN^2) - K_{cal} \quad [\text{dB}]$ |
| **Temporal Proximity Criterion** | $|\Delta t_{SAR - Optical}| \le 15\text{ days}$ relative to the target optical observation |

### 2.2 Role of SAR Conditioning
SAR backscatter provides dielectric, rough surface, and geometric structure invariants invariant to atmospheric moisture and cloud liquid water. However, SAR backscatter $\sigma^0$ is **never** used as optical ground truth or direct pixel supervision. It serves strictly as an auxiliary cross-modal spatial conditioning tensor $\mathbf{S} \in \mathbb{R}^{2 \times H \times W}$.

---

## 3. Cloud-Removal Pair Definition

A valid cloud-removal training pair comprises a cloudy target optical scene paired with an authoritative, temporally adjacent clear reference scene over an identical geographic footprint.

```
       Target Optical Date (t_target)                 Reference Optical Date (t_ref)
   ┌────────────────────────────────────┐         ┌────────────────────────────────────┐
   │                                    │         │                                    │
   │      I_cloudy (Cloudy Scene)       │         │       I_clear (Clear Reference)    │
   │     Contains target cloud layer    │         │      Temporally adjacent optical   │
   │                                    │         │                                    │
   └─────────────────┬──────────────────┘         └─────────────────┬──────────────────┘
                     │                                              │
                     │                 Learned Mapping              │
                     ▼         ──────────────────────────────►      ▼
           M_cloud (Cloud Mask)   f(I_cloudy, M_cloud, [S, I_hist])     Supervision Loss
                                                                    Ω_valid pixels ONLY
```

### 3.1 Mathematical Mapping Formulation
Let:
- $I_{cloudy} \in \mathbb{R}^{C \times H \times W}$: Top-of-atmosphere radiance of the cloudy target observation, where $C = 3$ (B2, B3, B4).
- $M_{cloud} \in \{0, 1\}^{H \times W}$: Binary cloud mask ($1 = \text{cloud/haze/shadow}$, $0 = \text{clear/valid surface}$).
- $I_{clear} \in \mathbb{R}^{C \times H \times W}$: Top-of-atmosphere radiance of the clear reference observation.
- $S \in \mathbb{R}^{2 \times H \times W}$: Optional co-registered EOS-04 SAR backscatter channels (HH, HV).
- $I_{hist} \in \mathbb{R}^{C \times H \times W}$: Optional historical clear optical observation.

The model parameterizes a reconstruction operator $f_\theta$:

$$\hat{I}_{clear} = f_\theta\left(I_{cloudy}, M_{cloud}, S, I_{hist}\right)$$

### 3.2 Loss Masking & Valid Pixel Domain ($\Omega_{valid}$)
Supervision loss is strictly constrained to clear, uncorrupted pixels in the ground-truth reference image. Training loss computed over corrupted, cloudy, or NoData pixels in the reference scene is scientifically invalid.

$$\mathcal{L} = \frac{1}{|\Omega_{valid}|} \sum_{p \in \Omega_{valid}} \ell\left(\hat{I}_{clear}(p), I_{clear}(p)\right)$$

where the valid pixel evaluation domain $\Omega_{valid}$ is defined by:

$$\Omega_{valid} = \left\{ p = (y, x) \in \{1, \dots, H\} \times \{1, \dots, W\} \;\middle|\; M_{clear}(p) = 0 \;\land\; M_{nodata}(p) = 0 \;\land\; M_{sat}(p) = 0 \right\}$$

- $M_{clear}(p) = 0$: The reference scene pixel is strictly verified cloud-free and shadow-free.
- $M_{nodata}(p) = 0$: Neither target nor reference pixel falls into border or missing data regions.
- $M_{sat}(p) = 0$: Neither target nor reference pixel exceeds the detector dynamic range.

---

## 4. Acceptance Gates (Mathematical Criteria)

To eliminate unverified, contaminated, or misregistered imagery from entering the research pipeline, every ingested product and candidate pair must sequentially pass nine deterministic gates.

```mermaid
flowchart TD
    G1[Gate 1: Archive Integrity] -->|PASS| G2[Gate 2: Metadata & Band Semantics]
    G2 -->|PASS| G3[Gate 3: Radiometric Calibration]
    G3 -->|PASS| G4[Gate 4: Cloud Mask Provenance]
    G4 -->|PASS| G5[Gate 5: Cloud Coverage Thresholds]
    G5 -->|PASS| G6[Gate 6: Spatial Co-registration]
    G6 -->|PASS| G7[Gate 7: Temporal Suitability]
    G7 -->|PASS| G8[Gate 8: Dataset Licensing]
    G8 -->|PASS| G9[Gate 9: Final Acceptance Decision]
    
    G1 -.->|FAIL| REJ[REJECTED with Audit Log]
    G2 -.->|FAIL| REJ
    G3 -.->|FAIL| REJ
    G4 -.->|FAIL| REJ
    G5 -.->|FAIL| REJ
    G6 -.->|FAIL| REJ
    G7 -.->|FAIL| REJ
    G8 -.->|FAIL| REJ
```

### Gate 1: Archive Integrity
- **ZIP CRC-32 Validation:** All internal archive members within `.zip` packages must verify against their header CRC-32 checksums without extraction errors.
- **SHA-256 Digest Verification:** An authoritative SHA-256 cryptographic digest must be computed upon download and matched against the recorded manifest receipt:
  $$\text{SHA256}(\text{ArchiveFile}) == \text{Hash}_{\text{receipt}}$$

### Gate 2: Product Metadata & Band Semantics
- **Quantization & Depth:** `BitsPerPixel` must equal 10. Bit allocation must conform to unsigned 16-bit container format (`uint16`).
- **Band Structure:** GeoTIFF or product directory must explicitly contain Bands 2, 3, and 4 (`BandNumbers = 234`). Single-band panchromatic extractions are rejected.
- **Georeferencing Metadata:** The GeoTIFF must contain valid CRS projection definitions, well-formed affine transformation matrices, and non-zero ground sample spacing ($5.0\text{ m} \pm 0.1\text{ m}$).

### Gate 3: Radiometric Calibration
- **Calibration Source:** $L_{min}$ and $L_{max}$ parameters must be parsed directly from product metadata (`BAND_META.txt` or XML sidecars). Hardcoded heuristic radiances are prohibited.
- **Calibration Linearity:** Scaling factor is defined as $\text{Scale}_b = \frac{L_{max, b}}{1024.0}$, $\text{Offset}_b = L_{min, b} = 0.0$ for all bands $b \in \{2, 3, 4\}$. Output units: $\text{mW}/(\text{cm}^2\cdot\text{sr}\cdot\mu\text{m})$.
- **Detector Saturation Threshold:** Radiance saturation ($DN \ge 1023$) represents non-linear clipping. Saturated pixels (Class 4) must not dominate:
  $$\frac{|\{p \in \Omega_{\text{footprint}} : DN(p) \ge 1023\}|}{|\Omega_{\text{valid}}| } < 0.01 \quad (< 1.0\%)$$

### Gate 4: Cloud Mask Provenance
- **Mask Grid Conformity:** Full-scene GeoTIFF mask must exist at the native raster resolution ($5.0\text{ m}$), matching spatial dimensions $H \times W$ and affine transform identical to the optical product.
- **Authoritative Classification Taxonomy:** Mask values must conform strictly to the 8-class remote sensing classification standard:
  - `0`: Clear / Valid Surface
  - `1`: Opaque Thick Cloud
  - `2`: Cloud Shadow
  - `3`: Semi-transparent Thin Cloud / Haze
  - `4`: Optical Detector Saturation
  - `5`: NoData / Out-of-swath Border
  - `255`: Unverified / Unknown Status
- **Quality Assurance Provenance:** Masks automatically generated by uncalibrated heuristic thresholding without human QA or validated reference models are marked `255` and rejected for training.

### Gate 5: Cloud Coverage Thresholds
Let $N_k = |\{p \in \Omega_{\text{footprint}} : M(p) = k\}|$ be the pixel count for class $k$. The active atmospheric contamination fraction is defined as:

$$F_{\text{cloud}} = \frac{N_1 + N_3}{N_0 + N_1 + N_2 + N_3 + N_4}$$

- **Cloudy Target Scene ($I_{cloudy}$):**
  $$F_{\text{cloud}}(I_{cloudy}) \ge 0.05 \quad (\ge 5.0\%)$$
  Target scenes with $F_{\text{cloud}} < 5.0\%$ do not present sufficient cloud contamination for reconstruction evaluation.
- **Clear Reference Scene ($I_{clear}$):**
  $$F_{\text{cloud}}(I_{clear}) \le 0.02 \quad (\le 2.0\% \text{ within overlapping intersection})$$
  Any candidate reference scene with $F_{\text{cloud}} > 0.02$ requires manual boundary masking or is disqualified.
- **Degenerate Pair Rejection:** A candidate pair where both scenes exhibit $F_{\text{cloud}} < 0.05$ is rejected as non-informative.

### Gate 6: Spatial Co-registration
- **Geographic Overlap:** Intersection area of valid footprints must satisfy:
  $$\frac{\text{Area}(\Omega_{\text{target}} \cap \Omega_{\text{reference}})}{\min(\text{Area}(\Omega_{\text{target}}), \text{Area}(\Omega_{\text{reference}}))} \ge 0.80 \quad (\ge 80.0\%)$$
- **Tie-Point Feature Matching:** Evaluated via Oriented FAST and Rotated BRIEF (ORB) feature extraction across high-contrast, non-cloud regions coupled with RANSAC affine/homographic estimation:
  - Valid inlier matches: $N_{\text{inliers}} \ge 100$
  - Inlier ratio: $\frac{N_{\text{inliers}}}{N_{\text{total}}} \ge 0.40$
- **Registration Residual Bound:** Mean Root Mean Square Error (RMSE) across RANSAC inlier tie points must not exceed:
  $$\text{RMSE}_{\text{reg}} \le 1.50\text{ pixels} \quad (\le 7.5\text{ m})$$
  Sub-pixel accuracy ($\text{RMSE}_{\text{reg}} \le 0.5\text{ pixels}$) is preferred.
- **Phase Correlation Peak:** Sub-window Fourier phase correlation peak metric $\rho_{\text{max}} > 0.30$ across cloud-free landmarks to guarantee visual alignment.

### Gate 7: Temporal Suitability
- **Temporal Baseline ($\Delta t$):**
  $$\Delta t = |t_{\text{target}} - t_{\text{ref}}| \le 60\text{ days (preferred)}, \quad \Delta t \le 90\text{ days (hard cutoff)}$$
- **Directionality:** Bi-directional pairing is permitted ($t_{\text{ref}} < t_{\text{target}}$ or $t_{\text{ref}} > t_{\text{target}}$) provided phenological stability is maintained.
- **Regional Land-Cover Dynamics Assessment:**
  - *Assam Kaziranga Floodplain:* Pre-monsoon vs. post-monsoon flood dynamics (June–September) induce severe river morphology shifts; pairs crossing peak inundation without water-mask conditioning are rejected.
  - *Agricultural Terrains:* Cropping cycle transitions (fallow $\leftrightarrow$ vegetative peak) can cause phenological ground truth shifts; NDVI baseline divergence must be recorded.
  - *Chilika Coastal Lagoon:* Tidal and seasonal water extents fluctuate; water-boundary stability must be verified.

### Gate 8: Dataset Licensing & Provenance
- **Data Origin:** Ingested imagery must originate from official NRSC Bhoonidhi Open Data catalogues.
- **Traceability:** Every ingested raster must preserve full metadata lineage: Satellite, Sensor, Mode, Path, Row, Date, Orbit Number, Processing Level, and Bhoonidhi Product ID.
- **Redistribution Compliance:** Raw downloaded archives are stored locally in the ignored data root (`data/liss4-cloud-removal-data/`); public release is restricted to processed feature arrays and open reproducible manifest specifications.

### Gate 9: Final Acceptance Decision
All candidate pairs must be classified into one of three explicit operational states:
1. `ACCEPTED_FOR_TRAINING`: Passes Gates 1–8 with confirmed cloudy target ($F_{cloud} \ge 5\%$) and pristine reference ($F_{cloud} \le 2\%$).
2. `ACCEPTED_FOR_EVALUATION`: Passes Gates 1–8 with validated cloud distribution; reserved exclusively for held-out evaluation benchmarking.
3. `REJECTED`: Fails any gate, annotated with machine-readable failure reason codes (e.g., `ERR_REGISTRATION_RESIDUAL_EXCEEDED`, `ERR_CLOUD_CONTAMINATED_REFERENCE`).

---

## 5. Staged Corpus Sizing

To ensure research progress while upholding strict acceptance criteria, data ingestion proceeds across three structured development tiers.

```mermaid
graph LR
    subgraph Sizing["Dataset Progression Tiers"]
        T1["Pilot Corpus<br/>(1-2 Verified Pairs)<br/>Smoke Tests & Overfit"] --> T2["Minimum Research Corpus<br/>(3-5 AOIs, 3+ Pairs)<br/>Benchmark Comparison"]
        T2 --> T3["Expansion Corpus<br/>(8-12 AOIs, 10+ Pairs)<br/>Ablations & Generalization"]
    end
```

| Corpus Tier | Target Size & AOI Scope | Split Architecture | Target Scientific Capability |
| :--- | :--- | :--- | :--- |
| **Tier 1: Pilot Corpus** *(Current Capability)* | • $1 - 2$ verified pairs<br>• $1 - 2$ independent geographic AOIs | `train`: 1 pair<br>`val`: 1 pair<br>`test`: None | • End-to-end pipeline verification<br>• Architecture smoke tests & tiny-overfit verification<br>• Checkpoint saving/reloading determinism<br>• Masked loss validation |
| **Tier 2: Minimum Research Corpus** *(Target)* | • $3 - 5$ independent geographic AOIs<br>• $\ge 3$ verified pairs<br>• Geographic diversity: Floodplain, Coastal Lagoon, Agricultural/Hilly | `train`: 2 pairs<br>`val`: 1 pair<br>`test`: 1+ held-out AOI pair | • Statistically defensible comparison against baselines<br>• Leakage-free cross-scene evaluation<br>• Evaluation of optical vs. multitemporal architectures |
| **Tier 3: Expansion Corpus** *(Aspirational)* | • $8 - 12$ diverse geographic AOIs<br>• $10+$ verified pairs<br>• Broad seasonal, terrain, and cloud-type variance | `train`: 6–8 pairs<br>`val`: 2 pairs<br>`test`: 2–3 held-out pairs | • Model generalizability and ablation studies<br>• Published diffusion/bridge architecture benchmarking<br>• Cross-seasonal robustness characterization |

---

## 6. Experimental Configuration Readiness

The dataset specification establishes explicit data contracts for three model configurations.

### Configuration 1: Optical-Only Cloud Removal
Reconstructs obscured optical radiance relying solely on spatial context from unclouded regions within the same scene.

$$\hat{I}_{clear} = f_{\theta}\left(I_{cloudy}, M_{cloud}\right)$$

- **Tensors Ingested:** $I_{cloudy} \in \mathbb{R}^{3 \times H \times W}$, $M_{cloud} \in \{0, 1\}^{1 \times H \times W}$
- **Supervision Target:** $I_{clear} \in \mathbb{R}^{3 \times H \times W}$, evaluated on $\Omega_{valid}$
- **Minimum Data Requirement:** 1 verified pair passing Gates 1–9.
- **Baseline Models:** Persistence baseline, Optical ResNet / Small U-Net.

### Configuration 2: Multitemporal Optical Cloud Removal
Leverages temporal redundancy by conditioning on a past or future clear optical observation of the same scene.

$$\hat{I}_{clear} = f_{\theta}\left(I_{cloudy}, M_{cloud}, I_{hist}\right)$$

- **Tensors Ingested:** $I_{cloudy} \in \mathbb{R}^{3 \times H \times W}$, $M_{cloud} \in \{0, 1\}^{1 \times H \times W}$, $I_{hist} \in \mathbb{R}^{3 \times H \times W}$
- **Supervision Target:** $I_{clear} \in \mathbb{R}^{3 \times H \times W}$, evaluated on $\Omega_{valid}$
- **Minimum Data Requirement:** 1 verified pair with $\Delta t \le 60\text{ days}$ and confirmed land-cover stationarity.

### Configuration 3: Multimodal SAR–Optical Cloud Removal
Incorporates active microwave backscatter to reconstruct high-frequency surface structure under thick cloud formations.

$$\hat{I}_{clear} = f_{\theta}\left(I_{cloudy}, M_{cloud}, S_{\text{EOS04}}, [I_{hist}]\right)$$

- **Tensors Ingested:** $I_{cloudy} \in \mathbb{R}^{3 \times H \times W}$, $M_{cloud} \in \{0, 1\}^{1 \times H \times W}$, $S_{\text{EOS04}} \in \mathbb{R}^{2 \times H \times W}$ (HH, HV backscatter)
- **Supervision Target:** $I_{clear} \in \mathbb{R}^{3 \times H \times W}$, evaluated on $\Omega_{valid}$
- **Minimum Data Requirement:** 1 verified LISS-IV optical pair with co-temporal EOS-04 SAR ($\Delta t \le 15\text{ days}$) passing Gate 6 co-registration.

---

## 7. Anti-Patterns (Explicit Scientific Prohibitions)

To maintain scientific integrity and prevent invalid evaluation results, the following practices are strictly prohibited:

> [!CAUTION]
> ### 1. Never label a clear image as cloudy
> Unverified images must never be given assumed cloud status. Misclassifying clear scenes as cloudy corrupts the conditioning distribution.
>
> ### 2. Never use SAR as optical ground truth
> Microwave backscatter ($\sigma^0$) captures dielectric and roughness properties, not optical reflectance. SAR is strictly an auxiliary input tensor, never a supervision label.
>
> ### 3. Never label synthetic cloud fixtures as real data
> Synthetic cloud masks or simulated obscurations used for code unit tests, loader verification, or overfit checks must remain in the `synthetic` data track and must never be merged with real LISS-IV benchmarks.
>
> ### 4. Never leak spatial patches across splits
> Random patch extraction prior to scene-level splitting creates spatial autocorrelation leakage. Spatial scenes and geographic AOIs must be split **before** patch extraction.
>
> ### 5. Never accept all-clear pairs for cloud removal training
> A pair where both target and reference scenes exhibit $F_{cloud} < 0.05$ teaches identity mapping and does not provide training signal for cloud reconstruction.
>
> ### 6. Never accept cloud-contaminated reference scenes
> Reference scenes with unmasked clouds ($F_{cloud} > 0.02$) penalize the network for predicting actual clear surface reflectance.
>
> ### 7. Never tune hyperparameters on the test split
> The held-out test split must remain untouched until final evaluation of frozen checkpoints to prevent optimistic performance bias.

---

## 8. Document Lineage & Review

| Version | Date | Author / Agent | Changes / Notes |
| :---: | :---: | :---: | :--- |
| `1.0.0` | 2026-10-12 | Documentation Specialist | Initial baseline specification for Phase B dataset acceptance. |

**Related Documentation:**
- Architectural Overview: [ARCHITECTURE.md](file:///home/mahi/Documents/major-project/ARCHITECTURE.md)
- Research Execution Plan: [PLAN.md](file:///home/mahi/Documents/major-project/PLAN.md)
- Project Constraints: [AGENTS.md](file:///home/mahi/Documents/major-project/AGENTS.md)
