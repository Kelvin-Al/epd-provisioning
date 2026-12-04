"""Calibration-only fixed-window SSE reference goodput; no validation lookup."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from reduce_common import audit_binding, lines, load, phase_identity


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def good(result, expected_output=None):
    if result.get("status") != "success" or result.get("sse_done_marker") is not True or result.get("finish_reason") not in ("stop", "length"):
        return False
    first, last = result.get("first_token_mono_ns"), result.get("last_token_mono_ns")
    count, prompt = result.get("output_tokens"), result.get("input_tokens")
    planned = result.get("planned_dispatch_mono_ns")
    if any(type(x) is not int for x in (first, last, count, prompt, planned)) or count <= 1 or last < first:
        return False
    if expected_output is not None and count != expected_output:
        return False
    return (first - planned) / 1e6 <= 2000 and (last - first) / 1e6 / (count - 1) <= 50


def main(args=None):
    if args is None:
        p = argparse.ArgumentParser(description=__doc__)
        for key in ("campaign-root", "deployment", "prepared", "low-dir", "high-dir", "low-audit", "high-audit", "output"):
            p.add_argument("--" + key, type=Path, required=True)
        p.add_argument("--workload", required=True)
        p.add_argument("--config-id", required=True, choices=("e1m1", "e1m4", "e2m1", "e2m4"))
        args = p.parse_args()
    deployment = args.deployment.resolve()
    if not deployment.is_relative_to(args.campaign_root.resolve()):
        raise ValueError("deployment outside campaign")
    entities = {e["entity_id"]: e for e in lines(args.prepared / f"entities/{args.workload}/calibration.jsonl")}
    sources = {}
    problems = []
    windows = []
    if args.low_dir.resolve() == args.high_dir.resolve() or args.low_audit.resolve() == args.high_audit.resolve():
        raise ValueError("low/high require distinct physical captures and audits")
    for label, directory, audit_path in (("low", args.low_dir, args.low_audit), ("high", args.high_dir, args.high_audit)):
        directory, audit_path = directory.resolve(), audit_path.resolve()
        if not directory.is_relative_to(deployment) or not audit_path.is_relative_to(deployment):
            raise ValueError("empirical source outside calibration deployment")
        audit_binding(audit_path, deployment, deployment, directory, problems, sources)
        run = load(directory / "run.json")
        phase_identity(audit_path, deployment, run, args.workload, "calibration_open", label, args.config_id, {"encoder": "off", "pd": "off"}, problems)
        events = lines(directory / "events.jsonl")
        for name in ("run.json", "events.jsonl"):
            path = directory / name
            sources[path.relative_to(deployment).as_posix()] = sha(path)
        if run.get("arrival_policy") != "absolute_open_loop" or run.get("phase") != "calibration_open" or run.get("duration_s") != 30 or run.get("workload_id") != args.workload:
            problems.append("not30second_calibration_open_capture")
        if run.get("status") != "completed":
            problems.append("calibration_open_client_incomplete")
        dispatch = [e for e in events if e.get("event") == "dispatch"]
        terminals = [e for e in events if e.get("event") == "result"]
        if len({t["request_id"] for t in terminals}) != len(terminals) or len(terminals) != run.get("planned_count"):
            problems.append("calibration_open_terminal_conservation_incomplete")
        for row in dispatch:
            entity = entities.get(row.get("entity_id"))
            if entity is None or row.get("executed_payload_sha256") != entity["payload_sha256"] or row.get("payload_sha256") != entity["payload_sha256"]:
                problems.append("calibration_only_input_wire_binding_differs")
        start = run["start_mono_ns"]
        finished = [t for t in terminals if t.get("status") == "success" and start <= t.get("done_mono_ns", -1) < start + 30_000_000_000]
        for row in terminals:
            entity = entities.get(row.get("entity_id"))
            if entity is None:
                problems.append("heldout_or_unknown_entity_in_calibration")
            elif row.get("status") == "success" and row.get("output_tokens") != entity["generation"]["max_tokens"]:
                problems.append("fixed_output_mismatch")
            expected = entity["generation"]["max_tokens"] if entity is not None else None
            if row.get("SLO_goodput_eligible") is not good(row, expected):
                problems.append("SLO_eligibility_does_not_replay")
        windows.append({"load_id": label, "seconds": 30, "interval_s": [0, 30], "SLO_good_completion_count": sum(good(t, entities[t["entity_id"]]["generation"]["max_tokens"]) for t in finished if t["entity_id"] in entities),
                        "SSE_success_completion_count": len(finished), "planned_count": run.get("planned_count"),
                        "terminal_status_counts": dict(Counter(t.get("status", "unknown") for t in terminals)),
                        "reference": "Fixed done-clock SSE goodput; all planned terminal states retained, not after-drain cohort throughput"})
    document = {"schema_version": 1, "kind": "calibration_open_goodput", "workload_id": args.workload, "config_id": args.config_id,
                "deployment_directory": deployment.relative_to(args.campaign_root.resolve()).as_posix(),
                "static_input_manifest_sha256": sha(args.prepared / "input-manifest.json"), "uses_heldout_images": False,
                "qualified": not problems, "issues": sorted(set(problems)), "source_program_sha256": sha(Path(__file__)),
                "source_sha256": sources, "windows": windows, "timing_mode": "all_heavy_off"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        f.write(json.dumps(document, indent=2) + "\n")
    print(json.dumps({"qualified": not problems, "issues": sorted(set(problems)), "sha256": sha(args.output)}))


if __name__ == "__main__":
    main()
