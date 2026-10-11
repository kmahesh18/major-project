# Instructions for Coding Agents

## Mission

Build a compact, reproducible research pipeline for multi-temporal SAR–optical cloud removal targeting Resourcesat-2A LISS-IV. Prioritize data validity and honest evaluation over model complexity.

## Read first

1. `README.md`
2. `PLAN.md`
3. `ARCHITECTURE.md`
4. The supplied project handover (`new.md`) if the user has placed it locally.
5. `major_11(8).pptx` literature review, especially problem statement, limitations, and the papers summarized in the literature-review slides.

Do not treat the handover as infallible. It is evidence from a previous attempt and should be verified when necessary.

## Non-negotiable rules

- Never print, commit, or embed Bhoonidhi usernames, passwords, access tokens, refresh tokens, HF tokens, cookies, or private responses.
- Never train on a sample until its target validity, cloud status, radiometry, spatial overlap, registration, and provenance have been assessed.
- Do not label unknown cloud status as cloudy or clear.
- Never use SAR as optical ground truth.
- Never treat a historical image as target-date ground truth without explicit justification.
- Keep synthetic, public-proxy, and real LISS-IV datasets and metrics separate.
- The previous Hyderabad target/reference/SAR triplet is rejected for real-cloud supervised learning until new evidence resolves its cloud-status and registration failures.
- The 32 synthetic patches are smoke-test / tiny-overfit fixtures only.
- Do not claim paper-exact DB-CR, DiffCR, SADER, or another published method unless its implementation, objective, conditioning, schedule, and sampler match the paper.
- Do not claim novelty such as “first system” without systematic prior-art verification.
- Never commit data, weights, generated arrays, token caches, `.env`, virtual environments, or caches.

## Implementation style

- Python 3.11; PyTorch for modeling; Rasterio/GDAL for raster operations; FastAPI only for serving inference/status.
- Keep functions small, names descriptive, types where useful, and errors explicit. Prefer simple Python/PyTorch over introducing frameworks without a demonstrated benefit.
- Keep the API thin. Training should run from CLI, not inside a long-running request handler.
- Do not add a database, queue, experiment-tracking server, Docker stack, notebook collection, or abstraction layer unless the project has a concrete requirement.
- Do not create placeholder files that do nothing. Each file must have a working responsibility.
- No large generic test suite is required by default, but retain minimal smoke/QC checks for archive integrity, tensor shapes, checkpoint reload, and leakage-free splits. These protect the research result and are not disposable ceremony.
- Avoid adding dependencies until a concrete module imports and uses them.
- Never download large pretrained weights automatically as a side effect of importing a module or starting the API.

## Required development sequence

1. Inspect repository and environment; summarize current state before editing.
2. Establish `.gitignore`, `.env.example`, package metadata, and external data root.
3. Implement bounded Bhoonidhi catalogue audit and secret-safe metadata storage.
4. Inspect already downloaded products before downloading duplicates.
5. Implement scene manifest, raster inspection, product QC, and rejection reports.
6. Prove one sample end-to-end, including CRS/grid, radiometry, cloud-mask provenance, and registration.
7. Create an optical-only baseline and tiny-overfit/checkpoint-reload smoke run.
8. Add SAR only after co-registration/QC; add historical optical only after temporal suitability/QC.
9. Add a published diffusion/bridge approach only after verifying paper and official implementation.
10. Add FastAPI inference once a checkpoint and input/output contract are stable.
11. Run a final repository audit: unused files, secrets, generated files, broken commands, and misleading claims.

## Data contract

Every scene/sample must preserve stable IDs, source provider/product, sensor, acquisition timestamp, footprint/AOI, CRS, transform, pixel size, bands, dtype, NoData, scale/offset/units if known, cloud-mask provenance, valid-pixel fraction, download checksum, license, source path, temporal gap, registration method/score, preprocessing version, split, and accepted/rejected/unresolved status. Unknown fields remain unknown.

Split by scene/AOI/source group **before** extracting patches. Prevent neighboring patches from the same source scene leaking across train/validation/test.

## Model discipline

- Start with persistence and optical-only residual U-Net baselines.
- Use explicit modality flags; missing SAR/history must not be silently replaced with fabricated tensors.
- Compare each modality with ablations on the same split and preprocessing.
- Preserve visible valid pixels only if this behavior is documented and evaluated.
- Log config, seed, commit, manifest hash, modality inputs, normalization, losses, optimizer, hardware, duration, checkpoint, and validation/test metrics.
- Do not tune on test scenes.

## Done means

A reproducible CLI can audit data, reject invalid samples with reasons, train a baseline, reload its checkpoint, run inference, and evaluate only valid ground-truth pixels. Results clearly identify synthetic/proxy/real data. The API starts without needing training to run. No secrets or large artifacts are tracked.
