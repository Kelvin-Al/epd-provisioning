"""Prepare, capture, freeze, and score a predeclared EPD estimator experiment."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys

import numpy as np
from numpy.polynomial import Polynomial

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
from reference.epd_capture import read_events, reduce_window, window_events
from reference.epd_demand import fit_encoder


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def one_replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unsupported source layout for adapter anchor: {old[:70]!r}")
    return text.replace(old, new, 1)


def audited_profiling(source):
    """Count physical forward invocations in both profiled and unprofiled paths."""
    start = source.index("@contextmanager\ndef gpu_forward(num_items: int):")
    end = source.index("\ndef profile_encoder_batch", start)
    replacement = '''@cache
def _prospective_forward_fd():
    return os.open(os.environ["EPD_FORWARD_AUDIT_FILE"], os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)


def _prospective_forward(items, begin, status):
    if os.environ.get("EPD_FORWARD_AUDIT_FILE"):
        event = {"stage": "visual_forward", "start_ns": begin, "time_ns": time.monotonic_ns(),
                 "items": items, "status": status}
        os.write(_prospective_forward_fd(), (json.dumps(event) + "\\n").encode())


@contextmanager
def gpu_forward(num_items: int):
    events = _gpu_events.get()
    begin = time.monotonic_ns()
    if events is None:
        try:
            yield
        except BaseException:
            _prospective_forward(num_items, begin, "failed")
            raise
        else:
            _prospective_forward(num_items, begin, "completed")
        return
    import torch
    before = torch.cuda.Event(enable_timing=True)
    after = torch.cuda.Event(enable_timing=True)
    before.record()
    try:
        yield
    except BaseException:
        _prospective_forward(num_items, begin, "failed")
        raise
    else:
        after.record()
        events.append((before, after, num_items))
        _prospective_forward(num_items, begin, "completed")

'''
    return source[:start] + replacement + source[end:]


def sparse_overlay(source, output, patches):
    """Mirror the active package without modifying source or copying all weights/code."""
    if any(not (source / name).is_file() for name in patches):
        raise ValueError("The active vLLM package lacks a required profiling module")
    output.mkdir(parents=True, exist_ok=False)
    def mirror(relative=Path()):
        for entry in (source / relative).iterdir():
            rel = relative / entry.name
            target = output / rel
            if rel.as_posix() in patches:
                shutil.copyfile(patches[rel.as_posix()], target)
            elif any(name.startswith(rel.as_posix() + "/") for name in patches):
                target.mkdir()
                mirror(rel)
            else:
                target.symlink_to(entry.resolve(), target_is_directory=entry.is_dir())
    mirror()


def evaluate_lanes(model, tokens):
    # Extrapolation is an explicitly predeclared research condition. The
    # production library correctly rejects it; this harness evaluates the
    # frozen polynomials without changing their support metadata or clipping.
    return {lane: float(Polynomial(coefficients)(tokens) / model["parallelism"][lane])
            for lane, coefficients in model["saturated_ms"].items()}


def old_rate(model, tokens):
    lanes = evaluate_lanes(model["encoder"], tokens)
    if min(lanes.values()) < 0 or max(lanes.values()) <= 0:
        raise ValueError("The predeclared old-model rate rule is invalid at this anchor")
    return 1000 / max(lanes.values())


def prepare(args):
    cfg = read(args.config)
    if cfg["central_fraction"] != 0.6:
        raise ValueError("The archived span reducer requires the declared central fraction 0.6")
    old = read(args.old_model)
    output = args.output.resolve()
    if output.exists():
        raise ValueError("Preparation needs a new output directory; do not overwrite a frozen plan")
    output.mkdir(parents=True)
    shutil.copyfile(args.old_model, output / "old-frozen-model.json")
    shutil.copyfile(args.config, output / "config.json")
    training = cfg["training_visual_tokens"]
    in_range = cfg["heldout_in_range_visual_tokens"]
    extrapolation = cfg["heldout_extrapolation_visual_tokens"]
    all_tokens = training + in_range + extrapolation
    if len(set(all_tokens)) != len(all_tokens) or any(math.isqrt(v) ** 2 != v for v in all_tokens):
        raise ValueError("Require distinct square token anchors")
    waves = {"training": [], "heldout": []}
    for phase, tokens_list, seed_bases, seconds, order_seed in [
        ("training", training, [cfg["training_seed_base"]], cfg["training_saturation_seconds"], cfg["training_order_seed"]),
        ("heldout", in_range + extrapolation, cfg["heldout_seed_bases"], cfg["heldout_saturation_seconds"], cfg["heldout_order_seed"]),
    ]:
        pairs = [(index, tokens, repeat, seed_base) for repeat, seed_base in enumerate(seed_bases)
                 for index, tokens in enumerate(tokens_list)]
        random.Random(order_seed).shuffle(pairs)
        for index, tokens, repeat, seed_base in pairs:
            size = 28 * math.isqrt(tokens)
            rate = round(min(cfg["max_offered_rps"], cfg["rate_multiplier"] * old_rate(old, tokens)), cfg["rate_decimal_places"])
            common = {"visual_tokens": tokens, "pixels": size, "repeat": repeat,
                      "group": "training" if phase == "training" else ("in_range" if tokens in in_range else "extrapolation"),
                      "buckets": str({(size, size, 1): 1.0}), "input_len": cfg["input_tokens"],
                      "output_len": cfg["output_tokens"], "range_ratio": 0}
            waves[phase].extend([
                {**common, "name": f"serial-{repeat}-{tokens}", "serial": True, "prompts": cfg["serial_requests"],
                 "rate": 1, "seed": seed_base + 2 * index},
                {**common, "name": f"saturated-{repeat}-{tokens}", "seconds": seconds,
                 "rate": rate, "prompts": max(8, round(rate * seconds)), "seed": seed_base + 2 * index + 1},
            ])

    legacy = args.legacy_runner.read_text(encoding="utf-8")
    adapted = one_replace(legacy, '                    "8192",', '                    str(args.max_model_len),')
    adapted = one_replace(adapted, '    parser.add_argument("--seconds", type=int, default=90)',
                          '    parser.add_argument("--max-model-len", type=int, default=16384)\n'
                          '    parser.add_argument("--model-revision", required=True)\n'
                          '    parser.add_argument("--proxy-path", type=Path)\n'
                          '    parser.add_argument("--seconds", type=int, default=90)')
    adapted = one_replace(adapted, '    if not proxy.is_file() or not shutil.which("vllm"):',
                          '    proxy = args.proxy_path or proxy\n    if not proxy.is_file() or not shutil.which("vllm"):')
    adapted = one_replace(adapted, '                    args.model,\n                    "--host",',
                          '                    args.model,\n                    "--revision", args.model_revision,\n                    "--host",')
    adapted = one_replace(adapted, '        print(f"Starting {name}", flush=True)',
                          '        if command[:3] == ["vllm", "bench", "serve"]:\n'
                          '            env = {**os.environ, "EPD_IMAGE_HASH_LOG": str(args.output / f"{name}-images.jsonl"),\n'
                          '                   "PYTHONPATH": str(Path(__file__).parent) + os.pathsep + os.environ.get("PYTHONPATH", "")}\n'
                          '        print(f"Starting {name}", flush=True)')
    adapted = one_replace(adapted, '                env["VLLM_MEDIA_LOADING_THREAD_COUNT"] = "1"',
                          '                env["VLLM_MEDIA_LOADING_THREAD_COUNT"] = "1"\n'
                          '                env["EPD_FORWARD_AUDIT_FILE"] = str(args.output / "forward-audit.jsonl")')
    (output / "runner.py").write_text(adapted, encoding="utf-8")
    shutil.copyfile(ROOT / "sitecustomize.py", output / "sitecustomize.py")
    proxy = args.proxy_source.read_text(encoding="utf-8")
    proxy = one_replace(proxy, '    mm_items = extract_mm_items(orig_request)\n',
                         '    mm_items = extract_mm_items(orig_request)\n'
                         '    import hashlib as _prospective_hashlib\n'
                         '    for _idx, _item in enumerate(mm_items):\n'
                         '        _item["uuid"] = _prospective_hashlib.sha256(f"prospective:{req_id}:{_idx}".encode()).hexdigest()\n')
    (output / "cold-proxy.py").write_text(proxy, encoding="utf-8")
    profile = audited_profiling(args.profile_source.read_text(encoding="utf-8"))
    (output / "epd_profiling.py").write_text(profile, encoding="utf-8")
    compile(adapted, "runner.py", "exec")
    compile(proxy, "cold-proxy.py", "exec")
    compile(profile, "epd_profiling.py", "exec")
    for phase in waves:
        write(output / f"{phase}-waves.json", waves[phase])
    protocol = {"schema_version": 1, "created_utc": datetime.now(timezone.utc).isoformat(),
                "config": cfg, "old_model_sha256": digest(args.old_model), "waves": waves,
                "source_identity": {"legacy_runner_sha256": digest(args.legacy_runner), "proxy_sha256": digest(args.proxy_source),
                                    "profiling_source_sha256": digest(args.profile_source)},
                "harness_files": {p.relative_to(ROOT).as_posix(): digest(p) for p in [
                    ROOT / "prospective.py", ROOT / "sitecustomize.py", ROOT / "reference/epd_capture.py",
                    ROOT / "reference/epd_demand.py", ROOT / "third_party/modserve/model.py"]},
                "prepared_files": {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()},
                "qualification": "INCONCLUSIVE until predeclared checks and review are complete"}
    write(output / "protocol.json", protocol)
    (output / "protocol.sha256").write_text(digest(output / "protocol.json") + "\n")
    print(json.dumps({"prepared": True, "training_wave_count": len(waves["training"]),
                      "heldout_wave_count": len(waves["heldout"]), "protocol_sha256": digest(output / "protocol.json")}))


def check_plan(path):
    protocol = read(path)
    if digest(path) != path.with_suffix(".sha256").read_text().strip():
        raise ValueError("Protocol hash changed")
    for filename, expected in protocol["prepared_files"].items():
        if digest(path.parent / filename) != expected:
            raise ValueError(f"Prepared input changed: {filename}")
    for filename, expected in protocol["harness_files"].items():
        if digest(ROOT / filename) != expected:
            raise ValueError(f"Frozen harness changed: {filename}")
    return protocol


def run_phase(args):
    protocol = check_plan(args.plan)
    cfg = protocol["config"]
    if args.phase == "heldout":
        if args.frozen is None or digest(args.frozen) != args.frozen.with_suffix(".sha256").read_text().strip():
            raise ValueError("Held-out capture requires the already-frozen predictors and matching hash")
        if read(args.frozen)["protocol_sha256"] != digest(args.plan):
            raise ValueError("Predictors cite a different prospective protocol")
        if digest(args.frozen.with_name("random-forests.joblib")) != read(args.frozen)["random_forest"]["model_sha256"]:
            raise ValueError("Frozen random-forest model artifact changed")
    command = [sys.executable, str(args.plan.parent / "runner.py"), "--repo", str(args.engine_root),
               "--output", str(args.output), "--waves", str(args.plan.parent / f"{args.phase}-waves.json"),
               "--encoders", str(cfg["encoder_gpus"]), "--pd", str(cfg["pd_gpus"]),
               "--encoder-max-seqs", str(cfg["encoder_max_seqs"]), "--pd-kv-bytes", str(cfg["pd_kv_bytes"]),
               "--pd-chunk", str(cfg["pd_chunk_tokens"]), "--max-model-len", str(cfg["max_model_len"]),
               "--model", cfg["model"], "--model-revision", cfg["model_revision"], "--profile", "--base-port", str(args.base_port),
               "--startup-timeout", str(args.startup_timeout), "--proxy-path", str(args.plan.parent / "cold-proxy.py")]
    if args.dry_run:
        print(json.dumps(command))
    else:
        package_spec = importlib.util.find_spec("vllm")
        if package_spec is None or not package_spec.submodule_search_locations:
            raise RuntimeError("Run inside the prepared profiling vLLM environment")
        package = Path(next(iter(package_spec.submodule_search_locations)))
        overlay = args.output.parent / (args.output.name + "-profiling-overlay")
        overlay.mkdir(parents=True, exist_ok=False)
        sparse_overlay(package, overlay / "vllm", {"epd_profiling.py": args.plan.parent / "epd_profiling.py"})
        environment = {**os.environ, "PYTHONPATH": str(overlay) + os.pathsep + os.environ.get("PYTHONPATH", ""),
                       "PYTHONDONTWRITEBYTECODE": "1"}
        subprocess.run(command, env=environment, check=True)


def metric_summary(path, start_ns, end_ns):
    by_port = defaultdict(list)
    for line in path.read_text().splitlines():
        row = json.loads(line)
        if not start_ns <= row["monotonic_ns"] <= end_ns:
            continue
        finished = defaultdict(float)
        waiting = 0.0
        for value in row["metrics"]:
            if value.startswith("vllm:request_success_total{"):
                reason = re.search(r'finished_reason="([^"]*)"', value)
                finished[reason.group(1) if reason else "unlabelled"] += float(value.rsplit(maxsplit=1)[-1])
            if value.startswith("vllm:num_requests_waiting{"):
                waiting += float(value.rsplit(maxsplit=1)[-1])
        if finished:
            by_port[row["port"]].append((row["monotonic_ns"], dict(finished), waiting))
    result = {}
    for port, samples in by_port.items():
        if len(samples) >= 2:
            seconds = (samples[-1][0] - samples[0][0]) / 1e9
            reasons = set().union(*(sample[1] for sample in samples))
            deltas = {reason: samples[-1][1].get(reason, 0) - samples[0][1].get(reason, 0) for reason in reasons}
            resets = any(b[1].get(reason, 0) < a[1].get(reason, 0)
                         for a, b in zip(samples, samples[1:]) for reason in reasons)
            result[port] = {"completion_rps": sum(deltas.get(reason, 0) for reason in ["stop", "length"]) / seconds,
                            "mean_waiting": float(np.mean([r[2] for r in samples])),
                            "peak_waiting": max(r[2] for r in samples), "samples": len(samples),
                            "start_monotonic_ns": samples[0][0], "end_monotonic_ns": samples[-1][0],
                            "finished_reason_start": samples[0][1], "finished_reason_end": samples[-1][1],
                            "finished_reason_deltas": deltas, "counter_reset": resets,
                            "non_success_finishes": sum(max(0, value) for reason, value in deltas.items() if reason not in {"stop", "length"})}
    return result


def capture_rows(protocol, phase, capture):
    events = read_events(capture / "native-profile")
    run_config = read(capture / "run-config.json")
    e_port, pd_port = run_config["base_port"] + 1, run_config["base_port"] + 2
    cfg = protocol["config"]
    eligibility = cfg["eligibility"]
    rows = []
    forward_path = capture / "forward-audit.jsonl"
    actual_forward_records = [json.loads(line) for line in forward_path.read_text().splitlines()] if forward_path.exists() else []
    scheduled = {row["name"]: row for row in protocol["waves"][phase]}
    for sat in [row for row in scheduled.values() if row["name"].startswith("saturated-")]:
        serial_name = sat["name"].replace("saturated-", "serial-", 1)
        reasons = []
        try:
            serial_window = read(capture / f"{serial_name}-window.json")
            sat_window = read(capture / f"{sat['name']}-window.json")
            serial_events = window_events(events, serial_window, central=False)
            saturated_events = window_events(events, sat_window, central=True)
            tokens, serial_ms, serial_stats = reduce_window(serial_events, serial=True)
            sat_tokens, saturation_ms, sat_stats = reduce_window(saturated_events, serial=False)
            if tokens != sat["visual_tokens"] or sat_tokens != tokens:
                reasons.append("observed_visual_token_count_mismatch")
            if serial_stats["serial_unattributed_ms"] > eligibility["serial_timeline_residual_max_ms"]:
                reasons.append("serial_timeline_not_closed")
            all_wave = window_events(events, sat_window, central=False)
            forward_audit = {}
            for name, window in [(serial_name, serial_window), (sat["name"], sat_window)]:
                successful = [r for r in window_events(events, window, central=False)
                              if r["stage"] == "request" and r.get("status") == 200]
                forwards = [r for r in actual_forward_records if window["begin_ns"] <= r["start_ns"] <= r["time_ns"] <= window["end_ns"]
                            and r["status"] == "completed"]
                forward_audit[name] = {"successful_encoder_requests": len(successful), "actual_visual_forwards": len(forwards)}
                if eligibility["require_one_forward_per_successful_encoder_request"] and (not forwards or any(f.get("items") != 1 for f in forwards) or len(forwards) != len(successful)):
                    reasons.append("cold_forward_audit_failed:" + name)
            first = min(r["start_ns"] for r in all_wave if r["stage"] == "ingress")
            start = first + 0.2e9 * sat_window["offered_seconds"]
            end = first + 0.8e9 * sat_window["offered_seconds"]
            counters = metric_summary(capture / f"{sat['name']}-metrics.jsonl", start, end)
            encoder = counters.get(e_port)
            pd = counters.get(pd_port)
            if not encoder or encoder["mean_waiting"] <= eligibility["encoder_mean_waiting_must_exceed"]:
                reasons.append("encoder_not_backlogged_or_missing_metrics")
            if not pd or pd["mean_waiting"] > eligibility["pd_mean_waiting_maximum"]:
                reasons.append("pd_not_qualified_as_nonbinding")
            for role, counter in [("encoder", encoder), ("pd", pd)]:
                if counter and (counter["counter_reset"] or counter["non_success_finishes"]):
                    reasons.append(role + "_counter_reset_or_non_success_finish")
            outcomes = [read(capture / f"{name}.json") for name in [serial_name, sat["name"]]]
            if any(outcome.get("failed", 0) for outcome in outcomes):
                reasons.append("failed_benchmark_requests")
            images = []
            for name in [serial_name, sat["name"]]:
                image_path = capture / f"{name}-images.jsonl"
                wave_images = [json.loads(line) for line in image_path.read_text().splitlines()] if image_path.exists() else []
                if eligibility["require_fresh_jpeg_hashes"] and not wave_images:
                    reasons.append("missing_actual_jpeg_hashes:" + name)
                images += wave_images
            hashes = [r["sha256"] for r in images]
            if eligibility["require_fresh_jpeg_hashes"] and len(set(hashes)) != len(hashes):
                reasons.append("duplicate_generated_jpeg_payload")
            seconds = 0.6 * sat_window["offered_seconds"]
            rows.append({"visual_tokens": tokens, "repeat": sat["repeat"], "group": sat["group"],
                         "serial_ms": serial_ms, "saturated_ms": saturation_ms,
                         "serial_wall_ms": serial_stats["serial_wall_ms"],
                         "observed_e_rps": sat_stats["completions"] / seconds,
                         "central_completions": sat_stats["completions"], "central_seconds": seconds,
                         "counters": {"encoder": encoder, "pd": pd},
                         "forward_audit": forward_audit,
                         "image_hashes": hashes, "seeds": {"serial": scheduled[serial_name]["seed"], "saturated": sat["seed"]},
                         "eligible": not reasons, "ineligibility_reasons": reasons})
        except Exception as error:
            rows.append({"visual_tokens": sat["visual_tokens"], "repeat": sat["repeat"], "group": sat["group"],
                         "eligible": False, "ineligibility_reasons": [type(error).__name__ + ": " + str(error)]})
    return rows


def freeze(args):
    protocol = check_plan(args.plan)
    if args.output.exists():
        raise ValueError("Refuse to overwrite frozen predictors")
    rows = capture_rows(protocol, "training", args.capture)
    write(args.output.parent / "training-reduction.json", rows)
    if not rows or not all(row["eligible"] for row in rows):
        raise ValueError("Training contains unqualified anchors; preserve the capture without retuning rates")
    model = fit_encoder({"anchors": rows, "parallelism": dict.fromkeys(rows[0]["saturated_ms"], 1)})
    tokens = np.array([row["visual_tokens"] for row in rows])
    coefficients = {"direct_X_quad": Polynomial.fit(tokens, [r["saturated_ms"]["X"] for r in rows], 2).convert().coef.tolist(),
                    "G_quad": Polynomial.fit(tokens, [r["saturated_ms"]["G"] for r in rows], 2).convert().coef.tolist(),
                    "direct_saturation": Polynomial.fit(tokens, [1000 / r["observed_e_rps"] for r in rows], 2).convert().coef.tolist()}
    source = ROOT / "third_party/modserve/model.py"
    spec = importlib.util.spec_from_file_location("pinned_modserve", source)
    rf_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rf_module)
    forests = {}
    rf_config = protocol["config"]["random_forest"]
    for lane in ["X", "G"]:
        points = [{"parallelism": 1, "batch": 1, "load_unit": float(r["visual_tokens"]),
                   "latency_ms": float(r["saturated_ms"][lane])} for r in rows]
        forests[lane] = rf_module.StageModel.fit(points, stage=lane, n_estimators=rf_config["trees"], random_state=rf_config["random_state"])
    predictions = {}
    for tokens in protocol["config"]["heldout_in_range_visual_tokens"] + protocol["config"]["heldout_extrapolation_visual_tokens"]:
        lanes = evaluate_lanes(model, tokens)
        demands = {"components": max(lanes.values()), "frozen_X_only": lanes["X"],
                   **{name: float(Polynomial(c)(tokens)) for name, c in coefficients.items()},
                   **{f"RF_{lane}": forests[lane].predict_latency(1, 1, tokens) for lane in forests}}
        predictions[str(tokens)] = {"lane_ms": lanes, "demand_ms": demands,
                                     "rate_rps": {name: 1000 / value if value > 0 and math.isfinite(value) else None for name, value in demands.items()}}
    import joblib
    forest_path = args.output.with_name("random-forests.joblib")
    joblib.dump({lane: forest._rf for lane, forest in forests.items()}, forest_path)
    frozen = {"protocol_sha256": digest(args.plan), "training": rows, "components": model,
              "quadratic_coefficients": coefficients, "random_forest": {**rf_config,
              "model_sha256": digest(forest_path), "source_sha256": digest(source)}, "predictions": predictions,
              "frozen_before_heldout_utc": datetime.now(timezone.utc).isoformat()}
    import sklearn
    frozen["fit_runtime"] = {"python": sys.version.split()[0], "numpy": np.__version__, "sklearn": sklearn.__version__, "joblib": joblib.__version__}
    write(args.output, frozen)
    args.output.with_suffix(".sha256").write_text(digest(args.output) + "\n")
    print(json.dumps({"predictors_frozen": True, "sha256": digest(args.output)}))


def score(args):
    protocol = check_plan(args.plan)
    if digest(args.frozen) != args.frozen.with_suffix(".sha256").read_text().strip():
        raise ValueError("Predictor hash changed")
    frozen = read(args.frozen)
    if frozen["protocol_sha256"] != digest(args.plan):
        raise ValueError("Predictors cite another plan")
    rows = capture_rows(protocol, "heldout", args.capture)
    training_hashes = {value for row in frozen["training"] for value in row["image_hashes"]}
    for row in rows:
        if training_hashes.intersection(row.get("image_hashes", [])):
            row["eligible"] = False
            row["ineligibility_reasons"].append("training_heldout_jpeg_overlap")
        row["predictions"] = frozen["predictions"][str(row["visual_tokens"])]
    summary = {}
    for group in ["in_range", "extrapolation"]:
        anchors = defaultdict(list)
        for row in rows:
            if row["group"] == group and row["eligible"]:
                anchors[row["visual_tokens"]].append(row)
        qualified = [samples for samples in anchors.values() if len(samples) == len(protocol["config"]["heldout_seed_bases"])]
        metrics = {}
        if qualified:
            for method in qualified[0][0]["predictions"]["rate_rps"]:
                observed = np.array([np.mean([r["observed_e_rps"] for r in samples]) for samples in qualified])
                estimates = [samples[0]["predictions"]["rate_rps"][method] for samples in qualified]
                if any(value is None for value in estimates):
                    metrics[method] = {"valid": False, "reason": "nonpositive_or_nonfinite_frozen_demand", "predicted_rps": estimates}
                    continue
                predicted = np.array(estimates, dtype=float)
                errors = predicted - observed
                metrics[method] = {"mae_rps": float(np.mean(abs(errors))), "mape_pct": float(100 * np.mean(abs(errors) / observed)),
                                   "rmse_rps": float(np.sqrt(np.mean(errors ** 2))), "bias_rps": float(np.mean(errors))}
        summary[group] = {"qualified_anchor_count": len(qualified), "metrics": metrics}
    write(args.output, {"protocol_sha256": digest(args.plan), "predictor_sha256": digest(args.frozen),
                        "rows": rows, "summary": summary, "campaign_verdict": "INCONCLUSIVE",
                        "limits": "Predeclared estimator experiment; no long-horizon SLO or answer-quality claim. Ineligible points are retained, not retuned."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("prepare")
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--old-model", type=Path, required=True)
    p.add_argument("--legacy-runner", type=Path, required=True)
    p.add_argument("--proxy-source", type=Path, required=True)
    p.add_argument("--profile-source", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.set_defaults(function=prepare)
    p = commands.add_parser("run")
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--phase", choices=["training", "heldout"], required=True)
    p.add_argument("--engine-root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--frozen", type=Path)
    p.add_argument("--base-port", type=int, default=19530)
    p.add_argument("--startup-timeout", type=int, default=900)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(function=run_phase)
    for command, function in [("freeze", freeze), ("score", score)]:
        p = commands.add_parser(command)
        p.add_argument("--plan", type=Path, required=True)
        p.add_argument("--capture", type=Path, required=True)
        p.add_argument("--output", type=Path, required=True)
        if command == "score":
            p.add_argument("--frozen", type=Path, required=True)
        p.set_defaults(function=function)
    args = parser.parse_args()
    args.function(args)


if __name__ == "__main__":
    main()
