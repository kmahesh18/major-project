"""Small regressions for invalid targets, spatial leakage and evidence gates."""

import json
import unittest

import torch

from cloudremoval.losses import CloudRemovalLoss
from cloudremoval.metrics import compute_metrics
from scripts.split_manifest import components


class ValidityChecks(unittest.TestCase):
    def test_invalid_target_values_do_not_affect_loss_metrics_or_gradients(self):
        target = torch.full((1, 3, 24, 24), 0.5)
        pred = torch.full_like(target, 0.4, requires_grad=True)
        valid = torch.ones((1, 1, 24, 24))
        valid[:, :, :8] = 0
        target[:, :, :8] = float("nan")
        loss = CloudRemovalLoss(ssim_weight=0.2)(pred, target, valid_mask=valid)
        self.assertTrue(torch.isfinite(loss))
        loss.backward()
        self.assertTrue(torch.isfinite(pred.grad).all())
        self.assertEqual(float(pred.grad[:, :, :8].abs().sum()), 0.0)
        result = compute_metrics(pred.detach(), target, valid_mask=valid)
        self.assertAlmostEqual(result["mae"], 0.1)
        self.assertEqual(result["pixels"], 16 * 24)
        self.assertAlmostEqual(result["ssim"], compute_metrics(
            pred.detach()[:, :, 8:], target[:, :, 8:])["ssim"])
        json.dumps(result, allow_nan=False)

    def test_zero_vector_regions_are_json_safe_and_sam_is_opt_in(self):
        image = torch.zeros((1, 3, 16, 16))
        result = compute_metrics(image, image, cloud_mask=torch.ones((1, 1, 16, 16)))
        self.assertIsNone(result["sam_deg"])
        self.assertIsNone(result["sam_deg_cloud"])
        self.assertIsNone(result["psnr"])
        self.assertEqual(result["psnr_status"], "positive_infinity_perfect_reconstruction")
        json.dumps(result, allow_nan=False)

    def test_sparse_valid_pixels_do_not_create_artificial_ssim_windows(self):
        image = torch.full((1, 3, 16, 16), 0.5)
        valid = torch.zeros((1, 1, 16, 16))
        valid[:, :, 8, 8] = 1
        result = compute_metrics(image, image, valid_mask=valid)
        self.assertIsNone(result["ssim"])
        self.assertEqual(result["ssim_windows"], 0)

    def test_cloud_fraction_is_relative_to_valid_pixels(self):
        image = torch.full((1, 3, 16, 16), 0.5)
        mask = torch.zeros((1, 1, 16, 16))
        mask[:, :, :8] = 1
        valid = mask.clone()
        result = compute_metrics(image, image, cloud_mask=mask, valid_mask=valid)
        self.assertEqual(result["cloud_fraction"], 1.0)
        self.assertEqual(result["pixels_clear"], 0)

    def test_nonfinite_valid_values_and_fractional_valid_masks_fail(self):
        image = torch.full((1, 3, 16, 16), 0.5)
        bad_target = image.clone()
        bad_target[0, 0, 0, 0] = float("nan")
        with self.assertRaises(ValueError):
            compute_metrics(image, bad_target)
        with self.assertRaises(ValueError):
            CloudRemovalLoss()(image, bad_target)
        with self.assertRaises(ValueError):
            compute_metrics(image, image, valid_mask=torch.full((1, 1, 16, 16), 0.5))

    def test_shared_supervision_reference_and_aoi_cannot_cross_splits(self):
        pairs = [
            {"target_scene_id": "a", "reference_scene_id": "reference", "aoi": "site-one"},
            {"target_scene_id": "b", "reference_scene_id": "reference", "aoi": "site-two"},
            {"target_scene_id": "c", "reference_scene_id": "c-clear", "aoi": "site-two"},
        ]
        self.assertEqual(len(components(pairs)), 1)


if __name__ == "__main__":
    unittest.main()
