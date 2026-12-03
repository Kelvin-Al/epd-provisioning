import copy
import json
from pathlib import Path
import tempfile
import unittest

import audit_sse
from audit_evidence import digest


def write(path, value):
    path.write_text(json.dumps(value, sort_keys=True) + "\n", encoding="utf-8")


class SseAuditTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="epd-sse-validator-fixture-")
        root = Path(self.temporary.name)
        self.seed = root / "frozen" / "seed-7"
        self.seed.mkdir(parents=True)
        self.run = root / "run"
        self.run.mkdir()
        self.requests = []
        self.events = []
        entity = {"entity_id": "entity-0", "prompt_sha256": "a" * 64,
                  "payload_sha256": "b" * 64, "images": [{"sha256": "c" * 64}]}
        write(self.seed.parent / "entities.jsonl", entity)
        for index, offset in enumerate((.5, 1.5, 2.5)):
            request = {"request_id": f"fixture-{index}", "entity_id": "entity-0",
                       "planned_offset_s": offset, "in_primary": 1 <= offset < 3,
                       "prompt_sha256": "a" * 64, "image_sha256": ["c" * 64], "payload_sha256": "b" * 64}
            self.requests.append(request)
            planned = 10_000_000_000 + round(offset * 1e9)
            actual = planned + 1_000_000
            first, last, done = actual + 10_000_000, actual + 20_000_000, actual + 40_000_000
            self.events.extend([
                {"event": "dispatch", **request, "executed_payload_sha256": "b" * 64,
                 "planned_dispatch_mono_ns": planned, "actual_dispatch_mono_ns": actual},
                {"event": "first_token", "request_id": request["request_id"], "first_token_mono_ns": first},
                {"event": "result", **request, "status": "success", "error": None,
                 "planned_dispatch_mono_ns": planned, "actual_dispatch_mono_ns": actual,
                 "first_token_mono_ns": first, "last_token_mono_ns": last, "done_mono_ns": done,
                 "input_tokens": 321, "output_tokens": 2, "usage_known": True,
                 "ttft_ms": 10., "tpot_ms": 30., "e2e_ms": 40.,
                 "sse_done_marker": True, "finish_reason": "length", "http_status": 200,
                 "text_sha256": "d" * 64},
            ])
        (self.seed / "requests.jsonl").write_text("\n".join(json.dumps(row) for row in self.requests), encoding="utf-8")
        self.manifest = {"schema_version": 1, "request_count": 3, "cohort_count": 1,
                         "seed": 7, "rate_rps": 1, "primary_start_s": 1, "primary_end_s": 3, "duration_s": 4,
                         "requests_file": "requests.jsonl", "entities_file": "../entities.jsonl",
                         "request_schedule_sha256": digest(self.seed / "requests.jsonl"),
                         "entities_sha256": digest(self.seed.parent / "entities.jsonl"),
                         "generation": {"max_tokens": 2, "ignore_eos": True},
                         "reference_slo": {"ttft_ms": 2000, "tpot_ms": 50}}
        write(self.seed / "manifest.json", self.manifest)
        (self.seed / "manifest.sha256").write_text(digest(self.seed / "manifest.json"), encoding="ascii")
        self.config = {"schema_version": 1, "start_mono_ns": 10_000_000_000,
                       "cutoff_mono_ns": 14_000_000_000, "deadline_mono_ns": 20_000_000_000,
                       "manifest_sha256": digest(self.seed / "manifest.json"),
                       "request_schedule_sha256": self.manifest["request_schedule_sha256"]}
        self.summary = {**self.config, "end_mono_ns": 14_400_000_000,
                        "measurement_start_mono_ns": 11_000_000_000, "measurement_end_mono_ns": 13_000_000_000,
                        "terminal_request_count": 3, "status_counts": {"success": 3},
                        "primary_arrival_count": 2, "primary_arrival_status_counts": {"success": 2},
                        "observation_reached_measurement_end": True, "primary_arrivals_fully_dispatched": True,
                        "measurement_window_fully_observed": True, "completion_window_count": 2,
                        "completion_window_throughput_rps": 1., "primary_arrival_completed_per_window_second": 1.,
                        "primary_arrival_slo_violations": 0, "primary_arrival_slo_violation_fraction": 0.}

    def tearDown(self):
        self.temporary.cleanup()

    def result(self):
        write(self.run / "run-config.json", self.config)
        (self.run / "events.jsonl").write_text("\n".join(json.dumps(row) for row in self.events), encoding="utf-8")
        self.summary["events_sha256"] = digest(self.run / "events.jsonl")
        write(self.run / "summary.json", self.summary)
        return audit_sse.audit(self.run, self.seed / "manifest.json")

    @staticmethod
    def check(result, identifier):
        return next(row for row in result["checks"] if row["id"] == identifier)

    def test_complete_fixture_recomputes_summary_without_claiming_cache(self):
        result = self.result()
        self.assertFalse(any(row["verdict"] == "FAIL" for row in result["checks"]), result["checks"])
        self.assertEqual(result["independently_recomputed"]["completion_window_throughput_rps"], 1)
        self.assertEqual(result["timing_ms"]["dispatch_lateness"]["maximum"], 1)
        self.assertEqual(self.check(result, "server_cache_qualification")["verdict"], "INCONCLUSIVE")

    def test_changed_executed_payload_is_detected_even_after_rehashing_journal(self):
        self.events[0]["executed_payload_sha256"] = "e" * 64
        self.assertEqual(self.check(self.result(), "executed_input_binding")["verdict"], "FAIL")

    def test_terminal_omission_cannot_shrink_the_arrival_denominator(self):
        self.events.pop()
        result = self.result()
        self.assertEqual(self.check(result, "terminal_coverage")["verdict"], "FAIL")
        self.assertEqual(result["independently_recomputed"]["primary_arrival_count"], 2)
        self.assertEqual(result["reference_slo_observation"]["actual_dispatch_joint_violations"], 1)

    def test_primary_membership_is_derived_from_the_frozen_schedule(self):
        self.events[-1]["in_primary"] = False
        result = self.result()
        self.assertEqual(self.check(result, "executed_input_binding")["verdict"], "FAIL")
        self.assertEqual(result["independently_recomputed"]["primary_arrival_count"], 2)

    def test_failed_request_is_an_slo_violation_even_if_latency_was_small(self):
        self.events[-1]["status"] = "failed"
        result = self.result()
        self.assertEqual(result["reference_slo_observation"]["actual_dispatch_joint_violations"], 1)
        self.assertEqual(self.check(result, "independent_summary_reconciliation")["verdict"], "FAIL")

    def test_missing_input_usage_is_unknown_even_if_output_usage_exists(self):
        self.events[-1].update(input_tokens=None, usage_known=False)
        self.summary.update(primary_arrival_slo_violations=1, primary_arrival_slo_violation_fraction=.5)
        result = self.result()
        self.assertEqual(self.check(result, "independent_summary_reconciliation")["verdict"], "PASS")
        self.assertEqual(result["reference_slo_observation"]["actual_dispatch_joint_violations"], 1)
        self.assertEqual(self.check(result, "fixed_output_budget")["verdict"], "INCONCLUSIVE")

    def test_latency_fabrication_is_detected(self):
        self.events[-1]["ttft_ms"] = 1
        self.assertEqual(self.check(self.result(), "latency_recomputation")["verdict"], "FAIL")

    def test_duplicate_terminal_is_detected(self):
        self.events.append(copy.deepcopy(self.events[-1]))
        self.assertEqual(self.check(self.result(), "terminal_coverage")["verdict"], "FAIL")

    def test_long_drain_does_not_replace_complete_primary_dispatch(self):
        self.config["cutoff_mono_ns"] = 12_000_000_000
        self.summary.update(cutoff_mono_ns=12_000_000_000, primary_arrivals_fully_dispatched=False,
                            measurement_window_fully_observed=False, completion_window_throughput_rps=None)
        result = self.result()
        self.assertEqual(self.check(result, "full_primary_wave")["verdict"], "INCONCLUSIVE")
        self.assertIsNone(result["independently_recomputed"]["completion_window_throughput_rps"])

    def test_mutated_schedule_is_detected_by_frozen_file_hash(self):
        path = self.seed / "requests.jsonl"
        path.write_text(path.read_text() + "\n", encoding="utf-8")
        self.assertEqual(self.check(self.result(), "frozen_input_hashes")["verdict"], "FAIL")

    def test_service_pool_binding_and_cleanup_are_audited(self):
        self.result()
        pool = self.run.parent / "pool"
        pool.mkdir()
        write(pool / "runner-status.json", {"encoders": 1, "pd": 1, "base_port": 100,
              "manifest_sha256": digest(self.seed / "manifest.json"),
              "children_reaped": True, "ec_directory_removed": True})
        rows = []
        for time, count in ((10, 0), (11, 0), (12, 1), (13, 2), (14, 3)):
            rows.append({"monotonic_ns": time * 1_000_000_000, "kind": "host_load", "load_average": [1, 2, 3]})
            for port in (101, 102):
                rows.append({"monotonic_ns": time * 1_000_000_000, "scrape_end_mono_ns": time * 1_000_000_000 + 100_000, "port": port,
                    "metrics": [f'vllm:request_success_total{{finished_reason="length"}} {count}',
                                'vllm:request_success_total{finished_reason="abort"} 99',
                                'vllm:num_requests_waiting 0', 'vllm:num_requests_running 1']})
        (pool / "metrics.jsonl").write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
        result = audit_sse.audit(self.run, self.seed / "manifest.json", pool_dir=pool)
        self.assertEqual(self.check(result, "pool_manifest_binding")["verdict"], "PASS")
        self.assertEqual(self.check(result, "pool_cleanup")["verdict"], "PASS")
        self.assertEqual(result["worker_telemetry"]["pool"]["pd"]["completion_rate_rps"], 1.)
        self.assertEqual(result["worker_telemetry"]["host_load"]["in_window_samples"], 3)
        write(pool / "runner-status.json", {"encoders": 1, "pd": 1, "base_port": 100,
              "manifest_sha256": "0" * 64})
        result = audit_sse.audit(self.run, self.seed / "manifest.json", pool_dir=pool)
        self.assertEqual(self.check(result, "pool_manifest_binding")["verdict"], "FAIL")
        self.assertEqual(self.check(result, "pool_cleanup")["verdict"], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
