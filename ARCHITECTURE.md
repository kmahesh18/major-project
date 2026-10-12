# Architecture

## Design goal

A small, domain-first Python package with a data pipeline and training CLI, plus a thin FastAPI inference layer. The repository should make data provenance and modality availability visible instead of hiding them behind abstractions.

## High-level flow

```text
Bhoonidhi STAC search ──> catalogue records ──> explicit product selection
                                               │
                                               v
                                      raw archives (immutable)
                                               │
                                  archive/raster/product inspection
                                               │
                            cloud/radiometry/geometry/registration QC
                                               │
                         accepted / rejected / unresolved scene manifests
                                               │
                                common grid + normalization + patches
                                               │
                                  scene/AOI-safe dataset splits
                                               │
                             optical baseline -> modality ablations
                                               │
                              conditional diffusion/bridge experiment
                                               │
                           checkpoint + metrics + prediction provenance
                                               │
                                  FastAPI loads checkpoint for inference
```

## Minimal repository

```text
repo/
├── README.md
├── AGENTS.md
├── PLAN.md
├── ARCHITECTURE.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── configs/
│   └── default.yaml
├── data/
│   └── README.md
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
│   ├── train.py
│   └── evaluate_model.py
└── src/cloudremoval/
    ├── __init__.py
    ├── settings.py
    ├── data.py
    ├── preprocessing.py
    ├── models/
    │   ├── __init__.py
    │   ├── baseline.py
    │   └── diffusion.py
    ├── losses.py
    ├── metrics.py
    ├── training.py
    └── api.py
```

Only create `diffusion.py` once the baseline and data contract work; do not leave empty placeholders. Keep generated data under the ignored project data root rather than beside source files. A single default YAML is enough initially; add experiment configs only when an experiment actually exists.

## Responsibilities

- `settings.py`: environment settings, repository-local data-root resolution, safe credential loading.
- `scripts/audit_bhoonidhi.py`: bounded catalogue query, token lifecycle, request throttling/backoff, secret-safe catalogue export.
- `scripts/download_bhoonidhi.py`: plan-only by default; bounded sequential download of an explicit online shortlist with checksums.
- `scripts/inspect_products.py`: archive checksum/integrity, archive-member listing, raster metadata, valid pixel summaries.
- `scripts/build_manifest.py`: join source scenes and candidate pairs; retain unknowns and rejection reasons.
- `scripts/run_spatial_qc.py`: reported footprint-polygon overlap, target-grid feasibility and exploratory native-pixel translation diagnostics. Stable-feature residual registration remains a separate QC gate.
- `scripts/mask_review.py`: explicit manual mask-review tasks and class-code validation; unknown pixels are never relabelled as clear or cloud.
- `scripts/split_manifest.py`: evidence-gated scene/AOI-connected train/validation/test splits before patch extraction.
- `scripts/compute_real_stats.py`: calibrated, train-scene-only normalization statistics after split validation.
- `scripts/prepare_real_patches.py`: windowed, calibrated real patches with nearest categorical masks and valid-target masks after all gates pass.
- `scripts/relocate_data_paths.py`: one-time, local-only repair of known artifact path fields after moving the ignored data root.
- `scripts/create_synthetic_smoke.py`: deterministic synthetic fixtures for loader/model/checkpoint smoke tests only.
- `scripts/evaluate_model.py`: checkpoint evaluation with benchmark-compatible metrics and persistence comparison.
- `preprocessing.py`: explicit common-grid setup, reprojection, registration checks, normalization, patch extraction.
- `data.py`: dataset manifest reader, sample validation, optional modality handling.
- `models/baseline.py`: compact residual U-Net or CNN; input is target optical plus cloud/valid mask.
- `models/diffusion.py`: later conditional denoiser/bridge implementation with explicit input channels and sampling config.
- `losses.py`: reconstruction and mask-weighted losses; optional spectral/structure terms only when justified.
- `metrics.py`: masked and per-region metrics, using documented normalization and valid targets.
- `training.py`: train/evaluate loop, checkpointing, experiment metadata.
- `scripts/train.py`: CLI entrypoint; no training hidden inside FastAPI.
- `api.py`: health/model-info/predict endpoints; load model once at startup, validate requests, return output and provenance.

## Data and metadata contract

Store one JSONL record per scene and a separate record per sample/pair. Keep raw catalogue responses separately from normalized manifest fields.

Required scene fields:
- stable `scene_id`, provider, collection, product ID, sensor, processing level/version;
- acquisition time (UTC), footprint, AOI, orbit/path/frame if available;
- CRS, affine transform, resolution, dimensions, band labels/order/wavelength if known;
- SAR polarization, orbit direction, incidence angle, calibration if applicable;
- dtype, NoData, scale, offset, physical units, numerical range;
- cloud-mask source/fraction, valid fraction, quality-mask source;
- source query timestamp/parameters, download status, file size, SHA-256;
- license/redistribution status and external local path;
- state `accepted`, `rejected`, or `unresolved`, with reason.

