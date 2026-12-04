"""Synthetic CPU contracts only; no calibration/validation observations."""
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import predict

WORKLOADS = ("frontend_png_o8", "decoder_jpeg_o64")


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")


class Fixture:
    def __init__(self, root):
        self.root = root
        self.prepared = root / "prepared"
        self.prepared.mkdir()
        dump(self.prepared / "input-manifest.json", {"files": []})
        self.entries = []
        for wi, workload in enumerate(WORKLOADS):
            entity = {"entity_id": "calibration-test", "payload_sha256": "p" * 64, "generation": {"max_tokens": 8 if wi == 0 else 64}}
            entity_file = self.prepared / f"entities/{workload}/calibration.jsonl"
            dump(entity_file, entity)
            directory = root / f"common/{workload}"
            directory.mkdir(parents=True)
            (directory / "proof.txt").write_text("synthetic source\n")
            self.pd_doc = {"workload_id": workload, "calibration_entities_sha256": predict.sha(entity_file), "source_sha256": {"proof.txt": predict.sha(directory / "proof.txt")}, "source_root_relative_to_common": ".", "PD_runtime": {"kv_cache_bytes": 8589934592, "chunk_tokens": 512, "max_model_len": 8192}, "levels": [{"per_pd_concurrency": 64, "duration_s": 20,
                "qualification": {k: True for k in ("capture_complete", "all3_simultaneous", "no_E_calls_during_measurement", "no_PD_physical_forward", "fixed_output_verified", "load_protocol_verified", "metrics_parseable", "backend_drain_verified", "cache_identity_verified", "role_route_verified", "window_verified")},
                "instances": [{"pd_instance": i, "completion_count": 200 if wi == 0 else 40, "backlog_observed": True, "input_tokens_verified": True,
                               "usage_known": True, "preemptions": 0, "cache_queries": 1000, "cache_hits": 1000} for i in (1, 2, 3)]}]}
            dump(directory / "pdprofile.json", self.pd_doc)
            profile = {"kind": "common_baseline_profile", "baseline_config_id": "e1m1", "workload_id": workload, "validation_outcome_access": False,
                       "deployment_directory": directory.relative_to(root).as_posix(), "static_input_manifest_sha256": predict.sha(self.prepared / "input-manifest.json"),
                       "calibration_entities_sha256": predict.sha(entity_file), "source_sha256": {"proof.txt": predict.sha(directory / "proof.txt"), "pdprofile.json": predict.sha(directory / "pdprofile.json")},
                       "qualification": {"complete": True, "issues": []}, "E": {"mean_demands_ms": {"media_pool": 120, "processor_slot": 10, "worker_slot": 50, "gpu": 30}},
                       "common_cold_backlog": {"sse_rps": 10}, "PD_profile_file": "pdprofile.json", "PD_profile_sha256": predict.sha(directory / "pdprofile.json"), "common_rate_artifact_sha256": "r" * 64}
            dump(directory / "common.json", profile)
            self.entries.append({"workload_id": workload, "file": (directory / "common.json").relative_to(root).as_posix(), "sha256": predict.sha(directory / "common.json")})
            dump(self.prepared / f"arrival-freeze-{workload}.json", {"common_rate_artifact_sha256": "r" * 64})
        dump(self.prepared / "prepared-manifest.json", {"files": []})
        self.index = root / "common-index.json"
        self.update_index()

    def update_index(self):
        for entry in self.entries:
            entry["sha256"] = predict.sha(self.root / entry["file"])
        dump(self.index, {"kind": "common_baseline_only_index", "profiles": self.entries})

    def update_PD(self, workload, fn):
        directory = self.root / f"common/{workload}"
        pd = predict.load(directory / "pdprofile.json")
        fn(pd)
        dump(directory / "pdprofile.json", pd)
        profile = predict.load(directory / "common.json")
        profile["PD_profile_sha256"] = predict.sha(directory / "pdprofile.json")
        profile["source_sha256"]["pdprofile.json"] = predict.sha(directory / "pdprofile.json")
        dump(directory / "common.json", profile)
        self.update_index()

    def candidate(self, name="candidate.json"):
        path = self.root / name
        predict.candidate(SimpleNamespace(campaign_root=self.root, index=self.index, prepared=self.prepared, output=path))
        return predict.load(path), path


class PredictorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.fixture = Fixture(Path(self.temp.name))

    def test_same_information_equivalence_and_PD_changes_ranking(self):
        result, _ = self.fixture.candidate()
        first, second = result["workloads"]
        self.assertEqual(first["same_information_classic_max_absolute_score_difference"], 0)
        self.assertEqual(first["methods"]["components_joint"]["recommended_config"], "e1m4")
        self.assertEqual(first["methods"]["X_only_joint"]["recommended_config"], "e1m1")
        self.assertEqual(second["methods"]["components_joint"]["recommended_config"], "e1m1")
        self.assertTrue(all(r["score_is_attainable_forecast"] is False for r in first["methods"]["components_joint"]["ranking"]))

    def test_numerical_ties_use_declared_configuration_order(self):
        rows = [{"config_id": "e2m1", "score": 10 + 5e-13}, {"config_id": "e1m1", "score": 10}, {"config_id": "e1m4", "score": 11}]
        ranked = predict.rank_with_tolerance(rows, "score", ["e1m1", "e1m4", "e2m1", "e2m4"])
        self.assertEqual([r["config_id"] for r in ranked], ["e1m4", "e1m1", "e2m1"])

    def test_PD_vision_forward_is_not_allowed(self):
        self.fixture.update_PD(WORKLOADS[0], lambda p: p["levels"][0]["qualification"].update(no_PD_physical_forward=False))
        result, _ = self.fixture.candidate()
        self.assertEqual(result["workloads"][0]["methods"]["components_joint"]["status"], "ABSTAIN")

    def test_C32_cannot_replace_missing_fixed_C64(self):
        self.fixture.update_PD(WORKLOADS[0], lambda p: p["levels"][0].update(per_pd_concurrency=32))
        result, _ = self.fixture.candidate()
        row = result["workloads"][0]
        self.assertEqual(row["methods"]["components_joint"]["status"], "ABSTAIN")
        self.assertIsNone(row["methods"]["components_joint"]["recommended_config"])
        self.assertEqual(row["diagnostic_config"], "e1m1")
        self.assertIn("fixed", row["diagnostic_fallback_reason"])

    def test_C32_higher_rate_not_selected(self):
        def add(p):
            level = copy.deepcopy(p["levels"][0]);level["per_pd_concurrency"] = 32
            for instance in level["instances"]:instance["completion_count"] = 20000
            p["levels"].append(level)
        self.fixture.update_PD(WORKLOADS[0], add)
        result, _ = self.fixture.candidate()
        self.assertEqual(result["workloads"][0]["PD_reference"]["per_pd_reference_rps"], 10)

    def test_PD_missing_protocol_evidence_causes_joint_abstention(self):
        self.fixture.update_PD(WORKLOADS[0], lambda p: p["levels"][0]["qualification"].update(load_protocol_verified=False))
        result, _ = self.fixture.candidate()
        self.assertTrue(all(m["status"] == "ABSTAIN" for m in result["workloads"][0]["methods"].values()))

    def test_zero_waiting_and_positive_preemption_are_retained_not_excluded(self):
        self.fixture.update_PD(WORKLOADS[0], lambda p: p["levels"][0]["instances"][0].update(backlog_observed=False, preemptions=7))
        result, _ = self.fixture.candidate()
        row = result["workloads"][0]
        self.assertEqual(row["methods"]["components_joint"]["status"], "conditional_recommendation")
        self.assertEqual(row["PD_reference"]["instance_load_observations"][0]["preemptions"], 7)

    def test_zero_PD_observation_kept_with_no_action_not_positive_imputation(self):
        def zero(p):
            for instance in p["levels"][0]["instances"]:
                instance["completion_count"] = 0
                instance["cache_queries"] = instance["cache_hits"] = 0
        self.fixture.update_PD(WORKLOADS[0], zero)
        result, _ = self.fixture.candidate()
        row = result["workloads"][0]
        self.assertEqual(row["PD_reference"]["per_pd_reference_rps"], 0)
        self.assertEqual(row["methods"]["components_joint"]["status"], "ABSTAIN")
        self.assertEqual([r["conditional_score_rps"] for r in row["methods"]["components_joint"]["ranking"]], [0, 0, 0, 0])
        self.assertIsNone(row["methods"]["components_joint"]["recommended_config"])

    def test_PD_wrong_KV_is_not_transferred(self):
        self.fixture.update_PD(WORKLOADS[0], lambda p: p["PD_runtime"].update(kv_cache_bytes=1073741824))
        result, _ = self.fixture.candidate()
        self.assertEqual(result["workloads"][0]["methods"]["components_joint"]["status"], "ABSTAIN")

    def test_PD_missing_raw_inventory_is_not_trusted(self):
        self.fixture.update_PD(WORKLOADS[0], lambda p: p.pop("source_sha256"))
        result, _ = self.fixture.candidate()
        self.assertEqual(result["workloads"][0]["methods"]["components_joint"]["status"], "ABSTAIN")

    def test_raw_common_source_tamper_rejected(self):
        (self.fixture.root / f"common/{WORKLOADS[0]}/proof.txt").write_text("mutated")
        with self.assertRaisesRegex(ValueError, "source changed"):
            self.fixture.candidate()

    def test_arrival_rate_binding_mismatch_rejected(self):
        dump(self.fixture.prepared / f"arrival-freeze-{WORKLOADS[0]}.json", {"common_rate_artifact_sha256": "wrong"})
        with self.assertRaisesRegex(ValueError, "rate"):
            self.fixture.candidate()

    def test_rate_uses_fixed_completion_window_not_drain(self):
        directory = self.fixture.root / "rate_phase"
        start = 100000000000
        dump(directory / "run.json", {"status": "completed", "workload_id": WORKLOADS[0], "duration_s": 20, "arrival_policy": "closed_loop", "start_mono_ns": start})
        rows = []
        for i, offset in enumerate((1, 20, 21)):
            rid = f"sel4-test-{i:06d}"
            rows += [{"event": "dispatch", "request_id": rid, "entity_id": "calibration-test", "payload_sha256": "p" * 64, "executed_payload_sha256": "p" * 64},
                     {"event": "result", "request_id": rid, "entity_id": "calibration-test", "actual_dispatch_mono_ns": start, "status": "success", "sse_done_marker": True,
                      "finish_reason": "length", "input_tokens": 100, "output_tokens": 8, "done_mono_ns": start + offset * 10**9}]
        (directory / "events.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
        out = self.fixture.root / "rate.json"
        predict.rate_from_backlog(SimpleNamespace(run_dir=directory, prepared=self.fixture.prepared, workload=WORKLOADS[0], output=out))
        result = predict.load(out)
        self.assertEqual(result["success_completion_count"], 1)
        self.assertEqual(result["workloads"][WORKLOADS[0]]["common_cold_baseline_sse_rps"], .05)

    def test_strong_empirical_can_choose_different_configuration_and_retains_zero(self):
        _, candidate = self.fixture.candidate()
        entries = []
        for workload in WORKLOADS:
            for config, count in (("e1m1", 30), ("e1m4", 60), ("e2m1", 90), ("e2m4", 0)):
                directory = self.fixture.root / f"empirical/{workload}/{config}"
                directory.mkdir(parents=True)
                (directory / "proof").write_text("synthetic")
                doc = {"kind": "calibration_open_goodput", "uses_heldout_images": False, "workload_id": workload, "config_id": config,
                       "qualified": True, "static_input_manifest_sha256": predict.sha(self.fixture.prepared / "input-manifest.json"),
                       "deployment_directory": directory.relative_to(self.fixture.root).as_posix(), "source_sha256": {"proof": predict.sha(directory / "proof")},
                       "windows": [{"load_id": label, "seconds": 30, "SLO_good_completion_count": count} for label in ("low", "high")]}
                dump(directory / "summary.json", doc)
                entries.append({"workload_id": workload, "config_id": config, "file": (directory / "summary.json").relative_to(self.fixture.root).as_posix(), "sha256": predict.sha(directory / "summary.json")})
        index = self.fixture.root / "empirical-index.json"
        dump(index, {"kind": "calibration_empirical_only_index", "profiles": entries})
        out = self.fixture.root / "all-methods.json"
        predict.empirical(SimpleNamespace(campaign_root=self.fixture.root, index=index, candidate=candidate, output=out))
        for row in predict.load(out)["workloads"]:
            self.assertEqual(row["recommended_config"], "e2m1")
            self.assertEqual(row["ranking"][-1]["mean_two_load_fixed_window_SLO_goodput_rps"], 0)


if __name__ == "__main__":
    unittest.main()
