"""Auditable scientific SVG figures; dependencies: numpy and matplotlib.

Only explicitly supplied JSON files are read. No fitting, inference, hypothesis
testing, acceptance threshold, outcome selection, or raw-request reading occurs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import platform

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np

METHODS = ["components", "frozen_X_only", "direct_X_quad", "G_quad", "direct_saturation", "RF_X", "RF_G"]
LABELS = ["Components", "Frozen X only", "Quadratic X", "Quadratic G", "Direct saturation", "RF X", "RF G"]
COLORS = ["#0072B2", "#56B4E9", "#009E73", "#E69F00", "#CC79A7", "#D55E00", "#332288"]
MARKERS = ["o", "s", "^", "v", "D", "P", "X"]
BOUNDARY = ("P0 is a new 2-GPU synthetic iid-JPEG calibration (4-GiB PD KV memory, chunk 2048, context 16384). "
            "P1 is a 4-GPU MMMU replay (1-GiB PD KV memory, chunk 512, context 8192) testing splits recommended "
            "by the previously published frozen model. The new P0 fit does not directly drive P1; this is not a calibration-transfer test.")


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON constant")))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def style():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False,
                         "axes.spines.right": False, "svg.fonttype": "none", "axes.titleweight": "normal",
                         "figure.facecolor": "white", "savefig.facecolor": "white"})


def save(fig, name, output, preview, fixture):
    if fixture:
        fig.text(.5, .992, "SYNTHETIC FIXTURE — NOT EXPERIMENTAL EVIDENCE", ha="center", va="top", fontsize=10, color="#9B1C20")
    fig.savefig(output / (name + ".svg"), format="svg", metadata={"Date": None, "Creator": "analysis_figures/plot_evidence.py"})
    if preview is not None:
        preview.mkdir(parents=True, exist_ok=True)
        fig.savefig(preview / (name + ".png"), dpi=180)
    plt.close(fig)


def initialize(output, preview):
    if preview is not None and preview.resolve().is_relative_to(output.resolve()):
        raise ValueError("PNG preview must be outside the public SVG directory")
    output.mkdir(parents=True, exist_ok=False)
    style()


def provenance(output, sources, fixture):
    write(output / "provenance.json", {"schema_version": 1, "synthetic_fixture": fixture,
          "source_sha256": {role: digest(path) for role, path in sources.items()},
          "plotter_sha256": digest(Path(__file__)), "software": {"python": platform.python_version(), "numpy": np.__version__, "matplotlib": matplotlib.__version__},
          "configuration_boundary": BOUNDARY, "no_new_statistical_or_acceptance_threshold": True})


def p0_data(predictors, results, inrange, extrapolation, repeats=2):
    if predictors.get("protocol_sha256") != results.get("protocol_sha256"):
        raise ValueError("Predictors and score cite different protocols")
    groups = {"in_range": inrange, "extrapolation": extrapolation}
    tokens = inrange + extrapolation
    if len(set(tokens)) != len(tokens) or set(predictors["predictions"]) != {str(v) for v in tokens}:
        raise ValueError("Declared anchor partition must cover every frozen prediction exactly once")
    rows = results["rows"]
    slots = {}
    for row in rows:
        key = (row["visual_tokens"], row["repeat"])
        if row["group"] not in groups or row["visual_tokens"] not in groups[row["group"]] or type(row["repeat"]) is not int or not 0 <= row["repeat"] < repeats or key in slots:
            raise ValueError("Unexpected or duplicated anchor/repeat; refusing silent omission")
        if row.get("predictions") is not None and row["predictions"] != predictors["predictions"][str(row["visual_tokens"])]:
            raise ValueError("A score row differs from frozen predictions")
        slots[key] = row
    anchors = []
    for group, values in groups.items():
        for value in values:
            rates = predictors["predictions"][str(value)]["rate_rps"]
            if set(rates) != set(METHODS):
                raise ValueError("Expected all seven methods; refusing method selection")
            observations = []
            for repeat in range(repeats):
                row = slots.get((value, repeat))
                rate = row.get("observed_e_rps") if row else None
                known = finite(rate) and rate >= 0
                if finite(rate) and rate < 0:
                    raise ValueError("Negative observed completion rate")
                if row and row.get("eligible") is True and (not known or rate == 0):
                    raise ValueError("An eligible observation needs a positive finite rate")
                observations.append({"repeat": repeat, "rate_rps": rate if known else None,
                                     "status": "missing" if row is None else "qualified" if row.get("eligible") is True else "ineligible",
                                     "reason_count": len(row.get("ineligibility_reasons", [])) if row else None})
            qualified = all(row["status"] == "qualified" for row in observations)
            anchors.append({"visual_tokens": value, "group": group, "predictions_rps": rates, "observations": observations,
                            "qualified_for_anchor_metric": qualified,
                            "observed_repeat_mean_rps": float(np.mean([row["rate_rps"] for row in observations])) if qualified else None})
    summary = {}
    for group in groups:
        qualified = [anchor for anchor in anchors if anchor["group"] == group and anchor["qualified_for_anchor_metric"]]
        metrics = {}
        for method in METHODS:
            valid = bool(qualified) and all(finite(anchor["predictions_rps"][method]) and anchor["predictions_rps"][method] > 0 for anchor in qualified)
            mape = float(100 * np.mean([abs(anchor["predictions_rps"][method] - anchor["observed_repeat_mean_rps"]) / anchor["observed_repeat_mean_rps"] for anchor in qualified])) if valid else None
            metrics[method] = {"mape_pct": mape, "qualified_anchors": len(qualified), "planned_anchors": len(groups[group])}
        summary[group] = {"qualified_anchor_count": len(qualified), "planned_anchor_count": len(groups[group]), "metrics": metrics}
        supplied = results.get("summary", {}).get(group)
        if supplied is not None:
            if supplied["qualified_anchor_count"] != len(qualified):
                raise ValueError("Qualified anchor count disagrees with score summary")
            for method, metric in metrics.items():
                claimed = supplied.get("metrics", {}).get(method, {}).get("mape_pct")
                # This tolerance only reconciles floating-point arithmetic, never scientific acceptance.
                if metric["mape_pct"] is not None and (not finite(claimed) or not math.isclose(claimed, metric["mape_pct"], rel_tol=1e-9, abs_tol=1e-9)):
                    raise ValueError("Recomputed MAPE disagrees with score summary")
    return {"anchors": anchors, "summary": summary, "expected_repeats": repeats, "configuration_boundary": BOUNDARY}


def plot_p0(args):
    predictors, results = read(args.predictors), read(args.results)
    args.fixture = args.fixture or predictors.get("synthetic_fixture") is True or results.get("synthetic_fixture") is True
    if results.get("predictor_sha256") != digest(args.predictors):
        raise ValueError("Score does not bind these exact predictor bytes")
    data = p0_data(predictors, results, args.inrange, args.extrapolation, args.repeats)
    initialize(args.output, args.private_preview_dir)
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.8), sharey=False)
    for ax, group, title in zip(axes, ("in_range", "extrapolation"), ("In-range heldout anchors", "Extrapolation anchors")):
        anchors = [a for a in data["anchors"] if a["group"] == group]
        x = np.array([anchor["visual_tokens"] for anchor in anchors], dtype=float)
        spacing = float(min(np.diff(sorted(x)))) if len(x) > 1 else 1.0
        for index in [1, 0, 2, 3, 4, 5, 6]:
            method = METHODS[index]
            y = [a["predictions_rps"][method] if finite(a["predictions_rps"][method]) and a["predictions_rps"][method] > 0 else np.nan for a in anchors]
            ax.plot(x, y, color=COLORS[index], marker=MARKERS[index], ms=4, lw=2.5 if index == 1 else 1.3,
                    linestyle="--" if index == 1 else "-", label=LABELS[index])
            for coordinate, value in zip(x, y):
                if not math.isfinite(value):
                    ax.text(coordinate, .08 + .035 * index, f"{LABELS[index]} N/A", transform=ax.get_xaxis_transform(), ha="center", fontsize=6)
        for coordinate, anchor in zip(x, anchors):
            values = [o["rate_rps"] for o in anchor["observations"] if o["rate_rps"] is not None]
            if len(values) > 1:
                ax.vlines(coordinate, min(values), max(values), color="0.35", lw=1.4, zorder=7)
            for observation in anchor["observations"]:
                offset = (observation["repeat"] - (args.repeats - 1) / 2) * .04 * spacing
                if observation["rate_rps"] is not None:
                    good = observation["status"] == "qualified"
                    ax.scatter(coordinate + offset, observation["rate_rps"], c="black" if good else "#BB3333", marker="o" if good else "x", s=24, zorder=8, clip_on=False)
                else:
                    ax.text(coordinate, .02 + .04 * observation["repeat"], f"r{observation['repeat'] + 1} {observation['status']}", transform=ax.get_xaxis_transform(), ha="center", fontsize=7, color="#BB3333")
            qualified_repeats = sum(o["status"] == "qualified" for o in anchor["observations"])
            if qualified_repeats != args.repeats:
                ax.axvspan(coordinate - .22 * spacing, coordinate + .22 * spacing, color="0.93", zorder=0)
            ax.text(coordinate, -.19, f"{qualified_repeats}/{args.repeats} qualified", transform=ax.get_xaxis_transform(), ha="center", fontsize=7)
        ax.set(title=title, xlabel="Merged visual tokens V", ylabel="Encoder completion rate (requests/s)")
        ax.set_xticks(x, [str(a["visual_tokens"]) for a in anchors])
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=.2)
    method_legend = [Line2D([], [], color=COLORS[i], marker=MARKERS[i], linestyle="--" if i == 1 else "-", label=LABELS[i]) for i in range(len(METHODS))]
    observation_legend = [Line2D([], [], color="black", marker="o", linestyle="none", label="Qualified repeat"), Line2D([], [], color="#BB3333", marker="x", linestyle="none", label="Ineligible repeat")]
    fig.legend(handles=method_legend + observation_legend, loc="lower center", ncol=3, frameon=False, fontsize=8, bbox_to_anchor=(.5, .005))
    fig.subplots_adjust(top=.87, bottom=.30, wspace=.28)
    save(fig, "p0-anchor-rates", args.output, args.private_preview_dir, args.fixture)

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2), sharey=True)
    for ax, group, title in zip(axes, ("in_range", "extrapolation"), ("In range", "Extrapolation")):
        summary = data["summary"][group]
        for index, method in enumerate(METHODS):
            value = summary["metrics"][method]["mape_pct"]
            if value is None:
                ax.text(.02, index, "not estimable", transform=ax.get_yaxis_transform(), va="center", color="0.4")
            else:
                ax.barh(index, value, color=COLORS[index], height=.65)
                ax.annotate(f"{value:.2f}%", (value, index), xytext=(4, 0), textcoords="offset points", va="center", fontsize=8)
        ax.set_title(f"{title}: {summary['qualified_anchor_count']}/{summary['planned_anchor_count']} qualified anchors")
        ax.set_xlabel("Anchor-weighted MAPE (%)")
        ax.set_yticks(range(len(METHODS)), LABELS)
        ax.set_ylim(len(METHODS) - .5, -.5)
        known_mape = [summary["metrics"][method]["mape_pct"] for method in METHODS if summary["metrics"][method]["mape_pct"] is not None]
        ax.set_xlim(0, max(known_mape, default=1) * 1.28 or 1)
        ax.grid(axis="x", alpha=.2)
    fig.subplots_adjust(top=.81, bottom=.16, left=.16, right=.96, wspace=.20)
    save(fig, "p0-mape", args.output, args.private_preview_dir, args.fixture)
    write(args.output / "figure-data.json", data)
    caption = ("# Figure captions\n\n" + ("SYNTHETIC FIXTURE. No experimental evidence.\n\n" if args.fixture else "") +
               "P0 anchor rates. All seven frozen methods are displayed at every declared heldout anchor. Lines connect discrete predictions, not newly fitted curves. Each available repeat is shown, including ineligible observations (red crosses); missing values are labeled rather than set to zero. Shading denotes anchors lacking all qualified repeats. Horizontal display jitter separates repeat markers. Vertical observed spans show the available two-repeat range, not a confidence interval. Coincident component and frozen-X predictions may overlap.\n\n"
               "P0 MAPE. Test anchors are equally weighted after averaging the expected two qualified repeat rates at each anchor. Both repeats must qualify for an anchor to enter this metric. Qualified/planned anchor counts are displayed separately for interpolation and extrapolation. All unavailable or ineligible slots remain in the rate figure and figure-data.json. No significance or scientific acceptance threshold is introduced.\n\n" + BOUNDARY + "\n")
    (args.output / "captions.md").write_text(caption, encoding="utf-8")
    provenance(args.output, {"predictors": args.predictors, "p0_results": args.results}, args.fixture)
    return data


def pair_data(summary):
    design = summary["design"]
    seeds = design["seeds"]
    arms = [a["id"] for a in design["arms"]]
    if len(arms) != 2 or len(set(seeds)) != len(seeds):
        raise ValueError("Need the exact two-arm planned seed design")
    paired = {p["seed"]: p for p in summary["pairs"]}
    if set(paired) != set(seeds) or len(paired) != len(summary["pairs"]):
        raise ValueError("Pair records must cover all planned seeds without duplicates")
    if any(run.get("seed") not in seeds or run.get("arm") not in arms for run in summary["all_recorded_attempts"]):
        raise ValueError("Unexpected recorded seed/arm; refusing silent omission")
    slots = []
    for seed in seeds:
        for arm in arms:
            attempts = [r for r in summary["all_recorded_attempts"] if r["seed"] == seed and r["arm"] == arm]
            observations = []
            for attempt in attempts:
                metrics = attempt.get("metrics", {})
                throughput = metrics.get("completion_time_window_throughput_rps")
                fraction = metrics.get("primary_joint_violation_fraction_actual_dispatch")
                if finite(throughput) and throughput < 0 or finite(fraction) and not 0 <= fraction <= 1:
                    raise ValueError("Impossible throughput or violation fraction")
                slo = attempt.get("primary_slo", {})
                denominator, violations = slo.get("denominator_all_planned_primary_arrivals"), slo.get("joint_violations_actual_dispatch")
                if finite(fraction) and type(denominator) is int and denominator > 0 and type(violations) is int and not math.isclose(fraction, violations / denominator, rel_tol=1e-9, abs_tol=1e-9):
                    raise ValueError("Joint violation count binding mismatch")
                observations.append({"attempt_ordinal": attempt.get("attempt_ordinal"), "runner_execution": attempt.get("runner_execution"),
                                     "complete_for_pairing": attempt.get("complete_for_pairing") is True,
                                     "completion_window_rps": throughput if finite(throughput) else None,
                                     "primary_joint_violation_fraction": fraction if finite(fraction) else None})
            slots.append({"seed": seed, "arm": arm, "complete_identity_matched_pair": paired[seed].get("complete_identity_matched_pair") is True,
                          "attempts": observations})
    return {"design": design, "slots": slots,
            "complete_pair_count": sum(paired[s].get("complete_identity_matched_pair") is True for s in seeds),
            "planned_pair_count": len(seeds), "unplanned_record_count": len(summary.get("unplanned_or_malformed_run_records", [])),
            "configuration_boundary": BOUNDARY}


def plot_pairs(args):
    summary = read(args.summary)
    args.fixture = args.fixture or summary.get("synthetic_fixture") is True
    data = pair_data(summary)
    initialize(args.output, args.private_preview_dir)
    seeds, arm_defs = data["design"]["seeds"], data["design"]["arms"]
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.8))
    keys = ["completion_window_rps", "primary_joint_violation_fraction"]
    for ax, key, title, ylabel in zip(axes, keys, ("Fixed completion-time window", "All planned primary arrivals"),
                                    ("Successful completions / window s", "Joint reference-SLO violation (%)")):
        for index, seed in enumerate(seeds):
            paired_points = []
            for arm_index, arm in enumerate(arm_defs):
                slot = next(s for s in data["slots"] if s["seed"] == seed and s["arm"] == arm["id"])
                x = index + (arm_index - .5) * .15
                available = [attempt for attempt in slot["attempts"] if attempt[key] is not None]
                for attempt_index, attempt in enumerate(available):
                    value = attempt[key] * (100 if key.endswith("fraction") else 1)
                    complete = slot["complete_identity_matched_pair"] and attempt["complete_for_pairing"]
                    point_x = x + (attempt_index - (len(available) - 1) / 2) * .035
                    ax.scatter(point_x, value, s=34, edgecolors=COLORS[arm_index * 5], facecolors=COLORS[arm_index * 5] if complete else "white", marker="o" if arm_index == 0 else "s", zorder=4)
                    if complete and len(slot["attempts"]) == 1:
                        paired_points.append((point_x, value))
                if not available:
                    ax.text(x, .035 + arm_index * .08, "missing" if not slot["attempts"] else "unavailable", transform=ax.get_xaxis_transform(), rotation=90, ha="center", va="bottom", fontsize=7, color="0.45")
                if len(slot["attempts"]) > 1:
                    ax.text(index, .985 - arm_index * .025, f"{arm['id']}: {len(slot['attempts'])} attempts", transform=ax.get_xaxis_transform(), ha="center", va="top", fontsize=6)
            if len(paired_points) == 2:
                ax.plot(*zip(*paired_points), color="0.65", lw=1, zorder=2)
            pair_good = any(s["complete_identity_matched_pair"] for s in data["slots"] if s["seed"] == seed)
            if not pair_good:
                ax.axvspan(index - .35, index + .35, color="0.94", zorder=0)
        ax.set_title(title)
        ax.set_ylabel(ylabel)
        ax.set_xlabel("Deployment / seed pair")
        ax.set_xticks(range(len(seeds)), [str(s) for s in seeds], rotation=40, ha="right")
        ax.set_ylim(bottom=0)
        if key.endswith("fraction"):
            ax.set_ylim(0, 105)
        else:
            known_rates = [attempt[key] for slot in data["slots"] for attempt in slot["attempts"] if attempt[key] is not None]
            ax.set_ylim(0, max(known_rates, default=1) * 1.16 or 1)
        ax.grid(axis="y", alpha=.2)
    handles = [Line2D([], [], color=COLORS[i * 5], marker="o" if i == 0 else "s", linestyle="none", label=arm["id"]) for i, arm in enumerate(arm_defs)]
    handles.append(Line2D([], [], color="0.4", marker="o", markerfacecolor="white", linestyle="none", label="Incomplete / inconsistent pair"))
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=False, fontsize=8)
    fig.text(.5, .91, f"Complete identity-matched pairs: {data['complete_pair_count']}/{data['planned_pair_count']}; unplanned/malformed records: {data['unplanned_record_count']}", ha="center", fontsize=9)
    fig.subplots_adjust(top=.78, bottom=.25, wspace=.27)
    save(fig, "paired-serving", args.output, args.private_preview_dir, args.fixture)
    write(args.output / "figure-data.json", data)
    caption = ("# Figure caption\n\n" + ("SYNTHETIC FIXTURE. No experimental evidence.\n\n" if args.fixture else "") +
               f"Paired serving observations over the declared {data['design']['primary_window_s']:g}-second primary window. Left: successful completions with done timestamps inside that fixed window, divided by its duration. Arrival-cohort completions including drain are never substituted. Right: joint operational-reference TTFT/TPOT violations over every planned primary arrival, retaining failures, unfinished/never-dispatched requests and unknown usage according to the audited report. All planned seeds are shown; unavailable values are labeled and duplicate attempts remain visible. Filled points/connecting segments indicate complete identity-matched deployment/seed pairs; open points and shaded columns remain descriptive incomplete evidence. The paired unit is deployment/seed, not request or sub-window; execution order is deterministic and alternating, not randomized. No new inference threshold is applied. All-wave successful-request latency quantiles are not primary-cohort quantiles and are not plotted as such. Finite-window observations do not establish long-horizon SLO, semantic-quality, or controller guarantees.\n\n" + BOUNDARY + "\n")
    (args.output / "captions.md").write_text(caption, encoding="utf-8")
    provenance(args.output, {"pair_summary": args.summary}, args.fixture)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("p0")
    p.add_argument("--predictors", type=Path, required=True)
    p.add_argument("--results", type=Path, required=True)
    p.add_argument("--inrange", type=int, nargs="+", default=[1936, 3600, 6084])
    p.add_argument("--extrapolation", type=int, nargs="+", default=[9216, 10816, 12544])
    p.add_argument("--repeats", type=int, default=2)
    p.set_defaults(run=plot_p0)
    p = sub.add_parser("pairs")
    p.add_argument("--summary", type=Path, required=True)
    p.set_defaults(run=plot_pairs)
    for p in sub.choices.values():
        p.add_argument("--output", type=Path, required=True)
        p.add_argument("--private-preview-dir", type=Path)
        p.add_argument("--fixture", action="store_true", help="Prominent synthetic-fixture watermark")
    args = parser.parse_args(argv)
    args.run(args)
    print(json.dumps({"figures_written": True, "synthetic_fixture": args.fixture}))


if __name__ == "__main__":
    main()
