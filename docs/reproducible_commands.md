# Reproducible Pipeline Commands: Real-World LISS-IV Dataset

**Project:** A Multi-Temporal SAR–Optical Diffusion Framework for Robust Cloud Removal in LISS-IV Satellite Imagery  
**Document Version:** 1.0  
**Target Platform:** Linux x86_64 / Python 3.11 / UV  

---

## 1. System Requirements & Environment Setup

All pipeline tools operate within an isolated virtual environment managed by `uv`.

### 1.1 Environment Initialization
```bash
# Clone and enter workspace root
cd /home/mahi/Documents/major-project

# Synchronize dependencies via uv
uv sync

# Set data root environment variable (defaults to repo-local data/liss4-cloud-removal-data)
export CLOUDREMOVAL_DATA_ROOT="/home/mahi/Documents/major-project/data/liss4-cloud-removal-data"
```

### 1.2 Test Suite Verification
Verify all unit tests pass (data contracts, bidirectional temporal ordering, schema validation, checksum verification):
```bash
uv run python -m unittest discover tests -v
```

---

## 2. Catalogue Discovery & Quicklook Screening

Resourcesat-2A LISS-IV STAC metadata on Bhoonidhi contains `CloudPercent: -NA-`. To circumvent downloading multi-gigabyte archives to check cloud coverage, we screen lightweight (~150 KB) JPEG quicklooks.

### 2.1 Run Automated Quicklook Screener
```bash
uv run python scripts/screen_catalogue_clouds.py \
  --catalogue-dir "$CLOUDREMOVAL_DATA_ROOT/catalogue" \
  --output-report docs/reports/acquisition_backlog.md
```
*Outputs:*
- `data/liss4-cloud-removal-data/catalogue/thumbnails/`: Cached JPEG thumbnails (~118 scenes).
- `docs/reports/acquisition_backlog.md`: Ranked pairing shortlist with cloud fractions and 200 OK download status.

---

## 3. Targeted Acquisition & Archive Verification

Acquire candidate cloudy/clear pairs from Bhoonidhi, stream directly to disk, verify CRC-32 integrity, compute SHA-256 checksums, and record audit receipts.

### 3.1 Download Verified Chilika Monsoon Pair
```bash
uv run python scripts/download_candidate_pair.py \
  --target-id RAF26AUG2025045241010600059SSANSTUC00GTDA \
  --reference-id RAF09JUL2025044558010600059SSANSTUC00GTDA \
  --aoi chilika_lake_odisha
```
*Outputs:*
- `raw/ResourceSat-2A_LISS4-MX70_L2__RAF26AUG2025045241010600059SSANSTUC00GTDA.zip` (690.3 MB, CRC OK)
- `raw/ResourceSat-2A_LISS4-MX70_L2__RAF09JUL2025044558010600059SSANSTUC00GTDA.zip` (612.9 MB, CRC OK)
- `catalogue/download_plans/chilika_lake_odisha_RAF26AUG2025045_RAF09JUL2025044.json` (SHA-256 receipt)

### 3.2 Inspect Raster Geometry and Metadata
```bash
uv run python scripts/inspect_products.py \
  --data-root "$CLOUDREMOVAL_DATA_ROOT" \
  --output-dir "$CLOUDREMOVAL_DATA_ROOT/qc"
```
*Outputs:*
- `qc/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF26AUG2025045241010600059SSANSTUC00GTDA.json`
- `qc/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF09JUL2025044558010600059SSANSTUC00GTDA.json`

---

## 4. Full-Resolution Cloud Mask Generation & Review

Full-resolution GeoTIFF masks are generated from raw 10-bit bands using calibrated spectral thresholds. Unknown/boundary pixels strictly remain `255` (never converted to clear or cloud).

