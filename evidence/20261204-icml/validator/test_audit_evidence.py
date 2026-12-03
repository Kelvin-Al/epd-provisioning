import copy
import json
from pathlib import Path
import tempfile
import unittest

import audit_evidence as audit


class EvidenceAuditTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="epd-validator-fixture-")
        self.directory = Path(self.temporary.name) / "wave-a"
        self.directory.mkdir()
        self.wave = {"num_prompts": 5, "completed": 5, "failed": 0, "duration": 4.2,
                     "request_throughput": 5 / 4.2, "total_input_tokens": 50,
                     "total_output_tokens": 10, "input_lens": [10] * 5,
                     "output_lens": [2] * 5, "ttfts": [.1] * 5,
                     "latencies": [.2] * 5, "start_times": [10., 11., 12., 13., 14.],
                     "errors": [""] * 5, "itls": [[.1]] * 5,
                     "p90_ttft_ms": 100., "p90_tpot_ms": 100.}
        self.window = {"begin_ns": 9_000_000_000, "end_ns": 15_000_000_000,
                       "offered_seconds": 4, "seed": 7, "rate": 1,
                       "input_len": 10, "output_len": 2, "range_ratio": 0}
        self.config = {"encoders": 1, "pd": 1, "base_port": 100,
                       "encoder_max_seqs": 1, "pd_kv_bytes": 1024, "pd_chunk": 512}
        self.records = []
        for time in range(9, 16):
            count = max(0, min(5, time - 10))
            for port in (101, 102):
                self.records.append({"monotonic_ns": time * 1_000_000_000, "scrape_end_mono_ns": time * 1_000_000_000 + 100_000, "port": port,
                    "metrics": [f'vllm:request_success_total{{finished_reason="length"}} {count}',
                                'vllm:num_requests_waiting 0', 'vllm:num_requests_running 1',
                                'vllm:mm_cache_queries_total 0', 'vllm:mm_cache_hits_total 0']})

    def tearDown(self):
        self.temporary.cleanup()

    def save(self):
        for name, value in (("wave.json", self.wave), ("wave-window.json", self.window), ("run-config.json", self.config)):
            (self.directory / name).write_text(json.dumps(value), encoding="utf-8")
        (self.directory / "wave-metrics.jsonl").write_text("\n".join(json.dumps(row) for row in self.records), encoding="utf-8")

    def add_canonical(self, hit=False):
        rows = [{"request_id": f"fixture-{index}", "input_sha256": f"{index:064x}",
                 "intended_arrival_offset_s": index, "visual_items": 1,
                 "visual_forwards": 1, "ec_hit": hit and index == 0,
                 "resident_hit": False} for index in range(5)]
        (self.directory / "audit-requests.jsonl").write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")

    def result(self, requirements=None):
        self.save()
        return audit.audit_wave(self.directory, requirements or {})

    @staticmethod
    def check(result, identifier):
        return next(row for row in result["checks"] if row["id"] == identifier)

    def test_legacy_arrays_do_not_fabricate_cache_or_identity_qualification(self):
        result = self.result()
        self.assertEqual(result["audit_verdict"], "INCONCLUSIVE")
        self.assertEqual(self.check(result, "cache_qualification")["verdict"], "INCONCLUSIVE")
        self.assertEqual(self.check(result, "request_identity")["verdict"], "INCONCLUSIVE")
        self.assertFalse(any(row["verdict"] == "FAIL" for row in result["checks"]))

    def test_complete_canonical_cohort_can_pass_consistency_audit(self):
        self.add_canonical()
        result = self.result({"expected_cache": "cold", "slo": {"ttft_ms": 200, "tpot_ms": 150}})
        self.assertEqual(result["audit_verdict"], "PASS", result["checks"])
        self.assertEqual(result["latency"]["all_request_slo_observation"]["joint_violation_count"], 0)

    def test_failure_is_retained_and_counted_in_all_request_slo(self):
        self.wave.update(completed=4, failed=1, request_throughput=4 / 4.2, total_input_tokens=40, total_output_tokens=8)
        self.wave["errors"][1] = "synthetic failure"
        self.wave["output_lens"][1] = 0
        self.wave["latencies"][1] = self.wave["ttfts"][1] = 0
        result = self.result({"slo": {"ttft_ms": 200, "tpot_ms": 150}})
        self.assertEqual(self.check(result, "request_outcome_reconciliation")["verdict"], "PASS")
        self.assertEqual(result["latency"]["all_request_slo_observation"]["joint_violation_count"], 1)
        self.assertEqual(result["execution_status"], "completed")

    def test_unfinished_requests_are_not_removed_from_slo_denominator(self):
        self.wave.update(completed=4, request_throughput=4 / 4.2, total_input_tokens=40, total_output_tokens=8)
        self.wave["output_lens"][4] = 0
        self.wave["latencies"][4] = self.wave["ttfts"][4] = 0
        result = self.result({"slo": {"ttft_ms": 200, "tpot_ms": 150}})
        observed = result["latency"]["all_request_slo_observation"]
        self.assertEqual(observed["cohort_requests"], 5)
        self.assertEqual(observed["joint_violation_count"], 1)
        self.assertEqual(result["execution_status"], "incomplete")

    def test_wrong_reported_denominator_is_detected(self):
        self.wave["request_throughput"] = 5 / 4
        self.assertEqual(self.check(self.result(), "reported_throughput_denominator")["verdict"], "FAIL")

    def test_counter_reset_cannot_be_sorted_or_averaged_away(self):
        self.records[-2]["metrics"][0] = 'vllm:request_success_total{finished_reason="length"} 0'
        self.assertEqual(self.check(self.result(), "counter_resets")["verdict"], "FAIL")

    def test_missing_worker_is_detected(self):
        self.records = [row for row in self.records if row["port"] != 102]
        self.assertEqual(self.check(self.result(), "worker_coverage")["verdict"], "FAIL")

    def test_interleaved_host_load_is_kept_separate_from_workers(self):
        self.records.append({"monotonic_ns": 12_000_000_000, "kind": "host_load", "load_average": [1, 2, 3]})
        result = self.result()
        self.assertEqual(self.check(result, "telemetry_schema")["verdict"], "PASS")
        self.assertEqual(result["telemetry"]["host_load"]["mean_1_5_15_min"], [1, 2, 3])

    def test_nonobject_metric_record_is_rejected_without_crashing(self):
        self.records.append(42)
        self.assertEqual(self.check(self.result(), "telemetry_schema")["verdict"], "FAIL")

    def test_missing_scrape_end_does_not_claim_strict_counter_bounds(self):
        for row in self.records:
            row.pop("scrape_end_mono_ns")
        result = self.result()
        self.assertEqual(self.check(result, "counter_observation_intervals")["verdict"], "INCONCLUSIVE")
        self.assertEqual(self.check(result, "client_counter_reconciliation")["verdict"], "INCONCLUSIVE")

    def test_slow_scrape_intervals_widen_counter_bounds(self):
        for row in self.records:
            row["scrape_end_mono_ns"] = row["monotonic_ns"] + 500_000_000
        result = self.result()
        bounds = result["telemetry"]["pool"]["pd"]
        self.assertEqual(bounds["completed_delta_lower_bound"], 1)
        self.assertEqual(bounds["completed_delta_upper_bound"], 4)

    def test_missing_queue_series_is_not_replaced_by_a_zero_measurement(self):
        for row in self.records:
            row["metrics"] = [line for line in row["metrics"] if not line.startswith("vllm:num_requests_waiting")]
        self.assertEqual(self.check(self.result(), "telemetry_series")["verdict"], "FAIL")

    def test_cache_hit_rejects_a_declared_cold_cohort(self):
        self.add_canonical(hit=True)
        self.assertEqual(self.check(self.result({"expected_cache": "cold"}), "cache_qualification")["verdict"], "FAIL")

    def test_mismatched_array_length_and_impossible_time_are_detected(self):
        self.wave["ttfts"].pop()
        self.assertEqual(self.check(self.result(), "per_request_arrays")["verdict"], "FAIL")
        self.wave["ttfts"] = [.1] * 5
        self.wave["ttfts"][0] = 1
        self.assertEqual(self.check(self.result(), "request_time_consistency")["verdict"], "FAIL")

    def test_completion_after_capture_close_is_detected(self):
        self.wave["latencies"][4] = 2
        self.assertEqual(self.check(self.result(), "completed_request_capture_bounds")["verdict"], "FAIL")

    def test_paired_length_mismatch_does_not_claim_content_identity(self):
        one = self.result()
        two = copy.deepcopy(one)
        two["wave"] = "wave-b"
        two["lengths"]["input_lens"]["sequence_sha256"] = "0" * 64
        pair = audit.audit_pairs([one, two], require_lengths=True)[0]
        self.assertEqual(self.check(pair, "paired_length_sequences")["verdict"], "FAIL")
        self.assertEqual(self.check(pair, "paired_request_identity")["verdict"], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
