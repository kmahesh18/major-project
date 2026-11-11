# Multi-Temporal SAR–Optical Diffusion for LISS-IV Cloud Removal

A compact research codebase for investigating cloud removal and land-feature reconstruction in Resourcesat-2A LISS-IV imagery using temporal optical context and SAR structural cues.

**Status:** bounded catalogue/download/archive-QC pipeline implemented; 13 raw archives are inventoried, the Phase-2 Assam fallback pair is explicitly rejected by full-resolution QC, and real-cloud training remains gated by mask review and registration evidence.

## Research goal

Given a cloudy LISS-IV observation at time *t*, estimate a cloud-reduced optical image using:
- the target-date optical image and an explicit cloud/valid-pixel mask;
- optionally, quality-checked historical optical observations of the same area;
- optionally, quality-checked SAR context (preferably EOS-04/RISAT where suitable products exist).

The project will evaluate whether each additional modality helps. It will not assume that a historical image is valid target-date ground truth or that SAR contains optical colour/texture truth.

## Critical data finding

The current archive-QC inventory contains 10 LISS-IV optical archives and 3 EOS-04 SAR archives. The Phase-2 Assam fallback pair (`RAF29APR2025...GTDB`, `RAF12MAR2025...GTDB`) passed local SHA-256/ZIP extraction, metadata, radiometry, and temporal checks, but its reference failed the clear-reference cloud gate and its registration failed the required inlier/phase-correlation thresholds; it is recorded as `REJECTED` in the master lifecycle manifest. The Kerala and Chilika independent-download attempts returned HTTP 500. The historical Assam and Chilika pair artifacts are retained, but current lifecycle manifests mark them unresolved/rejected because masks are heuristic and registration evidence is not uniformly sufficient. No real-cloud training is authorized until those evidence discrepancies are resolved.

## Research principles

1. **Data validity before model complexity.** Catalogue results are candidates, not samples.
2. **Unknown stays unknown.** Never infer cloud status, units, band meanings, or clear-reference validity from filenames.
3. **Separate evidence types.** Synthetic, public-proxy, and genuine LISS-IV results must be reported separately.
4. **Start with a baseline.** Optical-only residual U-Net before SAR, temporal fusion, and diffusion.
5. **Use ignored project data storage.** Raw satellite products, patches, checkpoints, and predictions stay under the project data root and do not belong in Git.
6. **Lean but not fragile.** Keep one focused smoke test / QC command where it prevents expensive data or training errors; do not add test scaffolding without a concrete need.

## Repository map

```text
.
├── README.md
├── AGENTS.md
├── PLAN.md
├── ARCHITECTURE.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── configs/
│   ├── default.yaml
│   └── alternative_aois.yaml
├── data/README.md
├── scripts/
│   ├── audit_bhoonidhi.py
│   ├── download_bhoonidhi.py
│   ├── inspect_products.py
│   ├── build_manifest.py
│   ├── run_spatial_qc.py
│   ├── mask_review.py
│   ├── split_manifest.py
│   ├── compute_real_stats.py
│   ├── prepare_real_patches.py
│   ├── product_evidence.py
│   ├── relocate_data_paths.py
│   ├── create_synthetic_smoke.py
│   ├── evaluate_model.py
│   └── train.py
├── tests/test_data_qc.py
└── src/cloudremoval/
    ├── settings.py
    ├── bhoonidhi.py
    ├── data.py
    ├── dataset.py
    ├── geo.py
    ├── preprocessing.py
    ├── models/
    │   └── baseline.py
    ├── losses.py
    ├── metrics.py
    └── training.py
```

Create a file only when it has a clear owner and a working purpose. Keep the FastAPI service thin; training and geospatial processing must work from CLI without the API.

## Setup