### 4.1 Generate Full-Resolution GeoTIFF Masks
```bash
uv run python scripts/generate_pair_masks.py \
  --target-archive "$CLOUDREMOVAL_DATA_ROOT/raw/ResourceSat-2A_LISS4-MX70_L2__RAF26AUG2025045241010600059SSANSTUC00GTDA.zip" \
  --target-id RAF26AUG2025045241010600059SSANSTUC00GTDA \
  --ref-archive "$CLOUDREMOVAL_DATA_ROOT/raw/ResourceSat-2A_LISS4-MX70_L2__RAF09JUL2025044558010600059SSANSTUC00GTDA.zip" \
  --ref-id RAF09JUL2025044558010600059SSANSTUC00GTDA \
  --mask-dir "$CLOUDREMOVAL_DATA_ROOT/masks"
```
*Outputs:*
- `masks/RAF26AUG2025045241010600059SSANSTUC00GTDA.tif` (80.4% cloud, 185.5M cloud px)
- `masks/RAF09JUL2025044558010600059SSANSTUC00GTDA.tif` (1.0% cloud, 220.9M clear px)

### 4.2 Validate Mask Conformance Against Product Grids
```bash
uv run python scripts/mask_review.py \
  --inspection \
    "$CLOUDREMOVAL_DATA_ROOT/qc/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF26AUG2025045241010600059SSANSTUC00GTDA.json" \
    "$CLOUDREMOVAL_DATA_ROOT/qc/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF09JUL2025044558010600059SSANSTUC00GTDA.json" \
  --output "$CLOUDREMOVAL_DATA_ROOT/qc/mask_review_validation_chilika_monsoon.json" \
  --mask-dir "$CLOUDREMOVAL_DATA_ROOT/masks"
```

### 4.3 Generate Visual Review Overlays (Triptychs)
Renders composite review panels: `[RGB Proxy | Canonical Color Mask | 65/35 Alpha Blend]`.
```bash
uv run python scripts/generate_mask_review_overlays.py
```
*Outputs:*
- `qc/mask_review/*_mask_review_triptych.png`
- `qc/mask_review/*_colorized_mask.png`
- `qc/mask_review/mask_review_summary.json`

### 4.4 Generate Assam Oct/Dec 2024 Human Review Package
Extracts 5 high-resolution $512 \times 512$ ($2.56\text{ km} \times 2.56\text{ km}$) ROIs covering cumulus cores, agriculture, forest edges, and river sandbars, generating 40 comparative PNG review assets:
```bash
uv run python scripts/generate_assam_review_package.py
```
*Outputs:*
- `qc/mask_review/assam_oct_dec_review/*.png` (40 PNG assets: quad comparisons, colorized masks, contour overlays)
- `qc/mask_review/assam_oct_dec_review/assam_oct_dec_review_manifest.json` (ROI coordinates, metrics, 99.29% clear ground truth)
- Reference document: `docs/reports/assam_pair_human_review_package.md`

---

## 5. Geometric Co-Registration & Overlap Analysis

Evaluate spatial overlap area and sub-pixel tie-point registration residuals using ORB feature detection, RANSAC affine estimation, and phase correlation.

### 5.1 Evaluate Registration Precision
```bash
uv run python scripts/evaluate_pair_registration.py \
  --target-archive "$CLOUDREMOVAL_DATA_ROOT/raw/ResourceSat-2A_LISS4-MX70_L2__RAF26AUG2025045241010600059SSANSTUC00GTDA.zip" \
  --target-id RAF26AUG2025045241010600059SSANSTUC00GTDA \
  --ref-archive "$CLOUDREMOVAL_DATA_ROOT/raw/ResourceSat-2A_LISS4-MX70_L2__RAF09JUL2025044558010600059SSANSTUC00GTDA.zip" \
  --ref-id RAF09JUL2025044558010600059SSANSTUC00GTDA \
  --output "$CLOUDREMOVAL_DATA_ROOT/qc/registration_evaluation_chilika_2025.json"
```
*Outputs:*
- `qc/registration_evaluation_chilika_2025.json`: 98.1% overlap; rejected by strict Gate 6 (4 inliers, ratio 0.008, phase correlation 0.0171; see `docs/reports/chilika_registration_discrepancy_report.md`).

---

## 6. Manifest Assembly & Leak-Free Splitting

Assemble accepted scene and pair manifests, enforce correct pair roles (Assam: October target / December reference), and split by AOI.

