"""Synthetic raw-resource and coverage contracts; no GPU observations."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import reduce_common as reducer
from test_predict import dump

WORKLOAD = "frontend_png_o8"


def journal(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


class RawFixture:
    def __init__(self, root):
        self.root = root
        self.common = root / "results/profiles" / WORKLOAD / "common"
        self.a, self.b = self.common / "A", self.common / "B"
        self.serial, self.backlog = self.a / "profile_serial", self.b / "profile_backlog"
        self.prepared = root / "prepared"
        dump(self.prepared / "input-manifest.json", {"files": []})
        entities = [{"entity_id": f"calibration-{i}", "payload_sha256": f"sha-{i}", "generation": {"max_tokens": 8}, "runtime_max_pixels": 1254400} for i in range(16)]
        journal(self.prepared / f"entities/{WORKLOAD}/calibration.jsonl", entities)
        self.hooks, self.native, client = [], [], []
        base = {"role": "encoder", "instance": 1, "mode": "on", "config_id": "e1m1"}
        for i in range(24):
            e = entities[i % 16]
            rid = f"sel4-profile-{WORKLOAD}-serial-{i:06d}"
            raw = "chatcmpl-" + rid + ":0:abcdef"
            engine = raw + "-1234abcd"
            t = (100 + i) * 10**9
            api = {**base, "event": "api_span", "request": raw, "pid": 100, "start_ns": t, "end_ns": t + 100_000_000, "status": "returned"}
            worker = {**base, "event": "worker_span", "request_ids": [rid], "pid": 200, "start_ns": t + 40_000_000, "end_ns": t + 90_000_000,
                      "status": "completed", "successful_forward_calls": 1, "successful_forward_items": 1, "failed_forward_calls": 0, "auxiliary_work_calls": 0}
            physical = {**base, "event": "physical_forward", "request_ids": [rid], "pid": 200, "start_ns": t + 45_000_000, "end_ns": t + 70_000_000, "status": "completed", "items": 1}
            media_ms = (i % 16 + 1) * (2 if i >= 16 else 1)
            media = {**base, "event": "native_media", "request": raw, "pid": 100, "start_ns": t + 1_000_000, "end_ns": t + (1 + media_ms) * 1_000_000, "status": "completed", "actual_pool_workers": 1}
            self.hooks += [api, worker, physical, media]
            self.native += [{"stage": "processor", "pid": 100, "start_ns": t + 25_000_000, "end_ns": t + 35_000_000},
                            {"stage": "worker", "pid": 200, "request_ids": [engine], "gpu_ms": 30, "start_ns": t + 40_000_000, "end_ns": t + 90_000_000},
                            {"stage": "tokens", "pid": 100, "request_id": raw, "visual_tokens": 100 + i % 16}]
            client += [{"event": "dispatch", "request_id": rid, "entity_id": e["entity_id"], "payload_sha256": e["payload_sha256"], "executed_payload_sha256": e["payload_sha256"]},
                       {"event": "result", "request_id": rid, "entity_id": e["entity_id"], "actual_dispatch_mono_ns": t, "status": "success", "sse_done_marker": True,
                        "finish_reason": "length", "input_tokens": 200, "output_tokens": 8}]
        journal(self.serial / "events.jsonl", client)
        dump(self.serial / "run.json", {"arrival_policy": "serial", "status": "completed", "phase": "profile_serial", "workload_id": WORKLOAD, "block": 0, "load_id": "serial"})
        back_rows = []
        for i in range(2):
            e = entities[i]
            rid = f"sel4-profile-{WORKLOAD}-backlog-{i:06d}"
            back_rows += [{"event": "dispatch", "request_id": rid, "entity_id": e["entity_id"]},
                          {"event": "result", "request_id": rid, "entity_id": e["entity_id"], "status": "success", "output_tokens": 8, "done_mono_ns": 501_000_000_000 + i}]
        journal(self.backlog / "events.jsonl", back_rows)
        dump(self.backlog / "run.json", {"arrival_policy": "closed_loop", "duration_s": 20, "status": "completed", "start_mono_ns": 500_000_000_000, "phase": "profile_backlog", "workload_id": WORKLOAD, "block": 0, "load_id": "backlog"})
        dump(self.backlog / "rate.json", {"workloads": {WORKLOAD: {"common_cold_baseline_sse_rps": .1}}})
        dump(self.a / "pd_isolation/pdprofile.json", {"synthetic": True})
        self.write_traces()
        self.write_audits()

    def write_traces(self):
        journal(self.a / "traces/encoder-1/events.jsonl", self.hooks)
        journal(self.a / "epd-profile/encoder-1/events.jsonl", self.native)

    def write_audits(self):
        for phase, artifact, path in ((self.serial, self.a, self.a / "serial-audit.json"), (self.backlog, self.b, self.b / "backlog-audit.json")):
            qualpath = artifact / "source-qualification.json"
            dump(qualpath, {"audit_verdict": "PASS", "config_id": "e1m1", "roles": [{"role": "encoder", "instance": 1, "mode": "on" if artifact == self.a else "off"}, *[{"role": "pd", "instance": i, "mode": "off"} for i in (1, 2, 3)]]})
            source = {p.relative_to(artifact).as_posix(): reducer.sha(p) for p in (phase / "run.json", phase / "events.jsonl")}
            source["source-qualification.json"] = reducer.sha(qualpath)
            if artifact == self.a:
                for p in (self.a / "traces/encoder-1/events.jsonl", self.a / "epd-profile/encoder-1/events.jsonl"):
                    source[p.relative_to(artifact).as_posix()] = reducer.sha(p)
            version, auditor = reducer.auditor_identity()
            run = reducer.load(phase / "run.json")
            dump(path, {"qualified": True, "capture_complete": True, "source_sha256": source, "audit_version": version, "logical_source_sha256": {"audit_source": auditor}, "identity": {k: run[k] for k in ("workload_id", "block", "phase", "load_id")},
                        "qualification_checks": {k: True for k in ("actual_tokens", "physical_forward", "cold_cache", "input_identity", "source_runtime_identity", "complete_capture")}})

    def run(self, name="normalized.json"):
        output = self.common / name
        args = SimpleNamespace(campaign_root=self.root, deployment=self.common, prepared=self.prepared, workload=WORKLOAD,
                               resource_deployment=self.a, serial_dir=self.serial, backlog_dir=self.backlog, serial_artifact_root=self.a, backlog_artifact_root=self.b,
                               serial_audit=self.a / "serial-audit.json", backlog_audit=self.b / "backlog-audit.json", pd_profile=self.a / "pd_isolation/pdprofile.json",
                               rate_file=self.backlog / "rate.json", output=output)
        with contextlib.redirect_stdout(io.StringIO()):
            reducer.normalize(args)
        return reducer.load(output)


class ReductionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fixture = RawFixture(Path(self.tmp.name))

    def test_actual_bound_spans_and_entity_equal_aggregation(self):
        result = self.fixture.run()
        self.assertTrue(result["qualification"]["complete"])
        self.assertEqual(result["E"]["qualified_samples"], 24)
        self.assertEqual(result["E"]["mean_demands_ms"], {"media_pool": 9.625, "processor_slot": 10, "worker_slot": 50, "gpu": 30})
        self.assertTrue(result["E"]["nested_GPU_not_added_to_worker"])

    def test_missing_actual_token_not_filled_from_pixel_metadata(self):
        self.fixture.native = [e for e in self.fixture.native if not (e.get("stage") == "tokens" and "000000:" in e.get("request_id", ""))]
        self.fixture.write_traces();self.fixture.write_audits()
        result = self.fixture.run()
        self.assertFalse(result["qualification"]["complete"])
        self.assertIsNone(result["E"]["mean_demands_ms"])

    def test_mismatched_mode_rejects_resource_demand(self):
        self.fixture.hooks[0]["mode"] = "off"
        self.fixture.write_traces();self.fixture.write_audits()
        result = self.fixture.run()
        self.assertFalse(result["qualification"]["complete"])
        self.assertIn("serial_resource_role_mode_configuration_mismatch", result["qualification"]["issues"])

    def test_stale_independent_source_binding_is_not_ignored(self):
        p = self.fixture.serial / "run.json"
        doc = reducer.load(p);doc["new_field"] = "changed";dump(p, doc)
        result = self.fixture.run()
        self.assertFalse(result["qualification"]["complete"])
        self.assertIn("independent_profile_source_binding_differs", result["qualification"]["issues"])

    def test_unknown_CUDA_demand_not_zero_filled(self):
        next(e for e in self.fixture.native if e.get("stage") == "worker")["gpu_ms"] = None
        self.fixture.write_traces();self.fixture.write_audits()
        self.assertFalse(self.fixture.run()["qualification"]["complete"])

    def test_old_checker_shape_does_not_supply_qualification(self):
        path = self.fixture.b / "backlog-audit.json"
        doc = reducer.load(path);doc["audit_version"] = "unrecognized-old-checker";dump(path, doc)
        result = self.fixture.run()
        self.assertFalse(result["qualification"]["complete"])
        self.assertIn("independent_auditor_version_or_frozen_source_mismatch", result["qualification"]["issues"])

    def test_common_B_must_be_all_off_baseline(self):
        path = self.fixture.b / "source-qualification.json"
        doc = reducer.load(path);doc["roles"][0]["mode"] = "on";dump(path, doc)
        audit = self.fixture.b / "backlog-audit.json"
        doc = reducer.load(audit);doc["source_sha256"]["source-qualification.json"] = reducer.sha(path);dump(audit, doc)
        result = self.fixture.run()
        self.assertFalse(result["qualification"]["complete"])
        self.assertIn("profile_actual_configuration_or_role_timing_mode_mismatch", result["qualification"]["issues"])

    def test_bad_suffix_is_not_substring_canonicalization(self):
        rid = "sel4-test-000000"
        self.assertEqual(reducer.canonical("chatcmpl-" + rid + ":0:abcdef-1234abcd", {rid}), rid)
        self.assertIsNone(reducer.canonical(rid + ":0:nothex", {rid}))
        self.assertIsNone(reducer.canonical("prefix" + rid, {rid}))

    def test_union_is_per_instance_not_across_instances(self):
        rows = [{"pid": 1, "start_ns": 0, "end_ns": 10_000_000}, {"pid": 1, "start_ns": 5_000_000, "end_ns": 15_000_000},
                {"pid": 2, "start_ns": 0, "end_ns": 10_000_000}]
        self.assertEqual(reducer.union_ms(rows), 25)


if __name__ == "__main__":
    unittest.main()
