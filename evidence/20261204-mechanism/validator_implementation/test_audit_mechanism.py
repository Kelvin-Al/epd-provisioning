import base64
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import audit_mechanism as validator


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.run_dir = self.root / "run"
        self.run_dir.mkdir()
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        image = b"synthetic-input-not-a-model-experiment"
        (self.inputs / "image.jpg").write_bytes(image)
        self.generation = {"model": "synthetic", "max_tokens": 8, "ignore_eos": True}
        manifest = {"generation": self.generation, "prompt": "synthetic",
                    "entries": [{"path": "image.jpg", "index": 4, "visual_tokens": 2304,
                                 "sha256": hashlib.sha256(image).hexdigest(), "pixels": [1344, 1344]}]}
        self.manifest = self.inputs / "manifest.json"
        self.manifest.write_bytes(encoded(manifest))
        body = {**self.generation, "messages": [{"role": "user", "content": [
            {"type": "text", "text": "synthetic"}, {"type": "image_url", "image_url": {
             "url": "data:image/jpeg;base64," + base64.b64encode(image).decode(), "min_pixels": 1344**2, "max_pixels": 1344**2}}]}]}
        self.payload = hashlib.sha256(encoded(body)).hexdigest()
        self.hook = {"case": "N", "pool_workers": 1, "repeats": 2,
                     "fixture_sha256": "a" * 64, "fixture_rgb_sha256": "b" * 64}
        self.make()

    def tearDown(self):
        self.temp.cleanup()

    def make(self, case="N"):
        self.hook["case"] = case
        start = 10**12
        prefix = f"mech3-isolated-{case}1-9120401-"
        self.run = {"phase": "isolated", "cell": case + "1", "seed": 9120401,
            "request_id_prefix": prefix, "index_start": 0, "concurrency": 1,
            "request_limit": 24, "duration_s": 120, "primary_start_s": 0, "primary_end_s": 120,
            "drain_s": 30, "start_mono_ns": start, "admission_cutoff_mono_ns": start + 120*10**9,
            "drain_deadline_mono_ns": start + 150*10**9, "end_mono_ns": start + 3*10**9,
            "admissions_closed_mono_ns": start + 3*10**9, "drain_stop_mono_ns": start + 3*10**9,
            "generation": self.generation, "requested_visual_tokens": 2304, "admitted_count": 24,
            "terminal_count": 24, "status": "completed", "worker_exception_types": [],
            "input_manifest_sha256": validator.digest(self.manifest), "source_sha256": validator.digest(__file__)}
        self.events, self.trace, self.native, self.cache = [], [], [], []
        for i in range(24):
            t = start + i*100_000_000
            key = prefix + f"{i:06d}"
            request = {"request_id": key, "index": i, "admitted_mono_ns": t,
                       "entity_id": "image.jpg", "payload_sha256": self.payload}
            self.events.extend([{"event": "admit", **request}, {"event": "dispatch", **request,
                "actual_dispatch_mono_ns": t+1_000_000, "executed_payload_sha256": self.payload},
                {"event": "result", **request, "status": "success", "actual_dispatch_mono_ns": t+1_000_000,
                 "first_token_mono_ns": t+20_000_000, "done_mono_ns": t+50_000_000, "input_tokens": 2310,
                 "output_tokens": 8, "finish_reason": "length", "sse_done_marker": True,
                 "ttft_ms": 19., "e2e_ms": 49., "tpot_ms": 30/7}])
            actual = "chatcmpl-" + key + ":0:abcdef-1234abcd"
            common = {"schema": "epd-mechanism-v1", "time_ns": t, "pid": 1, "tid": 1,
                      "case": case, "pool_workers": 1, "fixture_sha256": "a"*64, "scientific": True}
            self.trace.extend([{**common, "event": "native_media_queued", "request": actual, "submitted_ns": t, "actual_pool_workers": 1},
                {**common, "event": "native_media", "request": actual, "start_ns": t, "end_ns": t+1_000_000, "thread_cpu_ns": 900000, "status": "completed"}])
            self.trace.extend([{**common, "event": "api_span", "request": actual, "start_ns": t, "end_ns": t+19_000_000},
                {**common, "event": "api_observed", "request": actual, "engine_input_count": 1},
                {**common, "event": "physical_forward", "request_ids": [actual], "items": 1,
                 "status": "completed", "start_ns": t+5_000_000, "end_ns": t+10_000_000},
                {**common, "event": "worker_span", "request_ids": [actual], "start_ns": t+4_000_000,
                 "end_ns": t+18_000_000, "successful_forward_items": 1, "successful_forward_calls": 1,
                 "failed_forward_calls": 0, "auxiliary_work_calls": int(case == "X"), "status": "completed"}])
            if case != "N":
                self.trace.append({**common, "event": "cpu_work", "request": actual,
                    "placement": "worker" if case == "X" else "front_pool", "submitted_ns": None if case == "X" else t,
                    "start_ns": t+11_000_000 if case == "X" else t+1_000_000,
                    "end_ns": t+12_000_000 if case == "X" else t+2_000_000,
                    "thread_cpu_ns": 900000, "repeats": 2, "completed_repeats": 2,
                    "rgb_digest": "b"*64, "status": "completed"})
            self.native.extend([{"stage": "tokens", "request_id": actual, "visual_tokens": 2304},
                                {"stage": "worker", "request_ids": [actual], "gpu_ms": 2.}])
            self.cache.append({"stage": "ec_miss", "request": actual, "image": "image", "time_ns": t})

    def audit(self, cache=True):
        (self.run_dir / "run.json").write_bytes(encoded(self.run))
        for name, rows in (("events", self.events), ("trace", self.trace), ("native", self.native), ("cache", self.cache)):
            path = self.run_dir / (name + ".jsonl")
            path.write_bytes(b"".join(encoded(row)+b"\n" for row in rows))
        return validator.audit(self.run_dir, self.manifest, [self.run_dir / "trace.jsonl"],
            [self.run_dir / "native.jsonl"], self.hook, Path(__file__), [self.run_dir / "cache.jsonl"] if cache else [])

    def verdict(self, report, identifier):
        return next(row["verdict"] for row in report["checks"] if row["id"] == identifier)

    def test_complete_native(self):
        self.assertEqual(self.audit()["audit_verdict"], "PASS")

    def test_X_direct_call_has_no_submission_queue(self):
        self.make("X")
        self.assertEqual(self.audit()["audit_verdict"], "PASS")

    def test_P_requires_queue_submission(self):
        self.make("P")
        next(r for r in self.trace if r["event"] == "cpu_work")["submitted_ns"] = None
        self.assertEqual(self.verdict(self.audit(), "probe_work_and_ownership"), "FAIL")

    def test_missing_terminal_reports_fail_without_crash(self):
        self.events = [r for r in self.events if not (r["event"] == "result" and r["index"] == 0)]
        self.assertEqual(self.verdict(self.audit(), "per_admitted_id_accounting"), "FAIL")

    def test_duplicate_terminal(self):
        self.events.append(copy.deepcopy(self.events[2]))
        self.assertEqual(self.verdict(self.audit(), "per_admitted_id_accounting"), "FAIL")

    def test_requested_V_is_not_actual_evidence(self):
        self.native = [r for r in self.native if r["stage"] != "tokens"]
        self.assertEqual(self.verdict(self.audit(), "actual_visual_tokens"), "INCONCLUSIVE")

    def test_wrong_actual_V(self):
        self.native[0]["visual_tokens"] = 1600
        self.assertEqual(self.verdict(self.audit(), "actual_visual_tokens"), "FAIL")

    def test_missing_cache_is_inconclusive(self):
        self.assertEqual(self.verdict(self.audit(cache=False), "cold_cache_first_decisions"), "INCONCLUSIVE")

    def test_first_cache_hit_fails(self):
        self.cache[0]["stage"] = "ec_hit"
        self.assertEqual(self.verdict(self.audit(), "cold_cache_first_decisions"), "FAIL")

    def test_wrong_fixture_RGB_digest(self):
        self.make("X")
        next(r for r in self.trace if r["event"] == "cpu_work")["rgb_digest"] = "c"*64
        self.assertEqual(self.verdict(self.audit(), "probe_work_and_ownership"), "FAIL")

    def test_invalid_vendor_suffix_does_not_substring_match(self):
        row = next(r for r in self.trace if r["event"] == "physical_forward")
        row["request_ids"][0] += "-arbitrary"
        self.assertEqual(self.verdict(self.audit(), "mechanism_trace_schema_and_guards"), "FAIL")

    def test_other_frozen_phase_in_common_trace_is_not_false_foreign(self):
        self.trace.append({**self.trace[0], "request": "chatcmpl-mech3-serial1600-N1-9120401-000000"})
        self.assertEqual(self.verdict(self.audit(), "mechanism_trace_schema_and_guards"), "PASS")


if __name__ == "__main__":
    unittest.main()
