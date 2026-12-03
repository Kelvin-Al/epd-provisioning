"""Generate synthetic schema fixtures and figures, with prominent watermarks."""

import argparse
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import plot_evidence as plot

INRANGE = [1936, 3600, 6084]
EXTRA = [9216, 10816, 12544]


def fixtures(output):
    output.mkdir(parents=True, exist_ok=False)
    predictions = {}
    for tokens in INRANGE + EXTRA:
        reference = 50 / (1 + (tokens / 4000) ** 2)
        rates = {method: reference * multiplier for method, multiplier in zip(plot.METHODS, [1.02, 1.02, .95, 1.25, 1.08, .99, 1.12])}
        predictions[str(tokens)] = {"rate_rps": rates}
    predictors = {"synthetic_fixture": True, "protocol_sha256": "a" * 64, "predictions": predictions}
    predictor_path = output / "predictors.json"
    plot.write(predictor_path, predictors)
    rows = []
    for group, anchors in [("in_range", INRANGE), ("extrapolation", EXTRA)]:
        for index, tokens in enumerate(anchors):
            for repeat in range(2):
                if tokens == 10816 and repeat == 1:
                    continue
                eligible = not (tokens == 6084 and repeat == 1 or tokens == 12544)
                observed = 50 / (1 + (tokens / 4000) ** 2) * (1 + (.025 if repeat else -.025))
                if tokens == 12544 and repeat == 1:
                    observed = 0.0  # A measured zero is distinct from missing data.
                rows.append({"visual_tokens": tokens, "repeat": repeat, "group": group, "observed_e_rps": observed,
                             "eligible": eligible, "ineligibility_reasons": [] if eligible else ["synthetic_ineligible"],
                             "predictions": predictions[str(tokens)]})
    results = {"synthetic_fixture": True, "protocol_sha256": "a" * 64,
               "predictor_sha256": plot.digest(predictor_path), "rows": rows}
    result_path = output / "p0-results.json"
    plot.write(result_path, results)
    seeds = list(range(900001, 900007))
    pairs, runs = [], []
    for index, seed in enumerate(seeds):
        complete = index < 4
        pairs.append({"seed": seed, "complete_identity_matched_pair": complete})
        for arm_index, arm in enumerate(("1e3pd", "2e2pd")):
            if index == 5 and arm_index == 1:
                continue
            count = 2 if index == 4 and arm_index == 1 else 1
            for attempt in range(count):
                throughput = 21 + index * .3 + arm_index * (1 if index % 2 == 0 else -.5) + attempt * .1
                fraction = .12 + .03 * index - arm_index * .025
                runs.append({"seed": seed, "arm": arm, "attempt_ordinal": len(runs) + 1,
                             "runner_execution": "completed", "complete_for_pairing": complete,
                             "metrics": {"completion_time_window_throughput_rps": throughput,
                                         "arrival_cohort_completed_including_drain_per_window_second": 999,
                                         "primary_joint_violation_fraction_actual_dispatch": fraction},
                             "primary_slo": {"denominator_all_planned_primary_arrivals": 2000,
                                             "joint_violations_actual_dispatch": round(fraction * 2000)}})
    pair_summary = {"synthetic_fixture": True, "schema_version": 1,
                    "design": {"seeds": seeds, "arms": [{"id": "1e3pd", "encoders": 1, "pd": 3}, {"id": "2e2pd", "encoders": 2, "pd": 2}],
                               "primary_window_s": 360, "planned_rate_rps": 24.95, "assignment": "deterministic_alternating_order"},
                    "pairs": pairs, "all_recorded_attempts": runs, "unplanned_or_malformed_run_records": []}
    pair_path = output / "pair-summary.json"
    plot.write(pair_path, pair_summary)
    return predictor_path, result_path, pair_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paths = fixtures(args.output / "inputs")
    common = {"fixture": True}
    plot.plot_p0(SimpleNamespace(predictors=paths[0], results=paths[1], inrange=INRANGE, extrapolation=EXTRA,
                               repeats=2, output=args.output / "public/p0", private_preview_dir=args.output / "private_preview/p0", **common))
    plot.plot_pairs(SimpleNamespace(summary=paths[2], output=args.output / "public/pairs", private_preview_dir=args.output / "private_preview/pairs", **common))
    print(json.dumps({"synthetic_figures_written": True}))


if __name__ == "__main__":
    main()
