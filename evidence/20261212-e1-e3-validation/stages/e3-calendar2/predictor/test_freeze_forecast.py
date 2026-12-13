"""Synthetic CPU tests only; no serving imports, sockets, model or GPU."""
import copy
from pathlib import Path
import tempfile
import types
import unittest

import freeze_forecast as f


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = value if isinstance(value, bytes) else f.encoded(value) + b"\n"
    path.write_bytes(raw)
    return f.digest(raw)


class Fixture:
    def __init__(self, root, stage="e2"):
        self.root, self.stage = root, stage
        self.prepared = root / "prepared"
        self.code = root / "code"
        self.runtime = {"audit_verdict": "PASS"}
        runtime_sha = write(root / "qualification/runtime.json", self.runtime)
        reducer_sha = write(self.code / "e2/reduce_profile.py", b"# synthetic source placeholder\n")
        for path in ("e3/single_pd_profile.py", "patch/harness/client_v2.py", "patch/harness/wire_v2.py", "patch/harness/runtime_hook.py"):
            write(self.code / path, b"# synthetic external source\n")
        self.entities = []
        self.features = {}
        for V in f.ANCHORS[stage]:
            self.entity(f"cal-{V}", V, "calibration_o8", 8, "calibration")
        target_values = (196, 2304, 6084) if stage == "e2" else (256, 1024)
        names = (("mixed_resolution_o8", 8), ("cold_mmmu_o64", 64)) if stage == "e2" else (("ColdMMMU_o64", 64), ("ColdMMMU_o192", 192))
        self.target_ids = {}
        for workload, output in names:
            ids = []
            for i, V in enumerate(target_values):
                key = f"{workload}-{i}"
                self.entity(key, V, workload, output, "heldout")
                ids.append(key)
            self.target_ids[workload] = ids
        # Same image bytes/SHA across all entities. Equal catalogue weighting
        # still retains each row and its distinct expected V in this fixture.
        write(self.prepared / "entities.jsonl", b"".join(f.encoded(row) + b"\n" for row in self.entities))
        heldout = [{"workload_id": name, "entity_ids": ids} for name, ids in self.target_ids.items()]
        plan = {"heldout": heldout if stage == "e2" else {"outputs": [64, 192], "source_entities_per_output": 2}, "PD_seed_manifests": []}
        for workload, _ in names:
            label = f"pd_calibration/{workload}/manifest.json"
            schedule_path = f"pd_calibration/{workload}/schedule.jsonl"
            schedule_sha = write(self.prepared / schedule_path, b'{"entity_id":"synthetic-cal"}\n')
            seed = {"entities_file": "entities.jsonl", "entities_sha256": f.digest((self.prepared / "entities.jsonl").read_bytes()),
                    "schedule_file": schedule_path, "schedule_sha256": schedule_sha}
            seed_sha = write(self.prepared / label, seed)
            plan["PD_seed_manifests"].append({"workload_id": workload, "path": label, "sha256": seed_sha})
        write(self.prepared / "input-plan.json", plan)
        inventory = []
        for path in sorted(self.prepared.rglob("*")):
            if path.is_file():
                inventory.append({"path": path.relative_to(self.prepared).as_posix(), "sha256": f.digest(path.read_bytes()), "bytes": path.stat().st_size})
        self.static_sha = write(self.prepared / "prepared-manifest.json", {"files": inventory})
        self.token_path = root / "plan/traffic.json"
        token = {"kind": "CPU_processor_traffic_feature_log", "actual_native_V_populated": False, "GPU_calls": 0,
                 "prepared_manifest_sha256": self.static_sha, "entities_sha256": f.digest((self.prepared / "entities.jsonl").read_bytes()), "entities": self.features}
        token_sha = write(self.token_path, token)
        self.index = {"stage": stage, "source_roots": {"code": "code", "runtime_identity": "qualification"},
                      "runtime_descriptor": {"file": "qualification/runtime.json", "sha256": runtime_sha},
                      "profiles": [], "PD_profiles": []}
        self.Bs = ("B1", "B4") if stage == "e2" else ("B1",)
        for B in self.Bs:
            dep = root / f"calibration/{B}"
            status_sha = write(dep / "status.json", {"execution": "completed"})
            config = {"calibration_only": True, "settings": {"model": "synthetic", "revision": "synthetic-immutable"}}
            config_sha = write(dep / "deployment-config.json", config)
            q_sha = write(dep / "source-qualification.json", {"audit_verdict": "PASS", "config_sha256": config_sha, "runtime_qualification_sha256": runtime_sha})
            for V in f.ANCHORS[stage]:
                entry = {"B": B, "anchor_V": V, "deployment_dir": f"calibration/{B}"}
                for phase in ("serial", "backlog"):
                    scalar = 1 if B == "B1" else .6
                    report = {"contract": stage, "phase": phase, "B": B, "anchor_expected_V": V, "actual_anchor_V": V,
                        "actual_native_V_histogram": {str(V): 24}, "layout": {"encoders": 1, "pd": 3},
                        "qualification": {"source_capture_protocol": "PASS", "capture_complete": True, "calibration_fit_eligible": True},
                        "normalized_lane_ms": {"media_pool": 2 + .0001*V, "processor": 3 + .0002*V, "worker_X": scalar*(8+.001*V+.00000001*V*V)},
                        "CUDA_elapsed_ms_per_image": 2 + .0005*V + .00000001*V*V,
                        "serial_api_mean_ms": 20 + .001*V + .00000002*V*V,
                        "completion_windows": {"primary": {"interval_s": [5, 35], "seconds": 30,
                            "SSE_success_DONE_count": 600 if B == "B1" else 900,
                            "SSE_success_DONE_rps": 20. if B == "B1" else 30.}},
                        "static_inputs_sha256": self.static_sha, "token_log_sha256": token_sha,
                        "runtime_identity": {"runtime_qualification_sha256": runtime_sha, "deployment_config_sha256": config_sha,
                                             "model": "synthetic", "revision": "synthetic-immutable"},
                        "encoder_only_interpretation": {"qualification": "INCONCLUSIVE", "PD_waiting_is_global_execution_gate": False},
                        "source_sha256": {"deployment/status.json": status_sha, "deployment/deployment-config.json": config_sha,
                                          "deployment/source-qualification.json": q_sha}, "analysis_source_sha256": reducer_sha}
                    label = f"profiles/{B}/V{V}/{phase}.json"
                    entry[f"{phase}_sha256"] = write(root / label, report)
                    entry[f"{phase}_file"] = label
                self.index["profiles"].append(entry)
            write(dep / "metrics.jsonl", b"{}\n")
        for workload, output in names:
            dep = root / "calibration/B1"
            run_label = f"pd/{workload}/level64/run.json"
            write(dep / run_label, {"start_mono_ns": 1_000_000_000, "cutoff_mono_ns": 31_000_000_000,
                                   "drain_deadline_mono_ns": 61_000_000_000, "duration_s": 30, "primary_interval_s": [10, 30]})
            source = {}
            for label in ("status.json", "deployment-config.json", "source-qualification.json", "metrics.jsonl", run_label):
                path = dep / label
                source[label] = {"sha256": f.digest(path.read_bytes()), "bytes": path.stat().st_size}
            external = {label: f.digest((self.code / path).read_bytes()) for label, path in {
                "helper": "e3/single_pd_profile.py", "client": "patch/harness/client_v2.py", "wire": "patch/harness/wire_v2.py", "runtime_hook": "patch/harness/runtime_hook.py"}.items()}
            report = {"kind": "single_PD_finite_empirical_reference", "workload_id": workload, "output_tokens": output,
                "duration_seconds": 30, "primary_interval_seconds": [10, 30], "primary_duration_seconds": 20,
                "primary_level": 64, "C32_replaces_primary": False, "runtime_qualification_sha256": runtime_sha,
                "primary_qualification": "PASS", "producer_source_verified": True, "producer_source_checks": {"complete": True},
                "primary_reference_rps": 80., "PD_runtime_settings": config["settings"], "source_sha256": source, "external_source_sha256": external,
                "levels": [{"level": 32, "qualification": "PASS", "qualified_reference_rps": 999.},
                           {"level": 64, "qualification": "PASS", "checks": {"complete": True}, "producer_source_checks": {"complete": True},
                            "duration_seconds": 30, "primary_interval_seconds": [10, 30],
                            "primary_completion_count": 1600, "primary_duration_seconds": 20, "qualified_reference_rps": 80., "raw_primary_completion_rps": 80.,
                            "preemptions": 1, "PD_backlog_observed": False}]}
            seed = f.json_object((self.prepared / f"pd_calibration/{workload}/manifest.json").read_bytes())
            report["input_identities"] = {"manifest": f.digest((self.prepared / f"pd_calibration/{workload}/manifest.json").read_bytes()),
                "entities": seed["entities_sha256"], "schedule": seed["schedule_sha256"], "client": external["client"], "wire": external["wire"]}
            label = f"calibration/B1/pd/{workload}/pd-reference.json"
            identity = write(root / label, report)
            self.index["PD_profiles"].append({"B": "shared", "workload_id": workload, "output_tokens": output,
                                               "deployment_dir": "calibration/B1", "file": label, "sha256": identity})
        self.index_path = root / "calibration-index.json"
        self.save_index()
        self.args = types.SimpleNamespace(stage=stage, campaign_root=root, calibration_index=self.index_path,
                                          prepared=self.prepared, token_log=self.token_path, output=root / "forecast.json")

    def entity(self, key, V, workload, output, split):
        raw = b"synthetic identical image bytes"
        label = f"images/{key}.jpg"
        write(self.prepared / label, raw)
        image_sha = f.digest(raw)
        payload_sha = f.digest(f"payload-{key}".encode())
        self.entities.append({"entity_id": key, "image_relative_path": label, "image_sha256": image_sha,
                              "payload_sha256": payload_sha, "generation": {"max_tokens": output}, "workload_id": workload, "source_split": split})
        self.features[key] = {"visual_tokens": V, "image_sha256": image_sha, "payload_sha256": payload_sha, "error": None}

    def save_index(self):
        write(self.index_path, self.index)

    def change_report(self, entry, phase, mutate):
        path = self.root / entry[f"{phase}_file"]
        report = f.json_object(path.read_bytes())
        mutate(report)
        entry[f"{phase}_sha256"] = write(path, report)
        self.save_index()

    def change_pd(self, mutate, ordinal=0):
        entry = self.index["PD_profiles"][ordinal]
        path = self.root / entry["file"]
        report = f.json_object(path.read_bytes())
        mutate(report)
        entry["sha256"] = write(path, report)
        self.save_index()