Required sample fields:
- stable sample ID, source scene IDs and role for every modality;
- target/reference timestamps and temporal gaps;
- cloud mask, valid mask, target provenance;
- common CRS/grid, registration method/score, resampling methods;
- normalization stats, patch coordinates, preprocessing version;
- split group and split name; dataset type `synthetic`, `public_proxy`, or `real_liss4`.

Unknown fields must remain `unknown`/`null` with an explicit reason, not guessed.

## Geospatial rules

- A shared CRS alone does not imply pixel alignment. Check affine transforms, dimensions, footprint overlap, and residual registration error.
- Define the target grid deliberately. Optical continuous values can use a justified continuous resampler; SAR resampling should be documented; categorical masks use nearest-neighbor.
- Do not upsample SAR to 5 m and imply it gained 5 m information. Preserve source resolution in metadata and treat the resampled raster as lower-resolution context.
- Never infer radiometric meaning from `uint16` or a 0–1023-looking range alone.
- Use exact geometry intersection and report coverage of the target footprint.
- Reject weakly registered samples or mark them unresolved.

## Model roadmap

### Baseline
Input: target optical channels + cloud/valid mask.
Output: estimated clear optical channels.
Use a compact residual U-Net/CNN and simple reproducible loss. Compare against input persistence. Do not promise recovery where no evidence exists.

### SAR ablation
Add a separate SAR encoder and fuse at a small number of feature scales only after registration passes. SAR is structural/context information, not optical truth. Evaluate whether it helps.

### Temporal ablation
Add one or more historical optical references with acquisition-gap metadata and valid masks. Use explicit temporal/validity conditioning. Different-date land change can make historical imagery misleading, so measure and document that risk.

### Diffusion/bridge
Only after baseline validation. Implement a small conditional denoiser or verified bridge formulation. Document noise/bridge schedule, objective, conditioning, sampler, number of steps, and deterministic settings. Reproduce a paper only when the implementation actually matches it; otherwise describe it as a custom method inspired by the paper.

## Training and experiment artifacts

Each run writes outside Git:
- config snapshot and Git commit;
- seed, Python/package versions, hardware;
- dataset manifest hash and split strategy;
- modalities, bands, normalization and masks;
- model parameters, loss, optimizer, learning rate, batch size and epochs;
- checkpoint, runtime/memory, validation/test metrics;
- notes on artifacts and failures.

Use a scene/AOI-level split before patch extraction. Do not allow patches from the same source scene or overlapping spatial region to leak between splits.

## FastAPI contract

- `GET /health`: process status only.
- `GET /model-info`: model version, expected bands/channels, preprocessing version, checkpoint ID.
- `POST /predict`: accept input rasters or a documented archive format plus optional SAR/history/masks; return predicted raster and JSON provenance/QC summary.

Inference must fail clearly when required inputs are absent or incompatible. It must not silently fill a missing modality with zeros unless that is an explicitly trained and documented model path. Keep API uploads size-limited and validate file types. Do not expose arbitrary filesystem paths.

**Do not implement `/train` as a synchronous HTTP endpoint.** Training is long-running and resource-intensive; use the CLI. If remote training control is later needed, add a deliberately designed job mechanism rather than blocking a web request.

## Dependencies

Start with only the packages that are used: `torch`, `numpy`, `rasterio`, `pyproj`, `shapely`, `requests` or `httpx`, `pydantic-settings`, `fastapi`, `uvicorn`, `pillow` (if needed), and `PyYAML`. Add `scikit-image` for metrics/registration only when used. Use the official PyTorch install selector for the target machine. Do not add Diffusers, Transformers, Lightning, databases, or experiment platforms until a specific implementation needs them.

## Hugging Face / external model policy

A Hugging Face Space is primarily a hosted demo. Before reusing anything, verify:
1. model/repository source and license;
2. whether weights are available;
3. supported input sensor, band count/order, resolution and preprocessing;
4. whether code supports training/fine-tuning or only hosted inference;
5. GPU/VRAM requirement and usage limits;
6. whether it can be adapted without changing the published method beyond recognition.

First inspect official DiffCR code and weights. Treat general image inpainting, segmentation, or natural-image diffusion models as inspiration/tools, not as sensor-compatible cloud-removal checkpoints by default.

## Security and reproducibility

- `.env` is local-only; `.env.example` has placeholders.
- Remove auth headers, tokens, signed URLs, and sensitive account fields from logs.
- Respect Bhoonidhi request limits and retry/backoff guidance.
- Store raw source products immutably and hash them.
- Keep downloaded data, token caches, checkpoints, and generated rasters in the ignored project data root and outside Git.
