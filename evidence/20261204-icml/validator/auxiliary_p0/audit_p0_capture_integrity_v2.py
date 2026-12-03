"""V2 read-only integrity audit: derive auxiliary traffic from actual wave logs."""

import ast
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import statistics


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def jsonlines(path, findings):
    if not path.is_file():
        findings.append("missing:" + path.name)
        return []
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                rows.append(json.loads(line))
            except (ValueError, TypeError):
                findings.append(f"invalid_json:{path.name}:{line_number}")
    return rows


def auxiliary_request_policy(path):
    """Only the observed all-disabled branch has a known exact extra count."""
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    namespaces = [line for line in text.splitlines() if line.startswith("Namespace(")]
    parameters = {}
    for name in ["ready_check_timeout_sec", "num_warmups", "probe_request_rate"]:
        values = [float(value) for line in namespaces for value in re.findall(
            rf"(?<!\w){name}=([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)", line)]
        parameters[name] = values[0] if values and len(set(values)) == 1 else None
    skipped = "Skipping endpoint ready check." in text
    disabled = skipped and all(value == 0 for value in parameters.values())
    return {"observed_parameters": parameters, "skipping_endpoint_ready_check_logged": skipped,
            "branch": "all_auxiliary_traffic_disabled" if disabled else "unknown_nonzero_or_missing_branch",
            "expected_extra_native_requests": 0 if disabled else None,
            "log_sha256": sha(path) if path.is_file() else None}


def readiness_cli_default(source):
    if not source:
        return None
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_argument" and node.args
                and isinstance(node.args[0], ast.Constant) and node.args[0].value == "--ready-check-timeout-sec"):
            for keyword in node.keywords:
                if keyword.arg == "default" and isinstance(keyword.value, ast.Constant):
                    return keyword.value.value
    return None