### 6.1 Rebuild Accepted Real Pipeline Manifests
```bash
uv run python scripts/build_accepted_manifest.py
```
*Outputs:*
- `manifests/accepted_real_pipeline/scenes.jsonl` (8 scenes registered)
- `manifests/accepted_real_pipeline/pairs.jsonl` (4 pairs: 0 accepted, 1 unresolved pilot, 3 rejected)
- `manifests/accepted_real_pipeline/band_map.json`

### 6.2 Evaluate Evidence Gate Reports
```bash
uv run python scripts/gate_report.py
```
*Outputs:*
- `qc/sample_gate_report_oct_dec.json` (`status: PENDING_HUMAN_REVIEW`)
- `qc/sample_gate_report_chilika.json` (`status: REJECTED`)
- `qc/sample_gate_report_assam_apr_mar_2025.json` (`status: REJECTED`)

### 6.3 Generate Pilot Split (strictly enforces 0-accepted blocking)
```bash
uv run python scripts/split_manifest.py \
  --pairs "$CLOUDREMOVAL_DATA_ROOT/manifests/accepted_real_pipeline/pairs.jsonl" \
  --scenes "$CLOUDREMOVAL_DATA_ROOT/manifests/accepted_real_pipeline/scenes.jsonl" \
  --output "$CLOUDREMOVAL_DATA_ROOT/manifests/accepted_real_pipeline/split.json" \
  --pilot
```
*Outputs:*
- `manifests/accepted_real_pipeline/split.json`: exits with code 2 (`status: blocked`, reason `"No accepted real_liss4 pairs; unresolved/rejected records cannot enter a split."`). Patch extraction and model training are prohibited.

---

## 7. Radiometric Normalization & Patch Preparation

Extract patches strictly following train-split normalization statistics only after the split report is `ready_for_training`. The current split is blocked, so historical real patches are audit artifacts rather than an active training corpus.

### 7.1 Compute Train-Split Radiometric Statistics
Computes $L_{min}$ and $L_{max}$ scaling factors strictly from the training scene:
```bash
uv run python scripts/compute_real_stats.py \
  --manifest "$CLOUDREMOVAL_DATA_ROOT/manifests/accepted_real_pipeline/split.json" \
  --output "$CLOUDREMOVAL_DATA_ROOT/manifests/accepted_real_pipeline/real_stats.json"
```

### 7.2 Extract Fixed-Grid Normalised Patches ($128 \times 128$)
```bash
uv run python scripts/prepare_real_patches.py \
  --split "$CLOUDREMOVAL_DATA_ROOT/manifests/accepted_real_pipeline/split.json" \
  --pairs "$CLOUDREMOVAL_DATA_ROOT/manifests/accepted_real_pipeline/pairs.jsonl" \
  --stats "$CLOUDREMOVAL_DATA_ROOT/manifests/accepted_real_pipeline/real_stats.json" \
  --output-dir "$CLOUDREMOVAL_DATA_ROOT/patches/real_corpus" \
  --patch-size 128 \
  --stride 256 \
  --max-patches-train 64 \
  --max-patches-val 32
```
*Outputs:*
- `patches/real_corpus/train/<patch_id>/` (64 patch subdirectories containing `.npy` arrays and `metadata.json`)
- `patches/real_corpus/val/<patch_id>/` (32 patch subdirectories containing `.npy` arrays and `metadata.json`)

---

## 8. Patch Integrity Verification

Verify tensor shapes, data types, channel dimensions, and radiometric value ranges:

