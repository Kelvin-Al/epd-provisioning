"""Synthetic known answers only. No campaign data or runner imports."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("e1_arithmetic", Path(__file__).with_name("analyze_run.py"))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def fixture():
    start = 1_000_000_000
    run = {"start_mono_ns": start, "duration_s": 240, "primary_start_s": 30, "primary_end_s": 210,
           "admission_cutoff_mono_ns": start + 240_000_000_000, "end_mono_ns": start + 250_000_000_000,
           "status": "completed", "drain_s": 30, "max_inflight": 32, "arrival_policy": "closed_loop",
           "offered_count": 3, "dispatch_count": 3}
    events, light = [], []
    for i, (status, done_s) in enumerate((("success", 100), ("success", 220), ("timeout", 245))):
        key = f"sel4-e1-n4-p1-{i:06d}"
        planned = start + (40 + i) * 1_000_000_000
        events += [{"event": "offered", "request_id": key, "planned_dispatch_mono_ns": planned},
                   {"event": "dispatch", "request_id": key},
                   {"event": "result", "request_id": key, "status": status, "sse_done_marker": status == "success",
                    "finish_reason": "length", "http_status": 200, "input_tokens": 100, "output_tokens": 8,
                    "expected_output_tokens": 8, "sse_done_mono_ns": start + done_s * 1_000_000_000,
                    "first_token_mono_ns": planned + (i + 1) * 1_000_000,
                    "actual_dispatch_mono_ns": planned}]
        light += [{"event": "api_started", "role": "encoder", "pid": 7, "request_id": key,
                   "time_ns": planned},
                  {"event": "api_finished", "role": "encoder", "pid": 7, "request_id": key,
                   "time_ns": planned + 500_000, "status": "returned"}]
    return run, events, light


class ArithmeticTests(unittest.TestCase):
    def test_known_endpoints_and_failure_denominator(self):
        run, events, light = fixture()
        report = module.calculate(run, events, light, [], "off")
        self.assertEqual(report["arithmetic_integrity"], "PASS")
        self.assertEqual(report["scientific_verdict"], "INCONCLUSIVE")
        self.assertEqual(report["SSE"]["primary_success_DONE_count"], 1)
        self.assertEqual(report["SSE"]["primary_success_DONE_rps"], 1 / 180)
        self.assertEqual(report["E_API"]["primary_returned_count"], 3)
        self.assertEqual(report["counts"]["primary_cohort_status"], {"success": 2, "timeout": 1})
        self.assertEqual(report["TTFT"]["offer_to_first"]["observed_n"], 2)
        self.assertEqual(report["TTFT"]["offer_to_first"]["p50_ms"], 1.5)
        self.assertEqual(report["TTFT"]["offer_to_first"]["p90_ms"], 1.9)
        self.assertIsNone(report["native_E_ready"]["primary_aggregate_count"])

    def test_duplicate_or_missing_terminal_does_not_pass(self):
        run, events, light = fixture()
        events.append(copy.deepcopy(events[2]))
        self.assertEqual(module.calculate(run, events, light, [], "off")["arithmetic_integrity"], "INCONCLUSIVE")
        events = [e for e in events if not (e["event"] == "result" and e["request_id"].endswith("000002"))]
        self.assertIn("offered_without_terminal", module.calculate(run, events, light, [], "off")["findings"])

    def test_native_off_leak_and_on_aggregate_not_per_request(self):
        run, events, light = fixture()
        native = [{"stage": "output_ready", "pid": 7, "end_ns": run["start_mono_ns"] + 100_000_000_000}]
        self.assertEqual(module.calculate(run, events, light, native, "off")["arithmetic_integrity"], "INCONCLUSIVE")
        report = module.calculate(run, events, light, native, "on")
        self.assertEqual(report["native_E_ready"]["primary_aggregate_count"], 1)
        self.assertFalse(report["native_E_ready"]["per_request_binding"])

    def test_window_and_clock_failure_retained(self):
        run, events, light = fixture()
        run["end_mono_ns"] = run["start_mono_ns"] + 200_000_000_000
        self.assertIn("clock_not_observed_to_admission_cutoff", module.calculate(run, events, light, [], "off")["findings"])
        run["duration_s"] = 180
        with self.assertRaises(ValueError):
            module.calculate(run, events, light, [], "off")

    def test_empty_quantiles_and_native_startup_pid_ignored(self):
        self.assertIsNone(module.quantile([], .9))
        run, events, light = fixture()
        native = [{"stage": "output_ready", "pid": 99, "end_ns": run["start_mono_ns"] + 100_000_000_000}]
        self.assertIsNone(module.calculate(run, events, light, native, "on")["native_E_ready"]["primary_aggregate_count"])


if __name__ == "__main__":
    unittest.main()
