"""Synthetic client-clock/generation checks for the calibration-only baseline."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import reduce_empirical as empirical
import reduce_common as common
from test_predict import dump


class EmpiricalTests(unittest.TestCase):
    def sample(self, **values):
        row = {"status": "success", "sse_done_marker": True, "finish_reason": "length", "first_token_mono_ns": 1_000_000_000,
               "last_token_mono_ns": 1_100_000_000, "output_tokens": 8, "input_tokens": 100, "planned_dispatch_mono_ns": 0}
        row.update(values)
        return row

    def test_TTFT_includes_dispatch_lateness(self):
        self.assertTrue(empirical.good(self.sample(), 8))
        self.assertFalse(empirical.good(self.sample(first_token_mono_ns=2_100_000_000, last_token_mono_ns=2_200_000_000, actual_dispatch_mono_ns=2_000_000_000), 8))

    def test_fixed_generation_mismatch_not_goodput(self):
        self.assertFalse(empirical.good(self.sample(output_tokens=64), 8))

    def test_unknown_usage_or_invalid_finish_not_goodput(self):
        self.assertFalse(empirical.good(self.sample(output_tokens=None), 8))
        self.assertFalse(empirical.good(self.sample(finish_reason="error"), 8))

    def test_TPOT_uses_output_usage_not_chunk_count(self):
        self.assertFalse(empirical.good(self.sample(last_token_mono_ns=1_700_000_000, content_chunk_count=100), 8))

    def test_coalesced_content_zero_estimate_is_retained(self):
        self.assertTrue(empirical.good(self.sample(last_token_mono_ns=1_000_000_000, content_chunk_count=1), 8))

    def test_actual_raw_count_excludes_boundary_and_retains_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deployment, prepared = root / "deployment", root / "prepared"
            dump(prepared / "input-manifest.json", {"files": []})
            entity_file = prepared / "entities/frontend_png_o8/calibration.jsonl"
            dump(entity_file, {"entity_id": "calibration-one", "payload_sha256": "hash", "generation": {"max_tokens": 8}})
            qualpath = deployment / "source-qualification.json"
            dump(qualpath, {"audit_verdict": "PASS", "config_id": "e1m1", "roles": [{"role": "encoder", "instance": 1, "mode": "off"}, *[{"role": "pd", "instance": i, "mode": "off"} for i in (1, 2, 3)]]})
            for label in ("low", "high"):
                directory = deployment / label
                rows = []
                start = 100_000_000_000
                for i, (status, done_offset, late) in enumerate((("success", 29, False), ("success", 30, False), ("timeout", 29, False), ("success", 29, True))):
                    rid = f"sel4-synthetic-{i:06d}"
                    base = {"request_id": rid, "entity_id": "calibration-one", "payload_sha256": "hash"}
                    rows.append({**base, "event": "dispatch", "executed_payload_sha256": "hash"})
                    row = self.sample(status=status, planned_dispatch_mono_ns=start,
                                      first_token_mono_ns=start + (2_100_000_000 if late else 1_000_000_000),
                                      last_token_mono_ns=start + (2_200_000_000 if late else 1_100_000_000))
                    rows.append({**base, **row, "event": "result", "done_mono_ns": start + done_offset * 10**9, "SLO_goodput_eligible": empirical.good(row, 8)})
                directory.mkdir(parents=True)
                (directory / "events.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
                run = {"arrival_policy": "absolute_open_loop", "phase": "calibration_open", "duration_s": 30, "workload_id": "frontend_png_o8", "status": "completed", "planned_count": 4, "start_mono_ns": start, "load_id": label, "block": 0}
                dump(directory / "run.json", run)
                version, auditor = common.auditor_identity()
                dump(deployment / (label + "-audit.json"), {"qualified": True, "capture_complete": True,
                     "audit_version": version, "logical_source_sha256": {"audit_source": auditor}, "identity": {k: run[k] for k in ("workload_id", "block", "phase", "load_id")},
                     "source_sha256": {f"{label}/run.json": empirical.sha(directory / "run.json"), f"{label}/events.jsonl": empirical.sha(directory / "events.jsonl"), "source-qualification.json": empirical.sha(qualpath)},
                     "qualification_checks": {k: True for k in ("actual_tokens", "physical_forward", "cold_cache", "input_identity", "source_runtime_identity", "complete_capture")}})
            output = deployment / "summary.json"
            args = SimpleNamespace(campaign_root=root, deployment=deployment, prepared=prepared, workload="frontend_png_o8", config_id="e1m1",
                                   low_dir=deployment / "low", high_dir=deployment / "high", low_audit=deployment / "low-audit.json", high_audit=deployment / "high-audit.json", output=output)
            with contextlib.redirect_stdout(io.StringIO()):
                empirical.main(args)
            report = empirical.load(output)
            self.assertTrue(report["qualified"])
            for window in report["windows"]:
                self.assertEqual(window["SLO_good_completion_count"], 1)
                self.assertEqual(window["SSE_success_completion_count"], 2)
                self.assertEqual(window["terminal_status_counts"], {"success": 3, "timeout": 1})
            args.output = deployment / "duplicate.json"
            original_high, original_audit = args.high_dir, args.high_audit
            args.high_dir, args.high_audit = args.low_dir, args.low_audit
            with self.assertRaisesRegex(ValueError, "distinct"):
                empirical.main(args)
            args.high_dir, args.high_audit = original_high, original_audit
            run = empirical.load(args.high_dir / "run.json");run["load_id"] = "low";dump(args.high_dir / "run.json", run)
            audit = empirical.load(args.high_audit);audit["identity"]["load_id"] = "low";audit["source_sha256"]["high/run.json"] = empirical.sha(args.high_dir / "run.json");dump(args.high_audit, audit)
            args.output = deployment / "wrong-load.json"
            with contextlib.redirect_stdout(io.StringIO()):empirical.main(args)
            self.assertFalse(empirical.load(args.output)["qualified"])
            run["load_id"] = "high";dump(args.high_dir / "run.json", run)
            audit["identity"]["load_id"] = "high";audit["source_sha256"]["high/run.json"] = empirical.sha(args.high_dir / "run.json");dump(args.high_audit, audit)
            qualification = empirical.load(qualpath);qualification["roles"][0]["mode"] = "on";dump(qualpath, qualification)
            for name in (args.low_audit, args.high_audit):
                a = empirical.load(name);a["source_sha256"]["source-qualification.json"] = empirical.sha(qualpath);dump(name, a)
            args.output = deployment / "wrong-mode.json"
            with contextlib.redirect_stdout(io.StringIO()):empirical.main(args)
            self.assertFalse(empirical.load(args.output)["qualified"])
            args.config_id = "e2m1";args.output = deployment / "wrong-config.json"
            with contextlib.redirect_stdout(io.StringIO()):empirical.main(args)
            self.assertFalse(empirical.load(args.output)["qualified"])


if __name__ == "__main__":
    unittest.main()
