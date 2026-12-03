import copy
from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import stability_driver as s

OLD_SOURCE = Path(os.environ.get("FROZEN_FOLLOWUP_CONTROLLER", Path(__file__).resolve().parent.parent / "followup_controller/controller.py"))
OLD = s.load_old(OLD_SOURCE)


def write(path, value):
    import json
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")


def fixture():
    protocol = {"model": {"repository": "synthetic", "snapshot_revision": "r"},
        "long_cold_serving": {"seeds": list(range(4120401, 4120407)), "orders": [[1, 2], [2, 1]] * 3},
        "optional_configuration_sensitivity": {"seeds": [7120401, 7120402]}}
    original = {"attempts": [{"label": f"p1-pair-{i}-seed-{seed}-{encoder}e", "execution": "completed"}
        for i, seed in enumerate(protocol["long_cold_serving"]["seeds"], 1) for encoder in (1, 2)]}
    token = {"synthetic": True}
    followup = {"phase": "finished", "stopped": False, "final_cleanup_verified": True,
        "controller_sha256": s.OLD_CONTROLLER_SHA256, "allocation": "999999",
        "source_allocation": s.SOURCE_ALLOCATION, "token": token,
        "original_status_sha256": "a" * 64, "primary_all_twelve_actual_attempts_terminal": True,
        "attempts": [{"label": f"p2-pair-{i}-seed-{seed}-{encoder}e", "phase": "p2",
            "seed": seed, "encoders": encoder, "pd": 4 - encoder, "execution": "completed"}
            for i, seed in enumerate((7120401, 7120402), 1) for encoder in (1, 2)]}
    return protocol, original, followup, token


class GateTests(unittest.TestCase):
    def evaluate(self, original, followup, protocol, token):
        return s.prerequisites(OLD, original, followup, protocol, token, "999999", "a" * 64, True)

    def test_twelve_plus_four_unique_actual_terminal_records(self):
        protocol, original, followup, token = fixture()
        gate = self.evaluate(original, followup, protocol, token)
        self.assertTrue(gate["eligible"])
        self.assertEqual(gate["actual_primary_attempt_records"], 12)
        self.assertEqual(gate["actual_sensitivity_attempt_records"], 4)

    def test_missing_half_or_duplicate_primary_never_passes(self):
        for edit in (lambda rows: rows.pop(), lambda rows: rows.append(dict(rows[0]))):
            protocol, original, followup, token = fixture()
            edit(original["attempts"])
            self.assertFalse(self.evaluate(original, followup, protocol, token)["eligible"])

    def test_empty_primary_is_not_vacuously_complete(self):
        protocol, original, followup, token = fixture()
        original["attempts"] = []
        self.assertFalse(self.evaluate(original, followup, protocol, token)["eligible"])

    def test_missing_duplicate_or_nonterminal_sensitivity_blocks_extension(self):
        for edit in (lambda rows: rows.pop(), lambda rows: rows.append(dict(rows[0])), lambda rows: rows[0].update(execution="running")):
            protocol, original, followup, token = fixture()
            edit(followup["attempts"])
            self.assertFalse(self.evaluate(original, followup, protocol, token)["eligible"])

    def test_forced_old_stop_or_unverified_cleanup_cannot_be_bypassed(self):
        for change in ({"stopped": True}, {"phase": "stopped_or_failed"}, {"final_cleanup_verified": False}, {"allocation": "other"}, {"process_discovery_incomplete": True}):
            protocol, original, followup, token = fixture()
            followup.update(change)
            self.assertFalse(self.evaluate(original, followup, protocol, token)["eligible"])

    def test_terminal_failure_is_not_performance_based_selection(self):
        protocol, original, followup, token = fixture()
        original["attempts"][0]["execution"] = "failed"
        followup["attempts"][0]["execution"] = "failed"
        self.assertTrue(self.evaluate(original, followup, protocol, token)["eligible"])

    def test_primary_continuation_records_merge_without_double_counting(self):
        protocol, original, followup, token = fixture()
        followup["attempts"].append(original["attempts"].pop())
        self.assertTrue(self.evaluate(original, followup, protocol, token)["eligible"])

    def test_budget_and_dispatch_hard_boundaries(self):
        dispatch = OLD.DISPATCH_END
        now = dispatch - 600 - s.ARRIVAL_SECONDS
        self.assertTrue(s.budget_fits(now, now + s.WHOLE_ARM_SECONDS + 60, dispatch))
        self.assertFalse(s.budget_fits(now + 1, OLD.HARD_STOP, dispatch))
        self.assertFalse(s.budget_fits(now, now + s.WHOLE_ARM_SECONDS + 59, dispatch))

    def test_original_source_terminal_marker_cannot_be_inferred_from_counts(self):
        protocol, original, followup, token = fixture()
        gate = s.prerequisites(OLD, original, followup, protocol, token, "999999", "a" * 64, False)
        self.assertFalse(gate["eligible"])


class FileAndCommandTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="epd-stability-cpu-")
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def args(self):
        return SimpleNamespace(root=self.root, code=self.root / "code", source=self.root / "source",
            old_bundle=self.root / "followup/controller", old_prepared=self.root / "followup/prepared",
            bundle=self.root / "stability/controller", prepared=self.root / "stability/prepared",
            runtime_manifest=self.root / "qualification/leaves.json", output=self.root / "results-stability")

    def test_wrong_old_source_rejected_before_import(self):
        path = self.root / "counterfeit.py"
        path.write_text("raise RuntimeError('must not execute')")
        with self.assertRaisesRegex(ValueError, "67bc"):
            s.load_old(path)

    def test_explicit_one_gib_two_e_two_pd_and_original_generation(self):
        args = self.args()
        write(self.root / "private-runtime.json", {"cohort_root": "synthetic-cohort"})
        protocol = fixture()[0]
        label, command = s.command(args, protocol)
        for option, expected in (("--encoders", "2"), ("--pd", "2"), ("--kv-bytes", "1073741824"), ("--chunk", "512"), ("--max-model-len", "8192"), ("--startup-timeout", "300")):
            self.assertEqual(command[command.index(option) + 1], expected)
        self.assertEqual(label, "p3-exploratory-seed-8120401-2e")
        (args.output / label).mkdir(parents=True)
        with self.assertRaises(ValueError):
            s.command(args, protocol)

    def test_output_cannot_escape_or_overwrite_planned_results(self):
        args = self.args()
        s.verify_paths(args)
        args.output = self.root / "results-followup"
        with self.assertRaises(ValueError):
            s.verify_paths(args)
        args.output = self.root.parent / "outside-stability"
        with self.assertRaises(ValueError):
            s.verify_paths(args)

    def test_post_planned_plan_and_declared_configuration_are_required(self):
        protocol = fixture()[0]
        plan = {"post_planned": True, "source_protocol_sha256": "a" * 64, "seed": 8120401,
            "encoders": 2, "pd": 2, "pd_kv_cache_bytes": 1073741824, "pd_chunk_tokens": 512,
            "max_model_len": 8192, "duration_s": 1200, "primary_interval_offsets_seconds": [60, 1140],
            "rate_rps": 24.95, "scheduling_requirements": {"require_P1_actual_attempt_count": 12, "require_P2_actual_attempt_count": 4}}
        manifest = {"seed": 8120401, "duration_s": 1200, "primary_start_s": 60, "primary_end_s": 1140,
            "rate_rps": 24.95, "model_revision": "r"}
        s.validate_plan(plan, manifest, protocol, "a" * 64)
        for change in ({"post_planned": False}, {"pd_kv_cache_bytes": 8589934592}, {"scheduling_requirements": {"require_P1_actual_attempt_count": 0, "require_P2_actual_attempt_count": 4}}):
            with self.assertRaises(ValueError):
                s.validate_plan({**plan, **change}, manifest, protocol, "a" * 64)

    def test_host_has_one_lock_one_container_and_sequence_preserves_old_entry(self):
        directory = Path(s.__file__).parent
        host = (directory / "stability.sbatch").read_text()
        inside = (directory / "sequence_inside.sh").read_text()
        self.assertEqual(host.count("flock -n"), 1)
        self.assertEqual(host.count("apptainer exec"), 1)
        self.assertIn('bash "$EPD_FOLLOWUP_DIR/run_inside.sh"', inside)
        self.assertNotIn("followup.sbatch", inside)
        self.assertIn("set -euo pipefail", inside)

    def test_checkpoint_bytes_are_rehashed_without_download_or_gpu(self):
        cache = self.root / "cache"
        data = cache / "hub/models--synthetic--model/snapshots/r/weights.bin"
        data.parent.mkdir(parents=True)
        data.write_bytes(b"synthetic checkpoint")
        expected = {"model_repository": "synthetic/model", "model_revision": "r",
            "model_manifest": [{"path": "weights.bin", "sha256": s.digest(data), "bytes": data.stat().st_size}]}
        self.assertEqual(s.verify_checkpoint(OLD, expected, cache)["files_verified"], 1)
        data.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            s.verify_checkpoint(OLD, expected, cache)

    def run_main(self, blocked=False, late=False, interrupted=False):
        args = self.args()
        protocol, original, followup, old_token = fixture()
        original["finished_utc"] = "2026-12-03T23:59:59+00:00"
        write(args.code / "plan/protocol.json", protocol)
        write(args.root / "results/status.json", original)
        (args.root / "CAMPAIGN_FINISHED").write_text(original["finished_utc"] + "\n")
        followup["original_status_sha256"] = s.digest(args.root / "results/status.json")
        if blocked:
            followup["stopped"] = True
        write(args.root / "results-followup/status.json", followup)
        write(args.root / "results-followup/environment.json", {"synthetic": True})
        write(args.root / "prepared/dependency-versions.json", {"vllm": "synthetic"})
        write(args.code / "qualification/environment.json", {"synthetic": True})
        write(args.root / "private-runtime.json", {"cohort_root": "synthetic-cohort"})
        plan = {"post_planned": True, "source_protocol_sha256": s.digest(args.code / "plan/protocol.json"),
            "seed": 8120401, "encoders": 2, "pd": 2, "pd_kv_cache_bytes": 1073741824,
            "pd_chunk_tokens": 512, "max_model_len": 8192, "duration_s": 1200,
            "primary_interval_offsets_seconds": [60, 1140], "rate_rps": 24.95,
            "scheduling_requirements": {"require_P1_actual_attempt_count": 12, "require_P2_actual_attempt_count": 4}}
        manifest = {"seed": 8120401, "duration_s": 1200, "primary_start_s": 60, "primary_end_s": 1140,
            "rate_rps": 24.95, "model_revision": "r", "generation": {"max_tokens": 64},
            "entities_sha256": "c" * 64, "runtime_revision": "synthetic", "reference_slo": {"ttft_ms": 2000, "tpot_ms": 50}}
        write(args.prepared / "plan.json", plan)
        write(args.prepared / "seed-8120401/manifest.json", manifest)
        write(args.root / "prepared/serving/seed-4120401/manifest.json", manifest)
        calls = []
        class FakeExecutor(OLD.Executor):
            def execute(fake, label, command, environment, seconds, metadata=None):
                calls.append((label, command, seconds, metadata))
                record = {"label": label, "execution": "interrupted" if interrupted else "completed", **(metadata or {})}
                fake.state["attempts"].append(record)
                if interrupted:
                    raise InterruptedError("synthetic forced interruption")
                return 0, record
            def cleanup(fake):
                fake.save()
        fake_old = SimpleNamespace(original_attempts=OLD.original_attempts, primary_complete=OLD.primary_complete,
            HARD_STOP=OLD.HARD_STOP, DISPATCH_END=OLD.DISPATCH_END, Executor=FakeExecutor,
            gpu_idle=lambda devices: None, verify_qualification=lambda *values: None)
        argv = []
        for key in ("root", "code", "source", "old_bundle", "old_prepared", "bundle", "prepared", "runtime_manifest", "output"):
            argv += ["--" + key.replace("_", "-"), str(getattr(args, key))]
        argv += ["--expected-token-sha256", "new-synthetic", "--expected-freeze-commit", "e" * 40,
            "--old-expected-token-sha256", "old-synthetic", "--old-expected-freeze-commit", "f" * 40]
        now = OLD.DISPATCH_END - (1799 if late else 1900)
        with patch.object(s, "verify_inputs", return_value=(fake_old, {"post_planned": True}, old_token, {})), patch.object(s, "verify_checkpoint", return_value={"synthetic": True}), patch.object(s.time, "time", return_value=now), patch.object(s.signal, "signal"), patch.object(s.importlib.metadata, "version", return_value="synthetic"), patch.dict(os.environ, {"SLURM_JOB_ID": "999999", "SLURM_JOB_END_TIME": str(int(OLD.HARD_STOP)), "CUDA_VISIBLE_DEVICES": "0,1,2,3", "HF_HOME": "synthetic-cache"}):
            if interrupted:
                with self.assertRaises(InterruptedError):
                    s.main(argv)
            else:
                self.assertEqual(s.main(argv), 0)
        return calls, s.read(args.output / "status.json")

    def test_main_one_arm_only_after_planned_work_and_full_budget(self):
        calls, state = self.run_main()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][2], 2040)
        self.assertEqual(state["phase"], "finished")
        self.assertTrue(state["post_planned"])
        self.assertTrue(state["final_cleanup_verified"])

    def test_main_blocked_or_late_preserves_not_run_status(self):
        calls, state = self.run_main(blocked=True)
        self.assertEqual(calls, [])
        self.assertEqual(state["phase"], "not_run_prerequisites")

    def test_main_dispatch_cutoff_prevents_partial_long_arm(self):
        calls, state = self.run_main(late=True)
        self.assertEqual(calls, [])
        self.assertEqual(state["phase"], "not_run_full_arm_budget")

    def test_main_interrupted_attempt_is_retained_without_retry(self):
        calls, state = self.run_main(interrupted=True)
        self.assertEqual(len(calls), 1)
        self.assertEqual(state["attempts"][0]["execution"], "interrupted")
        self.assertEqual(state["phase"], "stopped_or_failed")


if __name__ == "__main__":
    unittest.main()
