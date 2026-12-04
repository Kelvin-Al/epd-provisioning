"""Synthetic-only independent freeze replay and mutation tests."""
import copy
import json
from pathlib import Path
import shutil
import sys
import unittest

import natural_freeze_review as review

CAMPAIGN = Path(__file__).resolve().parents[1]
NATURAL_CODE = CAMPAIGN / "natural_experiment"
sys.path.insert(0, str(NATURAL_CODE))
import predictor
import test_predictor_validator as fixture_module


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class FreezeReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture_module.NaturalTests.setUpClass()

    @classmethod
    def tearDownClass(cls):
        fixture_module.NaturalTests.tearDownClass()

    def setUp(self):
        self.fixture = fixture_module.NaturalTests(methodName="test_new_phase_URL_only_and_fixedpoint_complete")
        self.fixture.setUp()
        self.root = self.fixture.root
        shutil.copytree(self.fixture.input_dir, self.root / "inputs")
        source = self.root / "calibration/N1"
        target = self.root / "calibration/N4"
        shutil.copytree(source, target)
        def convert(value):
            if isinstance(value, dict):
                result = {key: convert(item) for key, item in value.items()}
                for key in ("pool_workers", "actual_pool_workers"):
                    if key in result:
                        result[key] = 4
                return result
            if isinstance(value, list):
                return [convert(item) for item in value]
            if isinstance(value, str):
                return value.replace("-N1-", "-N4-").replace('N1', 'N4')
            return value
        for path in target.rglob("*"):
            if path.suffix == ".json":
                write(path, convert(review.load(path)))
            elif path.suffix == ".jsonl":
                path.write_text("".join(json.dumps(convert(row)) + "\n" for row in review.rows(path)))
        config_sha = review.sha(target / "hook-config.json")
        for path in (target / "traces").glob("*.jsonl"):
            path.write_text("".join(json.dumps({**row, "config_sha256": config_sha}) + "\n" for row in review.rows(path)))
        for cell in ("N1", "N4"):
            folder = self.root / "calibration" / cell
            result = predictor.check_profile(folder, self.root / "inputs/manifest.json", CAMPAIGN / "harness/client.py")
            self.assertEqual(result["audit_verdict"], "PASS", result)
            write(folder / "qualification.json", result)
        self.freeze()
        write(self.root / "admission.json", {"input_manifest_sha256": review.sha(self.root / "inputs/manifest.json")})
        write(self.root / "progress.json", {"execution": "preflight_prepared", "admission_sha256": review.sha(self.root / "admission.json"),
                                             "attempts": [{"phase": "calibration", "cell": cell, "status": "completed"} for cell in ("N1", "N4")]})
        (self.root / "container.sha256").write_text(review.SIF_SHA)
        environment = review.load(CAMPAIGN / "qualification/expected-environment.json")
        environment.update(gpu_count=4, cpu_affinity_count=32, gpus=[{"name": "synthetic-H800"}] * 4)
        write(self.root / "preflight/qualification/environment.json", environment)
        write(self.root / "preflight/qualification/module-resolution.json", {"all_patched_modules_verified": True})

    def tearDown(self):
        self.fixture.tearDown()

    def freeze(self):
        write(self.root / "predictions/freeze.json", predictor.freeze(self.root))
        write(self.root / "freeze-ready.json", {"file": "predictions/freeze.json", "sha256": review.sha(self.root / "predictions/freeze.json"), "ready_utc": "2026-12-04T09:00:00Z"})

    def run_review(self):
        return review.review(self.root, CAMPAIGN, NATURAL_CODE)

    def test_full_raw_phase_and_point_replay(self):
        result = self.run_review()
        self.assertEqual(result["audit_verdict"], "PASS", result)
        self.assertEqual(set(result["cells"]), {"N1", "N4"})
        self.assertEqual(result["suggested_review_token"]["sha256"], review.sha(self.root / "predictions/freeze.json"))
        self.assertEqual(result["cells"]["N1"]["independent_reduction"]["SSE_success_completion_count"], 24)

    def test_prediction_mutation_with_refreshed_ready_is_rejected(self):
        path = self.root / "predictions/freeze.json"
        value = review.load(path)
        value["predictions"][0]["methods"]["fixed_point_components"]["rate_bound_rps"] += 1
        write(path, value)
        write(self.root / "freeze-ready.json", {"file": "predictions/freeze.json", "sha256": review.sha(path)})
        self.assertEqual(self.run_review()["audit_verdict"], "FAIL")

    def test_raw_mutation_cannot_be_hidden_in_saved_profile(self):
        path = self.root / "calibration/N1/profile-serial-2304/events.jsonl"
        path.write_bytes(path.read_bytes() + b'\n')
        result = self.run_review()
        self.assertEqual(result["audit_verdict"], "FAIL")
        self.assertIn("raw_source_identity", result["reason"])

    def test_missing_ready_or_started_validation_cannot_release_token(self):
        write(self.root / "freeze-ready.json", {"file": "predictions/freeze.json", "sha256": "0" * 64})
        self.assertNotIn("suggested_review_token", self.run_review())
        self.freeze()
        (self.root / "validation").mkdir()
        result = self.run_review()
        self.assertEqual(result["audit_verdict"], "FAIL")
        self.assertIn("validation_directory", result["reason"])

    def test_same_seed_bootstrap_independent_randbits_replay(self):
        samples = [{"resource_ms": {"media_pool": 20 + i, "processor_slot": 12 + i / 3,
                                    "worker_slot": 25 + (i % 5) * 7, "gpu": 2 + i / 20}} for i in range(24)]
        reduced = {"samples": samples, "resource_mean_ms": {name: review.mean([row["resource_ms"][name] for row in samples]) for name in review.RESOURCES},
                   "serial_native_ready_mean_ms": 50, "SSE_success_completion_rps": 0}
        authored = predictor.point_methods({"samples": samples, "placement": "N", "actual_visual_tokens": 2304, "pool_workers": 4,
                                            "serial_native_ready_mean_ms": 50, "backlog": {"SSE_success_completion_rps": 0}})
        replay = review.replay_methods(reduced, 4)
        review.compare_numbers(authored["fixed_point_components"]["conditional_request_bootstrap"], replay["bootstrap"])
        self.assertEqual(replay["SSE_reference"], 0)

    def test_failed_SSE_does_not_remove_modeled_E_actualV_requirement(self):
        folder = self.root / "calibration/N1"
        events = review.rows(folder / "profile-serial-2304/events.jsonl")
        next(row for row in events if row.get("event") == "result")["status"] = "failed"
        (folder / "profile-serial-2304/events.jsonl").write_text("".join(json.dumps(row) + "\n" for row in events))
        native = review.rows(folder / "epd-profile/native.jsonl")
        index = next(i for i, row in enumerate(native) if row.get("stage") == "tokens")
        del native[index]
        (folder / "epd-profile/native.jsonl").write_text("".join(json.dumps(row) + "\n" for row in native))
        profile = predictor.check_profile(folder, self.root / "inputs/manifest.json", CAMPAIGN / "harness/client.py")
        self.assertEqual(profile["audit_verdict"], "PASS")
        write(folder / "qualification.json", profile)
        self.freeze()
        result = self.run_review()
        self.assertNotEqual(result["audit_verdict"], "PASS")
        self.assertIn("modeled_serial_actual_V", result["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
