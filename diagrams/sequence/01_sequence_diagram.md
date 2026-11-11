# 1. Sequence Diagram — SAR–Optical Cloud-Removal Inference

![Sequence diagram](images/sequence.png)

## Purpose of this diagram

The sequence diagram explains **what happens, in what order, when a researcher submits imagery for cloud removal**. It focuses on a single inference request, not on how the entire dataset is collected or how classes are implemented.

Read it from top to bottom. Each vertical line is a participant (a system actor or software module); each horizontal arrow is a message or operation between participants.

## Participants and why they exist

| Participant | Meaning | Why it is included |
|---|---|---|
| **Researcher** | Person requesting a cloud-reduced product. | Represents the user who supplies inputs and receives the output. |
| **Inference Client** | The user-facing application or command-line entry point. | Accepts input paths/metadata and presents the result. It is a logical interface; the precise UI/API implementation can change. |
| **Input Validator** | Checks input files and their metadata. | Stops missing, incompatible, corrupted, or unsupported inputs before expensive processing begins. |
| **Geo-Preprocessor** | Geospatial and radiometric preparation stage. | Makes the source rasters consistent with the target LISS-IV grid and model's input convention. |
| **Feature Fusion** | Combines encoded optical, temporal, and SAR information. | Lets the model use complementary evidence from the different modalities. |
| **Conditional Diffusion** | Proposed generative reconstruction model. | Iteratively denoises a representation conditioned on the available observations and cloud mask. |
| **GeoTIFF Exporter** | Writes the prediction as a georeferenced raster. | Preserves the target image's CRS, transform, dimensions, and relevant metadata where valid. |

## End-to-end message flow

1. **Submit inputs.** The researcher supplies a cloudy LISS-IV target, historical optical imagery, SAR imagery, and a cloud mask. The exact set must match what the trained checkpoint supports.
2. **Validate files and metadata.** The client sends the inputs to the validator. It checks that files are readable and that expected metadata is present.
3. **Check bands, CRS, dates, and valid pixels.** The validator checks band identity, coordinate reference system (CRS), temporal information, and usable-pixel masks. Validation should also make sure that target, history, SAR, and mask are compatible with the chosen workflow.
4. **Alternative path when inputs fail.** The `alt` frame represents branching behavior. If the inputs fail, the system reports the problem and asks for corrected inputs; reconstruction should not continue with invalid data.
5. **Preprocess valid inputs.** Accepted inputs go to the geospatial preprocessor for radiometric conversion/normalization and spatial alignment to the target grid.
6. **Encode and fuse modalities.** Optical, historical optical, and SAR features are encoded and combined by the feature-fusion module. The cloud mask indicates which regions need special reconstruction attention.
7. **Run conditional denoising.** The diffusion model repeatedly predicts/refines noise or image content over denoising steps, producing a reconstructed optical raster.
8. **Export a georeferenced result.** The exporter writes a GeoTIFF and preserves spatial metadata. The client then displays or makes the result available to download.

## Technical terms

- **Inference:** using a trained model to produce a prediction; it is different from training the model.
- **LISS-IV:** an optical sensor/product family used here as the target image source. Optical imagery records reflected light and is affected by clouds.
- **Historical optical image:** an optical observation from another acquisition date for the same location. It can provide genuine prior surface information, but land cover may have changed between dates.
- **SAR (Synthetic Aperture Radar):** an active radar imaging modality. It can observe through many cloud conditions and provides structural/backscatter information, but it does not directly supply optical color or spectral values.
- **Cloud mask:** a raster identifying cloud pixels; related masks may separately mark cloud shadow and invalid/no-data pixels. Mask meanings must be verified.
- **CRS (Coordinate Reference System):** defines how raster coordinates relate to positions on Earth, for example a UTM zone.
- **Grid alignment / co-registration:** making pixels in different images correspond spatially. Matching bounding boxes alone is not enough to prove pixel alignment.
- **Conditional diffusion model:** a generative model that performs iterative denoising while conditioned on input evidence, rather than generating an image without context.
- **GeoTIFF:** a TIFF raster with geospatial metadata, commonly including CRS and affine transform.
- **Checkpoint:** saved model weights (and ideally configuration) used to resume training or run inference.

## Why this design is useful

The sequence makes validation explicit and shows where data errors should be caught. This is particularly important because a plausible-looking output is not necessarily scientifically correct. The model must receive compatible inputs, and its result must retain valid geospatial metadata so the output can be used in mapping or analysis.

## What to say in the review

> “This sequence diagram explains one inference request. The user submits a cloudy LISS-IV image and the auxiliary inputs supported by the selected checkpoint. We validate the files, metadata, bands, and coordinate systems first. Valid data are calibrated and aligned to the target grid, then the model encodes optical, temporal, and SAR information and fuses those features. The conditional diffusion network reconstructs cloud-obscured content, and the exporter writes a georeferenced GeoTIFF. If validation fails, the request is rejected before reconstruction. The diagram represents our proposed multimodal target pipeline.”

## Likely review questions

**Why validate before inference?** Invalid bands, wrong CRS, incompatible dimensions, or an unsuitable mask can mislead the model and invalidate the output.

**Why not feed the raw images directly to the model?** Sensors and acquisitions may differ in radiometry, spatial grid, resolution, and data validity. Those differences must be handled consistently with training preprocessing.

**Does SAR show the exact optical image under clouds?** No. SAR contributes structural evidence, not exact optical spectral ground truth. The model still has to infer optical appearance.

**Is the model already ready to accept all three modalities?** Only if the selected model was trained with that exact input design and preprocessing. The diagram is the intended architecture, not proof that the multimodal checkpoint is already trained.

## Status and caveat

The project's latest reported QC status states that the active supervised-pair manifest is blocked with **zero accepted real pairs**, one Assam candidate awaiting human mask review, and other candidates rejected. Therefore, describe this as the **proposed inference sequence** until a compatible model and approved data are available. Do not present reconstructed accuracy as established without held-out evaluation.
