# 3. Component Diagram — Software Modules and Interfaces

![Component diagram](images/component.png)

## Purpose of this diagram

The component diagram describes the **major software building blocks and how they depend on one another**. It sits between the high-level system architecture and the implementation. The component view answers: “Which modules exist in the design, and how does data pass between them?”

The displayed diagram groups components into four sections: (1) Data Sources and Ingestion, (2) Scientific QC and Geospatial Preparation, (3) Model Reconstruction and Training, and (4) Output and Evaluation.

## 1. Data Sources and Ingestion

- **Satellite Inputs:** cloudy LISS-IV target, historical optical image, EOS-04/RISAT SAR, and cloud mask.
- **Catalogue and Archive Adapter:** searches/requests products using the available catalogue/download workflow and handles product acquisition.
- **Raw Archives and Raster Products:** immutable source archives and extracted product files.

The adapter separates external catalogue-specific behavior from downstream code. Archive integrity checks (CRC-32 and SHA-256, where available) help detect corruption or unexpected changes; they do not prove that the imagery is scientifically suitable.

## 2. Scientific QC and Geospatial Preparation

- **Scene QC and Pair Manager:** records scene-level checks and candidate target/reference relationships.
- **QC Evidence and Dataset Manifests:** stores decisions, reasons, product provenance, and the authoritative scene/pair/split records.
- **Radiometry and Band Mapping:** maps product bands to their verified meaning and converts raw digital numbers to the documented radiometric representation where required.
- **Mask Review and Image Registration:** checks cloud/shadow masks and measures spatial correspondence between images.
- **Patch Builder and Leakage-Safe Splits:** extracts fixed-size examples only after source scenes have been grouped into independent splits.

This separation is important because an archive can be valid while its scene is unusable, and a scene can be usable while a particular target/reference pairing is not.

## 3. Model Reconstruction and Training

Inside the **Multimodal Cloud-Removal Engine**:

1. **Prepared inputs:** target optical, historical optical, SAR, and cloud mask in the agreed shape, scaling, and target grid.
2. **Optical Encoder:** learns features from the cloudy LISS-IV target.
3. **Temporal Encoder:** learns contextual features from historical optical imagery.
4. **SAR Encoder:** learns features from radar data such as spatial boundaries and backscatter patterns.
5. **Cross-Modal Feature Fusion:** combines encoder features into a shared conditioning representation.
6. **Conditional Diffusion Denoising Engine:** iteratively reconstructs cloud-obscured optical content, conditioned on the fused evidence and mask.

The **Training Controller / Optimizer and Losses** is a supporting component. It computes losses, updates model parameters, validates experiments, and selects checkpoints. **Selected Model Checkpoints** store the best selected weights and the associated configuration; at inference time a compatible checkpoint is loaded into the engine.

A key design requirement: a checkpoint must have been trained for the input modalities supplied at inference. An optical-only checkpoint cannot be assumed to accept historical optical and SAR just because the future architecture contains encoders for them.

## 4. Output and Evaluation

- **GeoTIFF Writer:** exports the reconstructed raster with spatial metadata.
- **Metrics Evaluator:** compares prediction and reference using PSNR, SSIM, LPIPS, SAM, and NDVI error where those metrics are valid for the available bands/data.
- **Research Dashboard / Image and Metrics View:** presents the output and its evaluation report to the analyst.
- **Clear Optical Reference:** used for training/evaluation only, not as a required inference input. It should not be contaminated by clouds in the regions used for supervised measurement.

## Connector and storage terminology

- **Component:** a modular unit with a defined responsibility.
- **Dependency arrow:** indicates that one module relies on another or passes data to it.
- **Manifest:** a structured, machine-readable record describing scenes, pairs, splits, or processing decisions.
- **QC evidence:** measurable results and review records that justify accepting, rejecting, or leaving a candidate pending.
- **Patch:** a smaller raster crop extracted from a larger image to make training and evaluation manageable.
- **Leakage-safe split:** separation by source scene, geographic region, and acquisition lineage before patch extraction to avoid near-duplicate train/test samples.
- **Checkpoint:** saved model weights and configuration; selected by validation rather than simply assumed to be the final epoch.

## Why this component structure is useful

It supports replacement and testing of components independently. For example, a new registration method can be introduced without changing the conceptual model interface, or U-Net can serve as a baseline before the diffusion architecture is ready. QC manifests allow every accepted training example and reported metric to be traced to source imagery and preprocessing.

## What to say in the review

> “The component diagram shows the software modules and their dependencies. Data acquisition is separated from the scientific QC pipeline, which validates radiometry, masks, registration, and target/reference pairs. The prepared data feed the optical, temporal, and SAR encoders, whose features are fused before conditional diffusion denoising. Training manages losses and checkpoints. The output component writes a georeferenced GeoTIFF, and the evaluator compares it with an independent clear reference using image and spectral metrics.”

## Likely review questions

**What is the difference between this and the system architecture diagram?** The system architecture describes the end-to-end system in broad layers. This component diagram breaks software into modules and shows their dependencies.

**Why keep acquisition/QC separate from model training?** Data integrity and scientific eligibility are independent concerns from model optimization; separating them makes data quality auditable and model experiments reproducible.

**Why have a dashboard?** It is a proposed research interface for inspecting outputs and metrics. It should be described as planned unless the actual application is implemented.

## Implementation-status note

This is a proposed component design. The latest QC status provided for the project reported zero accepted supervised pairs, so the full multimodal training path must remain gated until appropriate data are accepted. Avoid claiming all components are deployed as independent services if they are currently scripts/modules in one repository.
