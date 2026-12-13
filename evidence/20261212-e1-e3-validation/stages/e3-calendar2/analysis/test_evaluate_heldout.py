"""Synthetic closed snapshots only; no real campaign outcomes or runtime."""
import copy
import json
from pathlib import Path
import tempfile
import types
import unittest

import evaluate_heldout as e


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = value if isinstance(value, bytes) else e.encoded(value) + b"\n"
    path.write_bytes(raw)
    return e.sha(raw)


class Fixture:
    def __init__(self, directory, stage="e2"):
        self.root = directory / "campaign"
        self.code = self.root / "code"
        self.stage = stage
        self.plan = {"module": stage.upper(), "inputs": stage + "/prepared", "settings": {"model": "synthetic", "revision": "fixed"},
                     "calibration_deployments": [{"id": "cal" + str(i)} for i in range(2 if stage == "e2" else 1)], "heldout_deployments": []}
        workloads = ("mixed_resolution_o8", "cold_mmmu_o64") if stage == "e2" else ("ColdMMMU_o64", "ColdMMMU_o192")
        for B in ((1, 4) if stage == "e2" else (1,)):
            for ne, npd in ((1, 3), (2, 2), (3, 1)):
                waves = []
                for output, workload in zip((8, 64) if stage == "e2" else (64, 192), workloads):
                    for load in (("service",) if stage == "e2" else ("low", "high")):
                        wave_id = workload if stage == "e2" else f"o{output}-{load}"
                        manifest = f"validation/shared/{workload}/service/manifest.json" if stage == "e2" else f"heldout/o{output}/{load}/manifest.json"
                        wave = {"id": wave_id, "workload_id": workload, "service_manifest": manifest}
                        if stage == "e3":
                            wave.update(load=load, output_tokens=output)
                        waves.append(wave)
                self.plan["heldout_deployments"].append({"id": f"{stage.upper()}/heldout/B{B}/{ne}e{npd}pd", "B": B, "config_id": f"e{ne}m4", "waves": waves})
        write(self.code / "plan/protocol.json", self.plan)
        self.reducer_sha = write(self.code / "e2/reduce_profile.py", b"# synthetic frozen reducer, never executed\n")
        self.token_sha = write(self.code / "plan/traffic-features.json", {"kind": "synthetic_fixture_only"})
        self.runtime_sha = write(self.root / "qualification/runtime.json", {"audit_verdict": "PASS"})
        self.prepared = self.code / self.plan["inputs"]
        self.entities_sha = write(self.prepared / "entities.jsonl", b'{"entity_id":"synthetic"}\n')
        self.cells = e.plan_cells(stage, self.plan)
        if stage == "e2":
            for cell in self.cells:
                self.manifest(self.prepared, cell)
        self.static_sha = self.inventory(self.prepared, "prepared-manifest.json")
        index_sha = write(self.root / "calibration-index.json", {"synthetic": True})
        forecasts = []
        for B in (("B1", "B4") if stage == "e2" else ("B1",)):
            for output, workload in zip((8, 64) if stage == "e2" else (64, 192), workloads):
                methods = {}
                for method, scores in {"full_lane": [20, 40, 25], "same_information_classic": [20, 40, 25],
                                       "worker_only": [18, 36, 25], "GPU_inverse": [30, 50, 25], "serial_inverse": [10, 20, 25]}.items():
                    best = max(scores)
                    selected = next(split for split, score in zip(e.SPLITS, scores) if best-score <= e.TOL)
                    methods[method] = {"conditional_hybrid": {"status": "conditional_hybrid_prediction", "recommended_split": selected,
                        "scores": [{"split": split, "conditional_response_reference_rps": score} for split, score in zip(e.SPLITS, scores)]}}
                methods["direct_calibration_response_polynomial"] = {"status": "conditional_same_layout_response_diagnostic",
                    "same_layout": {"split": "1:3", "response_prediction_rps": 19},
                    "conditional_hybrid": {"status": "ABSTAIN", "recommended_split": None, "scores": []}}
                forecasts.append({"B": B, "workload": {"workload_id": workload, "output_tokens": output}, "methods": methods})
        self.forecast = {"stage": stage, "kind": "e3_frozen_joint_rates" if stage == "e3" else "e2_frozen_forecast",
                         "static_prepared_manifest_sha256": self.static_sha, "source_sha256": {"calibration-index.json": index_sha}, "forecasts": forecasts}
        forecast_sha = write(self.root / "forecast.json", self.forecast)
        marker = {"forecast_sha256": forecast_sha, "source_freeze_commit": "a"*40, "heldout_deployments_started": 0}
        write(self.root / "forecast-frozen.json", marker)
        write(self.root / "forecast-publication-ack.json", {**marker, "public_commit": "b"*40})
        if stage == "e3":
            self.prepared_runtime = self.root / "runtime_inputs"
            write(self.prepared_runtime / "entities.jsonl", (self.prepared / "entities.jsonl").read_bytes())
            write(self.prepared_runtime / "prepared-manifest.json", (self.prepared / "prepared-manifest.json").read_bytes())
            for cell in self.cells:
                self.manifest(self.prepared_runtime, cell)
            self.input_sha = self.inventory(self.prepared_runtime, "runtime-inputs-manifest.json", forecast_sha256=forecast_sha)
            marker = {"forecast_sha256": forecast_sha, "source_freeze_commit": "a"*40, "heldout_deployments_started": 0,
                      "runtime_input_inventory_sha256": self.input_sha}
            write(self.root / "runtime-inputs-frozen.json", marker)
            write(self.root / "runtime-inputs-publication-ack.json", {**marker, "public_commit": "c"*40})
        else:
            self.prepared_runtime, self.input_sha = self.prepared, self.static_sha
        for cell in self.cells:
            ne = cell["encoders"]
            observed = {1: 18, 2: 37, 3: 22}[ne] if stage == "e2" else 9 if cell["load_id"] == "low" else {1: 18, 2: 37, 3: 22}[ne]
            seconds = 60 if stage == "e2" else 80
            run_label = cell["deployment_dir"] + "/" + cell["wave_id"] + "/service/run.json"
            run_sha = write(self.root / run_label, {"status": "completed"})
            manifest_sha = e.sha((self.prepared_runtime / cell["manifest"]).read_bytes())
            report = {"contract": stage, "phase": "heldout", "B": cell["B"], "workload_id": cell["workload_id"],
                "layout": {"encoders": ne, "pd": cell["pd"]}, "counts": {"actual_offered": 99999, "failed": 0, "unoffered_frozen_open_arrivals": 0},
                "completion_windows": {"primary": {"interval_s": [15, 75] if stage == "e2" else [20, 100], "seconds": seconds,
                    "SSE_success_DONE_count": observed*seconds, "SSE_success_DONE_rps": observed}},
                "latency_all_primary_offer_cohort": {"offered_TTFT_ms": {"p90": 123}, "TPOT_ms": {"p90": 17}},
                "SLO_reference": {"good": 1, "violation_or_unknown": 2, "violation_fraction": 2/3},
                "encoder_only_interpretation": {"qualification": "INCONCLUSIVE", "PD_waiting_max": 1},
                "qualification": {"source_capture_protocol": "PASS", "capture_complete": True},
                "manifest_sha256": manifest_sha, "static_inputs_sha256": self.static_sha, "input_inventory_sha256": self.input_sha,
                "token_log_sha256": self.token_sha, "analysis_source_sha256": self.reducer_sha,
                "runtime_identity": {"runtime_qualification_sha256": self.runtime_sha, "model": "synthetic", "revision": "fixed"},
                "source_sha256": {"deployment/" + cell["wave_id"] + "/service/run.json": run_sha}}
            write(self.root / cell["profile_file"], report)
        self.refresh_indexes()
        freeze_sha = self.inventory(self.code, "freeze.json")
        write(self.root / "source-identity.json", {"public_commit": "a"*40, "freeze_sha256": freeze_sha})
        write(self.root / "submission-receipt.json", {"public_source_commit": "a"*40})
        self.seal()
        self.args = types.SimpleNamespace(stage=stage, campaign_root=self.root, code_root=self.code, output=directory / "output.json")

    def manifest(self, root, cell):
        schedule = str(Path(cell["manifest"]).with_name("schedule.jsonl")).replace("\\", "/")
        schedule_sha = write(root / schedule, b'{"index":0,"entity_id":"synthetic"}\n')
        manifest = {"workload_id": cell["workload_id"], "duration_s": 90 if self.stage == "e2" else 120,
                    "primary_start_s": 15 if self.stage == "e2" else 20, "primary_end_s": 75 if self.stage == "e2" else 100,
                    "arrival_policy": "closed_loop" if self.stage == "e2" else "absolute_open_loop",
                    "entities_file": "entities.jsonl", "entities_sha256": self.entities_sha,
                    "schedule_file": schedule, "schedule_sha256": schedule_sha}
        if self.stage == "e3":
            manifest["offered_rate_rps"] = 10 if cell["load_id"] == "low" else 50
        write(root / cell["manifest"], manifest)

    def inventory(self, root, name, **fields):
        rows = [{"path": p.relative_to(root).as_posix(), "bytes": p.stat().st_size, "sha256": e.sha(p.read_bytes())}
                for p in sorted(root.rglob("*")) if p.is_file() and p != root/name]
        return write(root / name, {"files": rows, **fields})

    def refresh_indexes(self):
        full = []
        for name in dict.fromkeys(cell["closed_index_file"] for cell in self.cells):
            rows = []
            for cell in self.cells:
                if cell["closed_index_file"] != name or not (self.root / cell["profile_file"]).exists():
                    continue
                rows.append({"file": cell["profile_file"], "sha256": e.sha((self.root / cell["profile_file"]).read_bytes()),
                    "phase": "heldout", "B": cell["B"], "workload_id": cell["workload_id"], "deployment_dir": cell["deployment_dir"],
                    "run_dir": cell["wave_id"] + "/service", "manifest": cell["manifest"], "profile_id": cell["profile_file"].removeprefix("profiles/")})
            write(self.root / name, {"profiles": rows})
            full.extend(rows)
        write(self.root / "profile-index.json", {"profiles": full})

    def seal(self):
        rows = [{"path": p.relative_to(self.root).as_posix(), "bytes": p.stat().st_size, "sha256": e.sha(p.read_bytes())}
                for p in sorted(self.root.rglob("*")) if p.is_file() and not p.is_relative_to(self.code) and p.name != "capture-inventory.json"]
        write(self.root / "capture-inventory.json", {"files": rows, "source_commit": "a"*40})

    def change_report(self, ordinal, mutate):
        path = self.root / self.cells[ordinal]["profile_file"]
        value = e.document(path.read_bytes())
        mutate(value)
        write(path, value)
        self.refresh_indexes()
        self.seal()


class HeldoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.directory = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_e2_twelve_cells_full_classic_and_observed_oracle(self):
        f = Fixture(self.directory)
        result = e.evaluate(f.args)
        self.assertEqual(result["planned_cell_count"], 12)
        self.assertEqual(result["qualified_cell_count"], 12, [(x["cell_id"], x["issues"]) for x in result["cells"]])
        self.assertTrue(all(x["full_classic_exact_equal"] for x in result["groups"]))
        self.assertTrue(all(x["observed_oracle"]["observed_best_split"] == "2:2" for x in result["groups"]))
        self.assertEqual(result["scientific_verdict"], "INCONCLUSIVE")

    def test_native_incomplete_keeps_SSE_latency_and_SLO_no_oracle(self):
        f = Fixture(self.directory)
        f.change_report(0, lambda x: x["qualification"].update(source_capture_protocol="INCONCLUSIVE", capture_complete=False))
        result = e.evaluate(f.args)
        row = result["cells"][0]
        self.assertEqual(row["observed_primary_SSE_rps"], 18)
        self.assertEqual(row["raw_metrics"]["latency_all_primary_offer_cohort"]["TPOT_ms"]["p90"], 17)
        self.assertEqual(row["raw_metrics"]["SLO_reference"]["violation_or_unknown"], 2)
        self.assertIsNone(row["methods"]["full_lane"]["qualified_comparison"])
        self.assertEqual(sum(x["complete_oracle_available"] for x in result["groups"]), 3)

    def test_zero_observed_relative_undefined_absolute_retained(self):
        f = Fixture(self.directory)
        f.change_report(0, lambda x: x["completion_windows"]["primary"].update(SSE_success_DONE_count=0, SSE_success_DONE_rps=0))
        row = e.evaluate(f.args)["cells"][0]
        errors = row["methods"]["full_lane"]["qualified_comparison"]["response_prediction_gap"]
        self.assertEqual(errors["absolute_rps"], 20)
        self.assertIsNone(errors["signed_relative"])
        self.assertTrue(errors["observed_zero_denominator"])

    def test_missing_report_retained_twelve_no_partial_oracle(self):
        f = Fixture(self.directory)
        (f.root / f.cells[0]["profile_file"]).unlink()
        f.refresh_indexes(); f.seal()
        result = e.evaluate(f.args)
        self.assertEqual(len(result["cells"]), 12)
        self.assertIsNone(result["cells"][0]["observed_primary_SSE_rps"])
        self.assertFalse(result["groups"][0]["complete_oracle_available"])

    def test_missing_forecast_preserves_observations_no_predictions(self):
        f = Fixture(self.directory)
        (f.root / "forecast.json").unlink(); f.seal()
        result = e.evaluate(f.args)
        self.assertEqual(len(result["cells"]), 12)
        self.assertEqual(result["qualified_cell_count"], 0)
        self.assertEqual(result["cells"][0]["observed_primary_SSE_rps"], 18)
        self.assertIsNone(result["cells"][0]["methods"]["full_lane"]["frozen_reference_rps"])

    def test_unindexed_report_raw_only_never_fallback_to_final(self):
        f = Fixture(self.directory)
        (f.root / f.cells[0]["closed_index_file"]).unlink(); f.seal()
        row = e.evaluate(f.args)["cells"][0]
        self.assertEqual(row["observed_primary_SSE_rps"], 18)
        self.assertFalse(row["qualified_for_comparison"])

    def test_final_index_disagreement_not_ignored(self):
        f = Fixture(self.directory)
        path = f.root / "profile-index.json"
        value = e.document(path.read_bytes()); value["profiles"][0]["sha256"] = "0"*64
        write(path, value); f.seal()
        self.assertIn("final_index_disagrees_with_closed_index", e.evaluate(f.args)["cells"][0]["issues"])

    def test_missing_index_SHA_retains_sealed_raw_not_qualified(self):
        f = Fixture(self.directory)
        for label in (f.cells[0]["closed_index_file"], "profile-index.json"):
            path = f.root / label
            value = e.document(path.read_bytes()); value["profiles"][0].pop("sha256")
            write(path, value)
        f.seal()
        row = e.evaluate(f.args)["cells"][0]
        self.assertEqual(row["observed_primary_SSE_rps"], 18)
        self.assertFalse(row["qualified_for_comparison"])

    def test_all_observed_zero_oracle_regret_denominator_undefined(self):
        f = Fixture(self.directory)
        for i in range(12):
            f.change_report(i, lambda x: x["completion_windows"]["primary"].update(SSE_success_DONE_count=0, SSE_success_DONE_rps=0))
        group = e.evaluate(f.args)["groups"][0]
        self.assertEqual(group["observed_oracle"]["observed_best_primary_SSE_rps"], 0)
        self.assertEqual(group["methods"]["full_lane"]["absolute_regret_rps"], 0)
        self.assertIsNone(group["methods"]["full_lane"]["relative_regret"])

    def test_direct_response_only_one_layout_no_ranking(self):
        f = Fixture(self.directory)
        result = e.evaluate(f.args)
        values = [row["methods"]["direct_calibration_response_polynomial"] for row in result["cells"]]
        self.assertEqual(sum(x["frozen_reference_rps"] is not None for x in values), 4)
        self.assertTrue(all(x["frozen_recommended_split"] is None for x in values))

    def test_e3_load_cap_frozen_lambda_not_observed_offered_rate(self):
        f = Fixture(self.directory, "e3")
        result = e.evaluate(f.args)
        self.assertEqual(result["qualified_cell_count"], 12, result["global_issues"])
        row = next(x for x in result["cells"] if x["split"] == "2:2" and x["load_id"] == "low")
        method = row["methods"]["full_lane"]
        self.assertEqual((method["frozen_reference_rps"], method["response_prediction_rps"]), (40, 10))
        self.assertTrue(method["reference_above_frozen_arrival_rate"])
        self.assertEqual(method["qualified_comparison"]["uncapped_reference_gap"]["signed_rps"], 31)
        self.assertEqual(method["qualified_comparison"]["response_prediction_gap"]["signed_rps"], 1)
        group = next(x for x in result["groups"] if x["load_id"] == "low")
        self.assertEqual(group["observed_oracle"]["observed_best_split"], "1:3")
        self.assertEqual(group["methods"]["full_lane"]["frozen_recommended_split"], "2:2")
        self.assertTrue(group["methods"]["full_lane"]["recommendation_matches_observed_best"])

    def test_e3_incomplete_open_arrivals_unqualified_not_zero(self):
        f = Fixture(self.directory, "e3")
        f.change_report(0, lambda x: x["counts"].update(unoffered_frozen_open_arrivals=1))
        row = e.evaluate(f.args)["cells"][0]
        self.assertEqual(row["observed_primary_SSE_rps"], 9)
        self.assertFalse(row["qualified_for_comparison"])

    def test_CODE_tamper_refused(self):
        f = Fixture(self.directory)
        (f.code / "e2/reduce_profile.py").write_bytes(b"changed source")
        with self.assertRaises(e.Invalid):
            e.evaluate(f.args)

    def test_unused_runtime_leaf_tamper_refused(self):
        f = Fixture(self.directory)
        log = f.root / "runtime-unconsumed.log"
        write(log, b"original unconsumed runtime log\n")
        f.seal()
        log.write_bytes(b"changed unconsumed runtime log\n")
        with self.assertRaises(e.Invalid):
            e.evaluate(f.args)

    def test_no_actual_request_replicates_or_SLO_selection_claim(self):
        f = Fixture(self.directory)
        result = e.evaluate(f.args)
        self.assertTrue(all(value["no_SLO_selection_accuracy_claim"] for group in result["groups"] for value in group["methods"].values()))
        self.assertEqual(result["descriptive_error_means"]["full_lane"]["response_prediction_gap"]["qualified_cell_count"], 12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