class TestFreeze(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_e2_positive_separate_B_and_classic(self):
        fixture = Fixture(self.root)
        result = f.freeze(fixture.args)
        self.assertEqual(result["status"], "frozen_conditional_forecasts", result["abstentions"])
        self.assertEqual(len(result["forecasts"]), 4)
        self.assertTrue(all(row["same_information_classic_exact_equal"] for row in result["forecasts"]))
        self.assertNotEqual(result["fit_models"]["B1"]["worker_X"], result["fit_models"]["B4"]["worker_X"])
        self.assertEqual(result["fit_models"]["B1"]["media_pool"]["raw_coefficients_abc"][2], 0)
        self.assertTrue(all("validation" not in label for label in result["source_sha256"] if label.startswith("calibration/")))

    def test_e3_materializer_shape_equal_E_different_outputs(self):
        fixture = Fixture(self.root, "e3")
        result = f.freeze(fixture.args)
        self.assertEqual(result["status"], "frozen_conditional_forecasts", result["abstentions"])
        self.assertEqual(result["kind"], "e3_frozen_joint_rates")
        self.assertEqual(result["static_prepared_manifest_sha256"], fixture.static_sha)
        self.assertEqual([row["output_tokens"] for row in result["outputs"]], [64, 192])
        rows = result["forecasts"]
        self.assertEqual(rows[0]["methods"]["full_lane"]["encoder_reference_rps_per_E"], rows[1]["methods"]["full_lane"]["encoder_reference_rps_per_E"])

    def test_source_mutation_abstains_no_partial_anchor_fit(self):
        fixture = Fixture(self.root)
        path = self.root / fixture.index["profiles"][0]["serial_file"]
        path.write_bytes(path.read_bytes() + b" ")
        result = f.freeze(fixture.args)
        self.assertEqual(result["fit_models"]["B1"], {})
        self.assertEqual(result["forecasts"][0]["methods"]["full_lane"]["conditional_hybrid"]["status"], "ABSTAIN")
        self.assertIsNone(result["forecasts"][0]["same_information_classic_exact_equal"])

    def test_PD_C32_never_rescues_unknown_C64(self):
        fixture = Fixture(self.root)
        fixture.change_pd(lambda row: row.update(primary_qualification="INCONCLUSIVE"))
        result = f.freeze(fixture.args)
        target = result["forecasts"][0]
        self.assertIsNotNone(target["methods"]["full_lane"]["encoder_reference_rps_per_E"])
        self.assertEqual(target["PD"]["status"], "ABSTAIN")
        self.assertEqual(target["methods"]["full_lane"]["conditional_hybrid"]["status"], "ABSTAIN")

    def test_PD_waiting_zero_preemptions_retained_not_gate(self):
        fixture = Fixture(self.root)
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["PD"]["status"], "source_qualified_finite_reference")
        self.assertEqual(result["forecasts"][0]["PD"]["levels"][1]["preemptions"], 1)

    def test_PD_raw_arithmetic_mismatch(self):
        fixture = Fixture(self.root)
        fixture.change_pd(lambda row: row.update(primary_reference_rps=999.))
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["PD"]["reason"], "PD_primary_arithmetic_mismatch")

    def test_PD_calibration_bank_mismatch(self):
        fixture = Fixture(self.root)
        fixture.change_pd(lambda row: row["input_identities"].update(manifest="0" * 64))
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["PD"]["reason"], "PD_calibration_bank_or_wire_identity_mismatch")

    def test_PD_settings_mismatch(self):
        fixture = Fixture(self.root)
        fixture.change_pd(lambda row: row.update(PD_runtime_settings={"model": "another-model"}))
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["PD"]["reason"], "PD_raw_config_qualification_binding")

    def test_PD_bool_count_is_not_one(self):
        fixture = Fixture(self.root)
        fixture.change_pd(lambda row: row["levels"][1].update(primary_completion_count=True))
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["PD"]["reason"], "PD_primary_count_or_duration_invalid")

    def test_PD_old_cold_twenty_second_report_not_reused(self):
        fixture = Fixture(self.root)
        fixture.change_pd(lambda row: row.update(duration_seconds=20, primary_interval_seconds=[0, 20]))
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["PD"]["reason"], "PD_frozen_warmup_primary_window_mismatch")

    def test_PD_raw_window_cannot_be_relabelled_by_summary(self):
        fixture = Fixture(self.root)
        entry = fixture.index["PD_profiles"][0]
        path = self.root / "calibration/B1/pd/mixed_resolution_o8/level64/run.json"
        run = f.json_object(path.read_bytes())
        run.update(duration_s=20, primary_interval_s=[0, 20], cutoff_mono_ns=21_000_000_000)
        identity = write(path, run)
        def relabel(row):
            row["source_sha256"]["pd/mixed_resolution_o8/level64/run.json"] = {"sha256": identity, "bytes": path.stat().st_size}
        fixture.change_pd(relabel)
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["PD"]["reason"], "PD_C64_raw_window_or_clock_mismatch")

    def test_PD_duplicate_reference_is_not_selected(self):
        fixture = Fixture(self.root)
        fixture.index["PD_profiles"].append(copy.deepcopy(fixture.index["PD_profiles"][0]))
        fixture.save_index()
        result = f.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")
        self.assertEqual(result["outputs"], [])

    def test_zero_PD_observation_no_positive_recommendation(self):
        fixture = Fixture(self.root, "e3")
        def zero(row):
            row["primary_reference_rps"] = 0.
            row["levels"][1].update(primary_completion_count=0, qualified_reference_rps=0., raw_primary_completion_rps=0.)
        fixture.change_pd(zero)
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["methods"]["full_lane"]["conditional_hybrid"]["recommended_split"], None)
        self.assertEqual([row["output_tokens"] for row in result["outputs"]], [192])

    def test_wrong_phase_no_heldout_fit(self):
        fixture = Fixture(self.root)
        fixture.change_report(fixture.index["profiles"][0], "backlog", lambda row: row.update(phase="heldout"))
        result = f.freeze(fixture.args)
        self.assertEqual(result["fit_models"]["B1"], {})

    def test_wrong_actual_V_not_fit(self):
        fixture = Fixture(self.root)
        fixture.change_report(fixture.index["profiles"][0], "backlog", lambda row: row.update(actual_anchor_V=100))
        result = f.freeze(fixture.args)
        self.assertEqual(result["fit_models"]["B1"], {})

    def test_incomplete_anchor_matrix_no_implicit_lookup(self):
        fixture = Fixture(self.root)
        fixture.index["profiles"].pop()
        fixture.save_index()
        result = f.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")

    def test_unknown_resource_not_zero(self):
        fixture = Fixture(self.root)
        fixture.change_report(fixture.index["profiles"][0], "backlog", lambda row: row["normalized_lane_ms"].update(media_pool=None))
        result = f.freeze(fixture.args)
        self.assertEqual(result["fit_models"]["B1"], {})

    def test_CPU_token_payload_mismatch(self):
        fixture = Fixture(self.root)
        log = f.json_object(fixture.token_path.read_bytes())
        log["entities"]["cal-1"]["payload_sha256"] = "0" * 64
        write(fixture.token_path, log)
        result = f.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")
        self.assertEqual(result["forecasts"], [])

    def test_missing_runtime_pin_no_forecast(self):
        fixture = Fixture(self.root)
        fixture.index["runtime_descriptor"]["sha256"] = "0" * 64
        fixture.save_index()
        result = f.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")
        self.assertEqual(result["forecasts"], [])

    def test_direct_runtime_descriptor_outcome_path_before_read(self):
        fixture = Fixture(self.root)
        identity = write(self.root / "validation/runtime.json", fixture.runtime)
        fixture.index["runtime_descriptor"] = {"file": "validation/runtime.json", "sha256": identity}
        fixture.save_index()
        result = f.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")
        self.assertNotIn("validation/runtime.json", result["source_sha256"])

    def test_result_path_firewall_before_read(self):
        fixture = Fixture(self.root)
        fixture.index["profiles"][0]["backlog_file"] = "validation/forbidden-result.json"
        fixture.save_index()
        result = f.freeze(fixture.args)
        self.assertEqual(result["fit_models"]["B1"], {})
        self.assertNotIn("validation/forbidden-result.json", result["source_sha256"])

    def test_nested_deployment_inventory_firewall_before_read(self):
        fixture = Fixture(self.root)
        path = self.root / "calibration/B1/heldout/forbidden-result.json"
        identity = write(path, {"forbidden": "outcome"})
        fixture.change_report(fixture.index["profiles"][0], "backlog", lambda row: row["source_sha256"].update({"deployment/heldout/forbidden-result.json": identity}))
        result = f.freeze(fixture.args)
        self.assertEqual(result["fit_models"]["B1"], {})
        self.assertNotIn("calibration/B1/heldout/forbidden-result.json", result["source_sha256"])

    def test_nested_PD_inventory_firewall_before_read(self):
        fixture = Fixture(self.root)
        path = self.root / "calibration/B1/heldout/forbidden-result.json"
        identity = write(path, {"forbidden": "outcome"})
        fixture.change_pd(lambda row: row["source_sha256"].update({"heldout/forbidden-result.json": {"sha256": identity, "bytes": path.stat().st_size}}))
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["PD"]["status"], "ABSTAIN")
        self.assertNotIn("calibration/B1/heldout/forbidden-result.json", result["source_sha256"])

    def test_nested_runtime_inventory_firewall_before_read(self):
        fixture = Fixture(self.root)
        path = self.root / "qualification/validation/forbidden-result.json"
        identity = write(path, {"forbidden": "outcome"})
        fixture.change_report(fixture.index["profiles"][0], "backlog", lambda row: row["source_sha256"].update({"runtime_identity/validation/forbidden-result.json": identity}))
        result = f.freeze(fixture.args)
        self.assertEqual(result["fit_models"]["B1"], {})
        self.assertNotIn("qualification/validation/forbidden-result.json", result["source_sha256"])

    def test_static_prepared_heldout_template_in_code_is_allowed(self):
        fixture = Fixture(self.root)
        path = self.root / "code/e3/prepared/heldout/templates/static.json"
        identity = write(path, {"static_input": True})
        fixture.change_report(fixture.index["profiles"][0], "backlog", lambda row: row["source_sha256"].update({"code/e3/prepared/heldout/templates/static.json": identity}))
        result = f.freeze(fixture.args)
        self.assertEqual(result["status"], "frozen_conditional_forecasts", result["abstentions"])

    def test_external_PD_helper_cannot_point_at_runtime_outcome(self):
        fixture = Fixture(self.root)
        path = self.root / "calibration/B1/heldout/forbidden.py"
        identity = write(path, b"# forbidden outcome\n")
        fixture.index["external_source_paths"] = {"helper": "calibration/B1/heldout/forbidden.py"}
        fixture.change_pd(lambda row: row["external_source_sha256"].update(helper=identity))
        result = f.freeze(fixture.args)
        self.assertEqual(result["forecasts"][0]["PD"]["status"], "ABSTAIN")
        self.assertNotIn("calibration/B1/heldout/forbidden.py", result["source_sha256"])

    def test_direct_response_same_layout_no_encoder_scaling(self):
        fixture = Fixture(self.root)
        result = f.freeze(fixture.args)
        direct = result["forecasts"][0]["methods"]["direct_calibration_response_polynomial"]
        self.assertAlmostEqual(direct["same_layout"]["response_prediction_rps"], 20.)
        self.assertEqual(direct["same_layout"]["split"], "1:3")
        self.assertIsNone(direct["encoder_reference_rps_per_E"])
        self.assertEqual(direct["conditional_hybrid"]["status"], "ABSTAIN")

    def test_zero_direct_response_abstains_only_baseline_no_anchor_drop(self):
        fixture = Fixture(self.root)
        fixture.change_report(fixture.index["profiles"][0], "backlog", lambda row: row["completion_windows"]["primary"].update(SSE_success_DONE_count=0, SSE_success_DONE_rps=0.))
        result = f.freeze(fixture.args)
        self.assertIn("worker_X", result["fit_models"]["B1"])
        self.assertNotIn("direct_response", result["fit_models"]["B1"])
        methods = result["forecasts"][0]["methods"]
        self.assertEqual(methods["direct_calibration_response_polynomial"]["status"], "ABSTAIN")
        self.assertEqual(methods["full_lane"]["conditional_hybrid"]["status"], "conditional_hybrid_prediction")

    def test_duplicate_SHA_keeps_entity_weights(self):
        fixture = Fixture(self.root)
        result = f.freeze(fixture.args)
        target = result["forecasts"][0]["workload"]
        self.assertEqual(target["entity_count"], 3)
        self.assertEqual(target["unique_wire_image_SHA_count"], 1)
        self.assertAlmostEqual(target["E_V"], (196 + 2304 + 6084) / 3)

    def test_max_of_means_not_mean_of_max(self):
        fits = {"media_pool": {"scaled_coefficients_abc": [1, 3, 0], "calibration_range": [1, 4096]},
                "processor": {"scaled_coefficients_abc": [4, -3, 0], "calibration_range": [1, 4096]},
                "worker_X": {"scaled_coefficients_abc": [.1, 0, 0], "calibration_range": [1, 4096]},
                "GPU": {"scaled_coefficients_abc": [.1, 0, 0], "calibration_range": [1, 4096]},
                "serial_API": {"scaled_coefficients_abc": [3, 0, 0], "calibration_range": [1, 4096]}}
        target = {"expected_V": [1, 4096], "workload_id": "w", "output_tokens": 8}
        row = f.forecasts(fits, [target], {}, "B1")[0]
        wanted = max(f.expectation(fits[key], target["expected_V"]) for key in ("media_pool", "processor", "worker_X"))
        self.assertEqual(row["methods"]["full_lane"]["expected_max_lane_ms"], wanted)
        self.assertNotEqual(wanted, ((4 - 3/4096) + 4) / 2)

    def test_nonpositive_point_no_clipping(self):
        fit = {"scaled_coefficients_abc": [-1, 1, 0], "calibration_range": [1, 4096]}
        with self.assertRaises(f.Invalid):
            f.expectation(fit, [1, 4096])

    def test_support_no_implicit_extrapolation(self):
        fit = {"scaled_coefficients_abc": [1, 1, 0], "calibration_range": [1, 4096]}
        with self.assertRaises(f.Invalid):
            f.expectation(fit, [5000])

    def test_safe_relative_paths_and_duplicate_JSON(self):
        for path in ("../outside", "/tmp/source", "C:/private/source", "a\\b", "a/../b"):
            with self.assertRaises(f.Invalid):
                f.safe_label(path)
        with self.assertRaises(f.Invalid):
            f.json_object(b'{"k":1,"k":2}')
        with self.assertRaises(f.Invalid):
            f.json_object(b'{"unknown_metadata":1e999}')

    def test_raw_and_scaled_coefficients_match(self):
        tokens = [1, 100, 1600, 4096, 7744]
        fit = f.fit_polynomial(tokens, [2 + .03*v + .00002*v*v for v in tokens], 2)
        a, b, c = fit["raw_coefficients_abc"]
        self.assertAlmostEqual(a, 2.)
        self.assertAlmostEqual(b, .03)
        self.assertAlmostEqual(c, .00002)
        self.assertAlmostEqual(f.expectation(fit, [196, 2304]), ((2 + .03*196 + .00002*196**2) + (2 + .03*2304 + .00002*2304**2)) / 2)

    def test_fresh_output_CLI_and_no_overwrite(self):
        fixture = Fixture(self.root)
        argv = ["--stage", "e2", "--campaign-root", str(self.root), "--prepared", str(fixture.prepared),
                "--calibration-index", str(fixture.index_path), "--token-log", str(fixture.token_path), "--output", str(self.root / "forecast.json")]
        self.assertEqual(f.main(argv), 0)
        with self.assertRaises(f.Invalid):
            f.main(argv)


if __name__ == "__main__":
    unittest.main(verbosity=2)
