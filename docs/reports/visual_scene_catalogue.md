# Visual Scene-Review Catalogue: Multi-Modal Satellite Previews & Inspection Notes

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Date:** October 13, 2026  
**Status:** Historical catalogue retained; current inventory contains 13 extracted products and Phase-2 review overlays are tracked separately  
**Preview Directory:** `data/liss4-cloud-removal-data/qc/visual_catalogue/`  
**Catalogue Index:** `data/liss4-cloud-removal-data/qc/visual_catalogue/visual_catalogue_index.json`

---

## 1. Executive Summary & Scientific Disclaimer

This visual catalogue provides qualitative, decimation-resampled preview imagery for all **11 satellite products** (8 Resourcesat-2A LISS-IV optical scenes and 3 EOS-04 SAR scenes) extracted from the local repository archives. 

> [!CAUTION]
> **Scientific Data Integrity Disclaimer (Display vs. Training Pipeline):**
> The PNG images referenced in this catalogue are 8-bit downsampled visualizations generated strictly for qualitative visual screening, cloud morphology assessment, and spatial artifact detection. 
> 
> - **Display Data:** 8-bit RGB PNGs ($0 - 255$) generated via 2%–98% percentile linear contrast stretching on valid non-zero pixels.
> - **Scientific / Training Data:** All model training, validation, patch extraction, and quantitative benchmarking **MUST** ingest the native 16-bit GeoTIFFs directly:
>   - Optical: 10-bit integer digital numbers ($0 \le DN \le 1023$) converted to Top-of-Atmosphere (TOA) spectral radiance ($L_{TOA}$) via authoritative sensor calibration gains ($L_{max}$).
>   - SAR: 16-bit integer amplitude rasters converted to calibrated radar backscatter cross-section ($\sigma^0$ or $\gamma^0$) using the processor calibration constant $K$ and Local Incidence Angle ($\theta_{LIA}$).
> - **Never** train or evaluate models on 8-bit visual previews.

---

## 2. Visualization Specifications & Band Formulations

### 2.1 Optical LISS-IV Color Formulations

Resourcesat-2A LISS-IV is a 3-band multispectral instrument lacking a native blue band ($0.45 - 0.52\text{ }\mu\text{m}$):
- **Band 2 (Green):** $0.52 - 0.59\text{ }\mu\text{m}$
- **Band 3 (Red):** $0.62 - 0.68\text{ }\mu\text{m}$
- **Band 4 (NIR):** $0.77 - 0.86\text{ }\mu\text{m}$

To provide intuitive visual screening, two standard composite modes are rendered for every optical scene:

1. **Natural Color Proxy (Simulated True Color RGB):**
   - **Red Channel:** Band 3 (Red)
   - **Green Channel:** Band 2 (Green)
   - **Blue Channel:** Synthesized visible blue proxy:
     $$B_{proxy} = \text{clip}\Big(0.8 \cdot DN_{B2} - 0.2 \cdot DN_{B3}, 0, 1023\Big)$$
   - *Purpose:* Provides human-interpretable natural coloration where vegetation appears green, bare soil tan/brown, and clouds bright white.

2. **Standard False-Color Infrared (CIR Composite):**
   - **Red Channel:** Band 4 (NIR)
   - **Green Channel:** Band 3 (Red)
   - **Blue Channel:** Band 2 (Green)
   - *Purpose:* Accurately distinguishes thick/thin clouds (white/cyan) from dense chlorophyll vegetation (intense red) and turbid open water (dark blue/black).

3. **Mask Triptych (Where Calibrated Cloud Masks Exist):**
   - Side-by-side composite: [1] Natural RGB, [2] Calibrated Cloud/Shadow Mask (Cloud=White, Shadow=Gray, Clear=Black), [3] False-Color CIR.

### 2.2 SAR EOS-04 Color & Backscatter Formulations

EOS-04 Level-2B products contain calibrated co-polarized (HH) and cross-polarized (HV) amplitude rasters:

1. **Dual-Polarization False-Color Composite:**
   - **Red Channel:** $\sigma^0_{HH}\text{ [dB]}$ (sensitive to surface roughness, double-bounce structures, and built-up terrain)
   - **Green Channel:** $\sigma^0_{HV}\text{ [dB]}$ (sensitive to volume scattering in vegetation canopy)
   - **Blue Channel:** $\sigma^0_{HH} - \sigma^0_{HV}\text{ [dB]}$ (cross-polarization ratio, sensitive to depolarization and surface type)
   - *Stretch:* 2%–98% percentile linear stretch on valid swath pixels.

