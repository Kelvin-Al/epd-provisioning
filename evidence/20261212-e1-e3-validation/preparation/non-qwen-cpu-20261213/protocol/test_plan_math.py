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

    def test_optional_extra_never_duplicates_existing128_flip(self):
        already = p.optional_extra_flip_rule(["2:2"], {128: ["1:3"], 256: ["1:3"]})
        self.assertEqual(already["status"], "NOT_TRIGGERED")
        self.assertIsNone(already["output_tokens"])
        selected = p.optional_extra_flip_rule(["2:2"], {128: ["2:2"], 256: ["2:2"], 384: ["1:3"]})
        self.assertEqual(selected["output_tokens"], 384)
        self.assertEqual(selected["status"], "CALIBRATION_ONLY_EXTRA_CASE")
        self.assertEqual(p.optional_extra_flip_rule(["2:2"], {128: ["2:2"]})["status"], "NOT_TRIGGERED")

    def test_matrix_and_conservative_budget_known_answers(self):
        core = p.enumerate_plan("core_estimator_only", 120)
        recommended = p.enumerate_plan("recommended_one_output", 120)
        expanded = p.enumerate_plan("expanded_two_output", 120)
        extra = p.enumerate_plan("expanded_two_output", 120, True)
        self.assertEqual([len(v["waves"]) for v in (core, recommended, expanded, extra)], [0, 12, 24, 24])
        self.assertEqual(extra["budget"]["maximum_service_wave_count"], 36)
        self.assertEqual(extra["optional_extra_case"]["materialized_wave_count"], 0)
        self.assertEqual([v["budget"]["deployment_count"] for v in (core, recommended, expanded)], [2, 8, 8])
        self.assertAlmostEqual(core["budget"]["main_allocated_GPU_hour_ceiling"], 3.85)
        self.assertAlmostEqual(recommended["budget"]["main_allocated_GPU_hour_ceiling"], 8.25)
        self.assertAlmostEqual(expanded["budget"]["main_allocated_GPU_hour_ceiling"], 10.733333333333334)
        self.assertAlmostEqual(extra["budget"]["main_allocated_GPU_hour_ceiling"], 13.3)
        self.assertEqual([v["budget"]["proposed_new_grant_GPU_hours_rounded"] for v in (core, recommended, expanded, extra)], [5, 10, 12, 15])
        self.assertFalse(recommended["execution_authorized"])
        self.assertIsNone(recommended["blocked_run_argv"])
        self.assertEqual(recommended["status"], "NOT_GPU_READY")
        self.assertEqual(recommended["primary_estimator"], "tile_linear_OLS_v1")
        self.assertIn(13, recommended["prediction_support"]["reachable_tile_counts"])

    def test_scientific_clock_caps_offline_cost_and_stage0_distinct(self):
        value = p.enumerate_plan("recommended_one_output", 120)
        b = value["budget"]
        self.assertEqual(b["irreducible_fixed_scientific_clock_seconds"], 1800)
        self.assertEqual(b["literal_phase_cap_sum_seconds"], 6825)
        self.assertEqual(b["main_reservation_ceiling_seconds"], 7425)
        self.assertEqual(b["rounded_main_requested_seconds"], 8100)
        self.assertIsNone(b["expected_measured_runtime_seconds"])
        self.assertEqual(b["offline_GPU_hour_charge"], 0)
        self.assertEqual(b["literal_phase_caps_seconds"]["five_calibration_serial_phase_caps"], 5*120)
        self.assertEqual(b["literal_phase_caps_seconds"]["live_forecast_publication_ACK_cap"], 180)
        self.assertEqual(sum(value["separate_stage0"]["literal_phase_caps_seconds"].values()), 600)
        self.assertAlmostEqual(b["separate_2GPU_stage0_cap_GPU_hours"], 1/3)

    def test_explicit_user_settings_and_single_output_recommended(self):
        value = p.enumerate_plan("recommended_one_output")
        settings = value["explicit_user_settings"]
        self.assertEqual(settings["encoder_max_seqs"], 1)
        self.assertEqual(settings["media_pool_workers_kM"], 4)
        self.assertEqual(settings["calibration_output_tokens"], 8)
        self.assertEqual(settings["max_model_len"], 8192)
        self.assertEqual(settings["gpu_memory_utilization"], .85)
        self.assertIsNone(settings["kv_cache_memory_bytes"])
        self.assertEqual({w["output_tokens"] for w in value["waves"]}, {64})

    def test_global_high_load_can_overload_weak_split_by3point45(self):
        values = p.split_scores(30, 1)["scores"]
        high = 1.15*max(row["conditional_reference_rps"] for row in values)
        self.assertAlmostEqual(high/min(row["conditional_reference_rps"] for row in values), 3.45)

    def test_counterbalance_exact_reverse_split_orders(self):
        value = p.enumerate_plan("expanded_two_output", 120)
        first = [w["split"] for w in value["waves"] if w["round"] == 1][::4]
        second = [w["split"] for w in value["waves"] if w["round"] == 2][::4]
        self.assertEqual(first, ["1:3", "2:2", "3:1"])
        self.assertEqual(second, list(reversed(first)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
