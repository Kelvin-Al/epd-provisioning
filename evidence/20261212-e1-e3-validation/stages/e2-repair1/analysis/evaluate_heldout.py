"""CPU-only E2/E3 heldout accounting over an explicit twelve-cell frozen plan.

No network, model, GPU, fitting, result globbing, or SLO-safe prediction.
The caller must first verify the closed archive and physically reconstruct CODE.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat


VERSION = "heldout-accounting-1.0.0"
METHODS = ("full_lane", "same_information_classic", "worker_only", "GPU_inverse", "serial_inverse", "direct_calibration_response_polynomial")
SPLITS = ("1:3", "2:2", "3:1")
TOL = 1e-12


class Invalid(ValueError):
    pass


def require(value, reason):
    if not value:
        raise Invalid(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def number(value, positive=False):
    try:
        return type(value) in (int, float) and math.isfinite(value) and (value > 0 if positive else value >= 0)
    except OverflowError:
        return False


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def document(raw):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            require(key not in out, "duplicate_JSON_key")
            out[key] = value
        return out
    def real(text):
        value = float(text)
        require(math.isfinite(value), "nonfinite_JSON")
        return value
    value = json.loads(raw, object_pairs_hook=unique, parse_float=real,
                       parse_constant=lambda _: (_ for _ in ()).throw(Invalid("nonfinite_JSON")))
    require(isinstance(value, dict), "JSON_object_required")
    return value


def label(value):
    require(isinstance(value, str) and value and "\\" not in value and ":" not in value, "unsafe_relative_source")
    path = PurePosixPath(value)
    require(not path.is_absolute() and path.as_posix() == value and not any(x in (".", "..") for x in path.parts), "unsafe_relative_source")
    return path


def regular(root, relative):
    path = root
    for part in label(relative).parts:
        path = path / part
        info = path.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not (getattr(info, "st_file_attributes", 0) & 0x400), "source_alias_forbidden")
    require(path.is_file() and path.resolve().is_relative_to(root), "source_not_owned_regular")
    return path


class Inputs:
    def __init__(self, root, code):
        self.root, self.code = Path(root).resolve(strict=True), Path(code).resolve(strict=True)
        require(self.code.is_relative_to(self.root), "CODE_must_be_reconstructed_inside_campaign_root")
        self.sources = {}
        self.capture_files = None
        self.code_files = None
        inventory = document(self.read(self.root / "capture-inventory.json", unbound=True))
        self.capture_files = self.inventory(inventory)
        identity = self.doc(self.root / "source-identity.json")
        submission = self.doc(self.root / "submission-receipt.json")
        require(re.fullmatch(r"[0-9a-f]{40}", identity.get("public_commit", "")) is not None
                and identity["public_commit"] == submission.get("public_source_commit") == inventory.get("source_commit"), "closed_source_commit_binding")
        self.source_commit = identity["public_commit"]
        # A closed snapshot is one evidence unit. Verify even unused logs and
        # partial artifacts, not only the leaves consumed by scoring below.
        for relative in self.capture_files:
            self.read(self.root / relative)
        freeze = self.doc(self.code / "freeze.json", identity["freeze_sha256"], unbound=True)
        self.code_files = self.inventory(freeze)
        for relative in self.code_files:
            self.read(self.code / relative)

    @staticmethod
    def inventory(value):
        rows = value.get("files")
        require(isinstance(rows, list) and rows, "empty_source_inventory")
        out = {}
        for row in rows:
            relative = label(row["path"]).as_posix()
            require(relative not in out and type(row.get("bytes")) is int and row["bytes"] >= 0
                    and isinstance(row.get("sha256"), str) and re.fullmatch(r"[0-9a-f]{64}", row["sha256"]), "duplicate_or_malformed_source_inventory")
            out[relative] = row
        return out

    def read(self, file, expected=None, unbound=False):
        file = Path(file).absolute()
        require(file.is_relative_to(self.root), "source_outside_campaign_root")
        relative = file.relative_to(self.root).as_posix()
        path = regular(self.root, relative)
        before = path.stat()
        raw = path.read_bytes()
        after = path.stat()
        require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), "source_changed_during_read")
        digest = sha(raw)
        if not unbound:
            if file.is_relative_to(self.code):
                require(self.code_files is not None, "CODE_inventory_not_ready")
                row = self.code_files.get(file.relative_to(self.code).as_posix())
            else:
                require(self.capture_files is not None, "capture_inventory_not_ready")
                row = self.capture_files.get(relative)
            require(row is not None and row["sha256"] == digest and row["bytes"] == len(raw), "sealed_source_SHA_or_size_mismatch")
        if expected is not None:
            require(digest == expected, "explicit_source_SHA_mismatch")
        require(relative not in self.sources or self.sources[relative] == digest, "source_changed_between_reads")
        self.sources[relative] = digest
        return raw

    def doc(self, file, expected=None, unbound=False):
        return document(self.read(file, expected, unbound))

    def final_recheck(self):
        for relative, digest in list(self.sources.items()):
            self.read(self.root / relative, digest, unbound=relative in ("capture-inventory.json", self.code.relative_to(self.root).as_posix() + "/freeze.json"))


def gap(predicted, observed):
    if not number(predicted) or not number(observed):
        return None
    difference = predicted - observed
    return {"signed_rps": difference, "absolute_rps": abs(difference),
            "signed_relative": difference / observed if observed > 0 else None,
            "absolute_relative": abs(difference) / observed if observed > 0 else None,
            "observed_zero_denominator": observed == 0}


def plan_cells(stage, plan):
    require(plan.get("module") == stage.upper(), "plan_stage_mismatch")
    deployments = plan.get("heldout_deployments")
    require(isinstance(deployments, list), "heldout_plan_missing")
    cells, seen = [], set()
    offset = len(plan.get("calibration_deployments", []))
    for ordinal, deployment in enumerate(deployments):
        identifier = label(deployment["id"]).as_posix()
        parts = identifier.split("/")
        require(type(deployment.get("B")) is int and deployment["B"] in ((1, 4) if stage == "e2" else (1,)), "unexpected_batch_setting")
        require(len(parts) == 4 and parts[:2] == [stage.upper(), "heldout"] and parts[2] == "B" + str(deployment["B"])
                and re.fullmatch(r"([123])e([123])pd", parts[3]), "unexpected_planned_deployment")
        match = re.fullmatch(r"([123])e([123])pd", parts[3])
        ne, npd = map(int, match.groups())
        require(ne + npd == 4 and deployment["config_id"] == f"e{ne}m4", "planned_split_config_mismatch")
        for wave in deployment["waves"]:
            wave_id = label(wave["id"]).as_posix()
            require("/" not in wave_id, "wave_ID_must_be_single_component")
            key = (parts[2], wave["workload_id"], wave.get("load", "service"), f"{ne}:{npd}")
            require(key not in seen, "duplicate_planned_heldout_cell")
            seen.add(key)
            cells.append({"cell_id": identifier + "/" + wave_id, "deployment_dir": identifier,
                "B": parts[2], "split": f"{ne}:{npd}", "encoders": ne, "pd": npd,
                "workload_id": wave["workload_id"], "load_id": wave.get("load", "service"),
                "wave_id": wave_id, "manifest": label(wave["service_manifest"]).as_posix(),
                "profile_file": "profiles/" + identifier + "/" + wave_id + ".json",
                "closed_index_file": f"closed-index/heldout-{offset + ordinal}.json"})
    require(len(cells) == 12 and len({row["deployment_dir"] for row in cells}) == (6 if stage == "e2" else 3), "planned_twelve_cell_matrix_required")
    groups = {}
    for cell in cells:
        groups.setdefault((cell["B"], cell["workload_id"], cell["load_id"]), []).append(cell["split"])
    require(len(groups) == 4 and all(set(value) == set(SPLITS) and len(value) == 3 for value in groups.values()), "incomplete_planned_three_split_groups")
    return cells


def profile_map(value):
    rows = value.get("profiles")
    require(isinstance(rows, list), "profile_index_list_missing")
    out = {}
    for row in rows:
        relative = label(row["file"]).as_posix()
        require(relative not in out, "duplicate_profile_index_entry")
        out[relative] = row
    return out


def forecast_context(inputs, stage):
    issues = []
    try:
        marker = inputs.doc(inputs.root / "forecast-frozen.json")
        raw = inputs.read(inputs.root / "forecast.json", marker["forecast_sha256"])
        forecast = document(raw)
        require(forecast.get("stage") == stage and marker.get("source_freeze_commit") == inputs.source_commit
                and marker.get("heldout_deployments_started") == 0, "forecast_stage_or_source_binding")
        ack = inputs.doc(inputs.root / "forecast-publication-ack.json")
        require(all(ack.get(key) == value for key, value in marker.items()) and re.fullmatch(r"[0-9a-f]{40}", ack.get("public_commit", "")), "forecast_publication_ACK_binding")
        require(isinstance(forecast.get("source_sha256"), dict) and forecast["source_sha256"], "forecast_source_inventory_missing")
        for relative, digest in forecast["source_sha256"].items():
            inputs.read(inputs.root / label(relative), digest)
        lookup = {}
        for row in forecast.get("forecasts", []):
            require(isinstance(row, dict) and isinstance(row.get("workload"), dict) and isinstance(row.get("methods"), dict), "malformed_frozen_forecast_row")
            key = (row["B"], row["workload"]["workload_id"])
            require(key not in lookup, "duplicate_frozen_forecast_workload")
            lookup[key] = row
        return forecast, lookup, True, issues
    except (Invalid, KeyError, TypeError, ValueError, OSError) as error:
        issues.append(str(error) if isinstance(error, Invalid) else type(error).__name__)
        return {}, {}, False, issues


def input_context(inputs, stage, plan, forecast):
    prepared = inputs.code / label(plan["inputs"]) if stage == "e2" else inputs.root / "runtime_inputs"
    static_sha = sha(inputs.read(inputs.code / label(plan["inputs"]) / "prepared-manifest.json"))
    if forecast:
        require(forecast.get("static_prepared_manifest_sha256") == static_sha, "forecast_static_input_identity")
    inventory_file = prepared / ("prepared-manifest.json" if stage == "e2" else "runtime-inputs-manifest.json")
    inventory = inputs.doc(inventory_file)
    inventory_sha = inputs.sources[inventory_file.relative_to(inputs.root).as_posix()]
    entries = Inputs.inventory(inventory)
    for relative, row in entries.items():
        inputs.read(prepared / relative, row["sha256"])
    if stage == "e3":
        marker = inputs.doc(inputs.root / "runtime-inputs-frozen.json")
        ack = inputs.doc(inputs.root / "runtime-inputs-publication-ack.json")
        forecast_sha = inputs.sources.get("forecast.json")
        require(marker.get("runtime_input_inventory_sha256") == inventory_sha
                and marker.get("forecast_sha256") == inventory.get("forecast_sha256") == forecast_sha
                and marker.get("source_freeze_commit") == inputs.source_commit and marker.get("heldout_deployments_started") == 0
                and all(ack.get(key) == value for key, value in marker.items())
                and re.fullmatch(r"[0-9a-f]{40}", ack.get("public_commit", "")), "dynamic_input_publication_binding")
    return prepared, entries, static_sha, inventory_sha


def method_reference(forecast_row, method, split):
    value = forecast_row.get("methods", {}).get(method, {})
    if not isinstance(value, dict):
        value = {}
    if method == "direct_calibration_response_polynomial":
        same = value.get("same_layout", {})
        if not isinstance(same, dict):
            same = {}
        rate = same.get("response_prediction_rps") if value.get("status") == "conditional_same_layout_response_diagnostic" and split == same.get("split") == "1:3" else None
        return rate if number(rate) else None, None, "same_layout_finite_response_diagnostic_not_encoder_capacity"
    hybrid = value.get("conditional_hybrid", {})
    if not isinstance(hybrid, dict):
        hybrid = {}
    scores = hybrid.get("scores", [])
    if not isinstance(scores, list):
        scores = []
    complete = (len(scores) == 3 and all(isinstance(row, dict) for row in scores) and {row.get("split") for row in scores} == set(SPLITS)
                and all(number(row.get("conditional_response_reference_rps")) for row in scores))
    rows = [row for row in scores if isinstance(row, dict) and row.get("split") == split]
    rate = rows[0].get("conditional_response_reference_rps") if len(rows) == 1 else None
    if not complete or hybrid.get("status") != "conditional_hybrid_prediction" or not number(rate):
        rate = None
    recommendation = hybrid.get("recommended_split")
    return rate, recommendation if complete and hybrid.get("status") == "conditional_hybrid_prediction" and recommendation in SPLITS else None, "conditional_empirical_hybrid_not_strict_capacity_or_SLO_forecast"


def evaluate_cell(inputs, stage, plan, cell, index, final_index, forecast_row, forecast_ok, prepared_context, common_issues):
    row = {**cell, "observation_status": "NOT_RUN", "qualified_for_comparison": False,
           "issues": list(common_issues), "raw_metrics": None, "methods": {}}
    expected = cell["profile_file"]
    entry = index.get(expected) if index is not None else None
    attempt_labels = [cell["deployment_dir"] + "/" + cell["wave_id"] + "/" + suffix
                      for suffix in ("service-attempt.json", "service-client.log", "service/run.json", "service/events.jsonl")]
    row["attempted"] = expected in inputs.capture_files or entry is not None or any(value in inputs.capture_files for value in attempt_labels)
    if entry is None:
        row["issues"].append("missing_authoritative_closed_index_entry")
    else:
        expected_fields = {"file": expected, "phase": "heldout", "B": cell["B"], "workload_id": cell["workload_id"],
            "deployment_dir": cell["deployment_dir"], "run_dir": cell["wave_id"] + "/service", "manifest": cell["manifest"],
            "profile_id": expected.removeprefix("profiles/")}
        if any(entry.get(key) != value for key, value in expected_fields.items()):
            row["issues"].append("closed_index_cell_identity_mismatch")
        if not isinstance(entry.get("sha256"), str) or re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) is None:
            row["issues"].append("closed_index_SHA_missing_or_malformed")
        if final_index is not None and final_index.get(expected) != entry:
            row["issues"].append("final_index_disagrees_with_closed_index")
    prepared = None
    manifest = {}
    static_sha = inventory_sha = None
    if prepared_context is not None:
        prepared, entries, static_sha, inventory_sha = prepared_context
        try:
            identity = entries[cell["manifest"]]
            manifest = inputs.doc(prepared / cell["manifest"], identity["sha256"])
            require(manifest.get("workload_id") == cell["workload_id"], "manifest_workload_mismatch")
            clock = (90, 15, 75, "closed_loop") if stage == "e2" else (120, 20, 100, "absolute_open_loop")
            require(tuple(manifest.get(key) for key in ("duration_s", "primary_start_s", "primary_end_s", "arrival_policy")) == clock, "heldout_manifest_clock_or_policy_mismatch")
            for key in ("entities", "schedule"):
                source = manifest[key + "_file"]
                require(source in entries and entries[source]["sha256"] == manifest[key + "_sha256"], "manifest_input_inventory_binding")
                inputs.read(prepared / label(source), manifest[key + "_sha256"])
        except (Invalid, KeyError, TypeError, ValueError, OSError) as error:
            row["issues"].append(str(error) if isinstance(error, Invalid) else type(error).__name__)
            manifest = {}
    rate = manifest.get("offered_rate_rps") if stage == "e3" else None
    if stage == "e3" and not number(rate, True):
        row["issues"].append("frozen_arrival_rate_unknown")
        rate = None
    row["frozen_arrival_rate_rps"] = rate
    observed = None
    try:
        # The closed archive pins bytes even when an index is incomplete/wrong.
        # Retain those arithmetic observations; an index disagreement cannot
        # qualify a comparison and cannot silently erase the sealed metrics.
        report = inputs.doc(inputs.root / expected)
        row["profile_sha256"] = inputs.sources[expected]
        if entry is not None and entry.get("sha256") != row["profile_sha256"]:
            row["issues"].append("closed_index_report_SHA_mismatch")
        row["observation_status"] = "OBSERVED_UNQUALIFIED"
        row["raw_metrics"] = {key: report.get(key) for key in ("counts", "completion_windows", "latency_all_primary_offer_cohort", "SLO_reference", "native_E_ready", "physical_forward_histograms", "encoder_only_interpretation", "qualification")}
        primary = report.get("completion_windows", {}).get("primary", {})
        count, seconds, raw_rate = primary.get("SSE_success_DONE_count"), primary.get("seconds"), primary.get("SSE_success_DONE_rps")
        expected_interval = [15, 75] if stage == "e2" else [20, 100]
        require(type(count) is int and count >= 0 and seconds == expected_interval[1] - expected_interval[0]
                and primary.get("interval_s") == expected_interval and number(raw_rate) and raw_rate == count / seconds, "primary_SSE_arithmetic_or_window_unknown")
        observed = raw_rate
        require(report.get("contract") == stage and report.get("phase") == "heldout" and report.get("B") == cell["B"]
                and report.get("workload_id") == cell["workload_id"], "reduced_report_cell_identity_mismatch")
        require(report.get("layout") == {"encoders": cell["encoders"], "pd": cell["pd"]}, "report_layout_mismatch")
        require(manifest and report.get("manifest_sha256") == sha(inputs.read(prepared / cell["manifest"]))
                and report.get("static_inputs_sha256") == static_sha and report.get("input_inventory_sha256") == inventory_sha, "report_frozen_input_binding")
        token_sha = sha(inputs.read(inputs.code / "plan/traffic-features.json"))
        runtime_sha = sha(inputs.read(inputs.root / "qualification/runtime.json"))
        require(report.get("token_log_sha256") == token_sha and report.get("runtime_identity", {}).get("runtime_qualification_sha256") == runtime_sha, "report_token_or_runtime_identity_mismatch")
        require(all(report.get("runtime_identity", {}).get(key) == plan.get("settings", {}).get(key) for key in ("model", "revision")), "report_model_revision_mismatch")
        require(report.get("analysis_source_sha256") == sha(inputs.read(inputs.code / "e2/reduce_profile.py")), "reducer_source_identity_mismatch")
        roots = {"deployment": inputs.root / cell["deployment_dir"], "prepared": prepared, "code": inputs.code,
                 "runtime_identity": inputs.root / "qualification", "token_identity": inputs.code / "plan"}
        sources = report.get("source_sha256")
        require(isinstance(sources, dict) and sources, "report_source_inventory_missing")
        for source, identity in sources.items():
            parts = label(source).parts
            require(len(parts) >= 2 and parts[0] in roots, "unknown_report_source_scope")
            digest = identity["sha256"] if isinstance(identity, dict) else identity
            inputs.read(roots[parts[0]] / PurePosixPath(*parts[1:]), digest)
        q = report.get("qualification", {})
        require(q.get("source_capture_protocol") == "PASS" and q.get("capture_complete") is True, "native_or_source_capture_INCONCLUSIVE")
        if stage == "e3":
            unoffered = report.get("counts", {}).get("unoffered_frozen_open_arrivals")
            require(type(unoffered) is int and unoffered == 0, "frozen_open_arrivals_not_complete_or_unknown")
        row["input_source_signature"] = {"manifest_sha256": report["manifest_sha256"], "static_inputs_sha256": static_sha,
            "input_inventory_sha256": inventory_sha, "token_log_sha256": token_sha, "runtime_qualification_sha256": runtime_sha,
            "model": report["runtime_identity"].get("model"), "revision": report["runtime_identity"].get("revision"),
            "reducer_source_sha256": report["analysis_source_sha256"]}
    except (Invalid, KeyError, TypeError, ValueError, OSError) as error:
        if row["attempted"]:
            row["observation_status"] = "INCONCLUSIVE"
        row["issues"].append(str(error) if isinstance(error, Invalid) else type(error).__name__)
    row["observed_primary_SSE_rps"] = observed
    row["qualified_for_comparison"] = not row["issues"] and observed is not None and forecast_ok
    if row["qualified_for_comparison"]:
        row["observation_status"] = "SOURCE_QUALIFIED_DESCRIPTIVE"
    for method in METHODS:
        reference, recommendation, semantic = method_reference(forecast_row, method, cell["split"])
        original_method = forecast_row.get("methods", {}).get(method, {})
        if not isinstance(original_method, dict):
            original_method = {}
        original_hybrid = original_method.get("conditional_hybrid", {})
        if not isinstance(original_hybrid, dict):
            original_hybrid = {}
        score_values = original_hybrid.get("scores", [])
        original_scores = [value for value in score_values if isinstance(value, dict) and value.get("split") == cell["split"]] if isinstance(score_values, list) else []
        capped = min(reference, rate) if stage == "e3" and number(reference) and number(rate) else reference if stage == "e2" else None
        raw_errors = {"uncapped_reference_gap": gap(reference, observed), "response_prediction_gap": gap(capped, observed)}
        row["methods"][method] = {"frozen_reference_rps": reference, "response_prediction_rps": capped,
            "reference_above_frozen_arrival_rate": reference > rate if stage == "e3" and number(reference) and number(rate) else None,
            "response_rule": "min(frozen_reference,frozen_manifest_arrival_rate)" if stage == "e3" else "frozen_reference",
            "semantic_kind": semantic, "frozen_recommended_split": recommendation,
            "frozen_prediction_status": original_method.get("status") if method == "direct_calibration_response_polynomial" else original_hybrid.get("status"),
            "frozen_prediction_reason": original_method.get("reason") if method == "direct_calibration_response_polynomial" else original_hybrid.get("reason"),
            "frozen_score_record": original_scores[0] if len(original_scores) == 1 else None,
            "raw_descriptive_gaps_not_qualified_accuracy": raw_errors,
            "qualified_comparison": raw_errors if row["qualified_for_comparison"] and reference is not None else None}
    return row


def group_rows(cells):
    grouped = {}
    for row in cells:
        grouped.setdefault((row["B"], row["workload_id"], row["load_id"]), []).append(row)
    out = []
    for key, rows in grouped.items():
        by_split = {row["split"]: row for row in rows}
        qualified = all(by_split[split]["qualified_for_comparison"] for split in SPLITS)
        signatures = [by_split[split].get("input_source_signature") for split in SPLITS]
        same = signatures[0] is not None and all(value == signatures[0] for value in signatures)
        complete = qualified and same
        oracle = None
        if complete:
            best = max(by_split[split]["observed_primary_SSE_rps"] for split in SPLITS)
            tied = [split for split in SPLITS if best - by_split[split]["observed_primary_SSE_rps"] <= TOL]
            oracle = {"observed_best_primary_SSE_rps": best, "observed_best_split": tied[0], "observed_best_tied_splits": tied}
        methods = {}
        for method in METHODS:
            choices = {row["methods"][method]["frozen_recommended_split"] for row in rows}
            selected = choices.pop() if len(choices) == 1 else None
            achieved = by_split[selected]["observed_primary_SSE_rps"] if complete and selected in SPLITS else None
            best = oracle["observed_best_primary_SSE_rps"] if oracle else None
            methods[method] = {"frozen_recommended_split": selected, "selected_observed_primary_SSE_rps": achieved,
                "recommendation_matches_observed_best": best - achieved <= TOL if achieved is not None else None,
                "absolute_regret_rps": best - achieved if achieved is not None else None,
                "relative_regret": (best - achieved) / best if achieved is not None and best > 0 else None,
                "no_SLO_selection_accuracy_claim": True}
        equal = all(row["methods"]["full_lane"]["frozen_reference_rps"] == row["methods"]["same_information_classic"]["frozen_reference_rps"]
                    and row["methods"]["full_lane"]["frozen_recommended_split"] == row["methods"]["same_information_classic"]["frozen_recommended_split"] for row in rows)
        known = all(row["methods"]["full_lane"]["frozen_reference_rps"] is not None for row in rows)
        out.append({"B": key[0], "workload_id": key[1], "load_id": key[2], "planned_splits": list(SPLITS),
            "qualified_split_count": sum(row["qualified_for_comparison"] for row in rows), "same_frozen_input_and_source": same,
            "complete_oracle_available": complete, "observed_oracle": oracle, "methods": methods,
            "full_classic_exact_equal": equal if known else None})
    return out


def summarize(cells):
    output = {}
    for method in METHODS:
        values = [row["methods"][method]["qualified_comparison"] for row in cells]
        selected = [value for value in values if value is not None]
        metrics = {}
        for kind in ("uncapped_reference_gap", "response_prediction_gap"):
            entries = [value[kind] for value in selected if value[kind] is not None]
            relative = [value["absolute_relative"] for value in entries if value["absolute_relative"] is not None]
            metrics[kind] = {"qualified_cell_count": len(entries), "positive_observed_denominator_count": len(relative),
                "MAE_rps": math.fsum(value["absolute_rps"] for value in entries) / len(entries) if entries else None,
                "MAPE_percent": 100 * math.fsum(relative) / len(relative) if relative else None}
        output[method] = metrics
    return output


def evaluate(args):
    inputs = Inputs(args.campaign_root, args.code_root)
    plan = inputs.doc(inputs.code / "plan/protocol.json")
    planned = plan_cells(args.stage, plan)
    forecast, forecast_rows, forecast_ok, global_issues = forecast_context(inputs, args.stage)
    try:
        prepared_context = input_context(inputs, args.stage, plan, forecast)
    except (Invalid, KeyError, TypeError, ValueError, OSError) as error:
        prepared_context = None
        global_issues.append(str(error) if isinstance(error, Invalid) else type(error).__name__)
    final = None
    if (inputs.root / "profile-index.json").exists():
        try:
            final = profile_map(inputs.doc(inputs.root / "profile-index.json"))
        except (Invalid, KeyError, TypeError, ValueError, OSError) as error:
            global_issues.append(str(error) if isinstance(error, Invalid) else type(error).__name__)
    indexes = {}
    for name in dict.fromkeys(row["closed_index_file"] for row in planned):
        try:
            index = profile_map(inputs.doc(inputs.root / name))
            expected = {row["profile_file"] for row in planned if row["closed_index_file"] == name}
            require(set(index) == expected, "closed_index_unexpected_or_missing_planned_profiles")
            indexes[name] = index
        except (Invalid, KeyError, TypeError, ValueError, OSError):
            indexes[name] = None
    cells = [evaluate_cell(inputs, args.stage, plan, cell, indexes[cell["closed_index_file"]], final,
                forecast_rows.get((cell["B"], cell["workload_id"]), {}), forecast_ok, prepared_context, global_issues) for cell in planned]
    result = {"schema_version": 1, "version": VERSION, "stage": args.stage, "kind": "prospective_heldout_descriptive_accounting",
        "generated_UTC": datetime.now(timezone.utc).isoformat(), "evaluator_source_sha256": sha(Path(__file__).read_bytes()),
        "scientific_verdict": "INCONCLUSIVE", "source_commit": inputs.source_commit,
        "planned_cell_count": 12, "qualified_cell_count": sum(row["qualified_for_comparison"] for row in cells),
        "global_issues": global_issues, "cells": cells, "groups": group_rows(cells), "descriptive_error_means": summarize(cells),
        "limits": ["Closed-capture inventory is a consistency table; caller must verify its archive independently. It is not hardware or signature attestation.",
            "All twelve cells come from the frozen plan. Missing/partial/unindexed/INCONCLUSIVE observations remain; unknown values are not zero.",
            "Reported reducer arithmetic is retained even when native ownership/source qualification is incomplete; qualified comparisons have separate denominators. This is not a second network observer.",
            "E2 is finite closed-loop response, not proof of stationary saturation. Realized request counts may differ across configurations under the same frozen input policy.",
            "E3 response predictions are capped by the frozen manifest arrival rate, never an observed load refit. Uncapped gaps under low offered load do not measure capacity accuracy or a capacity winner.",
            "Observed oracle requires all three source/input-complete splits. Original frozen recommendations are retained; load-capped ties do not create new actions.",
            "Direct calibration-response baseline predicts1E3PD same-layout response only; no encoder-demand interpretation or ranking is inferred.",
            "SLOs are observations only; no SLO-safe predictor was calibrated, so no SLO selection accuracy is reported.",
            "Cell/group counts are descriptive coverage, not independent request replicates. No CI, p-value, new gain threshold, refit or quality claim."]}
    inputs.final_recheck()
    result["source_sha256"] = inputs.sources
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--stage", required=True, choices=("e2", "e3"))
    parser.add_argument("--campaign-root", required=True)
    parser.add_argument("--code-root", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    output = Path(args.output).absolute()
    root, code = Path(args.campaign_root).resolve(strict=True), Path(args.code_root).resolve(strict=True)
    require(not output.exists() and output.parent.is_dir() and output.parent.resolve() == output.parent, "fresh_output_existing_regular_parent_required")
    require(not output.is_relative_to(root) and not output.is_relative_to(code), "analysis_output_must_stay_outside_sealed_capture_and_CODE")
    result = evaluate(args)
    with output.open("xb") as stream:
        stream.write(encoded(result) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"stage": args.stage, "planned_cells": 12, "qualified_cells": result["qualified_cell_count"],
                      "scientific_verdict": "INCONCLUSIVE", "output_sha256": sha(output.read_bytes())}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
