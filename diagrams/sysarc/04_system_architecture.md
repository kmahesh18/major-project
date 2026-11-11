# 4. System Architecture Diagram — End-to-End Project View

![System architecture diagram](images/system_architecture.png)

## Purpose of this diagram

This is the **overall architecture of the entire project**. It combines the input data, ingestion, scientific quality control, dataset preparation, model development, inference, evaluation, storage, and intended applications. It is the best diagram to use first when the review panel asks, “Explain your project from beginning to end.”

## The six main stages

### Stage 1 — Data Sources

The system begins with the data needed for cloud reconstruction:

- **Bhoonidhi / ISRO catalogue:** source for discovering satellite products, subject to availability and access conditions.
- **Cloudy LISS-IV target:** the optical image to be reconstructed.
- **Historical optical input:** a different-date image of the same area, potentially offering real surface context.
- **RISAT / EOS-04 SAR:** radar imagery that can add structural information under many cloudy conditions.
- **Cloud and validity masks:** mark cloud-affected regions and pixels unsuitable for processing/loss.
- **Clear reference:** reserved for training and evaluation; it is not a required inference input.

The temporal and geographic relationships among inputs must be validated. “Same area” is not enough: the grids must align, and land-cover change between dates must be considered.

### Stage 2 — Ingestion and Processing

- **Catalogue/download:** locate and acquire products.
- **CRC-32 / SHA-256 checks:** verify archive/file integrity. CRC-32 is a checksum for detecting accidental corruption; SHA-256 is a cryptographic hash useful for stable identity/integrity tracking. Neither one confirms scientific correctness.
- **Safe archive extraction:** unpack products into controlled directories while guarding against path traversal and overwrites.
- **Radiometric calibration:** convert digital numbers to the documented physical representation or apply verified scaling.
- **Band mapping / grid alignment:** establish correct band identity and align rasters spatially.

### Stage 3 — Scientific QC and Dataset

This stage checks cloud/shadow masks, registration, pair validity, reference contamination, temporal gap, valid pixels, and scene lineage. Only approved examples should enter the active supervised corpus. Data are then normalized and divided into training, validation, and test groups at the scene/geographic level before patch extraction.

- **Training split:** used to update model parameters.
- **Validation split:** used to compare experiments and select checkpoints.
- **Test split:** held back for final evaluation; it should not guide training or checkpoint selection.
- **Leakage:** occurs when related/overlapping scenes or patches appear across splits and make evaluation look better than real generalization.

### Stage 4 — Multimodal Diffusion Model

The proposed core model has three input encoders:

- **Optical encoder:** encodes information still visible in the cloudy target.
- **Temporal optical encoder:** provides context from historical acquisitions.
- **SAR encoder:** represents radar measurements and structural cues.
- **Cross-modal feature fusion:** combines their learned representations.
- **Conditional denoising:** the diffusion model iteratively reconstructs missing/cloud-obscured optical content using the conditions supplied to it.

A **conditional diffusion model** is a generative model that learns a denoising process guided by input evidence. It does not guarantee perfect truth under completely opaque clouds; the actual target surface is not visible in those pixels. Auxiliary data can constrain the reconstruction but also have temporal, registration, and modality differences.

### Stage 5 — Output and Evaluation

The model produces a cloud-reduced LISS-IV image and exports it as a **GeoTIFF** with preserved geospatial metadata. The predicted image is then compared with a held-out clear reference where suitable. The shown metrics are:

- **PSNR:** pixel error expressed as a logarithmic signal-to-noise ratio; depends on data range and scaling.
- **SSIM:** structural similarity, comparing luminance, contrast, and structure.
- **LPIPS:** learned perceptual distance; compares learned feature representations.
- **SAM:** spectral angle between band vectors; requires correct spectral band identity and data validity.
- **NDVI error:** difference in vegetation index values. NDVI is `(NIR - Red) / (NIR + Red)` and can only be used when valid near-infrared and red bands exist in the chosen product and mapping.

No single metric proves scientific fidelity. Use metrics together with visual checks, valid masks, and application-specific review.

### Stage 6 — Users and Applications

The diagram lists researchers/analysts and examples of downstream use: crop monitoring, water-body mapping, disaster response, and infrastructure assessment. These are potential applications, not proof of operational deployment. A reconstruction should be accompanied by uncertainty/quality limitations before it informs high-impact decisions.

## Persistent storage layer

The storage layer keeps source and derived artifacts traceable:

1. **Raw and extracted satellite products** — the immutable source products and extracted files.
2. **Metadata and radiometry records** — band mapping, scaling, CRS, sensor/product metadata.
3. **QC evidence, masks, pairs, patches, and splits** — evidence supporting data acceptance and exact training membership.
4. **Model checkpoints and experiment logs** — selected weights, configuration, losses, and experiment details.
5. **GeoTIFF outputs and metric reports** — reconstruction products and evaluation results.
6. **Analyst review and feedback records** — notes about visual/manual review and corrections.

## Training and checkpoint selection

The model-training block computes the reconstruction/spectral loss, updates parameters, uses validation data for model selection, and saves a selected checkpoint. This should be kept separate from inference: inference loads a previously selected compatible checkpoint and reconstructs new inputs.

## Why this architecture is appropriate

It places scientific QC before modeling, treats training data and reference data as different roles, separates training from inference, and keeps provenance and outputs in persistent storage. It also allows an optical-only baseline to be evaluated separately while the larger multimodal design is being prepared.

## What to say in the review

> “This diagram is the complete system view. We first acquire LISS-IV, historical optical and SAR products, then verify the archives and interpret the radiometry. Scientific QC validates masks, registration, temporal compatibility and reference suitability. Accepted scene groups become leakage-safe datasets. The proposed model encodes target optical, historical optical and SAR inputs, fuses the features, and applies conditional diffusion to reconstruct cloudy regions. The result is exported as a georeferenced GeoTIFF and evaluated with image-quality and spectral/application metrics. Storage preserves source provenance, masks, splits, checkpoints and reports.”

## Important current-status wording

The latest QC status you shared reported **zero accepted pairs for supervised training**, one Assam candidate pending human mask review, rejected candidates, and a blocked active split manifest. Therefore this diagram represents the **intended end-to-end architecture**, while training and validated multimodal inference remain gated by data acceptance. Say “the proposed model will…” rather than “the model has achieved…” until valid pairs and measured results exist.
