"""Independent descriptive E2 replay. Standard library only; no frozen imports.

Reads explicitly supplied local raw capture bytes and immutable forecasts.
Writes only beside this calculator. No model fit, transport, GPU or publication.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import stat


ARCHIVE_SHA = "1478a107ce70d14c9564e4266c1ffdf4c85ced70b1717903aa08ea0cf12f19e4"
SPLITS = ("1:3", "2:2", "3:1")
WORKLOADS = ("cold_mmmu_o64", "mixed_resolution_o8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def decode(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate_JSON_key")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonstandard_JSON")))


def encoded(value):
    return json.dumps(value, sort_keys=True, indent=2, allow_nan=False).encode() + b"\n"


def ensure(condition, reason):
    if not condition:
        raise ValueError(reason)


class Capture:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        raw = (self.root / "capture-inventory.json").read_bytes()
        self.inventory = decode(raw)
        self.rows = {row["path"]: row for row in self.inventory["files"]}
        ensure(len(self.rows) == len(self.inventory["files"]), "duplicate_inventory_leaf")
        self.hashes = {"capture-inventory.json": sha(raw)}

    def read(self, label):
        p = PurePosixPath(label)
        ensure(p.as_posix() == label and not p.is_absolute() and ".." not in p.parts and ":" not in label and "\\" not in label,
               "unsafe_capture_relative_path")
        path = self.root
        for part in p.parts:
            path = path / part
            mode = path.lstat()
            ensure(not stat.S_ISLNK(mode.st_mode) and not (getattr(mode, "st_file_attributes", 0) & 0x400), "aliased_capture_path")
        ensure(path.resolve().is_relative_to(self.root) and path.is_file(), "capture_path_not_owned_regular")
        raw = path.read_bytes()
        digest = sha(raw)
        if label != "capture-inventory.json":
            row = self.rows[label]
            ensure(len(raw) == row["bytes"] and digest == row["sha256"], "accessed_capture_leaf_differs_from_inventory")
        ensure(label not in self.hashes or self.hashes[label] == digest, "accessed_capture_leaf_changed")
        self.hashes[label] = digest
        return raw

    def document(self, label):
        return decode(self.read(label))

    def journal(self, label):
        return [decode(line) for line in self.read(label).splitlines()]

    def recheck(self):
        for label in list(self.hashes):
            self.read(label)


def quantiles(values):
    """Return both explicit order-statistic and type-7 conventions; no imputation."""
    if not values:
        return {"nearest_rank": {"P50_ms": None, "P90_ms": None}, "linear_type7": {"P50_ms": None, "P90_ms": None}}
    ordered = sorted(values)
    nearest, linear = {}, {}
    for name, p in (("P50_ms", .5), ("P90_ms", .9)):
        nearest[name] = ordered[max(0, math.ceil(p * len(ordered)) - 1)]
        index = p * (len(ordered) - 1)
        lo, hi = math.floor(index), math.ceil(index)
        linear[name] = ordered[lo] + (ordered[hi] - ordered[lo]) * (index - lo)
    return {"nearest_rank": nearest, "linear_type7": linear}


def strict_success(result, done_event):
    return (result is not None and done_event is not None and result.get("status") == "success"
            and result.get("transport_success") is True and result.get("protocol_success") is True
            and result.get("sse_done_marker") is True and result.get("error") is None
            and type(result.get("http_status")) is int and 200 <= result["http_status"] < 300
            and type(done_event.get("time_ns")) is int
            and result.get("sse_done_mono_ns") == done_event["time_ns"]
            and result.get("done_mono_ns") == done_event["time_ns"])


def client_window(capture, B, split, workload):
    layout = {"1:3": "1e3pd", "2:2": "2e2pd", "3:1": "3e1pd"}[split]
    base = f"E2/heldout/{B}/{layout}/{workload}/service"
    run = capture.document(base + "/run.json")
    raw = capture.read(base + "/events.jsonl")
    ensure(run["events_sha256"] == sha(raw), "client_event_digest_mismatch")
    rows = [decode(line) for line in raw.splitlines()]
    grouped = {}
    for row in rows:
        event = row["event"]
        records = grouped.setdefault(event, {})
        ensure(row["request_id"] not in records, "duplicate_request_event_no_selection")
        records[row["request_id"]] = row
    offered, dispatch, results = (grouped.get(name, {}) for name in ("offered", "dispatch", "result"))
    first, done = (grouped.get(name, {}) for name in ("sse_first_content", "sse_done"))
    ensure(run["primary_start_s"] == 15 and run["primary_end_s"] == 75 and run["duration_s"] == 90,
           "unexpected_frozen_window")
    start = run["start_mono_ns"]
    lo, hi = start + 15_000_000_000, start + 75_000_000_000
    primary = {key: row for key, row in offered.items() if lo <= row["planned_dispatch_mono_ns"] < hi}
    success = {key for key in offered if strict_success(results.get(key), done.get(key))}
    primary_done = {key for key in success if lo <= done[key]["time_ns"] < hi}
    finite_ttft, unknown, failed = [], 0, 0
    stored_ttft_differences = 0
    for key, offer in primary.items():
        result, token = results.get(key), first.get(key)
        if key not in success:
            failed += int(result is not None)
        if key not in success or token is None or token["time_ns"] < offer["planned_dispatch_mono_ns"]:
            unknown += 1
            continue
        ms = (token["time_ns"] - offer["planned_dispatch_mono_ns"]) / 1e6
        finite_ttft.append(ms)
        stored_ttft_differences += int(result.get("offered_ttft_ms") != ms)
    unoffered = set(results) - set(offered)
    checks = {
        "run_completed": run["status"] == "completed",
        "offered_count_equal": len(offered) == run["offered_count"],
        "dispatch_count_equal": len(dispatch) == run["dispatch_count"],
        "terminal_count_equal": len(results) == run["terminal_count"],
        "planned_count_equal": len(results) == run["planned_count"],
        "unoffered_tail_count_equal": len(unoffered) == run["unoffered_tail_count"],
        "dispatch_keys_equal_offered": set(dispatch) == set(offered),
        "unoffered_all_not_dispatched_deadline": all(results[key].get("status") == "not_dispatched_deadline" for key in unoffered),
        "primary_offer_clock_cohorts_equal": set(primary) == {key for key, row in offered.items() if lo <= row["observed_offer_mono_ns"] < hi},
        "raw_milestone_TTFT_equals_stored": stored_ttft_differences == 0,
    }
    result = {"B": B, "split": split, "workload_id": workload, "source_directory": base,
              "primary_interval_s": [15, 75], "primary_duration_s": 60,
              "primary_SSE_strict_DONE_count": len(primary_done), "primary_SSE_strict_DONE_rps": len(primary_done) / 60,
              "planned_count": len(results), "offered_count": len(offered), "dispatch_count": len(dispatch),
              "strict_success_all_offers": len(success), "offered_non_strict_success_count": len(offered) - len(success),
              "missing_offered_result_count": len(set(offered) - set(results)),
              "unoffered_tail_count": len(unoffered), "unoffered_status_counts": dict(Counter(results[key].get("status", "UNKNOWN") for key in unoffered)),
              "offered_status_counts": dict(Counter(results[key].get("status", "UNKNOWN") if key in results else "MISSING" for key in offered)),
              "primary_offered_count": len(primary), "primary_offered_finite_success_TTFT_count": len(finite_ttft),
              "primary_offered_failure_count": failed, "primary_offered_unknown_or_non_strict_TTFT_count": unknown,
              "offered_TTFT_ms": quantiles(finite_ttft) if unknown == 0 else None,
              "finite_subset_TTFT_ms_diagnostic": quantiles(finite_ttft),
              "quantile_scope": "All primary offers when fully observed; otherwise offered quantiles remain unknown, without imputation.",
              "checks": checks,
              "generation_contract_deviation_count": sum(results[key].get("generation_contract_deviation") is True for key in offered if key in results),
              "generation_usage_unknown_count": sum(results[key].get("generation_usage_unknown") is True for key in offered if key in results)}
    internal = {"offered": set(offered), "primary_offered": set(primary), "lo": lo, "hi": hi, "deployment": f"E2/heldout/{B}/{layout}"}
    return result, internal


def member_key(member):
    return tuple(member.get(key) for key in ("request_id", "raw_request_id", "image_index", "mm_hash", "modality", "actual_visual_tokens"))


def physical_records(capture, deployment):
    traces, native, duplicate_trace, duplicate_native = {}, {}, 0, 0
    labels = sorted(capture.rows)
    for label in labels:
        if not label.startswith(deployment + "/") or not label.endswith(".jsonl"):
            continue
        if "/traces/encoder-" in label:
            for row in capture.journal(label):
                if row.get("event") == "physical_forward":
                    key = (row["pid"], row["call_id"])
                    duplicate_trace += int(key in traces)
                    traces[key] = row
        elif "/epd-profile/encoder-" in label:
            for row in capture.journal(label):
                if row.get("stage") == "worker":
                    for forward in row.get("gpu_forwards", []):
                        key = (row["pid"], forward["call_id"])
                        duplicate_native += int(key in native)
                        native[key] = (forward, row)
    return traces, native, duplicate_trace, duplicate_native


def batch_evidence(records, internal):
    traces, native, duplicate_trace, duplicate_native = records
    offered, selected, primary = internal["offered"], [], []
    counts = Counter()
    checks = {"unique_trace_calls": duplicate_trace == 0, "unique_native_calls": duplicate_native == 0,
              "trace_native_call_key_sets_equal": set(traces) == set(native),
              "selected_call_member_records_match": True, "selected_item_counts_match_members": True,
              "selected_no_cross_window_members": True, "selected_positive_native_V": True,
              "selected_trace_inside_native_worker_span": True}
    for key, trace in traces.items():
        members = trace.get("members", [])
        if not any(member.get("request_id") in offered for member in members):
            continue
        selected.append(trace)
        checks["selected_no_cross_window_members"] &= all(member.get("request_id") in offered for member in members)
        checks["selected_item_counts_match_members"] &= type(trace.get("items")) is int and trace["items"] == len(members)
        checks["selected_positive_native_V"] &= all(type(m.get("actual_visual_tokens")) is int and m["actual_visual_tokens"] > 0 for m in members)
        if key not in native:
            checks["selected_call_member_records_match"] = False
            continue
        forward, worker = native[key]
        checks["selected_call_member_records_match"] &= (forward.get("items") == trace.get("items") and forward.get("batch_id") == trace.get("batch_id")
            and forward.get("forward_id") == trace.get("forward_id") and [member_key(m) for m in forward.get("members", [])] == [member_key(m) for m in members])
        checks["selected_trace_inside_native_worker_span"] &= worker["start_ns"] <= trace["start_ns"] <= trace["end_ns"] <= worker["end_ns"]
        for member in members:
            counts[(member.get("request_id"), member.get("image_index"))] += 1
        if internal["lo"] <= trace["start_ns"] < internal["hi"]:
            primary.append(trace)
    covered = {key[0] for key in counts}
    checks["every_offered_request_has_physical_member"] = covered == offered
    checks["no_repeated_request_image_member"] = all(value == 1 for value in counts.values())
    def hist(rows):
        return dict(sorted(Counter(str(row["items"]) for row in rows).items()))
    return {"all_service_call_count": len(selected), "all_service_item_histogram": hist(selected),
            "all_service_member_count": sum(counts.values()), "all_service_distinct_request_count": len(covered),
            "primary_clock_call_count": len(primary), "primary_clock_item_histogram": hist(primary),
            "primary_clock_multimember_call_count": sum(row["items"] > 1 for row in primary),
            "physical_status_counts": dict(Counter(row.get("status", "UNKNOWN") for row in selected)),
            "checks": checks,
            "scope": "Physical call/member evidence matched across captured hook traces and native GPU-forward records. Not full runtime/source qualification or performance validation."}


def method_arithmetic(forecast, windows):
    observed = {(row["B"], row["workload_id"], row["split"]): row["primary_SSE_strict_DONE_rps"] for row in windows}
    selections, abstentions, direct, point_checks = [], [], [], []
    for row in forecast["forecasts"]:
        B, workload = row["B"], row["workload"]["workload_id"]
        actual = {split: observed[B, workload, split] for split in SPLITS}
        oracle = max(actual.values())
        for lane, fit in forecast["fit_models"].get(B, {}).items():
            a, b, c = fit["scaled_coefficients_abc"]
            scale = fit["scale"]
            points = [a + b*(v/scale) + c*(v/scale)**2 for v in row["workload"]["expected_V"]]
            point_checks.append({"B": B, "workload_id": workload, "lane": lane,
                                 "nonpositive_point_count": sum(value <= 0 for value in points), "minimum_predicted_ms": min(points)})
        for method, value in row["methods"].items():
            hybrid = value["conditional_hybrid"]
            if method == "direct_calibration_response_polynomial":
                prediction = value["same_layout"]["response_prediction_rps"]
                direct.append({"B": B, "workload_id": workload, "status": value["status"],
                               "forecast_rps": prediction, "same_layout_observed_rps": actual["1:3"],
                               "signed_rps_error": None if prediction is None else prediction - actual["1:3"],
                               "no_split_selection": hybrid["recommended_split"] is None})
                continue
            if hybrid["status"] != "conditional_hybrid_prediction":
                abstentions.append({"B": B, "workload_id": workload, "method": method,
                                    "status": hybrid["status"], "recommended_split": hybrid["recommended_split"],
                                    "reason": hybrid.get("reason"), "missing": value.get("missing"),
                                    "not_imputed_or_ranked": True})
                continue
            e, pd = value["encoder_reference_rps_per_E"], row["PD"]["rps"]
            scores = {split: min(int(split[0])*e, int(split[2])*pd) for split in SPLITS}
            best = max(scores.values())
            tolerance = hybrid["tie_tolerance"]
            choice = next(split for split in SPLITS if best - scores[split] <= tolerance)
            selected = actual[choice]
            reported_scores = {r["split"]: r["conditional_response_reference_rps"] for r in hybrid["scores"]}
            selections.append({"B": B, "workload_id": workload, "method": method,
                               "frozen_recommended_split": hybrid["recommended_split"], "recomputed_recommended_split": choice,
                               "frozen_scores_equal_recomputed": reported_scores == scores,
                               "frozen_choice_equal_recomputed": hybrid["recommended_split"] == choice,
                               "observed_rps_by_split": actual, "observed_oracle_splits": [s for s in SPLITS if actual[s] == oracle],
                               "observed_selected_rps": selected, "observed_oracle_rps": oracle,
                               "absolute_regret_rps": oracle - selected,
                               "relative_regret": (oracle-selected)/oracle if oracle > 0 else None,
                               "signed_rps_error_by_split": {s: scores[s] - actual[s] for s in SPLITS}})
    return {"eligible_split_selections": selections, "abstentions_preserved": abstentions,
            "direct_same_layout_diagnostics": direct, "frozen_point_prediction_checks_no_refit": point_checks,
            "B4_frozen_lane_models_empty": forecast["fit_models"].get("B4") == {}}


def replay(raw_root, archive):
    archive_digest = hashlib.sha256()
    with Path(archive).open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024**2), b""):
            archive_digest.update(block)
    ensure(archive_digest.hexdigest() == ARCHIVE_SHA, "archive_digest_differs_from_supplied_identity")
    capture = Capture(raw_root)
    ensure(len(capture.rows) == 714, "unexpected_capture_inventory_count")
    windows, internals = [], []
    for B in ("B1", "B4"):
        for split in SPLITS:
            for workload in WORKLOADS:
                result, internal = client_window(capture, B, split, workload)
                windows.append(result)
                internals.append(internal)
    cache = {}
    for result, internal in zip(windows, internals):
        if result["B"] == "B4":
            deployment = internal["deployment"]
            if deployment not in cache:
                cache[deployment] = physical_records(capture, deployment)
            result["physical_B4_evidence"] = batch_evidence(cache[deployment], internal)
    forecast = capture.document("forecast.json")
    marker = capture.document("forecast-frozen.json")
    ensure(marker["forecast_sha256"] == capture.hashes["forecast.json"], "immutable_forecast_marker_digest_mismatch")
    arithmetic = method_arithmetic(forecast, windows)
    capture.recheck()
    return {"schema_version": 1, "kind": "independent_original_E2_raw_replay", "scientific_verdict": "INCONCLUSIVE",
            "author": "Codex subagent positive_calibration; independent replay calculator author",
            "author_relationship": "Authored a separate future model/interface, not the original predictor/reducer/evaluator. No frozen reducer/evaluator code was imported or used to compute these metrics.",
            "archive_sha256": archive_digest.hexdigest(), "capture_inventory_leaf_count": len(capture.rows),
            "source_commit": capture.inventory["source_commit"], "forecast_status": forecast["status"],
            "calculator_sha256": sha(Path(__file__).read_bytes()), "source_sha256": capture.hashes,
            "definitions": {
                "primary_response": "Strict successful SSE DONE event timestamp in half-open [run_start+15s,run_start+75s); denominator fixed60s.",
                "strict_success": "Success result, transport/protocol true, HTTP2xx, no error, DONE marker true, raw DONE time identical to both result DONE fields.",
                "offered_TTFT": "Primary offered population selected by planned_dispatch_mono_ns in [15,75); raw first-content time minus planned offer. Unoffered reserved tails excluded and explicitly counted.",
                "unknown_policy": "Failures and unknown milestones retained as counts. Offered quantiles are null if any primary offer lacks finite strict-success TTFT; no imputation.",
                "quantile_conventions": "Nearest-rank ceil(p*N) and linear type7 both disclosed; no method chosen from observed agreement.",
                "regret": "(maximum observed primary rps across three frozen splits minus observed rps at immutable selected split), divided by oracle for relative regret.",
                "native_scope": "B4 only; all-service membership selection plus primary start-clock histogram; no complete source/observer requalification."},
            "windows": windows, "frozen_method_arithmetic": arithmetic,
            "limits": ["Descriptive one-run replay, not general performance or SLO validation.",
                       "Accessed raw leaves are hash-checked against the exact capture inventory; not a full 714-leaf or reconstructed-code revalidation.",
                       "Archive SHA rehashed; no archive extraction or mutation performed.",
                       "Native member/call agreement establishes captured batch evidence, not independent hardware measurement calibration.",
                       "Frozen abstentions remain abstentions; no fitting, clipping, threshold changes or outcome-based method selection.",
                       "Separate future model and published proposal sources remain untouched."]}


def markdown(result):
    lines = ["# Independent original E2 replay", "", "Scientific status: **INCONCLUSIVE**. Counts and arithmetic are descriptive.", "",
             "The separate calculator imports no frozen reducer or evaluator. Every accessed capture leaf was checked against its inventory digest and rechecked. The supplied archive digest was independently reproduced. The author previously wrote a separate future model/interface, not the original predictor or evaluator.", "",
             "| B | Workload | Split | Primary strict DONE /60s | rps | Primary offers | Offered TTFT P50/P90 ms (nearest rank) | Unoffered tail |",
             "| --- | --- | --- | ---: | ---: | ---: | --- | ---: |"]
    for row in result["windows"]:
        q = row["offered_TTFT_ms"]
        text = "unknown" if q is None else f"{q['nearest_rank']['P50_ms']:.6f} / {q['nearest_rank']['P90_ms']:.6f}"
        lines.append(f"| {row['B']} | {row['workload_id']} | {row['split']} | {row['primary_SSE_strict_DONE_count']} | {row['primary_SSE_strict_DONE_rps']:.6f} | {row['primary_offered_count']} | {text} | {row['unoffered_tail_count']} |")
    lines += ["", "TTFT uses raw first-content minus planned-offer clocks. JSON also reports linear type7 quantiles, all failure/unknown counts, and clock-cohort and milestone checks. Unoffered reserved tails are not offered failures. Unknown primary TTFT is never imputed.", "",
              "Frozen method selection and regret are recomputed only for already eligible methods. Frozen B1 mixed-resolution full-lane/classic abstentions and all B4 abstentions remain unchanged. Direct response remains a same-layout diagnostic without split selection.", "",
              "B4 physical-forward/member evidence is matched between hook traces and native GPU-forward records, with histograms and coverage checks in JSON. This is not full runtime or source requalification.", "",
              "Limits: one run; no general performance/SLO claim, no refit, no changed gate or source, no GPU, remote, Git or publication action.", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", required=True)
    parser.add_argument("--archive", required=True)
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent
    output, report = directory / "independent-replay.json", directory / "independent-replay.md"
    ensure(not output.exists() and not report.exists(), "independent_output_must_be_fresh")
    result = replay(args.raw_root, args.archive)
    output.write_bytes(encoded(result))
    report.write_text(markdown(result), encoding="utf-8")
    print(json.dumps({"scientific_verdict": result["scientific_verdict"], "windows": len(result["windows"]),
                      "output_sha256": sha(output.read_bytes()), "report_sha256": sha(report.read_bytes())}, sort_keys=True))


if __name__ == "__main__":
    main()
