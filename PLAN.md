# Implementation Plan

## Objective

Develop and evaluate a multi-temporal SAR–optical reconstruction framework for cloud-obscured Resourcesat-2A LISS-IV imagery. The intended model uses target-date optical data, historical optical context, and EOS-04/RISAT SAR context where available and valid. The system must prefer evidence-grounded reconstruction over plausible hallucination.

## Evidence from the previous attempt

The previous handover records 90 online LISS-IV catalogue features and 80 online EOS-04 SAR features for a Hyderabad AOI `[78.38, 17.31, 78.55, 17.46]` over 2023-10-01 to 2026-10-03. These are catalogue candidates, not validated training examples.

The selected products were:
- LISS-IV target: 2024-06-14
- LISS-IV historical candidate: 2024-04-27
- EOS-04 SAR: 2024-06-29

The handover rejects this triplet for real-cloud supervised training because cloud/clear status is unknown, cloud percentage is `-NA-`, the LISS-IV grids differ by about 725 m east and 175 m north, SAR is 18 m versus LISS-IV at 5 m, and phase-correlation confidence was 0.148 (below the recorded 0.25 threshold). LISS-IV optical physical units/scale/offset also remain unresolved. The 32 synthetic samples are one-AOI training-only smoke fixtures without independent validation/test data.

## Guiding strategy

**Inventory → verify → document → split safely → baseline → evaluate → ablate → add complexity.**

Do not start by implementing a large diffusion architecture. Start by proving the data and target are meaningful.

## Phase 0 — New repository and environment

- [ ] Create a new Git repository.
- [ ] Add `.gitignore` before copying or downloading data.
- [ ] Use Python 3.11 and a local virtual environment.
- [ ] Set an external `CLOUDREMOVAL_DATA_ROOT`.
- [ ] Add only the four project docs, package metadata, environment template, and minimal config.
- [ ] Inspect the previous downloaded archives in place; do not duplicate 2.5 GB unnecessarily.
- [ ] Ensure `.env`, access/refresh tokens, HF tokens, cookies, and token caches are ignored.

**Exit condition:** clean repo, environment imports, external data path is configured, no secrets tracked.

## Phase 1 — Catalogue audit and data discovery

- [ ] Read the official Bhoonidhi API specification.
- [ ] Authenticate without requesting a new token for every call; refresh when needed.
- [ ] Query a bounded AOI/date range for `ResourceSat-2A_LISS4-MX70_L2`.
- [ ] Query relevant EOS-04 collections independently; compare acquisition times, geometry, mode, polarization, processing level, and online status.
- [ ] Save query JSON and catalogue responses to the external catalogue folder, with secrets stripped.
- [ ] Keep product ID, timestamp, geometry, processing level, online state, and license/access terms.
- [ ] Inspect already downloaded product sidecars before downloading again.
- [ ] Build a candidate table for each target scene: target optical, possible cloud mask, possible clear references, SAR candidates, temporal gaps, footprint overlap, and unresolved facts.

**Important:** do not assume a “same date” SAR scene exists. A nearby SAR acquisition can still be useful as structural context, but the time gap and land-change risk must be recorded. A catalogue item becomes a sample only after the product itself passes QC.

**Exit condition:** machine-readable catalogue inventory plus explicit candidate/rejection reasons.

## Phase 2 — Raster integrity, radiometry, and spatial QC

- [ ] Verify archive checksum/integrity and inventory archive members.
- [ ] Read CRS, affine transform, resolution, dimensions, dtype, NoData, scale, offset, units, band labels, and valid ranges from product metadata.
- [ ] Resolve LISS-IV band identity/wavelength mapping from authoritative product documentation, not assumptions.
- [ ] Resolve whether products are DN, radiance, TOA reflectance, or another processing level.
- [ ] Determine whether a usable cloud/quality mask exists. If absent, mark status unknown or produce a separately labelled manually/synthetically derived mask protocol.
- [ ] Compute exact geometry intersection, not just bounding-box overlap.
- [ ] Define one common target grid. Reproject continuous optical/SAR values with justified resampling; resample categorical masks with nearest-neighbor.
- [ ] Assess registration using stable features and measured residuals; do not rely on a visual overlay alone.
- [ ] Record registration method, residual/score, thresholds, and rejection reason.
- [ ] Keep SAR calibration, polarization, incidence angle, orbit direction, and product level in the manifest.
- [ ] Write accepted/rejected/unresolved records and a concise QC report.

**Exit condition:** at least one defensible sample group with known radiometry, cloud/reference status, common grid, and registration—or an honest report that the current data cannot support real-cloud supervised training.

## Phase 3 — Dataset contract and splits

- [ ] Define scene, pair, and patch manifest records.
- [ ] Required inputs: target optical, cloud/valid mask, optional historical optical, optional SAR, optional clear target only when valid.
- [ ] Keep source scene IDs and acquisition times for every tensor.
- [ ] Store grid/CRS, patch window, resampling, normalization statistics, preprocessing version, and QC status.
- [ ] Split by AOI/scene/acquisition group before extracting patches.
- [ ] Prevent overlapping/adjacent patches from the same scene leaking between splits.
- [ ] Keep `synthetic`, `public_proxy`, and `real_liss4` datasets distinct.
- [ ] Verify the license and exact release/splits of any public dataset before use.

