# 5. Activity Diagram — End-to-End Research Workflow

![Activity diagram](images/activity.png)

## Purpose of this diagram

The activity diagram shows **the process and its decision points**, split among three swimlanes: Data Engineer, Model Developer, and Researcher / Analyst. It explains what happens, which decisions control progression, and what happens when a quality gate fails.

A swimlane assigns responsibility to a role. A rounded activity box is work; a diamond is a decision; arrows are control flow; a start dot begins the workflow; a final/stop symbol ends a path.

## Swimlane 1 — Data Engineer

1. **Discover and acquire products.** Identify suitable LISS-IV and compatible RISAT/EOS-04 products from a supported catalogue.
2. **Verify archive integrity and inspect metadata.** Confirm files can be opened, check checksums where available, and inspect product metadata.
3. **Calibrate optical bands and prepare masks.** Verify band mapping and radiometric values; prepare or review cloud, shadow, and valid-pixel masks.
4. **Check registration and compatibility.** Evaluate spatial alignment, overlap, temporal difference, and whether the reference is clear where the target is cloudy.
5. **Decision: do all mandatory QC gates pass?**
   - **Yes:** approve the pair with supporting evidence and form scene-level train/validation/test groups; extract normalized patches only after group assignments are made.
   - **No:** record rejection or pending human review. The workflow stops for that candidate instead of silently accepting it.

**QC gate** means a required check that must pass before an item advances. A QC result should have evidence and a reason, not a manually hard-coded “pass.”

## Swimlane 2 — Model Developer

6. **Decision: are there enough independent accepted pairs and valid splits?** This is not answered by raw archive count or patch count alone. The developer must assess independent acquisition/geographic groups, usable target-cloud coverage, reference validity, modality availability, and separate validation/test groups.
   - **Yes:** train the conditional diffusion model using only modalities supported by the dataset and architecture; validate the model and select a checkpoint using validation data.
   - **No:** expand the acquisition corpus, then repeat scientific QC. The diagram correctly avoids training on an insufficient or scientifically unapproved corpus.

### Training terms

- **Conditional diffusion training:** learns to reconstruct target optical imagery while conditioned on inputs such as the cloudy target, historical optical features, SAR features, and cloud mask, according to the chosen architecture.
- **Loss:** a numerical objective measuring model errors, such as reconstruction or spectral differences. Loss definitions must match the bands and data scaling.
- **Validation:** evaluation on data not used for gradient updates, used to tune/select models. It is not the same as final test evaluation.
- **Checkpoint selection:** choosing a saved model state using pre-defined validation criteria rather than assuming the last epoch is best.
- **Independent pair/group:** a target/reference relationship from an acquisition/geographic group that is not leaking into other splits through the same scenes or overlapping patches.

## Swimlane 3 — Researcher / Analyst

7. **Provide inference inputs:** cloudy LISS-IV target, historical optical, SAR, and cloud mask. Only provide modalities supported by the selected checkpoint.
8. **Validate and align inputs:** check metadata, input requirements, grids, and valid pixels.
9. **Load a compatible checkpoint and reconstruct:** run inference and generate the reconstructed optical raster.
10. **Export GeoTIFF:** save the output with CRS, affine transform, and other valid metadata.
11. **Evaluate against a held-out clear reference:** report PSNR, SSIM, LPIPS, SAM and NDVI error where applicable. Test references must not be used to select the checkpoint.

## Decision logic and scientific rationale

The first gate protects the project from corrupt/invalid pairs and inaccurate supervision. The second gate protects it from attempting to learn from too little independent data. These gates matter because a cloud-removal model can produce visually plausible but incorrect textures under fully opaque cloud. A valid clear reference is needed to measure reconstruction error, while SAR provides structural evidence rather than exact optical truth.

## Why the workflow is role-based

- The **Data Engineer** is responsible for provenance and whether the data are scientifically usable.
- The **Model Developer** is responsible for training design, validation, and checkpoint choice.
- The **Researcher / Analyst** supplies inference inputs, inspects the result, and evaluates its usefulness.

In a student project, one person may perform several roles. Swimlanes describe responsibilities, not necessarily separate people or microservices.

## What to say in the review

> “The activity diagram represents the research lifecycle and its safeguards. The data engineer screens and calibrates the satellite data, validates masks and registration, and admits only pairs that pass mandatory QC. The model developer then checks that there are enough independent pairs and leakage-safe splits before training and selecting a checkpoint. The researcher supplies inference inputs, runs reconstruction, exports a GeoTIFF and evaluates it against held-out clear imagery. If QC or dataset readiness fails, the process returns to acquisition or human review instead of proceeding unsafely.”

## Current project status versus target flow

The latest status you provided says **zero real pairs are currently accepted for supervised training**, the active split is blocked, and the Assam October/December candidate is pending human mask review. That means the activity diagram currently describes the intended workflow. The “train model” branch should not be presented as completed until the dataset gate is genuinely passed.
