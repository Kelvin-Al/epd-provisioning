"""Known-answer CPU checks; no resource or serving operation."""
import unittest

import plan_math as p


class ProtocolMathTests(unittest.TestCase):
    def test_max_normalized_lanes_and_not_sum(self):
        self.assertEqual(p.resource_rate({"M": 10, "P": 20, "X": 40}), 25)
        with self.assertRaises(ValueError):
            p.resource_rate({"X": 40})

    def test_four_GPU_ratio_boundary_ties_retained(self):
        self.assertEqual(p.split_scores(20, 10)["all_exact_best_splits"], ["1:3", "2:2"])
        self.assertEqual(p.split_scores(5, 10)["all_exact_best_splits"], ["2:2", "3:1"])
        self.assertEqual(p.split_scores(10, 10)["all_exact_best_splits"], ["2:2"])

    def test_low_load_all_tied_cannot_be_capacity_oracle(self):
        self.assertEqual(p.split_scores(20, 10, 5)["all_exact_best_splits"], ["1:3", "2:2", "3:1"])

    def test_eq16_and_eq17_known_values(self):
        self.assertEqual(p.kv_token_steps(1600, 64, 512), 109152)
        result = p.eq17(10000, .01, 512, [(1600, 64)])
        self.assertAlmostEqual(result["lower_rps"], 8336 / 1091.52)
        self.assertAlmostEqual(result["upper_rps"], 10000 / 1091.52)
        self.assertAlmostEqual(result["relative_packing_slack_to_upper"], .1664)
        with self.assertRaises(ValueError):
            p.eq17(1664, .01, 512, [(1600, 64)])

    def test_long_output_direction_and_NOT_TRIGGERED(self):
        self.assertEqual(p.flip_rule(["1:3"], {128: ["2:2"]})["status"], "NOT_TRIGGERED")
        self.assertEqual(p.flip_rule(["2:2"], {128: ["2:2"], 256: ["1:3"], 384: ["1:3"]})["output_tokens"], 256)
        self.assertEqual(p.flip_rule(["2:2"], {})["status"], "NOT_TRIGGERED")
        self.assertEqual(p.flip_rule(["2:2"], {128: ["3:1"]})["status"], "NOT_TRIGGERED")

    def test_matrix_and_conservative_budget_known_answers(self):
        core = p.enumerate_plan("core_estimator_only", 120)
        reduced = p.enumerate_plan("reduced_one_output", 120)
        full = p.enumerate_plan("full_two_output", 180)
        flip = p.enumerate_plan("full_two_output", 180, True)
        self.assertEqual([len(v["waves"]) for v in (core, reduced, full, flip)], [0, 12, 24, 36])
        self.assertEqual([v["budget"]["deployment_count"] for v in (core, reduced, full)], [2, 8, 8])
        self.assertAlmostEqual(core["budget"]["allocated_GPU_hours"], 7.65)
        self.assertAlmostEqual(reduced["budget"]["allocated_GPU_hours"], 12.85)
        self.assertAlmostEqual(full["budget"]["allocated_GPU_hours"], 16.933333333333334)
        self.assertAlmostEqual(flip["budget"]["allocated_GPU_hours"], 20.3)
        self.assertFalse(full["execution_authorized"])
        self.assertIsNone(full["blocked_run_argv"])
        self.assertEqual(full["status"], "NOT_GPU_READY")
        self.assertEqual(full["primary_estimator"], "tile_linear_OLS_v1")
        self.assertIn(13, full["prediction_support"]["reachable_tile_counts"])

    def test_counterbalance_exact_reverse_split_orders(self):
        value = p.enumerate_plan("full_two_output", 120)
        first = [w["split"] for w in value["waves"] if w["round"] == 1][::4]
        second = [w["split"] for w in value["waves"] if w["round"] == 2][::4]
        self.assertEqual(first, ["1:3", "2:2", "3:1"])
        self.assertEqual(second, list(reversed(first)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
