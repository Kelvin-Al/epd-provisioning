"""Fixed-bin exploratory diagnostics. Dependencies: numpy, matplotlib.

Inputs must first receive the campaign's independent audit. This is a plotter,
not a validator, fit procedure, significance test or acceptance gate.
"""

import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def compliant(record, reference, planned_ns, planned_latency=False):
    if record is None or record.get("status") != "success" or record.get("finish_reason") not in ("stop", "length"):
        return False
    input_tokens, output_tokens = record.get("input_tokens"), record.get("output_tokens")
    dispatch, first, done = (record.get(key) for key in ("actual_dispatch_mono_ns", "first_token_mono_ns", "done_mono_ns"))
    if type(input_tokens) is not int or input_tokens < 0 or type(output_tokens) is not int or output_tokens < 2 or not all(type(x) is int for x in (dispatch, first, done)) or not dispatch <= first <= done:
        return False
    latency_origin = planned_ns if planned_latency else dispatch
    ttft = (first - latency_origin) / 1e6
    tpot = (done - first) / 1e6 / (output_tokens - 1)
    return ttft <= reference["ttft_ms"] and tpot <= reference["tpot_ms"]


def reduce(manifest, schedule, events, config, summary, runner, metric_rows, width=60):
    duration = manifest["duration_s"]
    if width != 60 or not finite(duration) or duration <= 0 or duration % width:
        raise ValueError("Use complete fixed 60-second bins; no fractional tail is silently dropped")
    ids = [row["request_id"] for row in schedule]
    id_set = set(ids)
    if len(schedule) != manifest["request_count"] or len(ids) != len(set(ids)):
        raise ValueError("Frozen schedule count/identity mismatch")
    if any(not finite(row.get("planned_offset_s")) or not 0 <= row["planned_offset_s"] < duration for row in schedule):
        raise ValueError("Planned arrival outside the declared window")
    terminals = {}
    for record in events:
        if record.get("event") in ("result", "not_dispatched"):
            identifier = record.get("request_id")
            if identifier not in id_set or identifier in terminals:
                raise ValueError("Unexpected/duplicated terminal identity; no silent filtering")
            terminals[identifier] = record
    start = config["start_mono_ns"]
    end = summary.get("end_mono_ns")
    cutoff = config.get("cutoff_mono_ns")
    if type(start) is not int or type(end) is not int or type(cutoff) is not int:
        raise ValueError("Monotonic observation/dispatch boundaries required")
    reference = manifest["reference_slo"]
    bins = []
    for begin in range(0, int(duration), width):
        stop = begin + width
        cohort = [row for row in schedule if begin <= row["planned_offset_s"] < stop]
        missing = sum(row["request_id"] not in terminals for row in cohort)
        actual_violations = sum(not compliant(terminals.get(row["request_id"]), reference,
                                            start + round(row["planned_offset_s"] * 1e9)) for row in cohort)
        planned_violations = sum(not compliant(terminals.get(row["request_id"]), reference,
                                             start + round(row["planned_offset_s"] * 1e9), True) for row in cohort)
        completions = sum(record.get("status") == "success" and record.get("finish_reason") in ("stop", "length") and type(record.get("done_mono_ns")) is int
                          and begin <= (record["done_mono_ns"] - start) / 1e9 < stop for record in terminals.values())
        observed = end >= start + round(stop * 1e9)
        dispatched = cutoff >= start + round(stop * 1e9) and all(type(terminals.get(row["request_id"], {}).get("actual_dispatch_mono_ns")) is int for row in cohort)
        bins.append({"start_s": begin, "end_s": stop, "primary_bin": manifest["primary_start_s"] <= begin and stop <= manifest["primary_end_s"],
                     "planned_arrivals": len(cohort), "missing_terminal_count": missing,
                     "joint_reference_violations_actual_dispatch": actual_violations,
                     "joint_reference_violation_fraction_actual_dispatch": actual_violations / len(cohort) if cohort else None,
                     "joint_reference_violations_planned_arrival": planned_violations,
                     "joint_reference_violation_fraction_planned_arrival": planned_violations / len(cohort) if cohort else None,
                     "successful_completions_by_done_time": completions, "completion_window_throughput_rps": completions / width if observed else None,
                     "observation_window_complete": observed, "dispatch_window_complete": dispatched})
    roles = runner["worker_roles_by_port"]
    if any(role not in ("encoder", "pd") for role in roles.values()):
        raise ValueError("Unknown worker role")
    worker_names, counts = {}, {"encoder": 0, "pd": 0}
    for port, role in sorted(roles.items(), key=lambda item: int(item[0])):
        counts[role] += 1
        worker_names[str(port)] = ("E" if role == "encoder" else "PD") + str(counts[role])
    queues = {name: [[] for _ in bins] for name in worker_names.values()}
    for sample in metric_rows:
        port, timestamp = str(sample.get("port")), sample.get("monotonic_ns")
        if port not in worker_names or type(timestamp) is not int:
            continue
        offset = (timestamp - start) / 1e9
        if not 0 <= offset < duration:
            continue
        values = []
        for line in sample.get("metrics", []):
            match = re.fullmatch(r'vllm:num_requests_waiting(?:\{.*\})?\s+([^\s]+)(?:\s+\d+)?', line)
            if match:
                value = float(match[1])
                if not math.isfinite(value) or value < 0:
                    raise ValueError("Invalid waiting gauge")
                values.append(value)
        if values:
            queues[worker_names[port]][int(offset // width)].append(sum(values))
    queue_summary = {name: [{"sample_count": len(values), "mean_sampled_waiting": float(np.mean(values)) if values else None,
                             "peak_sampled_waiting": max(values) if values else None} for values in samples] for name, samples in queues.items()}

    def window(begin, stop):
        selected = [row for row in bins if begin <= row["start_s"] and row["end_s"] <= stop]
        n = sum(row["planned_arrivals"] for row in selected)
        violations = sum(row["joint_reference_violations_actual_dispatch"] for row in selected)
        observed = all(row["observation_window_complete"] for row in selected)
        completed = sum(row["successful_completions_by_done_time"] for row in selected)
        return {"start_s": begin, "end_s": stop, "duration_s": stop - begin, "planned_arrivals": n,
                "missing_terminal_count": sum(row["missing_terminal_count"] for row in selected),
                "joint_reference_violations_actual_dispatch": violations,
                "joint_reference_violation_fraction_actual_dispatch": violations / n if n else None,
                "successful_completions_by_done_time": completed,
                "completion_window_throughput_rps": completed / (stop - begin) if observed else None,
                "observation_window_complete": observed, "dispatch_window_complete": all(row["dispatch_window_complete"] for row in selected)}
    return {"classification": "exploratory_post_planned_single_seed", "bin_width_s": width, "seed": manifest["seed"],
            "reference_slo": reference, "bins": bins, "worker_queues": queue_summary,
            "full_window": window(0, duration), "primary_window": window(manifest["primary_start_s"], manifest["primary_end_s"]),
            "terminal_count": len(terminals), "planned_request_count": len(schedule),
            "queue_mean_definition": "Arithmetic mean of observed waiting-gauge scrapes within each fixed bin, not a time-weighted integral or confidence interval"}


def render(data, output, preview, fixture):
    if preview.resolve().is_relative_to(output.resolve()):
        raise ValueError("Private PNG must be outside the public output directory")
    output.mkdir(parents=True, exist_ok=False)
    preview.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "svg.fonttype": "none", "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.2))
    bins = data["bins"]
    x = [(row["start_s"] + row["end_s"]) / 2 for row in bins]
    axes[0, 0].plot(x, [row["completion_window_throughput_rps"] if row["completion_window_throughput_rps"] is not None else np.nan for row in bins], "o-", color="#0072B2", ms=3)
    axes[0, 0].set(title="Completions by done timestamp", ylabel="Successful completions/s (60-s bins)")
    axes[0, 1].plot(x, [100 * row["joint_reference_violation_fraction_actual_dispatch"] if row["joint_reference_violation_fraction_actual_dispatch"] is not None else np.nan for row in bins], "s-", color="#D55E00", ms=3)
    axes[0, 1].set(title="Joint reference violations by planned-arrival cohort", ylabel="Violations / all planned arrivals (%)", ylim=(0, 105))
    colors = ["#0072B2", "#56B4E9", "#D55E00", "#E69F00", "#009E73", "#CC79A7"]
    for index, (name, values) in enumerate(data["worker_queues"].items()):
        for ax, metric in zip(axes[1], ("mean_sampled_waiting", "peak_sampled_waiting")):
            ax.plot(x, [row[metric] if row[metric] is not None else np.nan for row in values], marker="o", ms=2.5,
                    linestyle="--" if name.startswith("PD") else "-", color=colors[index % len(colors)], label=name)
    axes[1, 0].set(title="Mean sampled waiting requests", ylabel="Requests per worker")
    axes[1, 1].set(title="Peak sampled waiting requests", ylabel="Requests per worker")
    begin, stop = data["primary_window"]["start_s"], data["primary_window"]["end_s"]
    duration = data["full_window"]["end_s"]
    for ax in axes.flat:
        ax.axvspan(0, begin, color="0.93", zorder=0)
        ax.axvspan(stop, duration, color="0.93", zorder=0)
        ax.axvline(begin, color="0.5", ls=":", lw=.8)
        ax.axvline(stop, color="0.5", ls=":", lw=.8)
        ax.set(xlabel="Seconds since client measurement start", xlim=(0, duration))
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=.2)
    axes[1, 1].legend(frameon=False, ncol=2, fontsize=8)
    title = "Exploratory single-seed diagnostic; fixed 60-second bins"
    if fixture:
        title = "SYNTHETIC FIXTURE — NOT EXPERIMENTAL EVIDENCE"
    fig.suptitle(title, y=.98, fontsize=11, color="#9B1C20" if fixture else "black")
    fig.text(.5, .94, f"Planned requests: {data['planned_request_count']}; terminal records: {data['terminal_count']}; primary [{begin:g}, {stop:g}) s", ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, .91), h_pad=1.8, w_pad=2)
    fig.savefig(output / "stability-timeseries.svg", metadata={"Date": None, "Creator": "stability_inputs/diagnostics/plot_stability.py"})
    fig.savefig(preview / "stability-timeseries.png", dpi=170)
    plt.close(fig)
    (output / "figure-data.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    caption = ("# Figure caption\n\n" + ("SYNTHETIC FIXTURE. No experimental evidence.\n\n" if fixture else "") +
               "Post-planned single-seed exploratory diagnostic. Shading marks the two trim intervals; the fixed primary interval is unshaded. Top left counts successful completions by done timestamp within each 60-second bin, never arrival-cohort completions including drain. Top right groups every planned arrival by its planned offset and reports joint TTFT/TPOT reference violations using actual-dispatch latency; missing terminal/usage information remains in that denominator as unknown/violation. Planned-to-first reference counts are separately retained in the sidecar. Queue means and peaks are reported separately for each worker from observed waiting-gauge scrapes; means are arithmetic sample means and peaks are sampled maxima, not time-integral means or population bounds. Missing queue bins and incompletely observed throughput bins are null/gaps, never zero. No confidence interval, paired inference or new scientific threshold is applied. All requests from the full arrival interval remain in the outcome accounting, including those terminating in drain; completions after the fixed full window are not moved into it. This addition does not replace original P1/P2 trials and cannot establish answer quality or a long-horizon stability/SLO guarantee.\n")
    (output / "caption.md").write_text(caption, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "events", "config", "summary", "runner", "metrics", "output", "private-preview"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args()
    manifest = read(args.manifest)
    schedule_path = (args.manifest.parent / manifest["requests_file"]).resolve()
    if not schedule_path.is_relative_to(args.manifest.parent.resolve()):
        raise ValueError("Schedule reference leaves its frozen manifest directory")
    if manifest.get("request_schedule_sha256") is not None and sha(schedule_path) != manifest["request_schedule_sha256"]:
        raise ValueError("Schedule bytes do not match the frozen manifest")
    data = reduce(manifest, rows(schedule_path), rows(args.events), read(args.config), read(args.summary), read(args.runner), rows(args.metrics))
    render(data, args.output, args.private_preview, args.fixture)
    provenance = {"classification": "exploratory_post_planned_single_seed", "synthetic_fixture": args.fixture,
                  "plotter_sha256": sha(Path(__file__)), "requires_prior_independent_input_audit": True,
                  "source_sha256": {name: sha(getattr(args, name)) for name in ("manifest", "events", "config", "summary", "runner", "metrics")},
                  "requests_sha256": sha(schedule_path), "software": {"python": platform.python_version(), "numpy": np.__version__, "matplotlib": matplotlib.__version__}}
    (args.output / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
