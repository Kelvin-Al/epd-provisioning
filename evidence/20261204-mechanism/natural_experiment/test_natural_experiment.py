"""CPU-only safety, byte-contract and orchestration regressions."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import driver
import inputs
import pool


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


class InputTests(unittest.TestCase):
    def test_real_eight_frozen_jpeg_bytes_and_decoded_digest(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "inputs"
            manifest = inputs.prepare(root)
            expected = [[230,83,165],[250,21,101],[78,105,187],[136,182,232],
                        [43,193,171],[71,14,30],[158,249,118],[89,222,204]]
            self.assertEqual([row["rgb"] for row in manifest["entries"]], expected)
            self.assertEqual(len(manifest["entries"]), 8)
            for row in manifest["entries"]:
                file = root / row["path"]
                self.assertEqual(driver.sha(file), row["sha256"])
                with Image.open(file) as image:
                    self.assertEqual(image.size, (5600, 5600))
                    self.assertEqual(inputs.sha(image.convert("RGB").tobytes()), row["decoded_rgb_sha256"])
            with self.assertRaises(ValueError):
                inputs.prepare(root)


class FlagTests(unittest.TestCase):
    def test_only_processor_value_changes_for_encoder_and_PD(self):
        for suffix in (["--mm-encoder-only"], ["--kv-cache-memory-bytes", "1073741824"]):
            command = ["vllm", "serve", "frozen-model", "--mm-processor-kwargs", json.dumps(pool.OLD_MM), *suffix]
            updated, changed = pool.replace_processor_size(command)
            self.assertTrue(changed)
            self.assertEqual([i for i, (a, b) in enumerate(zip(command, updated)) if a != b], [4])
            self.assertEqual(json.loads(updated[4]), pool.NEW_MM)

    def test_changed_missing_or_duplicate_frozen_flag_rejected(self):
        for command in (["vllm", "serve", "m"],
                        ["vllm", "serve", "m", "--mm-processor-kwargs", "{}"],
                        ["vllm", "serve", "m", "--mm-processor-kwargs", json.dumps(pool.OLD_MM), "--mm-processor-kwargs", "{}"]):
            with self.assertRaises(ValueError):
                pool.replace_processor_size(command)
        proxy = ["python", "proxy.py", "--port", "23700"]
        self.assertEqual(pool.replace_processor_size(proxy), (proxy, False))

    def test_pool_source_tamper_rejected_before_import(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "harness").mkdir()
            (root / "harness/pool.py").write_text("tampered")
            (root / "harness/ownership.py").write_text("tampered")
            with self.assertRaises(ValueError):
                pool.pool_class(root)

    def test_expired_absolute_cleanup_still_signals_but_does_not_wait_or_probe(self):
        main_code = Path(__file__).resolve().parents[1]
        klass = pool.pool_class(main_code)
        closure = dict(zip(klass.__exit__.__code__.co_freevars,
                           (cell.cell_contents for cell in klass.__exit__.__closure__)))
        module = closure["module"]
        with tempfile.TemporaryDirectory() as temp:
            owned = Path(temp)
            folder = owned / "N1"
            instance = klass(folder, Path("synthetic-readonly"), "N1", {"case": "N", "repeats": 3}, 120, 150, owned)
            folder.mkdir()
            instance.status = {}
            instance.collect_owned = lambda: None
            process = Mock()
            process.poll.return_value = 0
            instance.processes = [process]
            with patch.object(pool.time, "monotonic", return_value=200), \
                 patch.object(pool.signal, "SIGKILL", 9, create=True), \
                 patch.object(module, "kill_groups") as kill, \
                 patch.object(pool.subprocess, "run") as probe:
                with self.assertRaises(RuntimeError):
                    instance.__exit__(None, None, None)
            self.assertEqual(kill.call_count, 2)
            process.wait.assert_not_called()
            probe.assert_not_called()
            self.assertTrue(json.loads((folder / "status.json").read_text())["cleanup_deadline_reached"])


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        rows = []
        for seed in (9120401, 9120402):
            for case in "NPX":
                for workers in (1, 4):
                    cell = f"{case}{workers}"
                    directory = f"validation/{seed}-{cell}"
                    write(self.root / directory / "status.json", {"execution": "completed", "children_reaped": True, "allocated_gpus_idle": True})
                    rows.append({"phase": "validation", "seed": seed, "cell": cell, "status": "completed", "directory": directory})
        self.progress = {"execution": "completed", "attempts": rows}
        self.admit()

    def admit(self):
        write(self.root / "progress.json", self.progress)
        self.admission = {"main_progress_sha256": driver.sha(self.root / "progress.json"), "source_healthy": True}

    def tearDown(self):
        self.temp.cleanup()

    def test_exact_twelve_actual_main_slots_and_cleanup(self):
        driver.verify_main(self.root, self.admission)

    def test_nine_fallback_or_duplicate_is_not_complete12(self):
        original = copy.deepcopy(self.progress)
        self.progress["attempts"] = self.progress["attempts"][:9]
        self.admit()
        with self.assertRaises(ValueError):
            driver.verify_main(self.root, self.admission)
        self.progress = original
        self.progress["attempts"][-1] = self.progress["attempts"][0]
        self.admit()
        with self.assertRaises(ValueError):
            driver.verify_main(self.root, self.admission)

    def test_cleanup_unknown_or_failure_blocks_admission(self):
        folder = self.root / self.progress["attempts"][0]["directory"]
        write(folder / "status.json", {"execution": "completed", "children_reaped": True})
        with self.assertRaises(ValueError):
            driver.verify_main(self.root, self.admission)
        self.progress["attempts"][0]["status"] = "failed"
        self.admit()
        with self.assertRaises(ValueError):
            driver.verify_main(self.root, self.admission)

    def test_budget_and_timezone_are_fail_closed(self):
        self.assertFalse(driver.budget_fits(100, 459, 360))
        self.assertFalse(driver.budget_fits(100, 500, 360, driver.LAST_DISPATCH + .01))
        self.assertTrue(driver.budget_fits(100, 460, 360, driver.LAST_DISPATCH))
        with self.assertRaises(ValueError):
            driver.timestamp("2026-12-04T09:00:00")

    def test_resource_unknown_or_active_allocation_never_creates_budget(self):
        document = {"authority": "sacct", "grant_reserved_gpu_hours_cap": 12,
                    "already_charged_reserved_gpu_hours": 9, "remaining_reserved_gpu_hours": 3,
                    "all_main_allocations_terminal": True}
        driver.verify_resource_ledger(document, 3)
        for key, value in (("already_charged_reserved_gpu_hours", None),
                           ("remaining_reserved_gpu_hours", 4),
                           ("all_main_allocations_terminal", False),
                           ("grant_reserved_gpu_hours_cap", 15)):
            mutated = {**document, key: value}
            with self.assertRaises(ValueError):
                driver.verify_resource_ledger(mutated, 3)

    def test_old_review_cannot_approve_changed_source_inventory(self):
        required = {"natural_experiment/driver.py"}
        inventory = {"natural_experiment/driver.py": "b" * 64}
        with self.assertRaises(ValueError):
            driver.verify_review_sources({"reviewed_source_sha256": {"natural_experiment/driver.py": "a" * 64}}, inventory, required)
        with self.assertRaises(ValueError):
            driver.verify_review_sources({}, inventory, required)
        driver.verify_review_sources({"reviewed_source_sha256": inventory}, inventory, required)

    def test_task_parent_escape_rejected(self):
        with self.assertRaises(ValueError):
            driver.relative(self.root, "../escape")

    def test_write_cannot_follow_an_outside_target(self):
        with patch.object(driver, "OWNED_ROOT", self.root.resolve()):
            with self.assertRaises(ValueError):
                driver.write(self.root.parent / "outside-natural.json", {})

    def test_task_path_alias_escape_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        alias = self.root / "alias"
        try:
            alias.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("OS did not permit a directory symlink")
        with self.assertRaises(ValueError):
            driver.relative(alias, "../outside/file")


class OrchestrationTests(unittest.TestCase):
    def run_synthetic(self, fail_profile=False, bad_token=False):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        main = Path(temp.name)
        root = main / "natural"
        code = main / "code"
        bundle = main / "bundle"
        root.mkdir(); code.mkdir(); bundle.mkdir()
        write(root / "admission.json", {})
        write(root / "allocation.json", {})
        write(root / "inputs/manifest.json", {"entries": [{"index": 0, "path": "image-2304-0.jpg", "sha256": "a" * 64, "decoded_rgb_sha256": "b" * 64}]})
        write(root / "preflight/qualification/module-resolution.json", {"all_patched_modules_verified": True})
        write(root / "progress.json", {"execution": "preflight_prepared", "attempts": [], "planned_arms": [{"seed": s, "cell": c, "status": "NOT_RUN"} for s, c in driver.ORDER],
                                       "admission_sha256": driver.sha(root / "admission.json"), "allocation_metadata_sha256": driver.sha(root / "allocation.json")})
        calls = []

        class FakePool:
            port = 23700
            def __init__(self, folder, source, cell, config, deadline, cleanup_deadline, owned_root):
                self.root, self.cell = folder, cell
                self.config = config
                if config["phase"] == "calibration":
                    self.assert_cleanup_offset = cleanup_deadline - deadline
                    assert abs(self.assert_cleanup_offset - 30) < 1e-6
                else:
                    assert abs((cleanup_deadline - deadline) - 240) < 1e-6
            def __enter__(self):
                self.root.mkdir(parents=True, exist_ok=False)
                calls.append(("deployment", self.cell, self.config["case"], self.config["repeats"]))
                return self
            def __exit__(self, *args):
                calls.append(("cleanup", self.cell))
            def healthy(self):
                pass

        class FakeRunner:
            def __init__(self, *args):
                self.main_code, self.end = code, time.monotonic() + 2500
            def command(self, argv, **kwargs):
                argv = list(map(str, argv))
                if argv[1] == "run":
                    phase = argv[argv.index("--phase") + 1]
                    out = Path(argv[argv.index("--output") + 1])
                    calls.append(("client", phase))
                    write(out / "run.json", {"status": "completed", "admitted_count": 24, "terminal_count": 24})
                elif argv[1] == "check-profile":
                    calls.append(("check-profile",))
                    write(Path(argv[argv.index("--output") + 1]), {"audit_verdict": "INCONCLUSIVE" if fail_profile else "PASS"})
                elif argv[1] == "freeze":
                    out = Path(argv[argv.index("--output") + 1])
                    calls.append(("freeze",))
                    write(out, {"audit_verdict": "PASS"})
                    write(root / "freeze-reviewed.json", {"sha256": "0" * 64 if bad_token else driver.sha(out), "verdict": "PASS"})
                else:
                    raise AssertionError(argv)

        args = type("Args", (), {"root": root, "main_code": code, "bundle": bundle, "admission": root / "admission.json", "allocation": root / "allocation.json"})()
        with patch.object(driver, "verify_contract", return_value=({}, {}, time.time() - 30, time.time() + 2700)), \
             patch.object(driver, "Runner", FakeRunner), patch.object(driver, "pool_class", return_value=FakePool), \
             patch.object(driver, "initial_gpu_idle"), \
             patch.dict("os.environ", {"EPD_SOURCE": "synthetic-readonly-source"}), \
             patch.object(driver, "LAST_DISPATCH", time.time() + 3600):
            try:
                driver.execute(args)
                error = None
            except ValueError as exception:
                error = exception
        return driver.load(root / "progress.json"), calls, error

    def test_all_fixed_arms_only_after_both_profiles_and_review(self):
        state, calls, error = self.run_synthetic()
        self.assertIsNone(error)
        self.assertEqual(state["execution"], "completed")
        self.assertEqual([(a["seed"], a["cell"]) for a in state["attempts"] if a["phase"] == "validation"], driver.ORDER)
        first_service = calls.index(("client", "service"))
        self.assertLess(calls.index(("freeze",)), first_service)
        self.assertEqual(sum(c == ("check-profile",) for c in calls[:first_service]), 2)
        self.assertTrue(all(c[2:] == ("N", 3) for c in calls if c[0] == "deployment"))

    def test_failed_profile_preserved_and_no_following_validation(self):
        state, calls, error = self.run_synthetic(fail_profile=True)
        self.assertIsNotNone(error)
        self.assertEqual(state["execution"], "failed_qualification")
        self.assertEqual(state["attempts"][0]["status"], "failed_qualification")
        self.assertEqual(len(state["attempts"]), 1)
        self.assertTrue(all(row["status"] == "NOT_RUN" for row in state["planned_arms"]))
        self.assertNotIn(("client", "service"), calls)

    def test_bad_review_token_preserves_profiles_without_validation(self):
        state, calls, error = self.run_synthetic(bad_token=True)
        self.assertIsNotNone(error)
        self.assertEqual(len(state["attempts"]), 2)
        self.assertTrue(all(row["status"] == "completed" for row in state["attempts"]))
        self.assertNotIn(("client", "service"), calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
