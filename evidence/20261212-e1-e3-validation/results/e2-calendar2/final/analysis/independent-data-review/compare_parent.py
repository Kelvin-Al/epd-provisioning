"""Compare the already committed independent replay to the parent report.

This imports only the separate independent calculator, never frozen code.
It also discloses offer-clock differences and independently counts contained
physical calls so boundary definitions cannot be silently conflated.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

import replay_e2 as replay


INITIAL_REPLAY_SHA = "9a714e99c79b0c3e92a91805e2a7578a18c771196f2c338de73a1511d5f1e0dd"


def difference(independent, parent):
    return {"independent": independent, "parent": parent, "exact_equal": independent == parent,
            "absolute_difference": abs(independent-parent) if isinstance(independent, (int, float)) and isinstance(parent, (int, float)) else None,
            "ulp_difference_bound": abs(independent-parent) / max(math.ulp(independent), math.ulp(parent))
            if type(independent) is float and type(parent) is float else None}


def compare(raw_root, parent_file):
    directory = Path(__file__).parent
    raw = (directory / "independent-replay.json").read_bytes()
    replay.ensure(replay.sha(raw) == INITIAL_REPLAY_SHA, "independent_replay_changed_before_comparison")
    own = replay.decode(raw)
    parent_raw = Path(parent_file).read_bytes()
    parent = replay.decode(parent_raw)
    cells = {(r["B"], r["workload_id"], r["split"]): r for r in parent["cells"]}
    groups = {(r["B"], r["workload_id"]): r for r in parent["groups"]}
    capture = replay.Capture(raw_root)
    comparisons, clock_notes, native, records_cache = [], [], [], {}
    for row in own["windows"]:
        key = (row["B"], row["workload_id"], row["split"])
        cell = cells[key]
        metrics = cell["raw_metrics"]
        latency = metrics["latency_all_primary_offer_cohort"]["offered_TTFT_ms"]
        values = {
            "primary_SSE_strict_DONE_count": difference(row["primary_SSE_strict_DONE_count"], metrics["completion_windows"]["primary"]["SSE_success_DONE_count"]),
            "primary_SSE_strict_DONE_rps": difference(row["primary_SSE_strict_DONE_rps"], cell["observed_primary_SSE_rps"]),
            "all_offered_count": difference(row["offered_count"], metrics["counts"]["actual_offered"]),
            "dispatch_count": difference(row["dispatch_count"], metrics["counts"]["dispatched"]),
            "reserved_unoffered_tail": difference(row["unoffered_tail_count"], metrics["counts"]["reserved_unoffered_tail"]),
            "primary_offered_count": difference(row["primary_offered_count"], latency["population_n"]),
            "primary_offered_unknown_count": difference(row["primary_offered_unknown_or_non_strict_TTFT_count"], latency["unobserved_n"]),
            "offered_TTFT_P50_linear_type7_ms": difference(row["offered_TTFT_ms"]["linear_type7"]["P50_ms"], latency["p50"]),
            "offered_TTFT_P90_linear_type7_ms": difference(row["offered_TTFT_ms"]["linear_type7"]["P90_ms"], latency["p90"]),
        }
        comparisons.append({"B": key[0], "workload_id": key[1], "split": key[2], "metrics": values})
        base = row["source_directory"]
        run = capture.document(base + "/run.json")
        journal = capture.journal(base + "/events.jsonl")
        offered = {r["request_id"]: r for r in journal if r["event"] == "offered"}
        lo, hi = run["start_mono_ns"] + 15_000_000_000, run["start_mono_ns"] + 75_000_000_000
        planned = {key for key, r in offered.items() if lo <= r["planned_dispatch_mono_ns"] < hi}
        observed = {key for key, r in offered.items() if lo <= r["observed_offer_mono_ns"] < hi}
        deltas = [(r["observed_offer_mono_ns"] - r["planned_dispatch_mono_ns"]) / 1e6 for r in offered.values()]
        clock_notes.append({"B": row["B"], "workload_id": row["workload_id"], "split": row["split"],
                            "planned_primary_offer_count": len(planned), "observed_primary_offer_count": len(observed),
                            "planned_only_count": len(planned-observed), "observed_only_count": len(observed-planned),
                            "observed_minus_planned_offer_ms_range": [min(deltas), max(deltas)],
                            "interpretation": "Clock equality diagnostic is false; frozen report matches planned-offer cohort/latency arithmetic. This is disclosed, not converted into a source failure or a changed population."})
        if row["B"] == "B4":
            deployment = base.rsplit("/", 2)[0]
            if deployment not in records_cache:
                records_cache[deployment] = replay.physical_records(capture, deployment)
            traces = records_cache[deployment][0]
            selected = [r for r in traces.values() if any(m.get("request_id") in offered for m in r.get("members", []))]
            contained = [r for r in selected if lo <= r["start_ns"] <= r["end_ns"] <= hi]
            histogram = dict(sorted(Counter(str(r["items"]) for r in contained).items()))
            parent_hist = metrics["physical_forward_histograms"]
            native.append({"B": row["B"], "workload_id": row["workload_id"], "split": row["split"],
                           "all_service_histogram": difference(row["physical_B4_evidence"]["all_service_item_histogram"], parent_hist["full_prefix_call_size"]),
                           "primary_contained_histogram": difference(histogram, parent_hist["primary_contained_call_size"]),
                           "primary_contained_call_count": difference(len(contained), parent_hist["primary_contained_calls"]),
                           "primary_contained_multimember_calls": sum(r["items"] > 1 for r in contained),
                           "original_independent_primary_histogram_scope": "Start in [15,75), including boundary-crossing end times; retained unchanged in initial replay.",
                           "comparison_histogram_scope": "Start and end contained in [15,75], matching frozen report definition."})
    selection = []
    for row in own["frozen_method_arithmetic"]["eligible_split_selections"]:
        group = groups[row["B"], row["workload_id"]]
        target = group["methods"][row["method"]]
        selection.append({"B": row["B"], "workload_id": row["workload_id"], "method": row["method"],
                          "choice": difference(row["recomputed_recommended_split"], target["frozen_recommended_split"]),
                          "selected_observed_rps": difference(row["observed_selected_rps"], target["selected_observed_primary_SSE_rps"]),
                          "absolute_regret_rps": difference(row["absolute_regret_rps"], target["absolute_regret_rps"]),
                          "relative_regret": difference(row["relative_regret"], target["relative_regret"]),
                          "oracle_rps": difference(row["observed_oracle_rps"], group["observed_oracle"]["observed_best_primary_SSE_rps"]),
                          "per_split_signed_prediction_error": {split: difference(value,
                              cells[row["B"], row["workload_id"], split]["methods"][row["method"]]["raw_descriptive_gaps_not_qualified_accuracy"]["response_prediction_gap"]["signed_rps"])
                              for split, value in row["signed_rps_error_by_split"].items()}})
    abstentions = []
    for row in own["frozen_method_arithmetic"]["abstentions_preserved"]:
        group = groups[row["B"], row["workload_id"]]["methods"][row["method"]]
        consistent = all(cells[row["B"], row["workload_id"], split]["methods"][row["method"]]["frozen_prediction_status"] == "ABSTAIN"
                         and cells[row["B"], row["workload_id"], split]["methods"][row["method"]]["response_prediction_rps"] is None for split in replay.SPLITS)
        abstentions.append({"B": row["B"], "workload_id": row["workload_id"], "method": row["method"],
                            "all_three_cells_preserve_abstention": consistent,
                            "no_selection_or_regret": all(group[k] is None for k in ("frozen_recommended_split", "absolute_regret_rps", "relative_regret"))})
    capture.recheck()
    replay.ensure(replay.sha(Path(parent_file).read_bytes()) == replay.sha(parent_raw), "parent_report_changed_during_comparison")
    mismatches = []
    for row in comparisons:
        for metric, item in row["metrics"].items():
            if not item["exact_equal"]:
                mismatches.append({"B": row["B"], "workload_id": row["workload_id"], "split": row["split"], "metric": metric, **item})
    return {"schema_version": 1, "scientific_verdict": "INCONCLUSIVE", "kind": "independent_replay_parent_comparison",
            "author_relationship": "Original replay was committed and hashed before parent report was read. Reviewer authored a separate future model/interface, not the original frozen evaluator.",
            "initial_replay_sha256": INITIAL_REPLAY_SHA, "parent_report_relative_label": "CPU-analysis/heldout-evaluation.json",
            "parent_report_sha256": replay.sha(parent_raw), "comparison_calculator_sha256": replay.sha(Path(__file__).read_bytes()),
            "source_sha256": capture.hashes, "window_comparisons": comparisons, "window_metric_exact_mismatches": mismatches,
            "selection_regret_comparisons": selection, "abstention_comparisons": abstentions,
            "B4_contained_physical_histogram_comparisons": native, "offer_clock_diagnostics": clock_notes,
            "limits": ["Comparison reproduces reported descriptive arithmetic, not the parent's full source qualification.",
                       "Initial nearest-rank and linear quantiles both retained; the parent uses linear type7. No convention was chosen to hide a discrepancy.",
                       "Initial start-clock physical histogram and supplementary contained histogram have distinct boundary definitions.",
                       "No fit, clipping, threshold change, substitution for abstention, GPU, transport, Git or publication."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", required=True)
    parser.add_argument("--parent-report", required=True)
    args = parser.parse_args()
    output = Path(__file__).parent / "parent-comparison.json"
    replay.ensure(not output.exists(), "comparison_output_must_be_fresh")
    value = compare(args.raw_root, args.parent_report)
    output.write_bytes(replay.encoded(value))
    print(json.dumps({"scientific_verdict": value["scientific_verdict"], "window_comparisons": len(value["window_comparisons"]),
                      "exact_window_metric_mismatch_count": len(value["window_metric_exact_mismatches"]),
                      "output_sha256": replay.sha(output.read_bytes())}, sort_keys=True))


if __name__ == "__main__":
    main()