2. **Single-Band Physical Maps:**
   - $\sigma^0_{HH}$ Backscatter map (grayscale in dB)
   - $\sigma^0_{HV}$ Backscatter map (grayscale in dB)
   - Local Incidence Angle (LIA) map (grayscale in degrees, range $20^\circ - 50^\circ$)

---

## 3. Optical Scene Visual Review (8 Scenes)

### 3.1 Chilika Lake Lagoon (Path 106, Row 058/059 — EPSG:32645)

#### Scene 1: `RAF26AUG2025045241010600059SSANSTUC00GTDA` (Primary Training Target)
- **Acquisition Date:** 26-AUG-2025 (Monsoon)
- **Path/Row:** `106` / `059` (Sub-scene A)
- **Cloud Coverage:** **80.36%** (Thick convective cumulonimbus, extensive cloud shadows, thin cirrus fringes)
- **Valid Data Fraction:** 78.6%
- **Associated Preview Files:**
  - Natural RGB: `.../RAF26AUG2025045241010600059SSANSTUC00GTDA_natural_rgb.png`
  - False-Color CIR: `.../RAF26AUG2025045241010600059SSANSTUC00GTDA_cir_false_color.png`
  - Mask Triptych: `.../RAF26AUG2025045241010600059SSANSTUC00GTDA_mask_triptych.png`
- **Visual Inspection Notes:** Dense monsoon cloud deck covers majority of Chilika lagoon northern wetlands and agricultural hinterland. Coastal barrier spit visible through clear southern breaks. Cloud mask captures thick cores and diffuse cloud edges cleanly without misclassifying bright sandspits.

#### Scene 2: `RAF09JUL2025044558010600059SSANSTUC00GTDA` (Primary Training Reference)
- **Acquisition Date:** 09-JUL-2025 (Monsoon Pre-break)
- **Path/Row:** `106` / `059` (Sub-scene A)
- **Cloud Coverage:** **0.97%** (Isolated cumulus puffs, negligible cloud cover)
- **Valid Data Fraction:** 78.7%
- **Associated Preview Files:**
  - Natural RGB: `.../RAF09JUL2025044558010600059SSANSTUC00GTDA_natural_rgb.png`
  - False-Color CIR: `.../RAF09JUL2025044558010600059SSANSTUC00GTDA_cir_false_color.png`
  - Mask Triptych: `.../RAF09JUL2025044558010600059SSANSTUC00GTDA_mask_triptych.png`
- **Visual Inspection Notes:** Exceptional clear-sky acquisition during monsoon season. Lagoon boundaries, wetland macrophytes, and river delta channels are crisply resolved. Perfect radiometric and spatial partner for `RAF26AUG2025` (48-day temporal baseline, identical sub-scene footprint).

#### Scene 3: `RAF08JAN2025041973010600058SSANSTUC00GTDC` (Clear-sky Benchmark)
- **Acquisition Date:** 08-JAN-2025 (Winter Post-monsoon)
- **Path/Row:** `106` / `058` (Sub-scene C)
- **Cloud Coverage:** **0.00%** (Completely cloud-free)
- **Valid Data Fraction:** 80.9%
- **Associated Preview Files:**
  - Natural RGB: `.../RAF08JAN2025041973010600058SSANSTUC00GTDC_natural_rgb.png`
  - False-Color CIR: `.../RAF08JAN2025041973010600058SSANSTUC00GTDC_cir_false_color.png`
  - Mask Triptych: `.../RAF08JAN2025041973010600058SSANSTUC00GTDC_mask_triptych.png`
- **Visual Inspection Notes:** Pristine winter atmospheric transmission. No haze or cloud. Agricultural fields in post-harvest stubble and winter crop cycle. 

