# Multi-Temporal SAR–Optical Diffusion for LISS-IV Cloud Removal

A compact research codebase for investigating cloud removal and land-feature reconstruction in Resourcesat-2A LISS-IV imagery using temporal optical context and SAR structural cues.

**Status:** research plan / implementation scaffold. No claim of validated real-cloud performance is made.

## Research goal

Given a cloudy LISS-IV observation at time *t*, estimate a cloud-reduced optical image using:
- the target-date optical image and an explicit cloud/valid-pixel mask;
- optionally, quality-checked historical optical observations of the same area;
- optionally, quality-checked SAR context (preferably EOS-04/RISAT where suitable products exist).

The project will evaluate whether each additional modality helps. It will not assume that a historical image is valid target-date ground truth or that SAR contains optical colour/texture truth.

## Critical data finding

The previous Hyderabad triplet is **not accepted as real-cloud supervised training data**. The handover reports unknown cloud status, no verified cloud/quality layer, different LISS-IV grids, SAR at a different resolution, and weak phase-correlation registration (peak 0.148 against a 0.25 reliability threshold). The 32 synthetic patches are smoke-test / tiny-overfit fixtures only, not a benchmark.

## Research principles

1. **Data validity before model complexity.** Catalogue results are candidates, not samples.
2. **Unknown stays unknown.** Never infer cloud status, units, band meanings, or clear-reference validity from filenames.
3. **Separate evidence types.** Synthetic, public-proxy, and genuine LISS-IV results must be reported separately.
4. **Start with a baseline.** Optical-only residual U-Net before SAR, temporal fusion, and diffusion.
5. **Use external data storage.** Raw satellite products, patches, checkpoints, and predictions do not belong in Git.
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
│   └── default.yaml
├── data/README.md
├── scripts/
│   ├── audit_bhoonidhi.py
│   ├── inspect_products.py
│   ├── build_manifest.py
│   ├── prepare_patches.py
│   ├── train.py
│   └── evaluate.py
└── src/cloudremoval/
    ├── api.py
    ├── settings.py
    ├── data.py
    ├── preprocessing.py
    ├── models/
    │   ├── baseline.py
    │   └── diffusion.py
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
cp .env.example .env
```

Never put live credentials in Git, source code, issue comments, agent prompts, or shared logs. Put Bhoonidhi credentials in `.env` locally and keep `.env` ignored.

## Data layout

Set `CLOUDREMOVAL_DATA_ROOT` to an external directory, e.g. `/data/liss4-cloud-removal`:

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

Never commit satellite products, tokens, checkpoints, or generated patch arrays.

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

## Initial commands (to be implemented by the coding agent)

The CLI should eventually support commands equivalent to:

```bash
python scripts/audit_bhoonidhi.py --aoi configs/aoi.yaml
python scripts/inspect_products.py --manifest "$CLOUDREMOVAL_DATA_ROOT/manifests/scenes.jsonl"
python scripts/build_manifest.py --config configs/default.yaml
python scripts/prepare_patches.py --config configs/default.yaml
python scripts/train.py --config configs/default.yaml --experiment optical_baseline
python scripts/evaluate.py --checkpoint <path> --split test
uvicorn cloudremoval.api:app --host 127.0.0.1 --port 8000
```

These are target interfaces, not claims that the scripts already exist.

## Evaluation

Report MAE/RMSE, PSNR, SSIM, SAM, per-band and cloud-region errors where valid ground truth exists. Report LPIPS only with a justified compatible input representation. NDVI error is appropriate only if the relevant red/NIR bands and radiometric calibration are valid; do not assume LISS-IV has an NIR band based on an unrelated sensor. Include inference time, parameter count, failure cases, target source, masks, normalization, split strategy, and whether each result is synthetic, proxy, or real-world.

## Citation and novelty

Use the papers and DOI information in `major_11(8).pptx` as a starting bibliography, then verify each claim against the primary paper and official code. Do not claim “first system” until a systematic prior-art review supports that statement. Phrase the contribution as a proposed LISS-IV + SAR + temporal reconstruction framework until validated.

See `PLAN.md`, `ARCHITECTURE.md`, and `AGENTS.md` before implementation.
