"""Focused offline checks for artifact isolation, download integrity and QC provenance."""

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import torch
from rasterio.transform import from_origin
from shapely.geometry import mapping, box

from cloudremoval.bhoonidhi import (
    BhoonidhiAuth,
    BhoonidhiClient,
    BhoonidhiError,
    BhoonidhiHTTPError,
    parse_cloud_status,
    redact_catalogue_payload,
    retry_delay,
)
from cloudremoval.dataset import PatchDataset
from cloudremoval.geo import measure_phase_correlation
from cloudremoval.metrics import compute_metrics, metric_definitions
from cloudremoval.preprocessing import _parse_metadata_lines
from cloudremoval.settings import PROJECT_DATA_ROOT, REPOSITORY_ROOT, Settings, external_path
from scripts.build_manifest import build_pairs, merge_archive_qc, scene_from_catalogue_feature
from scripts.download_bhoonidhi import main as download_main, shortlist_records
from scripts.download_candidate_pair import failure_result
from scripts.run_spatial_qc import RasterSource, overlap_report


def zip_bytes():
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("BAND_META.txt", "CloudPercent=-NA-\n")
    return output.getvalue()


class Response(io.BytesIO):
    def __init__(self, value, length=None):
        super().__init__(value)
        self.headers = {"Content-Type": "application/zip", "Content-Length": str(length or len(value))}