#### Scene 4: `RAF15FEB2025042512010600058SSANSTUC00GTDC` (Clear-sky Benchmark)
- **Acquisition Date:** 15-FEB-2025 (Winter Late)
- **Path/Row:** `106` / `058` (Sub-scene C)
- **Cloud Coverage:** **0.00%** (Completely cloud-free)
- **Valid Data Fraction:** 78.7%
- **Associated Preview Files:**
  - Natural RGB: `.../RAF15FEB2025042512010600058SSANSTUC00GTDC_natural_rgb.png`
  - False-Color CIR: `.../RAF15FEB2025042512010600058SSANSTUC00GTDC_cir_false_color.png`
  - Mask Triptych: `.../RAF15FEB2025042512010600058SSANSTUC00GTDC_mask_triptych.png`
- **Visual Inspection Notes:** Completely clear acquisition 38 days after Scene 3. Excellent benchmark pair for testing zero-reconstruction error and model preservation of clear pixels.

---

### 3.2 Assam Kaziranga Floodplain (Path 111, Row 053 — EPSG:32646)

#### Scene 5: `RAF19OCT2024040821011100053SSANSTUC00GTDB` (Primary Validation Target)
- **Acquisition Date:** 19-OCT-2024 (Post-monsoon Retreat)
- **Path/Row:** `111` / `053` (Sub-scene B)
- **Cloud Coverage:** **7.27%** (Scattered cumulus clouds with distinctive geometric shadows over floodplain)
- **Valid Data Fraction:** 78.5%
- **Associated Preview Files:**
  - Natural RGB: `.../RAF19OCT2024040821011100053SSANSTUC00GTDB_natural_rgb.png`
  - False-Color CIR: `.../RAF19OCT2024040821011100053SSANSTUC00GTDB_cir_false_color.png`
  - Mask Triptych: `.../RAF19OCT2024040821011100053SSANSTUC00GTDB_mask_triptych.png`
- **Visual Inspection Notes:** Brahmaputra sandbars and alluvial channels clearly visible. Scattered cumulus clouds cast sharp shadows southwest of cloud centroids. Ideal test case for localized cloud inpainting without overwhelming entire image structure.

#### Scene 6: `RAF06DEC2024041503011100053SSANSTUC00GTDB` (Primary Validation Reference)
- **Acquisition Date:** 06-DEC-2024 (Winter Dry)
- **Path/Row:** `111` / `053` (Sub-scene B)
- **Cloud Coverage:** **0.33%** (Virtually clear, localized light river haze)
- **Valid Data Fraction:** 78.5%
- **Associated Preview Files:**
  - Natural RGB: `.../RAF06DEC2024041503011100053SSANSTUC00GTDB_natural_rgb.png`
  - False-Color CIR: `.../RAF06DEC2024041503011100053SSANSTUC00GTDB_cir_false_color.png`
  - Mask Triptych: `.../RAF06DEC2024041503011100053SSANSTUC00GTDB_mask_triptych.png`
- **Visual Inspection Notes:** Exceptional winter reference image. Brahmaputra braided river channels and grassland margins are sharply defined. 48-day temporal baseline with Scene 5.

#### Scene 7: `RAF01OCT2023035365011100053SSANSTUC00GTDB` (Candidate Unpaired Scene)
- **Acquisition Date:** 01-OCT-2023
- **Path/Row:** `111` / `053` (Sub-scene B)
- **Cloud Coverage:** ~2.3% (Scattered light clouds)
- **Valid Data Fraction:** 78.4%
- **Associated Preview Files:**
  - Natural RGB: `.../RAF01OCT2023035365011100053SSANSTUC00GTDB_natural_rgb.png`
  - False-Color CIR: `.../RAF01OCT2023035365011100053SSANSTUC00GTDB_cir_false_color.png`
- **Visual Inspection Notes:** High-water stage of Brahmaputra River following 2023 monsoon. Temporal match with SAR scene `13OCT2023` (+12 days).

#### Scene 8: `RAF18MAY2026049005011100053SSANSTUC00GTDB` (Candidate Unpaired Scene)
- **Acquisition Date:** 18-MAY-2026
- **Path/Row:** `111` / `053` (Sub-scene B)
- **Cloud Coverage:** ~21.6% (Pre-monsoon convective cloud bands)
- **Valid Data Fraction:** 78.5%
- **Associated Preview Files:**
  - Natural RGB: `.../RAF18MAY2026049005011100053SSANSTUC00GTDB_natural_rgb.png`
  - False-Color CIR: `.../RAF18MAY2026049005011100053SSANSTUC00GTDB_cir_false_color.png`
