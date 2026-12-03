from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import os
import unittest
from unittest.mock import patch

import controller as c


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.phase = {"seeds": [4120401 + i for i in range(6)], "orders": [[1, 2], [2, 1]] * 3}

    def test_never_attempted_pairs_and_half_pair_are_distinguished(self):
        status = {"attempts": [{"label": "p1-pair-1-seed-4120401-1e", "execution": "interrupted"}]}
        slots = c.original_attempts(status, self.phase)
        self.assertTrue(any(slots[(4120401, encoder)] for encoder in (1, 2)))
        self.assertFalse(any(slots[(4120402, encoder)] for encoder in (1, 2)))
        self.assertFalse(c.primary_complete(slots))

    def test_primary_requires_all_twelve_unique_actual_terminal_attempts(self):
        status = {"attempts": [{"label": f"p1-pair-{i}-seed-{seed}-{encoder}e", "execution": "failed" if encoder == 1 else "completed"} for i, seed in enumerate(self.phase["seeds"], 1) for encoder in (1, 2)]}
        slots = c.original_attempts(status, self.phase)
        self.assertTrue(c.primary_complete(slots))
        slots[(4120401, 1)].append(dict(slots[(4120401, 1)][0]))
        self.assertFalse(c.primary_complete(slots))
        slots[(4120401, 1)] = [{"execution": "running"}]
        self.assertFalse(c.primary_complete(slots))

    def test_mismatched_original_seed_order_is_rejected(self):
        with self.assertRaises(ValueError):
            c.original_attempts({"attempts": [{"label": "p1-pair-2-seed-4120401-1e"}]}, self.phase)

    def test_whole_pair_budget_and_second_arm_dispatch_end(self):
        # Generous allocation alone cannot admit a second arm after 03:45.
        early = datetime(2026, 12, 4, 0, tzinfo=timezone.utc).timestamp()
        self.assertTrue(c.budget_fits(early, c.HARD_STOP, 480))
        arm = 600 + 480 + 180 + 60
        latest = c.DISPATCH_END - arm - 600 - 480
        self.assertTrue(c.budget_fits(latest, c.HARD_STOP, 480))
        self.assertFalse(c.budget_fits(latest + 1, c.HARD_STOP, 480))
        self.assertFalse(c.budget_fits(early, early + 2 * arm + 59, 480))

    def test_environment_requires_cpu_gpu_and_identical_model_source_versions(self):
        actual = {"model_repository": "synthetic", "model_revision": "r", "model_manifest": [], "source_manifest": [], "torch": "t", "vllm": "v", "cuda_runtime": "c", "gpu_count": 4, "cpu_affinity_count": 32, "gpus": [{"name": "NVIDIA H800"}] * 4}
        c.verify_qualification(actual, actual, {"p": "v"}, {"p": "v"})
        with self.assertRaises(ValueError):
            c.verify_qualification({**actual, "cpu_affinity_count": 31}, actual, {}, {})
        with self.assertRaises(ValueError):
            c.verify_qualification(actual, {**actual, "model_revision": "other"}, {}, {})

    def test_239_minutes_charged_cannot_admit_another_primary_pair(self):
        status = {"attempts": [{"label": "p1-pair-1-seed-4120401-1e", "execution": "failed",
            "started_utc": "2026-12-03T20:00:00Z", "finished_utc": "2026-12-03T23:58:00Z"}]}
        budget = c.primary_budget(status, {"gpu_walltime_budget_minutes": 240})
        self.assertEqual(budget["original_known_charged_seconds"], 239 * 60)
        self.assertEqual(budget["remaining_seconds"], 60)
        self.assertFalse(c.budget_fits(c.DISPATCH_END - 10000, c.DISPATCH_END - 10000 + budget["remaining_seconds"], 480))

    def test_unknown_or_invalid_primary_times_never_expand_budget(self):
        valid = {"label": "p1-pair-1-seed-4120401-1e", "execution": "completed",
            "started_utc": "2026-12-03T20:00:00+00:00", "finished_utc": "2026-12-03T20:01:00+00:00"}
        for change in ({"finished_utc": None}, {"finished_utc": "invalid"}, {"execution": "running"},
                {"finished_utc": "2026-12-03T19:59:00Z"}, {"started_utc": "2026-12-03T20:00:00"},
                {"finished_utc": "2026-12-03T20:01:00"}):
            budget = c.primary_budget({"attempts": [{**valid, **change}]}, {"gpu_walltime_budget_minutes": 240})
            self.assertFalse(budget["known"])
            self.assertEqual(budget["remaining_seconds"], 0)

    def test_cleanup_overhead_is_charged_for_every_outcome(self):
        attempts = [{"label": f"p1-synthetic-{i}", "execution": outcome,
            "started_utc": "2026-12-03T20:00:00Z", "finished_utc": "2026-12-03T20:01:00Z"}
            for i, outcome in enumerate(("completed", "failed", "interrupted"))]
        budget = c.primary_budget({"attempts": attempts}, {"gpu_walltime_budget_minutes": 240})
        self.assertEqual(budget["original_known_charged_seconds"], 360)
        self.assertEqual(budget["original_reserved_overhead_seconds"], 180)

    def test_missing_attempt_metadata_is_unknown_while_explicit_empty_history_is_known(self):
        for status in ({}, {"attempts": None}, {"attempts": {}}, {"attempts": [None]}, {"attempts": [{}]}):
            budget = c.primary_budget(status, {"gpu_walltime_budget_minutes": 240})
            self.assertFalse(budget["known"])
            self.assertEqual(budget["remaining_seconds"], 0)
        budget = c.primary_budget({"attempts": []}, {"gpu_walltime_budget_minutes": 240})
        self.assertTrue(budget["known"])
        self.assertEqual(budget["remaining_seconds"], 240 * 60)


class FileTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="epd-followup-smoke-")
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_manifest_hash_and_path_traversal(self):
        data = self.root / "payload.json"
        data.write_text("synthetic")
        manifest = self.root / "manifest.json"
        write(manifest, {"files": [{"path": "payload.json", "sha256": c.digest(data), "bytes": data.stat().st_size}]})
        self.assertEqual(c.verify_files(manifest, self.root)["files_verified"], 1)
        data.write_text("altered")
        with self.assertRaises(ValueError):
            c.verify_files(manifest, self.root)
        with self.assertRaises(ValueError):
            c.relative(self.root, "../outside")

    def test_runtime_materialized_leaf_and_extra_leaf(self):
        package = self.root / "vllm"
        package.mkdir()
        data = package / "override.py"
        data.write_text("synthetic")
        manifest = self.root / "leaves.json"
        write(manifest, {"files": [{"path": "override.py", "kind": "overlay_file", "sha256": c.digest(data), "bytes": data.stat().st_size}]})
        self.assertEqual(c.verify_runtime_leaves(manifest, package)["leaves_verified"], 1)
        (package / "unexpected.py").write_text("extra")
        with self.assertRaises(ValueError):
            c.verify_runtime_leaves(manifest, package)

    def test_task_owned_output_rejects_outside_and_aliased_parent(self):
        args = SimpleNamespace(root=self.root, code=self.root / "code", bundle=self.root / "bundle",
            prepared=self.root / "prepared", runtime_manifest=self.root / "leaves.json", output=self.root / "results-followup")
        c.verify_task_paths(args)
        args.output = self.root.parent / "outside-result"
        with self.assertRaises(ValueError):
            c.verify_task_paths(args)
        args.output = self.root / "results-followup"
        actual_resolve = Path.resolve
        def alias_resolve(path, *parameters, **keywords):
            if path == args.output:
                return self.root.parent / "outside-result"
            return actual_resolve(path, *parameters, **keywords)
        with patch.object(Path, "resolve", alias_resolve):
            with self.assertRaises(ValueError):
                c.verify_task_paths(args)

    def test_symlink_identity_without_reading_base_package(self):
        package = self.root / "vllm"
        package.mkdir()
        leaf = package / "base.py"
        leaf.write_text("never read this as package bytes")
        target = c.CONTAINER_PACKAGE_PREFIX + "base.py"
        manifest = self.root / "leaves.json"
        write(manifest, {"files": [{"path": "base.py", "kind": "container_symlink", "link_target_sha256": hashlib.sha256(target.encode()).hexdigest()}]})
        with patch.object(Path, "is_symlink", lambda path: path == leaf), patch.object(c.os, "readlink", return_value=target):
            self.assertEqual(c.verify_runtime_leaves(manifest, package)["kinds"]["container_symlink"], 1)
        with patch.object(Path, "is_symlink", lambda path: path == leaf), patch.object(c.os, "readlink", return_value="/different/base.py"):
            with self.assertRaises(ValueError):
                c.verify_runtime_leaves(manifest, package)

    def test_sensitivity_command_explicit_memory_chunk_startup_and_manifest(self):
        args = SimpleNamespace(root=self.root, code=self.root / "code", source=self.root / "source", prepared=self.root / "p2", output=self.root / "results-followup")
        protocol = {"model": {"repository": "synthetic", "snapshot_revision": "r"},
            "long_cold_serving": {"max_model_len": 8192},
            "optional_configuration_sensitivity": {"arrival_seconds": 300, "primary_interval_offsets_seconds": [60, 240], "offered_rps": 24.95, "pd_kv_cache_bytes": 8589934592, "pd_chunk_tokens": 512}}
        write(args.prepared / "seed-7120401/manifest.json", {"seed": 7120401, "duration_s": 300, "primary_start_s": 60, "primary_end_s": 240, "rate_rps": 24.95, "model_revision": "r"})
        write(self.root / "private-runtime.json", {"cohort_root": "synthetic-cohort"})
        label, command = c.arm_command(args, protocol, 7120401, 1, 1, "p2")
        self.assertEqual(command[command.index("--kv-bytes") + 1], "8589934592")
        self.assertEqual(command[command.index("--chunk") + 1], "512")
        self.assertEqual(command[command.index("--startup-timeout") + 1], "300")
        self.assertEqual(label, "p2-pair-1-seed-7120401-1e")
        (args.output / label).mkdir(parents=True)
        with self.assertRaises(ValueError):
            c.arm_command(args, protocol, 7120401, 1, 1, "p2")

    def test_forced_interrupt_cleans_owned_groups_and_stops_remaining_work(self):
        class Process:
            pid = 123456
            returncode = None
            def poll(self):
                return self.returncode
            def wait(self, timeout=None):
                self.returncode = -2
                return self.returncode
        state = {"attempts": []}
        executor = c.Executor(self.root, state, 1000, "synthetic-allocated-devices")
        with patch.object(c.signal, "SIGKILL", 9, create=True), patch.object(c.subprocess, "Popen", return_value=Process()), patch.object(c, "process_identity", return_value={"pgid": 123456, "starttime": 100}), patch.object(c, "collect_groups", return_value={123456, 123457}), patch.object(c, "kill_groups") as killed, patch.object(c, "gpu_idle") as idle, patch.object(c.time, "time", return_value=100):
            with self.assertRaises(InterruptedError):
                executor.execute("synthetic-interruption", ["never-launched"], {}, 0)
            self.assertTrue(executor.stop)
            self.assertEqual(state["attempts"][0]["execution"], "interrupted")
            self.assertTrue(any(call.args[1] == c.signal.SIGKILL for call in killed.call_args_list))
            idle.assert_called_once()

    def test_ordinary_failed_child_is_retained_without_forced_stop(self):
        class Process:
            pid, returncode = 123456, 1
            def poll(self):
                return self.returncode
            def wait(self, timeout=None):
                return self.returncode
        state = {"attempts": []}
        executor = c.Executor(self.root, state, 1000, "synthetic-allocated-devices")
        with patch.object(c.signal, "SIGKILL", 9, create=True), patch.object(c.subprocess, "Popen", return_value=Process()), patch.object(c, "process_identity", return_value={"pgid": 123456, "starttime": 100}), patch.object(c, "collect_groups", return_value={123456}), patch.object(c, "kill_groups"), patch.object(c, "gpu_idle"), patch.object(c.time, "time", return_value=100):
            rc, record = executor.execute("synthetic-failure", ["never-launched"], {}, 10)
        self.assertEqual(rc, 1)
        self.assertEqual(record["execution"], "failed")
        self.assertFalse(executor.stop)

    def input_args(self):
        args = SimpleNamespace(root=self.root / "campaign", bundle=self.root / "bundle", code=self.root / "code",
            prepared=self.root / "sensitivity", source=self.root / "source", runtime_manifest=self.root / "runtime-leaves.json",
            expected_freeze_commit="f" * 40)
        proxy = args.source / "examples/disaggregated/disaggregated_encoder/disagg_epd_proxy.py"
        proxy.parent.mkdir(parents=True)
        proxy.write_text("synthetic frozen proxy")
        write(args.root / "prepared/extrapolation/protocol.json", {"source_identity": {"proxy_sha256": c.digest(proxy)}})
        write(args.root / "prepared-manifest.json", {"files": [{"path": "extrapolation/protocol.json", "sha256": c.digest(args.root / "prepared/extrapolation/protocol.json")}]})
        write(args.code / "plan/protocol.json", {"synthetic": True})
        write(args.code / "qualification/environment.json", {"synthetic": True})
        write(args.code / "code-manifest.json", {"files": [{"path": "plan/protocol.json", "sha256": c.digest(args.code / "plan/protocol.json")}]})
        write(args.bundle / "controller.py", {"synthetic": True})
        write(args.bundle / "code-manifest.json", {"files": [{"path": "controller.py", "sha256": c.digest(args.bundle / "controller.py")}]})
        write(args.prepared / "entity.jsonl", {"synthetic": True})
        write(args.prepared / "prepared-manifest.json", {"files": [{"path": "entity.jsonl", "sha256": c.digest(args.prepared / "entity.jsonl")}]})
        write(args.runtime_manifest, {"synthetic": True})
        for path in (args.root / "runtime-container.sha256", args.bundle / "container-observed.sha256"):
            path.write_text("a" * 64 + "\n")
        token = {"source_allocation": c.SOURCE_ALLOCATION, "freeze_commit": args.expected_freeze_commit,
            "container_sha256": "a" * 64}
        for key, path in {"code_manifest_sha256": args.bundle / "code-manifest.json", "original_code_manifest_sha256": args.code / "code-manifest.json",
            "prepared_manifest_sha256": args.prepared / "prepared-manifest.json", "original_prepared_manifest_sha256": args.root / "prepared-manifest.json",
            "runtime_leaf_manifest_sha256": args.runtime_manifest, "protocol_sha256": args.code / "plan/protocol.json",
            "expected_environment_sha256": args.code / "qualification/environment.json"}.items():
            token[key] = c.digest(path)
        write(args.bundle / "EXECUTE", token)
        args.expected_token_sha256 = c.digest(args.bundle / "EXECUTE")
        return args, token, proxy

    def test_exact_token_parent_allocation_and_publication_commit_bindings(self):
        args, token, _ = self.input_args()
        with patch.object(c, "verify_runtime_leaves", return_value={"synthetic": True}):
            c.verify_inputs(args)
            token["source_allocation"] = "845064"
            write(args.bundle / "EXECUTE", token)
            args.expected_token_sha256 = c.digest(args.bundle / "EXECUTE")
            with self.assertRaises(ValueError):
                c.verify_inputs(args)
            token["source_allocation"] = c.SOURCE_ALLOCATION
            token["freeze_commit"] = "e" * 40
            write(args.bundle / "EXECUTE", token)
            args.expected_token_sha256 = c.digest(args.bundle / "EXECUTE")
            with self.assertRaises(ValueError):
                c.verify_inputs(args)

    def test_external_proxy_cannot_change_between_allocations(self):
        args, _, proxy = self.input_args()
        proxy.write_text("changed proxy")
        with patch.object(c, "verify_runtime_leaves", return_value={"synthetic": True}):
            with self.assertRaisesRegex(ValueError, "proxy"):
                c.verify_inputs(args)

    def test_reused_pid_never_adopts_foreign_process_group_or_descendants(self):
        known = {100: 10, 101: 11}
        records = {100: {"ppid": 1, "pgid": 100, "starttime": 10},
            101: {"ppid": 999, "pgid": 900, "starttime": 50},
            102: {"ppid": 101, "pgid": 901, "starttime": 51},
            103: {"ppid": 100, "pgid": 103, "starttime": 52}}
        alive = c.discover_owned(records, known)
        self.assertEqual(alive, {100, 103})
        self.assertEqual(known[101], 11)
        self.assertNotIn(102, known)

    def test_signal_revalidates_birth_identity_instead_of_historical_group(self):
        records = {100: {"ppid": 1, "pgid": 100, "starttime": 999},
            103: {"ppid": 1, "pgid": 103, "starttime": 52}}
        with patch.object(c, "process_snapshot", return_value=records), patch.object(c.os, "getpgrp", return_value=777, create=True), patch.object(c.os, "killpg", create=True) as killed:
            c.kill_groups({100, 103}, c.signal.SIGTERM, {100: 10, 103: 52})
            killed.assert_called_once_with(103, c.signal.SIGTERM)

    def run_main_synthetic(self, old_attempts, forced=False):
        primary = {"seeds": list(range(4120401, 4120407)), "orders": [[1, 2], [2, 1]] * 3, "gpu_walltime_budget_minutes": 240,
            "max_model_len": 8192, "arrival_seconds": 480, "primary_interval_offsets_seconds": [60, 420],
            "offered_rps": 24.95, "pd_kv_cache_bytes": 1073741824, "pd_chunk_tokens": 512}
        sensitivity = {"seeds": [7120401, 7120402], "arrival_seconds": 300,
            "primary_interval_offsets_seconds": [60, 240], "offered_rps": 24.95,
            "pd_kv_cache_bytes": 8589934592, "pd_chunk_tokens": 512}
        protocol = {"model": {"repository": "synthetic", "snapshot_revision": "r"},
            "long_cold_serving": primary, "optional_configuration_sensitivity": sensitivity}
        code = self.root / "code"
        prepared = self.root / "sensitivity"
        output = self.root / "results-followup"
        write(code / "plan/protocol.json", protocol)
        write(prepared / "plan.json", {"source_protocol_sha256": c.digest(code / "plan/protocol.json"),
            "source_optional_protocol": sensitivity, "seeds": sensitivity["seeds"], "orders": [[1, 2], [2, 1]]})
        write(self.root / "results/status.json", {"attempts": old_attempts})
        write(self.root / "private-runtime.json", {"cohort_root": "synthetic-cohort"})
        write(self.root / "prepared/dependency-versions.json", {"vllm": "synthetic"})
        expected = {"model_repository": "synthetic", "model_revision": "r", "model_manifest": [], "source_manifest": [],
            "torch": "t", "vllm": "synthetic", "cuda_runtime": "c", "gpu_count": 4, "cpu_affinity_count": 32,
            "gpus": [{"name": "NVIDIA H800"}] * 4}
        write(code / "qualification/environment.json", expected)
        for settings, base in ((primary, self.root / "prepared/serving"), (sensitivity, prepared)):
            for seed in settings["seeds"]:
                write(base / f"seed-{seed}/manifest.json", {"seed": seed, "duration_s": settings["arrival_seconds"],
                    "primary_start_s": settings["primary_interval_offsets_seconds"][0], "primary_end_s": settings["primary_interval_offsets_seconds"][1],
                    "rate_rps": settings["offered_rps"], "model_revision": "r"})
        calls = []
        clock = {"now": datetime(2026, 12, 3, 22, tzinfo=timezone.utc).timestamp()}
        class FakeExecutor(c.Executor):
            def execute(fake, label, command, environment, seconds, metadata=None):
                calls.append((label, {**(metadata or {}), "synthetic_actual_deadline": fake.deadline}))
                record = {"label": label, "execution": "completed", **(metadata or {})}
                fake.state["attempts"].append(record)
                if label == "qualification":
                    write(output / "environment.json", expected)
                else:
                    if label.startswith("p1-"):
                        clock["now"] += 10  # synthetic service/outer cleanup overhead
                    if forced:
                        record["execution"] = "interrupted"
                        fake.stop = True
                        raise InterruptedError("synthetic forced stop")
                return 0, record
            def cleanup(fake):
                fake.save()
        argv = ["--root", str(self.root), "--code", str(code), "--source", str(self.root / "source"),
            "--bundle", str(self.root / "bundle"), "--prepared", str(prepared), "--runtime-manifest", str(self.root / "leaves.json"),
            "--output", str(output), "--expected-token-sha256", "synthetic", "--expected-freeze-commit", "f" * 40]
        with patch.object(c, "verify_inputs", return_value=({"source_allocation": c.SOURCE_ALLOCATION}, {})), patch.object(c, "Executor", FakeExecutor), patch.object(c, "gpu_idle"), patch.object(c.time, "time", side_effect=lambda: clock["now"]), patch.object(c.importlib.metadata, "version", return_value="synthetic"), patch.object(c.signal, "signal"), patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": "0,1,2,3", "SLURM_JOB_END_TIME": str(int(c.HARD_STOP)), "SLURM_JOB_ID": "999999"}):
            if forced:
                with self.assertRaises(InterruptedError):
                    c.main(argv)
            else:
                c.main(argv)
        return calls, c.read(output / "status.json")

    def test_main_half_pair_never_retries_either_arm_and_blocks_sensitivity(self):
        calls, state = self.run_main_synthetic([{"label": "p1-pair-1-seed-4120401-1e", "execution": "interrupted",
            "started_utc": "2026-12-03T20:00:00Z", "finished_utc": "2026-12-03T20:01:00Z"}])
        self.assertEqual(len([label for label, _ in calls if label.startswith("p1-")]), 10)
        self.assertFalse(any("seed-4120401" in label for label, _ in calls))
        self.assertFalse(any(label.startswith("p2-") for label, _ in calls))
        self.assertFalse(state["primary_all_twelve_actual_attempts_terminal"])
        phase_end = datetime.fromisoformat(state["p1_cumulative_budget"]["continuation_phase_end_utc"]).timestamp()
        self.assertTrue(all(metadata["synthetic_actual_deadline"] == phase_end for label, metadata in calls if label.startswith("p1-")))
        self.assertEqual(state["p1_cumulative_budget"]["continuation_actual_elapsed_seconds"], 100)
        self.assertEqual(state["p1_cumulative_budget"]["known_cumulative_charged_seconds"], 220)

    def test_main_all_primary_attempts_terminal_then_two_sensitivity_pairs(self):
        attempts = [{"label": f"p1-pair-{i}-seed-{seed}-{encoder}e", "execution": "completed"}
            for i, seed in enumerate(range(4120401, 4120407), 1) for encoder in (1, 2)]
        calls, state = self.run_main_synthetic(attempts)
        self.assertEqual([label for label, _ in calls if label.startswith("p2-")], [
            "p2-pair-1-seed-7120401-1e", "p2-pair-1-seed-7120401-2e",
            "p2-pair-2-seed-7120402-2e", "p2-pair-2-seed-7120402-1e"])
        self.assertFalse(any(label.startswith("p1-") for label, _ in calls))
        self.assertTrue(state["primary_all_twelve_actual_attempts_terminal"])
        self.assertFalse(state["p1_cumulative_budget"]["known"])
        self.assertTrue(all(metadata["synthetic_actual_deadline"] == c.HARD_STOP for label, metadata in calls if label.startswith("p2-")))

    def test_main_239_minutes_does_not_continue_and_retains_tight_phase_budget(self):
        calls, state = self.run_main_synthetic([{"label": "p1-pair-1-seed-4120401-1e", "execution": "completed",
            "started_utc": "2026-12-03T20:00:00Z", "finished_utc": "2026-12-03T23:58:00Z"}])
        self.assertFalse(any(label.startswith(("p1-", "p2-")) for label, _ in calls))
        self.assertEqual(state["p1_cumulative_budget"]["remaining_seconds"], 60)

    def test_main_forced_interrupt_stops_other_arm_and_all_remaining_phases(self):
        calls, state = self.run_main_synthetic([], forced=True)
        self.assertEqual(len([label for label, _ in calls if label.startswith("p1-")]), 1)
        self.assertFalse(any(label.startswith("p2-") for label, _ in calls))
        self.assertEqual(state["phase"], "stopped_or_failed")
        self.assertEqual(state["p1_cumulative_budget"]["continuation_actual_elapsed_seconds"], 10)


if __name__ == "__main__":
    unittest.main()
