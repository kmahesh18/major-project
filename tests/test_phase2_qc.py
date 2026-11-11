import unittest

from scripts.evaluate_candidate_pair_qc import cloud_gate, mask_stats
from scripts.evaluate_pair_registration import registration_gate_failures


class Phase2QCGates(unittest.TestCase):
    def test_heuristic_mask_and_contaminated_reference_cannot_pass(self):
        report = {
            "tasks": [
                {
                    "scene_id": "target",
                    "status": "validated_pending_human_review",
                    "human_review_status": "pending",
                    "mask_source": "heuristic_full_resolution_generated_by_generate_pair_masks.py",
                    "class_counts": {"0": 10, "1": 90, "3": 0, "5": 0, "255": 0},
                },
                {
                    "scene_id": "reference",
                    "status": "validated_pending_human_review",
                    "human_review_status": "pending",
                    "mask_source": "heuristic_full_resolution_generated_by_generate_pair_masks.py",
                    "class_counts": {"0": 70, "1": 30, "3": 0, "5": 0, "255": 0},
                },
            ]
        }
        gate = cloud_gate(mask_stats(report, "target"), mask_stats(report, "reference"))
        self.assertEqual(gate["status"], "FAIL")
        self.assertIn("ERR_CLOUD_CONTAMINATED_REFERENCE", gate["failure_reasons"])
        self.assertIn("ERR_MASK_HUMAN_REVIEW_PENDING", gate["failure_reasons"])

    def test_registration_gate_requires_all_thresholds(self):
        failures = registration_gate_failures(
            overlap_target=0.955,
            overlap_reference=0.956,
            inliers=5,
            inlier_ratio=0.03,
            mean_residual=0.81,
            phase_peak=0.0158,
        )
        self.assertEqual(
            failures,
            [
                "ERR_REGISTRATION_INLIERS_BELOW_100",
                "ERR_REGISTRATION_INLIER_RATIO_BELOW_40_PERCENT",
                "ERR_REGISTRATION_PHASE_PEAK_BELOW_0_30",
            ],
        )

    def test_registration_pass_requires_inliers_ratio_residual_and_phase(self):
        self.assertEqual(
            registration_gate_failures(0.95, 0.95, 100, 0.4, 1.5, 0.3001),
            [],
        )


if __name__ == "__main__":
    unittest.main()