- **Visual Inspection Notes:** Pre-monsoon thunderstorms. Significant cloud coverage across northern half of swath. Temporal match with SAR scene `22MAY2026` (+4 days).

---

## 4. SAR Scene Visual Review (3 Scenes — Assam Kaziranga)

All 3 SAR products are EOS-04 C-band Level-2B MRS products covering Assam Kaziranga in UTM Zone 46N (`EPSG:32646`).

#### Scene 9: `E04_SAR_MRS_11DEC2024_346234856410_15602_STUC00ZTD_20662_7_DH_D_R_N26396_E092613`
- **Acquisition Date:** 11-DEC-2024 (Descending pass)
- **Polarizations:** Dual-Pol HH + HV ($10.0\text{ m}$ spacing)
- **Dimensions:** $18,722 \times 18,902$ pixels
- **Temporal Baseline with Optical:** **+5 days from `RAF06DEC2024`**; **+53 days from `RAF19OCT2024`**
- **Associated Preview Files:**
  - Dual-Pol Composite: `.../E04_SAR_MRS_11DEC2024_..._dual_pol_rgb.png`
  - HH Backscatter: `.../E04_SAR_MRS_11DEC2024_..._hh_backscatter.png`
  - HV Backscatter: `.../E04_SAR_MRS_11DEC2024_..._hv_backscatter.png`
  - LIA Map: `.../E04_SAR_MRS_11DEC2024_..._lia_incidence_angle.png`
- **Visual Inspection Notes:** Smooth water bodies in Brahmaputra appear dark black (specular reflection), while riverine forests and tea plantations exhibit strong green volume scattering in HV. Urban structures and rocky bluffs exhibit intense red/yellow double bounce in HH. LIA varies smoothly across range from $22^\circ$ (near range) to $48^\circ$ (far range).

#### Scene 10: `E04_SAR_MRS_13OCT2023_286234959019_9177_STUC00ZTD_11421_7_DH_D_R_N26396_E092611`
- **Acquisition Date:** 13-OCT-2023 (Descending pass)
- **Polarizations:** Dual-Pol HH + HV ($10.0\text{ m}$ spacing)
- **Temporal Baseline with Optical:** **+12 days from `RAF01OCT2023`**
- **Associated Preview Files:**
  - Dual-Pol Composite: `.../E04_SAR_MRS_13OCT2023_..._dual_pol_rgb.png`
  - HH Backscatter: `.../E04_SAR_MRS_13OCT2023_..._hh_backscatter.png`
  - HV Backscatter: `.../E04_SAR_MRS_13OCT2023_..._hv_backscatter.png`
  - LIA Map: `.../E04_SAR_MRS_13OCT2023_..._lia_incidence_angle.png`
- **Visual Inspection Notes:** High-flood stage visible along Brahmaputra banks. Flooded riparian grasslands show distinct enhanced double-bounce backscatter (trunks standing in water).

#### Scene 11: `E04_SAR_MRS_22MAY2026_142234711525_23569_STUC00ZTD_32026_7_DH_D_R_N26396_E092607`
- **Acquisition Date:** 22-MAY-2026 (Descending pass)
- **Polarizations:** Dual-Pol HH + HV ($10.0\text{ m}$ spacing)
- **Temporal Baseline with Optical:** **+4 days from `RAF18MAY2026`**
- **Associated Preview Files:**
  - Dual-Pol Composite: `.../E04_SAR_MRS_22MAY2026_..._dual_pol_rgb.png`
  - HH Backscatter: `.../E04_SAR_MRS_22MAY2026_..._hh_backscatter.png`
  - HV Backscatter: `.../E04_SAR_MRS_22MAY2026_..._hv_backscatter.png`
  - LIA Map: `.../E04_SAR_MRS_22MAY2026_..._lia_incidence_angle.png`
- **Visual Inspection Notes:** Pre-monsoon dry season baseflow. Extensive exposed sandbars in Brahmaputra. Excellent backscatter contrast between water, sediment, and emergent vegetation.

---

## 5. Summary & Archival Location

All 29 generated visual preview PNG files and the master lookup table `visual_catalogue_index.json` are maintained under:
```
data/liss4-cloud-removal-data/qc/visual_catalogue/
```
These assets remain permanently decoupled from model inputs, providing a transparent, auditable visual baseline for data gatekeeping and paper figures.
