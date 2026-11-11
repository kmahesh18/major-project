# 7. Deployment Diagram — Research Runtime and Physical Resources

![Deployment diagram](images/deployment.png)

## Purpose of this diagram

The deployment diagram shows **where software runs and where files are stored**. Unlike the component diagram (logical modules) or sequence diagram (message order), this diagram focuses on physical/logical execution nodes and the network or storage connections between them.

## Deployment nodes and contents

### 1. Research Workstation — Linux / Python
This is the main development machine. It contains:

- **QC and Acquisition Scripts:** scripts for catalogue discovery, archive checking, metadata inspection, mask/registration QC, and manifest generation.
- **Inference / Training Runner:** the command-line or application entry point that launches preprocessing, training, or inference.
- **Rasterio / GDAL:** geospatial raster libraries used to read/write raster formats, inspect geospatial metadata, reproject/warp grids when appropriate, and preserve georeferencing.
- **PyTorch Runtime:** the deep-learning framework/runtime for model execution, differentiation, training, and inference.

A **node** is a runtime or hardware/environment boundary. An **artifact** is a deployable file/program or data artifact placed on a node. These are logical UML representations; they do not imply that every item runs as a separate operating-system service.

### 2. External Service — Bhoonidhi / ISRO
Contains the scene catalogue and product downloads. The workstation communicates with the service through HTTPS/authorized access, subject to the provider's access workflow. The service is outside the local project and can be unavailable or fail; local receipts should record the result without exposing credentials or sensitive responses.

### 3. Local NVMe Storage
Persists the main data assets:

- **Raw and Extracted Satellite Products:** original archives and extracted source products.
- **Masks, Manifests and Prepared Patches:** QC masks, accepted/pending/rejected pair records, split manifests, and derived training crops.
- **Checkpoints, GeoTIFFs and Evaluation Reports:** model weights/configuration, reconstructed outputs, and reports.

Keeping raw data separate from derived data supports reproducibility. A patch should be traceable to the source scene/pair and preprocessing configuration that produced it. NVMe storage gives fast local access, but capacity must be managed because extracted satellite rasters can be much larger than the archives.

### 4. Optional Remote Training Host
The GPU host contains a GPU training job when local compute is insufficient. It is optional, not a required dependency. If used, data and checkpoints must be transferred securely, and the returned artifacts must be versioned and validated before they replace selected local results.

## Connections in the diagram

- **Researcher → Workstation:** operates the local workflow.
- **QC/Acquisition Scripts → Bhoonidhi/ISRO:** authorized HTTPS requests for catalogue/product access.
- **QC scripts → Local storage:** download, verify, and preserve raw/extracted products.
- **Rasterio/GDAL → stored rasters:** read rasters and geospatial metadata for preprocessing.
- **Runner → PyTorch:** execute training/inference code.
- **Runner → prepared data:** load validated inputs or prepared patches.
- **PyTorch / Runner → results storage:** save checkpoints, predictions, GeoTIFF outputs, and reports.
- **Optional GPU offload:** sends a training job to a remote host and returns artifacts to local storage.

## Technology terms: what and why

| Technology / term | Definition | Why it is used here |
|---|---|---|
| **Linux** | Operating system environment. | Hosts the repository, scripts, data directories, Python tools, and optional local compute workflow. |
| **Python** | High-level programming language. | Suitable for satellite-data processing, ML experiments, automation, and analysis. |
| **PyTorch** | Deep-learning framework. | Provides tensor operations, automatic differentiation, neural-network modules, optimization, and GPU execution. |
| **Rasterio** | Python interface for geospatial raster I/O, built around GDAL. | Conveniently reads/writes GeoTIFFs and exposes raster dimensions, CRS, transform, bounds, and masks. |
| **GDAL** | Geospatial Data Abstraction Library. | Provides core raster/vector geospatial operations and format support. |
| **GeoTIFF** | TIFF raster with georeferencing metadata. | Allows reconstructed pixels to remain tied to a geographic location and map grid. |
| **NVMe** | High-speed non-volatile storage interface for SSDs. | Holds large archives, extracted rasters, patches, checkpoints, and result files with fast local access. |
| **HTTPS** | HTTP secured with TLS encryption. | Protects traffic to supported external catalogue/download services in transit. It does not replace credential safety or access authorization. |
| **GPU** | Graphics Processing Unit used for parallel computation. | Can accelerate deep-learning training and inference; a remote GPU is optional in this architecture. |
| **Artifact** | File/program/data item deployed on or stored by a node. | Makes code, datasets, checkpoints, and outputs visible in the deployment view. |

## Security and reproducibility considerations

Do not commit raw satellite archives, large derived rasters, model weights, or secret credentials unless repository policy explicitly permits them. Keep credentials outside source control, avoid printing tokens or full sensitive provider responses, log product IDs and safe error summaries, and retain checksums/receipts. Record environment versions and checkpoint configurations so a run can be repeated.

## What to say in the review

> “The deployment diagram describes the research runtime rather than the algorithm itself. Our main environment is a Linux/Python workstation. Acquisition and QC scripts access the external Bhoonidhi/ISRO service through authorized HTTPS, and data are preserved on local NVMe storage. Rasterio/GDAL handle geospatial raster I/O, while PyTorch runs the model. The runner reads validated patches or inference inputs and saves checkpoints, GeoTIFF predictions, and evaluation reports. A remote GPU host can be used optionally if local compute is insufficient.”

## Likely review questions

**Why show the model separately from storage?** The model is an executing software runtime; checkpoints and image files are persistent artifacts stored separately.

**Is a remote GPU mandatory?** No. It is explicitly optional. The deployment can run locally when compute and memory allow.

**Why retain raw archives after extraction?** They are immutable source material for provenance and reproducible re-extraction; derived files should not replace the originals.

## Status caveat

This depicts the proposed research environment. It should be updated if the final application adds a FastAPI service, Streamlit interface, remote GPU execution, containerization, or cloud storage. Do not claim optional nodes or interfaces are deployed unless they actually are.
