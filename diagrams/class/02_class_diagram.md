# 2. Class Diagram — Core Domain and Model Objects

![Class diagram](images/class.png)

## Purpose of this diagram

A class diagram describes the **static structure** of the system: the important data objects, their attributes, operations, and relationships. Unlike a sequence diagram, it does not describe message timing. The diagram groups classes into three areas: *Satellite Data and Quality Control*, *Reconstruction Model*, and *Experiments and Evaluation*.

## Group 1 — Satellite Data and Quality Control

### `SatelliteScene` (abstract)
A common parent type for satellite acquisitions. It holds:

- `sceneId : String` — identifier for the product/scene.
- `acquisitionDate : Date` — time/date of acquisition.
- `crs : CRS` — coordinate reference system metadata.
- `validateMetadata()` — checks required metadata.

**Abstract class** means this is a shared conceptual base rather than a scene type normally instantiated directly. `OpticalScene` and `SARScene` inherit common identity/date/CRS fields.

### `OpticalScene`
Represents an optical raster product.

- `bands : RasterStack` — multiple aligned raster bands.
- `radiometry : Calibration` — information needed to interpret digital numbers or calibrated values.

Optical bands contain the spectral measurements used to produce the LISS-IV target and optical reference. Exact band labels and radiometric conversion must come from product documentation and verified metadata, not assumptions.

### `SARScene`
Represents a radar acquisition.

- `polarization : String` — polarization channel(s), such as HH or HV when supplied by the product.
- `backscatter : Raster` — radar measurement raster in the product's documented representation.

SAR is an auxiliary input for spatial/structural evidence. It must not be treated as optical ground truth.

### `CloudMask`
Stores separate pixel classifications:

- `cloudPixels : Mask` — pixels marked as cloud.
- `shadowPixels : Mask` — pixels marked as cloud shadow.
- `validPixels : Mask` — pixels eligible for a particular processing/loss calculation.
- `source : String` — provenance, such as an authoritative product layer or a generated and reviewed mask.

Keeping cloud, shadow, and valid-data classes separate avoids treating invalid data as clouds or assuming every non-cloud pixel is valid.

### `ScenePair`
Represents a proposed supervised target/reference relationship.

- `target : OpticalScene` — cloudy optical input.
- `clearReference : OpticalScene` — reference observation intended to supervise/evaluate reconstruction.
- `temporalGapDays : Integer` — time between target and reference.
- `registrationError : Float` — measured spatial alignment error.
- `qcStatus : Status` — candidate status (for example, pending, accepted, or rejected).
- `checkEligibility()` — evaluates pair-level requirements.

A scene is not automatically a valid pair. Pair eligibility depends on target cloud coverage, reference clarity under the same locations, mask quality, registration, temporal difference, and valid overlap.

### `DatasetSplit`
Contains `trainGroups`, `validationGroups`, and `testGroups`, plus `checkLeakage()`. Splitting should be based on scene/geographic lineage before patch extraction. Patches from the same or overlapping source scene are correlated and should not be randomly separated across splits.

## Group 2 — Reconstruction Model

### `GeoPreprocessor`
Operations: `calibrate()`, `alignToTargetGrid()`, `normalize()`. It standardizes input data into the spatial and numerical form expected by the model. The same preprocessing definition must be used in training and inference.

### `ModalityEncoders`
Operations: `encodeOptical()`, `encodeHistory()`, and `encodeSAR()`. Conceptually, these extract features from the target optical image, historical optical image, and SAR image. A real implementation may use separate modules/classes rather than one combined class.

### `FeatureFusion`
`fuseFeatures()` combines features from different inputs. Cross-modal fusion must align feature representations and learn how evidence from the modalities relates.

### `ConditionalDiffusionModel`
Contains `timesteps : Integer` and `noiseSchedule : Schedule`; operations include `denoise()` and `reconstruct()`. A diffusion model learns a denoising process. In conditional reconstruction, inputs such as encoded imagery and a cloud mask guide that process.