**Exit condition:** deterministic manifests, reproducible splits, and no leakage.

## Phase 4 — First baseline

1. Persistence baseline: copy visible input pixels as a simple reference.
2. Optical-only residual CNN/small U-Net, conditioned on optical and cloud mask.
3. Masked reconstruction loss plus a simple full-valid-region loss as appropriate.
4. Tiny-overfit check on a handful of synthetic examples.
5. Save/reload checkpoint and verify deterministic inference.
6. Evaluate on held-out scenes only when ground truth is valid.

Do not use the 32 existing synthetic patches to claim generalization or real-cloud performance. They are only useful to check that the data loader, forward pass, loss, optimizer, checkpointing, and inference path work.

**Exit condition:** repeatable optical baseline with documented target provenance and held-out metrics where possible.

## Phase 5 — Add modalities through ablations

Run the same split and preprocessing for each:
- A: optical + cloud mask
- B: A + SAR
- C: A + historical optical
- D: A + SAR + historical optical

Add SAR only after registration and temporal compatibility pass. Add historical imagery only when clear status, temporal gap, registration, and land-cover-change risk are documented. The model must explicitly represent a missing modality rather than silently inventing it.

**Exit condition:** quantitative and qualitative comparison showing whether each modality helps, where it fails, and at what compute cost.

## Phase 6 — Diffusion/bridge model

Review primary papers and official implementations before coding. Prioritize the papers highlighted in the project PPT:
- DiffCR — efficient conditional diffusion baseline.
- DB-CR — diffusion bridge and SAR fusion idea.
- IDF-CR — iterative / divide-and-conquer reconstruction.
- HPN-CR — heterogeneous SAR-optical fusion.
- CLEAR-Diff — cloud-context and scene-feature guidance.
- SADER — multi-temporal, structure-aware diffusion (verify paper/version/code availability).
- DC4CR — controllable diffusion and efficiency ideas.

The list is a research starting point, not proof every method is released or directly transferable. Verify the paper, version, exact objective, input modalities, dataset, official code, license, and pretrained weights. Label our code as a custom adaptation unless it is a faithful reproduction.

Build the smallest defensible conditional diffusion/bridge design that can beat the baseline under matched data, splits, and compute. Prefer a small patch model and fewer inference steps over an oversized generic text-to-image model. A natural-image HF model or Space is not a LISS-IV cloud-removal solution by itself.

**Exit condition:** matched ablations and a reproducible sampler/checkpoint with documented limitations.

## Phase 7 — Evaluation

For valid targets report:
- MAE, RMSE, PSNR, SSIM.
- SAM and per-band error when band identity/calibration support it.
- Cloud-region and visible-region error separately.
- LPIPS only with a compatible, justified representation.
- NDVI only if valid red/NIR inputs and calibration are available.
- Parameter count, memory, inference time, failures, and uncertainty/ambiguous regions.

Report synthetic, public proxy, and real LISS-IV results separately. Include scene/AOI split, target source, cloud-mask source, radiometry, normalization, and metric aggregation. Do not compare numbers across datasets or preprocessing pipelines as if directly comparable.

## Phase 8 — FastAPI inference

Implement only after a checkpoint and inference contract stabilize:
- `GET /health`
- `GET /model-info`
- `POST /predict` for local/uploaded input files and explicit optional modalities

Keep training as a CLI process. Do not start expensive training inside a normal HTTP request. A future background-job system is unnecessary until a real deployment requirement exists.

**Exit condition:** API loads checkpoint once, validates input shapes/CRS metadata where relevant, returns an output plus provenance/QC metadata, and does not claim reliable reconstruction when required inputs are missing.

## First week — concrete sequence

**Day 1:** initialize repo, `.gitignore`, environment, external data root; inspect existing ZIPs and sidecars.

**Day 2:** implement one bounded Bhoonidhi search script and save safe catalogue metadata. Query LISS-IV and EOS-04 independently.

**Day 3:** implement product inventory/raster metadata report and checksum validation. Resolve bands and radiometry from product docs.

**Day 4:** implement geometry intersection, common-grid reprojection, registration diagnostics, and explicit reject reasons.

**Day 5:** define manifests and scene-level splits; audit cloud-mask/clear-reference availability. Decide whether real-cloud supervision is feasible.

**Day 6:** create tiny synthetic smoke data or a verified public proxy; train optical-only baseline and save/reload checkpoint.

**Day 7:** evaluate pipeline correctness, write QC summary, and decide the next step based on evidence—not on whether a complex model can be made to run.

## Definition of done for the first milestone

- No secrets or large artifacts in Git.
- Catalogue queries and downloads are reproducible and bounded.
- Product metadata/radiometry are documented.
- Cloud status and reference validity are explicit.
- Registration and grid compatibility have measured QC.
- Rejected samples have reasons.
- Splits are scene/AOI-safe.
- Optical baseline trains and reloads.
- Synthetic/proxy metrics are clearly labelled.
- One documented command reproduces the baseline run.
