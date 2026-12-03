import copy
import json
from pathlib import Path
import tempfile
import unittest

import summarize_pairs as summary


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


class SignTestTests(unittest.TestCase):
    def test_small_n_attainability_is_exact(self):
        for n, expected in ((1, 1.), (2, .5), (3, .25), (6, .03125)):
            test = summary.sign_test([1.] * n)
            self.assertEqual(test["p_value"], expected)
            self.assertEqual(test["minimum_attainable_two_sided_p"], expected)

    def test_ties_are_exactly_zero_and_excluded(self):
        test = summary.sign_test([1., 0., 1., 1e-20])
        self.assertEqual(test["nonzero_pairs"], 3)
        self.assertEqual(test["zero_differences_excluded"], 1)
        self.assertEqual(test["p_value"], .25)

    def test_balanced_empty_and_all_zero_cases(self):
        self.assertEqual(summary.sign_test([1, 1, 1, -1, -1, -1])["p_value"], 1.)
        self.assertEqual(summary.sign_test([0, 0])["p_value"], 1.)
        self.assertIsNone(summary.sign_test([])["p_value"])

    def test_nonfinite_or_boolean_inputs_are_not_numeric_effects(self):
        for value in (True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                summary.sign_test([value])


class PairSummaryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="epd-summary-synthetic-")
        self.root = Path(self.temporary.name)
        self.index_path = self.root / "index.json"
        self.index = {"schema_version": 1,
            "design": {"source_plan_sha256": "f" * 64, "seeds": list(range(101, 107)),
                "arms": [{"id": "1e3pd", "encoders": 1, "pd": 3}, {"id": "2e2pd", "encoders": 2, "pd": 2}],
                "orders": [["1e3pd", "2e2pd"] if seed % 2 else ["2e2pd", "1e3pd"] for seed in range(101, 107)],
                "assignment": "deterministic_alternating_order", "primary_window_s": 360,
                "planned_rate_rps": 24.95, "reference_slo_ms": {"ttft_ms": 2000, "tpot_ms": 50}},
            "runs": [], "pair_reports": []}
        self.reports, self.statuses = {}, {}
        for offset, seed in enumerate(self.index["design"]["seeds"], 1):
            for arm, encoders, pd in (("1e3pd", 1, 3), ("2e2pd", 2, 2)):
                record = {"seed": seed, "arm": arm,
                    "audit_report": f"seed-{seed}/{arm}/audit.json", "runner_status": f"seed-{seed}/{arm}/runner-status.json"}
                self.index["runs"].append(record)
                status = {"execution": "completed", "encoders": encoders, "pd": pd,
                    "model": "synthetic-model", "model_revision": "synthetic-revision",
                    "children_reaped": True, "ec_directory_removed": True,
                    "encoder_max_seqs": 1, "pd_kv_cache_bytes": 1024,
                    "pd_chunk_tokens": 512, "max_model_len": 8192, "cpu_affinity_count": 32}
                count = 7200 + (offset * 360 if encoders == 2 else 0)
                observed = {"terminal_request_count": 10100, "status_counts": {"success": 10000, "failed": 100},
                    "primary_arrival_count": 400, "primary_arrival_status_counts": {"success": 360, "failed": 40},
                    "measurement_window_fully_observed": True, "completion_window_count": count,
                    "completion_window_throughput_rps": count / 360,
                    "primary_arrival_completed_per_window_second": 1.,
                    "primary_arrival_slo_violations": 40, "primary_arrival_slo_violation_fraction": .1}
                checks = [{"id": identifier, "verdict": "PASS"} for identifier in summary.CORE_CHECKS]
                next(row for row in checks if row["id"] == "latency_recomputation")["observed"] = {"successful_requests_with_unknown_usage": 3}
                checks.append({"id": "fixed_output_budget", "verdict": "INCONCLUSIVE"})
                report = {"schema_version": 1, "validator_version": "1.0.4", "seed": seed,
                    "audit_verdict": "INCONCLUSIVE", "checks": checks, "primary_window_s": 360,
                    "planned_rate_rps": 24.95, "source_sha256": {"events.jsonl": f"{seed * 10 + encoders:064x}"},
                    "independently_recomputed": observed,
                    "reference_slo_observation": {"limits_ms": {"ttft_ms": 2000, "tpot_ms": 50},
                        "actual_dispatch_joint_violations": 40, "planned_arrival_joint_violations": 45, "primary_requests": 400},
                    "timing_ms": {key: {"count": 10000, "p50": 100, "p90": 200, "p99": 300, "minimum": 50, "maximum": 500}
                        for key in ("completed_actual_dispatch_ttft", "completed_planned_arrival_ttft", "completed_tpot")}}
                self.statuses[(seed, arm)], self.reports[(seed, arm)] = status, report
            self.index["pair_reports"].append({"seed": seed, "report": f"seed-{seed}/pair.json"})

    def tearDown(self):
        self.temporary.cleanup()

    def save(self):
        for record in self.index["runs"]:
            key = (record["seed"], record["arm"])
            write(self.root / record["runner_status"], self.statuses[key])
            report = self.reports[key]
            report["source_sha256"]["runner-status.json"] = summary.sha(self.root / record["runner_status"])
            write(self.root / record["audit_report"], report)
        for record in self.index["pair_reports"]:
            seed = record["seed"]
            report = {"schema_version": 1, "validator_version": "1.0.0",
                "checks": [{"id": name, "verdict": "PASS"} for name in summary.PAIR_IDENTITY_CHECKS],
                "arm_a_source_sha256": self.reports[(seed, "1e3pd")]["source_sha256"],
                "arm_b_source_sha256": self.reports[(seed, "2e2pd")]["source_sha256"]}
            write(self.root / record["report"], report)
        write(self.index_path, self.index)

    def result(self):
        self.save()
        return summary.summarize(self.index_path)

    def test_six_pairs_mean_median_ratios_and_sign_test(self):
        result = self.result()
        self.assertEqual(result["complete_identity_matched_pair_count"], 6)
        aggregate = result["paired_aggregates"]["completion_time_window_throughput_rps"]
        self.assertEqual(aggregate["paired_delta"]["mean"], 3.5)
        self.assertEqual(aggregate["paired_delta"]["median"], 3.5)
        self.assertAlmostEqual(aggregate["paired_ratio"]["mean"], 1.175)
        self.assertEqual(aggregate["sign_test"]["p_value"], .03125)
        self.assertEqual(result["campaign_verdict"], "INCONCLUSIVE")

    def test_failures_and_unknown_usage_remain_in_original_denominators(self):
        result = self.result()
        arm = result["all_recorded_attempts"][0]
        self.assertTrue(arm["complete_for_pairing"])
        self.assertEqual(arm["outcomes"]["primary_arrival_status_counts"]["failed"], 40)
        self.assertEqual(arm["primary_slo"]["denominator_all_planned_primary_arrivals"], 400)
        self.assertEqual(arm["metrics"]["primary_joint_violation_fraction_actual_dispatch"], .1)
        self.assertEqual(arm["unknown_usage"]["all_wave_successful_requests"], 3)
        self.assertIsNone(arm["unknown_usage"]["primary_cohort_requests"])
        self.assertIsNone(arm["primary_slo"]["ttft_only_violations"])

    def test_missing_and_duplicate_attempts_remain_visible_and_excluded(self):
        self.index["runs"] = [row for row in self.index["runs"] if row["seed"] != 102]
        self.index["runs"].append(copy.deepcopy(self.index["runs"][0]))
        result = self.result()
        self.assertEqual(len(result["pairs"]), 6)
        self.assertEqual(result["recorded_attempt_count"], 11)
        self.assertEqual(result["complete_identity_matched_pair_count"], 4)
        self.assertFalse(result["pairs"][0]["complete_identity_matched_pair"])
        self.assertFalse(result["pairs"][1]["complete_identity_matched_pair"])
        self.assertIn("missing", summary.markdown(result))

    def test_failed_or_partial_runner_is_not_complete_pair(self):
        self.statuses[(101, "1e3pd")]["execution"] = "failed"
        self.reports[(102, "2e2pd")]["independently_recomputed"]["measurement_window_fully_observed"] = False
        result = self.result()
        self.assertEqual(result["complete_identity_matched_pair_count"], 4)
        self.assertEqual(len(result["all_recorded_attempts"]), 12)

    def test_pair_report_must_bind_actual_arm_source_hashes(self):
        self.save()
        path = self.root / self.index["pair_reports"][0]["report"]
        report = json.loads(path.read_text())
        report["arm_a_source_sha256"] = {"events.jsonl": "0" * 64}
        write(path, report)
        result = summary.summarize(self.index_path)
        self.assertEqual(result["complete_identity_matched_pair_count"], 5)
        self.assertIn("pair_report_arm_source_binding", result["pairs"][0]["pairing_exclusion_reasons"])

    def test_reversed_compare_report_order_is_allowed_without_randomization_claim(self):
        self.save()
        path = self.root / self.index["pair_reports"][0]["report"]
        report = json.loads(path.read_text())
        report["arm_a_source_sha256"], report["arm_b_source_sha256"] = report["arm_b_source_sha256"], report["arm_a_source_sha256"]
        write(path, report)
        result = summary.summarize(self.index_path)
        self.assertEqual(result["complete_identity_matched_pair_count"], 6)
        self.assertEqual(result["pairs"][0]["pair_identity"]["orientation"], "comparison_then_reference")
        self.assertIn("deterministic", summary.markdown(result).lower())

    def test_runner_status_mutation_without_reauditing_is_detected(self):
        self.save()
        path = self.root / self.index["runs"][0]["runner_status"]
        status = json.loads(path.read_text())
        status["startup_seconds"] = 123
        write(path, status)
        result = summary.summarize(self.index_path)
        self.assertFalse(result["pairs"][0]["complete_identity_matched_pair"])
        self.assertIn("runner_status_digest_binding", result["all_recorded_attempts"][0]["pairing_exclusion_reasons"])

    def test_wrong_throughput_denominator_and_slo_count_are_detected(self):
        self.reports[(101, "1e3pd")]["independently_recomputed"]["completion_window_throughput_rps"] = 19
        self.reports[(102, "1e3pd")]["independently_recomputed"]["primary_arrival_slo_violations"] = 0
        result = self.result()
        self.assertEqual(result["complete_identity_matched_pair_count"], 4)

    def test_zero_reference_ratio_remains_undefined(self):
        self.assertIsNone(summary.effect(0., 1.)["comparison_over_reference"])
        result = self.result()
        effect = result["pairs"][0]["effects"]["primary_joint_violation_fraction_actual_dispatch"]
        self.assertEqual(effect["comparison_minus_reference"], 0)

    def test_labeled_timing_quantiles_are_not_pooled(self):
        result = self.result()
        self.assertIn("all_wave_successful_actual_ttft", result["all_recorded_attempts"][0]["all_wave_successful_timing_ms"])
        aggregate = result["paired_aggregates"]["all_wave_successful_actual_ttft_p90_ms"]
        self.assertEqual(aggregate["paired_delta"]["n"], 6)
        self.assertEqual(aggregate["sign_test"]["nonzero_pairs"], 0)

    def test_input_paths_are_bounded_to_index_directory(self):
        self.save()
        self.index["runs"][0]["audit_report"] = "../outside.json"
        write(self.index_path, self.index)
        result = summary.summarize(self.index_path)
        self.assertIn("audit_reference_outside_index_root", result["all_recorded_attempts"][0]["pairing_exclusion_reasons"])

    def test_malformed_nonfinite_report_is_retained_as_unavailable(self):
        self.save()
        (self.root / self.index["runs"][0]["audit_report"]).write_text('{"bad": NaN}', encoding="utf-8")
        result = summary.summarize(self.index_path)
        self.assertEqual(result["complete_identity_matched_pair_count"], 5)
        self.assertIn("audit_missing_or_malformed_json", result["all_recorded_attempts"][0]["pairing_exclusion_reasons"])

    def test_impossible_completion_count_cannot_enter_inference(self):
        self.reports[(101, "1e3pd")]["independently_recomputed"].update(completion_window_count=20000, completion_window_throughput_rps=20000/360)
        result = self.result()
        self.assertIn("completion_count_exceeds_successes", result["all_recorded_attempts"][0]["pairing_exclusion_reasons"])

    def test_complete_wave_with_all_request_failures_still_enters_slo_inference(self):
        report = self.reports[(101, "1e3pd")]
        report["independently_recomputed"].update(status_counts={"failed": 10100},
            primary_arrival_status_counts={"failed": 400}, completion_window_count=0,
            completion_window_throughput_rps=0., primary_arrival_completed_per_window_second=0.,
            primary_arrival_slo_violations=400, primary_arrival_slo_violation_fraction=1.)
        report["reference_slo_observation"].update(actual_dispatch_joint_violations=400, planned_arrival_joint_violations=400)
        next(row for row in report["checks"] if row["id"] == "latency_recomputation")["observed"]["successful_requests_with_unknown_usage"] = 0
        report["timing_ms"] = {key: {"count": 0} for key in report["timing_ms"]}
        result = self.result()
        self.assertTrue(result["pairs"][0]["complete_identity_matched_pair"])
        self.assertEqual(result["pairs"][0]["effects"]["primary_joint_violation_fraction_actual_dispatch"]["reference"], 1.)
        self.assertEqual(result["paired_aggregates"]["primary_joint_violation_fraction_actual_dispatch"]["paired_delta"]["n"], 6)

    def test_duplicate_all_slots_does_not_erase_descriptive_observations(self):
        self.index["runs"] += copy.deepcopy(self.index["runs"])
        result = self.result()
        self.assertEqual(result["recorded_attempt_count"], 24)
        self.assertEqual(result["complete_identity_matched_pair_count"], 0)
        self.assertEqual(result["all_recorded_arms_descriptive"]["1e3pd"]["completion_time_window_throughput_rps"]["n"], 12)


if __name__ == "__main__":
    unittest.main()
