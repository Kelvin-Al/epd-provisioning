"""Synthetic migration integrity and actual controller-flow tests; CPU only."""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

CODE = Path(__file__).resolve().parents[1]
WORKSPACE = CODE.parents[1]
sys.path.insert(0, str(CODE / "harness"))
import driver
import resume


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(resume.encoded(value))


class Fixture:
    def __init__(self, root):
        self.root = root; self.source = root / "resume-source"; self.prepared = root / "prepared-v2"
        source_code = self.source / "code"
        paths = ["plan/authority.json", "plan/campaign-policy.json", "harness/runtime_adapter.py", "harness/runtime_hook.py", "harness/pool.py",
                 "harness/qualification.py", "harness/client_v2.py", "harness/wire_v2.py", "harness/pd_profile.py", "harness/ownership.py",
                 "validator/selection_audit_v2.py", "predictor/predict.py", "predictor/reduce_common.py", "predictor/reduce_empirical.py",
                 "predictor/rules-v1.json", "input-identities/profile-schedules-manifest.json"]
        for name in paths:
            target = source_code / name; target.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(CODE / name, target)
        old_driver = WORKSPACE / "private/frozen-code-r2/harness/driver.py"
        shutil.copyfile(old_driver, source_code / "harness/driver.py")
        entries = [{"path": p.relative_to(source_code).as_posix(), "bytes": p.stat().st_size, "sha256": resume.sha(p)} for p in source_code.rglob("*") if p.is_file()]
        put(source_code / "freeze-manifest.json", {"files": entries}); put(source_code / "execution/frozen-identities.json", {"base": "synthetic"})
        pp = self.source / "prepared-v2"; put(pp / "input-manifest.json", {"kind": "synthetic_static"})
        put(pp / "prepared-manifest.json", {"files": [{"path": "input-manifest.json", "sha256": resume.sha(pp / "input-manifest.json")}]})
        cleanup = {"execution": "completed", "children_reaped": True, "allocated_gpus_idle": True, "ec_directory_removed": True, "metrics_collector_stopped": True}
        attempts = []; common = []
        for w in resume.WORKLOADS:
            base = self.source / f"results/profiles/{w}/common"
            for cell in ("A", "B"):
                put(base / cell / "status.json", cleanup)
                attempts.append({"deployment": f"results/profiles/{w}/common/{cell}", "status": "completed", "config_id": "e1m1"})
            put(base / "common-profile.json", {"workload_id": w})
            common.append({"workload_id": w, "file": f"results/profiles/{w}/common/common-profile.json", "sha256": resume.sha(base / "common-profile.json")})
            put(base / "B/empirical-profile.json", {"workload_id": w, "config_id": "e1m1", "kind": "calibration_open_goodput", "uses_heldout_images": False})
        put(self.source / "results/common-index.json", {"kind": "common_baseline_only_index", "profiles": common})
        old_sha = resume.sha(old_driver); policy_sha = resume.sha(CODE / "plan/campaign-policy.json")
        put(self.source / "results/status.json", {"attempts": attempts, "allocation_id": "849407", "source_sha256": {"driver": old_sha}, "started_mono_ns": 0, "finished_mono_ns": 1_000_000_000})
        candidate = {"kind": "common_only_candidate_freeze", "validation_outcome_access": False, "empirical_candidate_probe_access": False,
            "source_program_sha256": resume.sha(CODE / "predictor/predict.py"), "rule_sha256": resume.sha(CODE / "predictor/rules-v1.json"),
            "static_input_manifest_sha256": resume.sha(pp / "input-manifest.json"), "complete_prepared_manifest_sha256": resume.sha(pp / "prepared-manifest.json"),
            "common_index_sha256": resume.sha(self.source / "results/common-index.json"), "workloads": [{"workload_id": w, "diagnostic_config": "e1m1"} for w in resume.WORKLOADS]}
        put(self.source / "results/candidate-freeze.json", candidate)
        put(self.source / "results/freezes/candidate-ready.json", {"stage": "candidate", "artifact": "results/candidate-freeze.json", "artifact_sha256": resume.sha(self.source / "results/candidate-freeze.json"), "driver_sha256": old_sha, "policy_sha256": policy_sha, "validation_started": False})
        put(self.source / "code-identity.json", {"code_manifest_sha256": resume.sha(source_code / "freeze-manifest.json"), "policy_sha256": policy_sha, "input_manifest_sha256": candidate["static_input_manifest_sha256"]})
        env = {"model_manifest": ["model"], "source_manifest": ["source"], "torch": "same", "vllm": "same", "cuda_runtime": "same", "model_repository": "same", "model_revision": "same", "gpu_count": 4, "cpu_affinity_count": 32, "gpus": [{"name": "NVIDIA H800"} for _ in range(4)]}
        runtime = {"audit_verdict": "PASS", "sif_sha256": "SIF", "runtime_manifest_sha256": "PATCH", "code_manifest_sha256": resume.sha(source_code / "freeze-manifest.json")}
        put(self.source / "qualification/preflight/environment.json", env)
        runtime["environment_sha256"] = resume.sha(self.source / "qualification/preflight/environment.json")
        put(self.source / "qualification/preflight/runtime.json", runtime)
        put(self.source / "execution/allocation.json", {"job_id": "849407", "runtime_qualification_sha256": resume.sha(self.source / "qualification/preflight/runtime.json")})
        old_status = resume.load(self.source / "results/status.json")
        old_status["source_sha256"]["runtime"] = resume.sha(self.source / "qualification/preflight/runtime.json")
        put(self.source / "results/status.json", old_status)
        put(self.source / "execution/prior-ledger.json", {"charged_reserved_gpu_hours": .25})
        self.manifest_path = root / "migration.json"; self.approval_path = root / "approval.json"
        self.manifest = resume.prepare(self.source, CODE, "a" * 64); put(self.manifest_path, self.manifest)
        self.approval = {"kind": resume.APPROVAL_KIND, "audit_verdict": "PASS", "resume_manifest_sha256": resume.sha(self.manifest_path),
            "ready_sha256": self.manifest["candidate_ready_sha256"], "artifact_sha256": self.manifest["candidate_sha256"],
            "resumed_driver_sha256": self.manifest["r3_driver_sha256"], "source_driver_sha256": old_sha, "source_allocation_id": "849407",
            "approved_before_allocation": True, "approved_before_empirical": True, "approved_utc": "2026-12-04T15:50:00Z", "prior_reserved_gpu_hours_minimum": 2.4833333333333334}
        put(self.approval_path, self.approval)
        shutil.copytree(pp, self.prepared)
        self.output = root / "results"; self.output.mkdir()
        allocation = root / "allocation.json"; put(allocation, {"start_utc": "2026-12-04T16:00:00Z"})
        ledger = root / "prior-ledger.json"; put(ledger, {"charged_reserved_gpu_hours": 2.4833333333333334})
        fresh = root / "fresh"; put(fresh / "environment.json", env); put(fresh / "runtime.json", runtime)
        args = SimpleNamespace(resume_source_root=self.source, resume_manifest=self.manifest_path, resume_manifest_sha256=resume.sha(self.manifest_path),
            resume_approval=self.approval_path, resume_approval_sha256=resume.sha(self.approval_path), allocation=allocation, allocation_id="NEW", prior_ledger=ledger, runtime_qualification=fresh / "runtime.json")
        cpu = {"allocated_logical_ids": list(range(100, 132)), "server_logical_ids": list(range(100, 130)), "client_logical_ids": [130, 131]}
        self.controller = SimpleNamespace(args=args, root=root, code=CODE, prepared=self.prepared, output=self.output, runtime=runtime, cpu=cpu,
            common=[], empirical=[], frozen_artifacts={}, state={}, save=Mock())

    def verify(self):
        return resume.verify(self.source, CODE, self.manifest_path, resume.sha(self.manifest_path), self.approval_path,
                             resume.sha(self.approval_path), "2026-12-04T16:00:00Z")


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.fixture = Fixture(Path(self.temp.name))

    def test_exact_import_keeps_prediction_and_ready_bytes_and_seeds_two_baselines(self):
        f = self.fixture; candidate = resume.install(f.controller)
        self.assertEqual(candidate.read_bytes(), (f.source / "results/candidate-freeze.json").read_bytes())
        self.assertEqual((f.output / "freezes/candidate-ready.json").read_bytes(), (f.source / "results/freezes/candidate-ready.json").read_bytes())
        self.assertFalse((f.source / "results/freezes/candidate-reviewed.json").exists())
        self.assertEqual(len(f.controller.empirical), 2); self.assertEqual(len(f.controller.common), 2)
        self.assertEqual(f.controller.state["approved_freezes"][0]["approval_context"], "r3_migrated_common_only")

    def test_approval_after_allocation_rejected(self):
        f = self.fixture; f.approval["approved_utc"] = "2026-12-04T16:01:00Z"; put(f.approval_path, f.approval)
        with self.assertRaises(ValueError): f.verify()

    def test_wrong_approval_source_driver_rejected(self):
        f = self.fixture; f.approval["source_driver_sha256"] = "0" * 64; put(f.approval_path, f.approval)
        with self.assertRaises(ValueError): f.verify()

    def test_source_leaf_change_rejected(self):
        f = self.fixture; (f.source / "results/candidate-freeze.json").write_bytes(b"changed")
        with self.assertRaises(ValueError): f.verify()

    def test_even_empty_heldout_stage_marker_rejected(self):
        f = self.fixture; (f.source / "results/validation").mkdir()
        with self.assertRaises(ValueError): f.verify()

    def test_original_R2_approval_cannot_be_backfilled(self):
        f = self.fixture; put(f.source / "results/freezes/candidate-reviewed.json", {"audit_verdict": "PASS"})
        with self.assertRaises(ValueError): f.verify()

    def test_previous_resource_cost_may_not_reset(self):
        f = self.fixture; put(f.controller.args.prior_ledger, {"charged_reserved_gpu_hours": 0})
        with self.assertRaises(ValueError): resume.install(f.controller)

    def test_model_revision_or_CPU_partition_change_rejected(self):
        f = self.fixture; p = f.controller.args.runtime_qualification.parent / "environment.json"; original = p.read_bytes()
        changed = resume.load(p); changed["model_revision"] = "changed"; put(p, changed)
        with self.assertRaises(ValueError): resume.install(f.controller)
        p.write_bytes(original); f.controller.cpu["client_logical_ids"] = [100, 101]
        with self.assertRaises(ValueError): resume.install(f.controller)

    def test_resume_budget_does_not_require_repeating_completed_common(self):
        now = driver.epoch("2026-12-04T16:00:00Z"); end = driver.epoch("2026-12-05T00:10:00Z")
        self.assertEqual(driver.execution_end(end, "2026-12-05T00:10:00Z", now=now, mandatory_remaining=resume.MANDATORY_SECONDS), end)
        with self.assertRaises(ValueError): driver.execution_end(end, "2026-12-05T00:10:00Z", now=now)

    def test_actual_main_skips_common_and_stops_at_new_allmethods_gate(self):
        f = self.fixture; c = object.__new__(driver.Controller); c.__dict__.update(f.controller.__dict__)
        c.resuming = True; c.deadline = time.monotonic() + 40000; c.policy = {"workloads": list(resume.WORKLOADS), "configuration_ids": list(driver.CONFIGS)}
        c.inputs_check = Mock(); c.common_workload = Mock(side_effect=AssertionError("common rerun forbidden")); calls = []
        def deployment(relative, workload, config, cap, setup, mode, action):
            calls.append((relative, config, cap)); return SimpleNamespace(workload_id=workload, config_id=config)
        c.deployment = deployment; c.empirical_reduce = lambda p: c.empirical.append({"workload_id": p.workload_id, "config_id": p.config_id, "file": "synthetic", "sha256": "s"})
        c.commands = SimpleNamespace(command=Mock())
        class StopBeforeHeldout(Exception): pass
        def review(name, artifact, mandatory_remaining):
            self.assertEqual(name, "all-methods"); self.assertEqual(len(c.empirical), 8)
            raise StopBeforeHeldout()
        c.review = review
        with self.assertRaises(StopBeforeHeldout): c.main()
        self.assertEqual(len(calls), 6); self.assertTrue(all(config != "e1m1" and cap == 300 for _, config, cap in calls))
        c.common_workload.assert_not_called()
        self.assertEqual(c.commands.command.call_args.args[0], "freeze-empirical")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ResumeTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