def metric_window(rows, port, start, end):
    selected = [r for r in rows if r.get("port") == port and start <= r.get("monotonic_ns", -1) <= end]
    times = sorted(r["monotonic_ns"] for r in selected)
    missing_waiting = missing_finished = invalid_values = 0
    finishes = []
    for row in selected:
        waiting = [line for line in row.get("metrics", []) if line.startswith("vllm:num_requests_waiting{")]
        terminal = [line for line in row.get("metrics", []) if line.startswith("vllm:request_success_total{")]
        missing_waiting += not waiting
        missing_finished += not terminal
        for line in waiting + terminal:
            try:
                numeric = float(line.rsplit(maxsplit=1)[-1])
                invalid_values += not math.isfinite(numeric) or numeric < 0
            except (ValueError, IndexError):
                invalid_values += 1
        values = defaultdict(float)
        for line in terminal:
            reason = re.search(r'finished_reason="([^"]*)"', line)
            try:
                numeric = float(line.rsplit(maxsplit=1)[-1])
                if math.isfinite(numeric) and numeric >= 0:
                    values[reason.group(1) if reason else "unlabelled"] += numeric
            except (ValueError, IndexError):
                pass
        if values:
            finishes.append((row["monotonic_ns"], dict(values)))
    finishes.sort()
    reasons = set().union(*(r[1] for r in finishes)) if finishes else set()
    delta = {reason: finishes[-1][1].get(reason, 0) - finishes[0][1].get(reason, 0) for reason in reasons}
    resets = any(b[1].get(reason, 0) < a[1].get(reason, 0)
                 for a, b in zip(finishes, finishes[1:]) for reason in reasons)
    gaps = [(b-a)/1e9 for a, b in zip(times, times[1:])]
    return {
        "samples": len(selected), "samples_missing_waiting_metric": missing_waiting,
        "samples_missing_finished_metric": missing_finished,
        "invalid_metric_values": invalid_values,
        "requested_window_seconds": (end-start)/1e9,
        "first_sample_offset_seconds": (times[0]-start)/1e9 if times else None,
        "last_sample_to_window_end_seconds": (end-times[-1])/1e9 if times else None,
        "sample_span_seconds": (times[-1]-times[0])/1e9 if len(times)>1 else 0,
        "gap_seconds_median": statistics.median(gaps) if gaps else None,
        "gap_seconds_max": max(gaps) if gaps else None,
        "gap_seconds_all": gaps,
        "native_runner_sleep_seconds": 2,
        "density_assessment": "Descriptive only; no post-freeze sampling-density threshold is introduced.",
        "finished_reason_start": finishes[0][1] if finishes else {},
        "finished_reason_end": finishes[-1][1] if finishes else {},
        "finished_reason_deltas": delta, "counter_reset_observed": resets,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--phase", choices=["training", "heldout"], default="training")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--benchmark-source", type=Path)
    parser.add_argument("--dataset-source", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Do not overwrite a prior integrity audit")
    if args.output.resolve().is_relative_to(args.capture.resolve()) or args.output.resolve().is_relative_to(args.prepared.resolve()):
        raise ValueError("Write the auxiliary report outside the frozen prepared/capture trees")
    protocol = load(args.prepared / "protocol.json")
    findings = []
    for name, expected in protocol["prepared_files"].items():
        if not (args.prepared/name).is_file() or sha(args.prepared/name) != expected:
            findings.append("prepared_identity_mismatch:" + name)
    config = load(args.capture / "run-config.json")
    windows = []
    for wave in protocol["waves"][args.phase]:
        path = args.capture / (wave["name"] + "-window.json")
        if path.is_file():
            windows.append((wave, load(path)))
        else:
            findings.append("missing_window:" + wave["name"])
    native = []
    for path in sorted((args.capture / "native-profile").glob("epd-*.jsonl")):
        native.extend(jsonlines(path, findings))
    if not native:
        findings.append("missing_native_encoder_events")
    forwards = jsonlines(args.capture / "forward-audit.jsonl", findings)
    all_hashes = Counter()
    rows = []
    for wave, window in windows:
        local = []
        begin, end = window["begin_ns"], window["end_ns"]
        events = [r for r in native if begin <= r.get("start_ns", -1) <= r.get("end_ns", -1) <= end]
        stages = Counter(r["stage"] for r in events)
        requests = [r for r in events if r["stage"] == "request"]
        success = sum(r.get("status") == 200 for r in requests)
        actual = [r for r in forwards if begin <= r.get("start_ns", -1) <= r.get("time_ns", -1) <= end]
        completed = [r for r in actual if r.get("status") == "completed"]
        failed = [r for r in actual if r.get("status") == "failed"]
        images = jsonlines(args.capture / (wave["name"] + "-images.jsonl"), local)
        expected_images = wave["prompts"]
        if len(images) != expected_images:
            local.append("generated_JPEG_count_does_not_equal_main_prompts")
        hashes = [r.get("sha256") for r in images]
        for record in images:
            if (not re.fullmatch(r"[0-9a-f]{64}", record.get("sha256", ""))
                    or record.get("width") != wave["pixels"] or record.get("height") != wave["pixels"]
                    or record.get("mode") != "RGB" or record.get("format") != "JPEG" or record.get("bytes", 0) <= 0):
                local.append("invalid_generated_JPEG_identity_record")
                break
        if len(set(hashes)) != len(hashes):
            local.append("duplicate_generated_JPEG_payload")
        all_hashes.update(h for h in hashes if h)
        main_path = args.capture / (wave["name"] + ".json")
        main = load(main_path) if main_path.is_file() else {}
        if not main:
            local.append("missing_main_benchmark_summary")
        if main.get("completed", 0) + main.get("failed", 0) != wave["prompts"]:
            local.append("main_terminal_count_does_not_equal_planned_prompts")
        inferred_probes = len(requests) - wave["prompts"]
        auxiliary = auxiliary_request_policy(args.capture / (wave["name"] + ".log"))
        expected_extra = auxiliary["expected_extra_native_requests"]
        if expected_extra is None:
            local.append("auxiliary_request_branch_unknown_INCONCLUSIVE")
        elif inferred_probes != expected_extra:
            local.append("native_request_count_not_main_plus_observed_auxiliary_policy")
        if success != len(requests) or failed or len(completed) != success or any(r.get("items") != 1 for r in completed):
            local.append("physical_forward_or_native_request_completeness_anomaly")
        ingress = [r["start_ns"] for r in events if r["stage"] == "ingress"]
        telemetry = {}
        metric_rows = jsonlines(args.capture / (wave["name"] + "-metrics.jsonl"), local)
        if ingress:
            bounds = [("full_wave", begin, end)]
            if not wave.get("serial"):
                bounds.append(("frozen_central_window", min(ingress)+0.2e9*window["offered_seconds"],
                               min(ingress)+0.8e9*window["offered_seconds"]))
            for label, start, finish in bounds:
                telemetry[label] = {}
                for role, port in [("encoder", config["base_port"]+1), ("pd", config["base_port"]+2)]:
                    metric = metric_window(metric_rows, port, start, finish)
                    telemetry[label][role] = metric
                    if metric["samples"] < 2 or metric["samples_missing_waiting_metric"] or metric["samples_missing_finished_metric"]:
                        local.append(label + ":" + role + ":missing_queue_or_counter_evidence")
                    if metric["counter_reset_observed"]:
                        local.append(label + ":" + role + ":counter_reset")
                    if metric["invalid_metric_values"]:
                        local.append(label + ":" + role + ":invalid_metric_values")
        else:
            local.append("missing_ingress_window_origin")
        rows.append({
            "wave": wave["name"], "visual_tokens": wave["visual_tokens"], "seed": wave["seed"],
            "main_prompts_planned": wave["prompts"], "generated_JPEG_records": len(images),
            "expected_generated_JPEG_records": expected_images,
            "native_request_count": len(requests), "native_success_count": success,
            "observed_extra_native_requests": inferred_probes,
            "expected_native_request_count": wave["prompts"] + expected_extra if expected_extra is not None else None,
            "auxiliary_request_policy": auxiliary,
            "native_stage_counts": dict(stages), "completed_forward_count": len(completed),
            "failed_forward_count": len(failed), "completed_forward_items": sum(r.get("items", 0) for r in completed),
            "main_terminal_counts": {key: main.get(key) for key in ["completed", "failed"]},
            "telemetry": telemetry, "integrity_findings": sorted(set(local)),
        })
    sources = {}
    for label, path in [("native_benchmark", args.benchmark_source), ("native_dataset", args.dataset_source)]:
        if path:
            sources[label] = {"sha256": sha(path)}
    benchmark_source = args.benchmark_source.read_text(encoding="utf-8") if args.benchmark_source else ""
    dataset_source = args.dataset_source.read_text(encoding="utf-8") if args.dataset_source else ""
    source_checks = {
        "enabled_readiness_branch_uses_first_preencoded_payload": all(marker in benchmark_source for marker in [
            "input_requests[0].multi_modal_data", "multi_modal_content=test_mm_content"]),
        "readiness_branch_requires_positive_timeout": "if ready_check_timeout_sec > 0:" in benchmark_source,
        "readiness_CLI_default": readiness_cli_default(benchmark_source),
        "readiness_else_logs_skipping": "Skipping endpoint ready check." in benchmark_source,
        "new_main_ID_prefix_per_benchmark": 'default=f"bench-{uuid.uuid4().hex[:8]}-"' in benchmark_source,
        "native_dataset_uses_Pillow_default_JPEG": 'image.save(image_data, format="JPEG")' in dataset_source,
    }
    duplicates = sum(count-1 for count in all_hashes.values() if count > 1)
    if duplicates:
        findings.append("generated_payload_overlap_between_waves")
    report = {
        "audit_kind": "auxiliary_read_only_capture_integrity", "audit_version": 2, "phase": args.phase,
        "protocol_sha256": sha(args.prepared/"protocol.json"), "audit_script_sha256": sha(Path(__file__)),
        "source_identity": sources, "campaign_verdict": "INCONCLUSIVE",
        "native_source_checks": source_checks,
        "all_expected_windows_present": len(windows) == len(protocol["waves"][args.phase]),
        "no_detected_integrity_findings": not findings and all(not row["integrity_findings"] for row in rows),
        "findings": findings, "cross_wave_duplicate_generated_payloads": duplicates, "waves": rows,
        "probe_interpretation": "Use each wave's actual Namespace and skip message. ready_check_timeout_sec=0, num_warmups=0 and probe_request_rate=0 with the skip message imply zero extra requests. Nonzero or missing branches remain INCONCLUSIVE; no fixed one-probe assumption is used. If readiness is enabled, source shows reuse of the first preencoded payload, but this audit does not assume how many retries occur.",
        "UUID_interpretation": "The prepared proxy derives the shared E/PD UUID from HTTP request ID and image index; native main IDs use a new benchmark UUID prefix per process. Disabled readiness produces no request to evaluate. Physical-forward counts audit cache behavior in the actual capture.",
        "limits": [
            "This report never changes the frozen fit, qualification gate, sample set, seeds, rate, window, or predictor.",
            "Missing or inconsistent evidence is INCONCLUSIVE; do not select points or recompute the original fit based on this audit.",
            "Queue sampling density is reported descriptively; no new numeric density threshold is added after freeze.",
            "Native request and physical-forward matching is aggregate; native spans do not expose request-to-image payload mapping.",
            "No scientific estimator ordering, prediction error, or throughput comparison is computed here.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({"phase": args.phase, "audited_waves": len(rows),
                      "waves_with_integrity_findings": sum(bool(r["integrity_findings"]) for r in rows),
                      "campaign_verdict": "INCONCLUSIVE"}))


if __name__ == "__main__":
    main()