### `Reconstruction`
Stores `image : Raster` and `georeference : Metadata`, with `exportGeoTIFF()`. It represents the generated cloud-reduced product and its spatial metadata.

## Group 3 — Experiments and Evaluation

### `TrainingRun`
Contains `epochs : Integer` and `lossHistory : Series`; operations `train()` and `selectCheckpoint()`. It records a training experiment and supports model selection using validation results rather than automatically choosing the final epoch.

### `ReconstructionLoss`
Provides `computePixelLoss()` and `computeSpectralLoss()`. Pixel loss measures numeric differences from a target; spectral loss encourages preservation of spectral relationships. Specific loss terms must match the verified bands and data representation. The diagram's methods are conceptual interfaces.

### `ModelCheckpoint`
Stores `weights : File` and `config : File`, with `load()` and `save()`. The configuration should identify architecture, preprocessing, input modality order, normalization, and other details needed to reproduce inference.

### `EvaluationReport`
Stores metrics such as `psnr`, `ssim`, `lpips`, `sam`, and `ndviError`.

- **PSNR:** Peak Signal-to-Noise Ratio; a logarithmic image-fidelity measure based on error relative to a peak signal value.
- **SSIM:** Structural Similarity Index; compares luminance, contrast, and structure.
- **LPIPS:** Learned Perceptual Image Patch Similarity; estimates perceptual difference using learned features.
- **SAM:** Spectral Angle Mapper; measures the angle between spectral vectors and is meaningful only when the required bands are valid and correctly mapped.
- **NDVI error:** difference in Normalized Difference Vegetation Index derived from suitable red and near-infrared bands. Only calculate it if the sensor/product actually provides the needed bands and mapping.

## UML relationship symbols

| Symbol / notation | Meaning in this diagram |
|---|---|
| Hollow triangle arrow `SatelliteScene <|-- OpticalScene` | Inheritance/generalization: `OpticalScene` is a kind of `SatelliteScene`. |
| Solid association line | Two classes have a relationship. |
| Dashed dependency arrow `..>` | One class uses or depends on another, without necessarily owning it. |
| `1` | Exactly one related instance. |
| `0..1` | Optional: zero or one. |
| `0..*` | Zero or more. |
| `1..*` | One or more. |
| Attribute `name : Type` | A stored property and its type. |
| Method `+operation()` | A public operation; `+` conventionally means public visibility. |

## Why these classes are separated

The design isolates source-scene records and QC from the model internals and from training/evaluation bookkeeping. This makes it easier to trace any prediction back to source scenes, masks, preprocessing, checkpoint, and evaluation report. It also supports future comparisons of U-Net, diffusion, or alternative fusion architectures without redesigning the data-provenance concepts.

## What to say in the review

> “The class diagram shows the main objects in our proposed framework. `SatelliteScene` is a common abstraction for optical and SAR products. `ScenePair` records the target/reference relationship and its QC evidence, while `CloudMask` keeps cloud, shadow, and valid pixels distinct. The reconstruction side contains preprocessing, modality encoders, fusion, and conditional diffusion. Training runs save checkpoints, and evaluation reports record image and spectral metrics. The relationships make the data lineage and model lifecycle explicit.”

## Likely review questions

**Why have both `OpticalScene` and `ScenePair`?** A scene is one acquisition; a pair describes whether two acquisitions have a scientifically valid target/reference relationship.

**Why store a checkpoint configuration as well as weights?** Weights alone do not tell us the band order, normalization, model architecture, or preprocessing required to reproduce predictions.

**Are these exact Python classes already in the repository?** This is a conceptual UML model. Class and method names should be synchronized with the actual implementation before claiming each is implemented.

## Status caveat

This is the target domain/model design. The latest project QC report supplied to us says there are currently zero accepted real supervised pairs and the active split is blocked. The diagram therefore explains the intended classes and relationships, not a claim that all model components are already trained or validated.
