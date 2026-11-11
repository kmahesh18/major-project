# Phase-2 Acquisition Shortlist

Generated: `2026-10-13T04:57:12.052398+00:00`

This is a pre-download ranking from saved Online=Y catalogue evidence and quicklook screening. It is not pair acceptance.

## Recommended bounded downloads

| Rank | AOI | Target | Reference | Purpose | Score | Local status |
|---:|---|---|---|---|---:|---|
| 1 | kerala_kochi_foothills | `RAF01AUG2024039700010000067SSANSTUC00GTDA` | `RAF18SEP2024040382010000067SSANSTUC00GTDA` | independent_test_candidate | 132.283 | missing_online_candidate |
| 2 | kerala_kochi_foothills | `RAF01AUG2024039700010000067SSANSTUC00GTDA` | `RAF14JUN2024039017010000067SSANSTUC00GTDA` | independent_test_candidate | 122.289 | missing_online_candidate |
| 3 | chilika_lake_odisha | `RAF24SEP2024040466010600059SSANSTUC00GTDA` | `RAF07AUG2024039784010600059SSANSTUC00GTDA` | same_train_aoi_expansion | 111.546 | missing_online_candidate |
| 4 | assam_kaziranga_floodplain | `RAF29APR2025043549011100053SSANSTUC00GTDB` | `RAF12MAR2025042867011100053SSANSTUC00GTDB` | same_validation_aoi_expansion | 109.609 | downloaded_verified / rejected_full_resolution_qc |
| 5 | chilika_lake_odisha | `RAF26AUG2025045241010600059SSANSTUC00GTDA` | `RAF09JUL2025044558010600059SSANSTUC00GTDA` | same_train_aoi_expansion | 104.213 | already_downloaded |

## Evidence and required follow-up

- Quicklook cloud estimates are screening evidence only.
- Every downloaded product must pass archive, full-resolution metadata, mask, reference, registration, temporal-risk, and provenance gates.
- Kerala is the highest-value candidate because it can establish an independent third AOI, but terrain/DEM registration is an explicit risk.
- Existing Assam and Chilika archives are not redownloaded.

## Execution updates

- The Kerala rank-1 target download returned HTTP 500; no pair archive was published.
- The Chilika rank-3 target download returned HTTP 500; no pair archive was published.
- The Assam rank-4 pair downloaded with verified local SHA-256 receipts, then failed full-resolution QC because the reference remained cloud-contaminated and Gate 6 registration had only 5 RANSAC inliers, a 0.03 inlier ratio, and a 0.0158 phase-correlation peak.
- The Assam disposition is recorded in `data/liss4-cloud-removal-data/qc/candidate_qc_assam_apr_mar_2025.json`; it is not eligible for training.