Use Python 3.11 and a virtual environment. Install PyTorch using the official selector for your CPU/GPU, then install the project:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e .
test -f .env || cp .env.example .env
```

Never put live credentials in Git, source code, issue comments, agent prompts, or shared logs. Put Bhoonidhi credentials in `.env` locally and keep `.env` ignored.

## Data layout

Set `CLOUDREMOVAL_DATA_ROOT` in the local `.env` to
`<major-project>/data/liss4-cloud-removal-data`. This ignored directory is the
single permitted runtime data root, so the source tree cannot be used as an
artifact destination and no sibling-workspace fallback exists.

```text
<data-root>/
├── catalogue/      # raw STAC responses and query parameters
├── raw/            # immutable downloaded product archives
├── interim/        # extracted and reprojected scenes
├── processed/      # normalized/quality-controlled scenes
├── manifests/      # scene, pair, patch and rejection records
├── patches/        # generated model samples
├── qc/             # machine-readable reports and preview images
├── checkpoints/
├── metrics/
└── predictions/
```

Never commit satellite products, tokens, checkpoints, or generated patch arrays. The data subtree is ignored by Git.

## Bhoonidhi workflow

The official API specification describes token authentication, STAC search, and product download. Start with bounded queries and save the request and response metadata. Relevant collections include `ResourceSat-2A_LISS4-MX70_L2` and EOS-04 SAR collections such as `EOS-04_SAR-MRS_L2A`; inspect the catalogue metadata before selecting a collection or product.

Official documentation: https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/

Recommended order:
1. Authenticate once and reuse/refresh the access token according to the API specification.
2. Search a small AOI and date range for LISS-IV; save raw metadata and query parameters.
3. Search EOS-04 SAR independently for the same AOI and a justified time window.
4. Select only products reported as online for API download.
5. Verify archive integrity, band members, metadata, radiometry, cloud/quality status, and licensing.
6. Build accepted/rejected/unresolved manifests before preparing patches.

Do not paste tokens into prompts or commit API responses containing sensitive information.

## Existing research/code to inspect

- Official DiffCR implementation and pretrained checkpoints: https://github.com/XavierJiezou/DiffCR
- SEN12MS-CR dataset page and baseline models: https://patricktum.github.io/cloud_removal/sen12mscr/
- Bhoonidhi API specification: https://bhoonidhi.nrsc.gov.in/bhoonidhi-api/
- Bhoonidhi official portal and help: https://bhoonidhi.nrsc.gov.in/bhoonidhi/home.html

DiffCR is a useful reference implementation and possible baseline on its supported datasets, not a drop-in LISS-IV/RISAT model. Check license, preprocessing, band assumptions, and weights before adapting. Hugging Face Spaces are demos, not necessarily reusable training implementations; prefer source repositories, model cards, licenses, and reproducible checkpoints over screenshots or hosted inference.

## Implemented data milestone

Use the Python 3.11 virtual environment. Set the shell variable below when using these commands; loading `.env` inside Python does not export it to your shell.

```bash
export CLOUDREMOVAL_DATA_ROOT="$PWD/data/liss4-cloud-removal-data"
python scripts/audit_bhoonidhi.py --config configs/alternative_aois.yaml --dry-run
python scripts/audit_bhoonidhi.py --config configs/alternative_aois.yaml
python scripts/download_bhoonidhi.py --summary "$CLOUDREMOVAL_DATA_ROOT/catalogue/alternative_aois/assam_kaziranga_floodplain/summary.json"
python scripts/download_bhoonidhi.py --summary "$CLOUDREMOVAL_DATA_ROOT/catalogue/alternative_aois/assam_kaziranga_floodplain/summary.json" --max-products 6 --download
python scripts/inspect_products.py --zip-dir "$CLOUDREMOVAL_DATA_ROOT/raw" --output-dir "$CLOUDREMOVAL_DATA_ROOT/qc"
python scripts/build_manifest.py --catalogue-dir "$CLOUDREMOVAL_DATA_ROOT/catalogue" --aoi-id assam_kaziranga_floodplain --qc-dir "$CLOUDREMOVAL_DATA_ROOT/qc"
python scripts/run_spatial_qc.py --download-plan "$CLOUDREMOVAL_DATA_ROOT/catalogue/download_plans/assam_kaziranga_floodplain.json" --qc-dir "$CLOUDREMOVAL_DATA_ROOT/qc" --output "$CLOUDREMOVAL_DATA_ROOT/qc/spatial_qc_assam_kaziranga_floodplain.json"
python scripts/mask_review.py --inspection "$CLOUDREMOVAL_DATA_ROOT/qc/close_pair/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF06DEC2024041503011100053SSANSTUC00GTDB.json" "$CLOUDREMOVAL_DATA_ROOT/qc/close_pair/product_inspection_ResourceSat-2A_LISS4-MX70_L2__RAF19OCT2024040821011100053SSANSTUC00GTDB.json" --output "$CLOUDREMOVAL_DATA_ROOT/qc/close_pair/mask_review.json"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:. python -m unittest discover -s tests -v
```

Downloads are sequential, capped at six selected products and 4 GiB per archive by default. A completed file is published only after size, ZIP CRC and SHA-256 checks; existing files are verified against receipts before reuse. Draft plans do not overwrite download receipts. No provider checksum is available, so the recorded SHA-256 proves local identity, not provider authenticity. Runtime artifact paths are restricted to the repository-local data root.

Spatial QC intersects reported image-corner polygons (or a labelled raster extent fallback), clips to the AOI, and checks three native-grid windows per pair. Raw-intensity phase correlation is exploratory, especially across SAR/optical. It is not a stable-feature residual-registration acceptance test. The newly inspected optical pair is 48 days apart with about 99% reported-footprint overlap, but all three exploratory windows exceed the shift bound; it remains unresolved and is not a supervised temporal pair.

The baseline code is retained for isolated smoke work. Manifest-gated patch preparation, independent evaluation, modality ablations, diffusion and FastAPI remain later milestones; no removed fixtures are auto-loaded.

### CPU baseline smoke run

The baseline supports CUDA when available and automatically falls back to CPU.
The checked-in environment has no CUDA device, so the reproducible smoke run
uses two deterministic synthetic patches, a compact optical-only residual
U-Net, eight CPU threads, and an explicit checkpoint reload check:

```bash
export CLOUDREMOVAL_DATA_ROOT="$PWD/data/liss4-cloud-removal-data"
python scripts/create_synthetic_smoke.py \
  --output-dir "$CLOUDREMOVAL_DATA_ROOT/patches/synthetic_smoke" \
  --samples 2 --size 64
OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 python scripts/train.py \
  --patches-dir "$CLOUDREMOVAL_DATA_ROOT/patches/synthetic_smoke" \
  --dataset-type synthetic --overfit-check --device cpu \
  --output-dir "$CLOUDREMOVAL_DATA_ROOT/checkpoints/synthetic_smoke" \
  --report-path "$CLOUDREMOVAL_DATA_ROOT/metrics/synthetic_cpu_smoke_report.json"
python scripts/evaluate_model.py \
  --checkpoint "$CLOUDREMOVAL_DATA_ROOT/checkpoints/synthetic_smoke/smoke_overfit_checkpoint.pt" \
  --patches-dir "$CLOUDREMOVAL_DATA_ROOT/patches/synthetic_smoke" \
  --dataset-type synthetic --device cpu \
  --output "$CLOUDREMOVAL_DATA_ROOT/metrics/synthetic_evaluation_report.json"
```

The JSON reports include MAE, RMSE, PSNR, SSIM, optional SAM only when spectral evidence is enabled, per-band metrics,
cloud-region and clear-region errors, persistence comparison, parameter count,
device, runtime, normalization, and target provenance. “Accuracy” is not
reported because this is continuous image regression. These smoke metrics are
not real LISS-IV or held-out benchmark results.

The alternative-AOI audit queries the three configured regions independently
for LISS-IV and each required EOS-04 collection. It writes sanitized catalogue
responses, `Online = Y` query results, exact geometry-overlap summaries, and a
small archive-QC shortlist under
`$CLOUDREMOVAL_DATA_ROOT/catalogue/alternative_aois/`. It does not download
products automatically. Catalogue totals and online counts are evidence for
shortlisting only; cloud status, physical units, radiometry, and clear-target
validity remain unresolved until archive-level inspection and authoritative
metadata checks pass.

## Evaluation

Report MAE, RMSE, PSNR, SSIM, and per-band/cloud-region errors where valid ground truth exists. Report SAM only when channel identity and calibrated spectral semantics are verified; the current synthetic smoke path leaves it explicitly unrequested. These are continuous-image reconstruction metrics; classification accuracy is not meaningful for this regression task. Report LPIPS only with a justified compatible input representation. NDVI error is appropriate only if the relevant red/NIR bands and radiometric calibration are valid; do not assume LISS-IV has an NIR band based on an unrelated sensor. Include inference time, parameter count, failure cases, target source, masks, normalization, split strategy, and whether each result is synthetic, proxy, or real-world.

## Citation and novelty

Use the papers and DOI information in `major_11.pptx` as a starting bibliography, then verify each claim against the primary paper and official code. Do not claim “first system” until a systematic prior-art review supports that statement. Phrase the contribution as a proposed LISS-IV + SAR + temporal reconstruction framework until validated.

See `PLAN.md`, `ARCHITECTURE.md`, and `AGENTS.md` before implementation.
