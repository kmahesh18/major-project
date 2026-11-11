# 6. Use Case Diagram — Actors and System Capabilities

![Use case diagram](images/use_case.png)

## Purpose of this diagram

The use case diagram defines **who interacts with the proposed system and what goals the system supports**. It is not a detailed processing flow. The rectangle is the system boundary; ovals are use cases; stick figures represent actors; lines show which actors participate in which capabilities.

## Actors

### Satellite Catalogue (Bhoonidhi / ISRO)
An **external system actor** that provides searchable satellite-product information and product access where available. It is not part of the cloud-removal model itself; it is an upstream data source.

### Data Curator
The person responsible for reviewing product metadata, radiometry, masks, spatial registration, candidate pairs, and dataset splits. The curator decides whether the evidence supports acceptance or rejection.

### Model Developer
The person who prepares experiments, trains the model when the dataset is approved, and selects a checkpoint from validation results.

### Researcher / Analyst
The person who submits supported inference inputs, inspects reconstruction products, and assesses their quality for research or downstream analysis.

Actors are roles. In a small team, one student may act as curator, developer, and analyst; the diagram separates responsibilities for clarity.

## Six use cases

1. **Acquire satellite products** — discover and obtain target optical, historical optical, SAR, and relevant quality/mask products. The catalogue is associated with acquisition; the curator oversees source suitability.
2. **Review radiometry, masks and image registration** — check band/radiometric semantics, cloud/shadow/valid-pixel masks, grid alignment, overlap, and registration residuals. This is scientific verification, not merely file download validation.
3. **Prepare independent train / validation / test splits** — group scenes and acquisition lineage before patch extraction to prevent leakage. Validation helps choose models; the final test set remains separate.
4. **Train model and select diffusion checkpoint** — run the chosen model configuration, monitor losses, evaluate validation results, and save the selected checkpoint. It is only performed when approved training data and appropriate splits exist.
5. **Reconstruct cloud-obscured LISS-IV imagery** — run inference using a cloudy target and the auxiliary modalities supported by the selected checkpoint.
6. **Export georeferenced GeoTIFF and evaluate quality metrics** — preserve geospatial referencing and report suitable image/spectral metrics against a clear reference.

## Diagram notation

- **System boundary rectangle:** defines the scope of this software system. The catalogue lies outside because it is an external dependency.
- **Use case oval:** a user-visible goal or capability, not necessarily a single function or screen.
- **Actor-to-use-case association:** indicates that the role participates in that capability. It does not mean one action must immediately follow another.
- **Hidden layout links (if present in source):** affect diagram arrangement only; they are not real system behavior and should not be explained as functional relationships.

The diagram does not show `<<include>>` or `<<extend>>` relationships. Those should be added only if there is a clear mandatory reusable sub-flow or optional extension, rather than to decorate the diagram.

## Why these use cases are important

They cover the complete project lifecycle rather than only inference: data acquisition, scientific validation, dataset preparation, model training, deployment/inference, and evaluation. This makes it clear that cloud removal requires trustworthy data and independent evaluation in addition to a model architecture.

## What to say in the review

> “This use case diagram shows system capabilities from the perspective of each actor. The satellite catalogue supplies products. The data curator verifies radiometry, masks, registration, and split independence. The model developer trains and selects a checkpoint only when the dataset is ready. The researcher or analyst runs reconstruction and exports a georeferenced image with evaluation metrics. The system boundary separates our framework from the external Bhoonidhi/ISRO catalogue.”

## Likely review questions

**Why is the catalogue an actor?** It is an external system that interacts with the framework through product discovery/download; it is not an internal model module.

**Does the use case diagram show the order of operations?** No. Use cases show capabilities and participants. Use the activity and sequence diagrams to explain order and message-level behavior.

**Does “Export and evaluate” guarantee accuracy?** No. It defines a capability to generate outputs and measure them. Accuracy must be demonstrated by valid held-out data and reported metrics.

## Status caveat

The use case diagram describes the target capability set. According to the latest project QC status provided, the active supervised-training split is blocked while valid pair approval is unresolved. State that training and multimodal reconstruction are planned capabilities until their data prerequisites and implementation are confirmed.