class DataQCChecks(unittest.TestCase):
    def test_settings_do_not_serialize_credentials_or_create_repository_outputs(self):
        settings = Settings(_env_file=None, bhoonidhi_username="fixture-user", hf_username="fixture-hf")
        self.assertNotIn("fixture-user", repr(settings))
        self.assertNotIn("fixture-hf", str(settings))
        self.assertNotIn("bhoonidhi_username", settings.model_dump())
        with self.assertRaises(ValueError):
            external_path(REPOSITORY_ROOT / "data" / "forbidden-output")
        with self.assertRaises(ValueError):
            external_path(Path("/tmp/forbidden-output"))

    def test_refresh_payload_matches_spec_without_network(self):
        settings = Settings(_env_file=None, bhoonidhi_username="fixture-user")
        auth = BhoonidhiAuth(settings)
        with patch.object(auth, "_post_json", return_value={}) as request, patch.object(auth, "_store_token_response"):
            auth._refresh_token("fixture-refresh")
        self.assertEqual(request.call_args.kwargs["payload"]["userId"], "fixture-user")

    def test_download_checks_crc_size_budget_and_preserves_existing(self):
        client = BhoonidhiClient(auth=Mock(get_access_token=Mock(return_value="fixture-access")))
        payload = zip_bytes()
        with tempfile.TemporaryDirectory(dir=PROJECT_DATA_ROOT) as directory:
            destination = Path(directory) / "product.zip"
            with patch("cloudremoval.bhoonidhi.urlopen", return_value=Response(payload)):
                result = client.download_product("product", "collection", destination, attempts=1)
            self.assertTrue(result["integrity_ok"])
            self.assertEqual(result["sha256"], hashlib.sha256(payload).hexdigest())
            with self.assertRaises(FileExistsError):
                client.download_product("product", "collection", destination)
            for content, length, budget in ((b"error payload", None, 1000), (payload, len(payload)+1, 1000), (payload, None, 1)):
                bad_path = Path(directory) / "invalid.zip"
                with patch("cloudremoval.bhoonidhi.urlopen", return_value=Response(content, length)):
                    with self.assertRaises(BhoonidhiError):
                        client.download_product("other", "collection", bad_path, attempts=1, max_bytes=budget)
                self.assertFalse(bad_path.exists())
                self.assertEqual(list(Path(directory).glob("*.part")), [])

    def test_candidate_download_failure_receipt_is_secret_safe_and_not_verified(self):
        result = failure_result("candidate", "collection", BhoonidhiHTTPError(500, "Product download failed: HTTP 500"))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["http_status"], 500)
        self.assertFalse(result["integrity_ok"])
        self.assertNotIn("Authorization", json.dumps(result))

    def test_retry_after_date_and_budget(self):
        later = datetime.now(timezone.utc) + timedelta(seconds=10)
        self.assertTrue(0 <= retry_delay(format_datetime(later), 1) <= 11)
        with self.assertRaises(BhoonidhiError):
            retry_delay("3600", 1)

    def test_sanitized_catalogue_urls_and_accounts(self):
        value = {"userId": "fixture-user", "access_token": "fixture-secret",
                 "assets": {"href": "https://user:password@example.test/file?signature=abc#fragment"}}
        serialized = json.dumps(redact_catalogue_payload(value))
        for secret in ("fixture-user", "fixture-secret", "signature", "password"):
            self.assertNotIn(secret, serialized)

    def test_numeric_cloud_fields_remain_unknown(self):
        self.assertEqual(parse_cloud_status({"cloud_cover": 2}), ("unknown", None))
        self.assertEqual(parse_cloud_status({"cloud_fraction": 0.9}), ("unknown", None))
        self.assertEqual(parse_cloud_status({"cloud_status": "clear"}), ("clear", None))

    def test_pagination_finishing_on_cap_is_not_truncated(self):
        client = BhoonidhiClient(auth=Mock())
        pages = [{"features": [], "links": [{"rel": "next", "href": "/data/search", "method": "POST",
                                               "merge": True, "body": {"token": "page2"}}]},
                 {"features": [], "links": []}]
        with patch.object(client, "_authenticated_request", side_effect=pages) as request:
            result = client.search_bounded({"collections": ["collection"], "bbox": [0, 0, 1, 1]}, max_pages=2)
        self.assertFalse(result["audit"]["pagination_capped"])
        self.assertEqual(request.call_args.kwargs["payload"]["collections"], ["collection"])

    def test_native_translation_direction_and_nonfinite_inputs(self):
        reference = np.random.default_rng(7).normal(size=(128, 128))
        moving = np.roll(reference, (3, -5), axis=(0, 1))
        result = measure_phase_correlation(reference, moving)
        self.assertEqual((result.dy_pixels, result.dx_pixels), (-3, 5))
        self.assertTrue(result.confidence_pass)
        moving[0, 0] = np.nan
        with self.assertRaises(ValueError):
            measure_phase_correlation(reference, moving)
        self.assertFalse(measure_phase_correlation(np.zeros((16, 16)), np.zeros((16, 16))).confidence_pass)

    def test_footprint_polygons_not_shared_bounding_boxes(self):
        common = dict(collection="collection", archive_path=Path("/unused"), member_name="band.tif",
                      sensor_role="optical", width=10, height=10, crs="EPSG:32646",
                      transform=tuple(from_origin(0, 10, 1, 1)), bounds=(0, 0, 10, 10),
                      resolution=(1, 1), nodata=None)
        first = RasterSource(product_id="one", **common, image_footprint={"geometry": mapping(box(0, 0, 4, 10)), "crs": "EPSG:32646"})
        second = RasterSource(product_id="two", **common, image_footprint={"geometry": mapping(box(6, 0, 10, 10)), "crs": "EPSG:32646"})
        self.assertEqual(overlap_report(first, second)["status"], "no_intersection")

    def test_qc_merge_keeps_catalogue_time_and_rejects_corruption(self):
        feature = {"id": "scene", "geometry": mapping(box(92.85, 26.35, 93.08, 26.58)),
                   "properties": {"datetime": "2024-12-11T23:48:56Z", "Online": "Y"}}
        scene = scene_from_catalogue_feature(feature, "EOS-04_SAR-MRS_L2B")
        merge_archive_qc(scene, {"integrity_ok": False}, Path("report.json"))
        self.assertEqual(scene.acquisition_timestamp, "2024-12-11T23:48:56+00:00")
        self.assertEqual(scene.footprint, feature["geometry"])
        self.assertEqual(scene.status, "rejected")
        self.assertFalse(scene.training_eligible)

    def test_intact_archive_is_not_a_verified_training_target(self):
        feature = {"id": "optical", "properties": {"datetime": "2024-01-01T00:00:00Z"}}
        scene = scene_from_catalogue_feature(feature, "ResourceSat-2A_LISS4-MX70_L2")
        merge_archive_qc(scene, {"integrity_ok": True, "has_cloud_mask_layer": None}, Path("report.json"))
        self.assertEqual(scene.cloud_status, "unknown")
        self.assertEqual(scene.status, "rejected")
        self.assertFalse(scene.training_eligible)

    def test_future_and_disjoint_images_are_not_historical_references(self):
        scenes = []
        for identity, date, area in (("earlier", "2024-01-01", box(0, 0, 1, 1)),
                                    ("later", "2024-01-10", box(0, 0, 1, 1)),
                                    ("elsewhere", "2024-01-09", box(3, 3, 4, 4))):
            scenes.append(scene_from_catalogue_feature({"id": identity, "geometry": mapping(area),
                          "properties": {"datetime": date + "T00:00:00Z", "Online": "Y"}}, "ResourceSat-2A_LISS4-MX70_L2"))
        pairs = build_pairs(scenes, [], 180, 30, aoi=box(0, 0, 1, 1), aoi_id="fixture")
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].historical_scene_id, "earlier")
        self.assertEqual(pairs[0].status, "unresolved")

    def test_metadata_retains_duplicate_unit_fields(self):
        fields = _parse_metadata_lines("MeanError: 2 pixels\nMeanError: 10 m\nCloudPercent=-NA-")
        self.assertEqual(fields["MeanError"], ["2 pixels", "10 m"])
        self.assertEqual(fields["CloudPercent"], "-NA-")

    def test_plan_only_does_not_erase_verified_receipt(self):
        with tempfile.TemporaryDirectory(dir=PROJECT_DATA_ROOT) as directory:
            root = Path(directory)
            collection = "ResourceSat-2A_LISS4-MX70_L2"
            summary = {"aoi_id": "fixture", "liss_collection": collection,
                       "suggested_archive_qc_shortlist": {"optical_products": [{"product_id": "fixture"}]},
                       "collection_summaries": {collection: {"records": [{"product_id": "fixture", "online": True,
                           "aoi_overlap": {"intersection_fraction_of_first": 1.0}}]}}}
            source = root / "summary.json"
            source.write_text(json.dumps(summary))
            raw = root / "raw"
            raw.mkdir()
            (raw / f"{collection}__fixture.zip").write_bytes(zip_bytes())
            settings = Settings(_env_file=None, CLOUDREMOVAL_DATA_ROOT=root)
            arguments = ["download", "--summary", str(source), "--max-products", "1"]
            with patch("scripts.download_bhoonidhi.get_settings", return_value=settings), patch("scripts.download_bhoonidhi.BhoonidhiClient") as client, contextlib.redirect_stdout(io.StringIO()):
                with patch("sys.argv", arguments + ["--download"]):
                    self.assertEqual(download_main(), 0)
                receipt = root / "catalogue/download_plans/fixture.json"
                saved = receipt.read_bytes()
                with patch("sys.argv", arguments):
                    self.assertEqual(download_main(), 0)
                self.assertEqual(receipt.read_bytes(), saved)
                client.assert_not_called()
            summary["collection_summaries"][collection]["records"][0]["online"] = False
            with self.assertRaises(ValueError):
                shortlist_records(summary, 1)

    def test_metrics_include_benchmark_and_region_outputs(self):
        target = torch.full((1, 3, 16, 16), 0.5)
        prediction = target.clone()
        prediction[:, :, 4:12, 4:12] = 0.25
        mask = torch.zeros((1, 1, 16, 16))
        mask[:, :, 4:12, 4:12] = 1.0
        metrics = compute_metrics(prediction, target, cloud_mask=mask)
        self.assertEqual(metrics["mae"], 0.0625)
        self.assertEqual(metrics["mae_cloud"], 0.25)
        self.assertEqual(metrics["mae_clear"], 0.0)
        self.assertIn("ssim", metrics)
        self.assertIn("sam_deg", metrics)
        self.assertFalse(metric_definitions()["accuracy"]["reported"])

    def test_dataset_rejects_missing_mask_instead_of_fabricating_clear_pixels(self):
        with tempfile.TemporaryDirectory(dir=PROJECT_DATA_ROOT) as directory:
            patch_dir = Path(directory) / "patch_000"
            patch_dir.mkdir()
            optical = np.full((3, 16, 16), 0.5, dtype=np.float32)
            np.save(patch_dir / "optical.npy", optical)
            np.save(patch_dir / "target_clear.npy", optical)
            dataset = PatchDataset(directory, dataset_type="synthetic")
            with self.assertRaisesRegex(ValueError, "cloud_mask"):
                dataset[0]


if __name__ == "__main__":
    unittest.main()