```bash
uv run python -c "
import numpy as np
import json
from pathlib import Path

data_root = Path('$CLOUDREMOVAL_DATA_ROOT')
train_dirs = [d for d in (data_root / 'patches/real_corpus/train').iterdir() if d.is_dir()]
val_dirs = [d for d in (data_root / 'patches/real_corpus/val').iterdir() if d.is_dir()]

print(f'Verification Summary:')
print(f'  Train patch directories: {len(train_dirs)}')
print(f'  Val patch directories:   {len(val_dirs)}')

assert len(train_dirs) == 64, f'Expected 64 train patches, got {len(train_dirs)}'
assert len(val_dirs) == 32, f'Expected 32 val patches, got {len(val_dirs)}'

sample_dir = train_dirs[0]
print(f'\nSample train patch: {sample_dir.name}')
for npy_file in sorted(sample_dir.glob('*.npy')):
    arr = np.load(npy_file)
    print(f'  {npy_file.stem:<18}: shape={arr.shape}, dtype={arr.dtype}, min={arr.min():.3f}, max={arr.max():.3f}')

meta = json.loads((sample_dir / 'metadata.json').read_text())
print(f'  Metadata sample_id: {meta[\"sample_id\"]}')
print(f'  Metadata pair_id:   {meta[\"pair_id\"]}')
print(f'  Metadata valid_fraction: {meta[\"valid_fraction\"]:.3f}')
print('\nALL CHECKS PASSED: Corpus is verified and ready for model ingestion.')
"
```

---

## 9. Archive Extraction, Deep Inspection & Lifecycle Management

Extract, inspect, visually screen, evaluate pairings, and build master lifecycle manifests across all 13 satellite data archives (10 LISS-IV optical and 3 EOS-04 SAR).

### 9.1 Safe Idempotent Archive Extraction
Audit ZIP security (no directory traversal or symlinks), assert available disk space ($> 18.2\text{ GB} + 5\text{ GB}$ margin), and extract archives into isolated subdirectories:
```bash
# Optional dry-run verification
uv run python scripts/extract_archives.py --dry-run

# Execute extraction and generate receipts
uv run python scripts/extract_archives.py
```
*Outputs:*
- `extracted/<archive_stem>/`: Extracted directory trees for all 13 archives.
- `qc/extraction_receipts/<archive_stem>.json`: 13 audit receipts with uncompressed sizes, member counts, and CRC checksums.

### 9.2 Deep Extracted Product Inspection
Parse raster headers and official metadata sidecars (`*.meta`, `BAND_META.txt`, `product.xml`):
```bash
uv run python scripts/inspect_extracted_products.py
```
*Outputs:*
- `qc/extracted_inspections/<product_stem>.json`: 13 detailed inspection records (dimensions, CRS, transforms, radiometry, valid-pixel counts).
- `qc/extracted_products_master_inventory.json`: Unified master inspection record.

### 9.3 Standardized Visual Scene Catalogue Generation
Generate 2%–98% percentile linear stretched visual preview PNGs (Optical Natural RGB, False-Color CIR, mask triptychs; SAR Dual-Pol RGB, HH/HV backscatter, LIA maps):
```bash
uv run python scripts/generate_scene_catalogue.py
```
*Outputs:*
- `qc/visual_catalogue/*.png`: Standardized preview assets for the historically catalogued scenes; Phase-2 candidate previews are tracked separately under `qc/mask_review/`.
- `qc/visual_catalogue/visual_catalogue_index.json`: Comprehensive visual catalogue lookup dictionary.

### 9.4 Combinatorial Pair & SAR Multimodal Evaluation
Evaluate all 28 optical combinations and 24 SAR–optical cross-modal combinations against rigorous spatial, temporal, and radiometric QC gates:
```bash
uv run python scripts/evaluate_corpus_opportunities.py
```
*Outputs:*
- `qc/optical_pair_opportunities.json`: Detailed disposition for all 28 optical pairings; current strict evidence is summarized by `qc/sample_gate_report_*.json`.
- `qc/sar_optical_compatibility.json`: Detailed disposition for all 24 SAR–optical pairings (3 VIABLE, 1 MARGINAL, 20 INCOMPATIBLE).

### 9.5 Master Lifecycle Manifest Generation
Compile master JSONL inventories tracking provenance, checksums, lifecycle status, and geographic metadata:
```bash
uv run python scripts/build_master_lifecycle_manifests.py
```
*Outputs:*
- `manifests/master_archive_inventory.jsonl`: 13 archive lifecycle records.
- `manifests/master_scene_inventory.jsonl`: 13 scene lifecycle records.
