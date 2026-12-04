"""Per-workload dynamic arrival freeze, avoiding cross-workload startup cycles.

The immutable prepare.py image builder and its static input manifest stay intact.
"""
import argparse
import json
import math
from pathlib import Path
import random

from prepare import inventory, load, jsonl, SLO, sha, write


def schedule(root, entities_file, directory, wid, block, load_id, phase, policy, duration, trim, rows, rate):
    jsonl(root / directory / "requests.jsonl", rows)
    value = {"schema_version": 1, "workload_id": wid, "block": block, "load_id": load_id, "phase": phase,
             "duration_s": duration, "primary_start_s": trim, "primary_end_s": duration - trim,
             "entities_file": entities_file, "entities_sha256": sha((root / entities_file).read_bytes()),
             "schedule_file": (Path(directory) / "requests.jsonl").as_posix(),
             "schedule_sha256": sha((root / directory / "requests.jsonl").read_bytes()),
             "arrival_policy": policy, "rate_rps": rate, "slo": SLO, "max_inflight": 256}
    write(root / directory / "manifest.json", value)


def build(args):
    root = args.prepared
    plan = load(root / "input-plan.json")
    rates = load(args.rates)
    matches = [(i, w) for i, w in enumerate(plan["workloads"]) if w["workload_id"] == args.workload]
    if len(matches) != 1:
        raise ValueError("unknown or duplicate workload")
    wi, workload = matches[0]
    wid = args.workload
    base = rates["workloads"][wid]["common_cold_baseline_sse_rps"]
    if type(base) not in (int, float) or not math.isfinite(base) or base <= 0:
        raise ValueError("positive finite observed common SSE rate required")
    for phase, blocks, group, duration, trim in [("calibration_open", [0], "calibration", 30, 0), ("service", [1, 2, 3], "heldout", 300, 60)]:
        entity_file = workload["groups"][group]["entities_file"]
        entities = [json.loads(line) for line in (root / entity_file).read_bytes().splitlines()]
        for block in blocks:
            for li, (load_id, factor) in enumerate((("low", .8), ("high", 1.1))):
                seed = 12124000 + wi * 1000 + block * 10 + li
                arrival_rng = random.Random(seed)
                entity_rng = random.Random(seed ^ 0x5EED)
                offsets = []
                elapsed = 0.0
                while True:
                    elapsed += arrival_rng.expovariate(base * factor)
                    if elapsed >= duration:
                        break
                    offsets.append(round(elapsed * 1e9))
                rows = []
                while len(rows) < len(offsets):
                    cycle = list(entities)
                    entity_rng.shuffle(cycle)
                    for entity in cycle:
                        i = len(rows)
                        if i >= len(offsets):
                            break
                        rows.append({"index": i, "offset_ns": offsets[i], "entity_id": entity["entity_id"], "request_id": f"sel4-{phase}-{wid}-b{block}-{load_id}-{i:06d}", "payload_sha256": entity["payload_sha256"]})
                directory = f"windows/{wid}/b{block}/{load_id}" if phase == "service" else f"profiles/{wid}/open-{load_id}"
                schedule(root, entity_file, directory, wid, block, load_id, phase, "absolute_open_loop", duration, trim, rows, base * factor)
    selected = [r for r in inventory(root) if r["path"].startswith(f"windows/{wid}/") or r["path"].startswith(f"profiles/{wid}/open-")]
    write(root / f"arrival-freeze-{wid}.json", {"schema_version": 1, "kind": "per_workload_common_rate_arrival_freeze", "workload_id": wid,
          "source_program_sha256": sha(Path(__file__).read_bytes()), "common_rate_artifact_sha256": sha(args.rates.read_bytes()),
          "static_input_manifest_sha256": sha((root / "input-manifest.json").read_bytes()),
          "policy": {"factors": [.8, 1.1], "max_inflight": 256, "seed_formula": "12124000+workload_index*1000+block*10+load_index", "arrival_RNG": "Random(seed).expovariate(rate)", "image_RNG": "independent Random(seed XOR0x5EED) shuffled cycles", "config_independent": True},
          "files": selected})


def finalize(args):
    root = args.prepared
    for entry in load(root / "input-manifest.json")["files"]:
        target = (root / entry["path"]).resolve()
        if not target.is_relative_to(root.resolve()) or target.stat().st_size != entry["bytes"] or sha(target.read_bytes()) != entry["sha256"]:
            raise ValueError("static frozen input leaf differs")
    freezes = []
    for workload in load(root / "input-plan.json")["workloads"]:
        p = root / f"arrival-freeze-{workload['workload_id']}.json"
        value = load(p)
        if value["static_input_manifest_sha256"] != sha((root / "input-manifest.json").read_bytes()):
            raise ValueError("static input identity differs")
        for entry in value["files"]:
            target = root / entry["path"]
            if target.stat().st_size != entry["bytes"] or sha(target.read_bytes()) != entry["sha256"]:
                raise ValueError("frozen arrival file differs")
        freezes.append({"workload_id": workload["workload_id"], "file": p.name, "sha256": sha(p.read_bytes())})
    write(root / "prepared-manifest.json", {"schema_version": 1, "kind": "pre_validation_complete_inputs", "files": inventory(root), "arrival_freezes": freezes,
          "design": {"configuration_ids": ["e1m1", "e1m4", "e2m1", "e2m4"], "blocks": [1, 2, 3], "load_ids": ["low", "high"], "service_seconds": 300, "primary_interval_s": [60, 240], "configuration_dependent_requests": False}})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--prepared", type=Path, required=True)
    b.add_argument("--rates", type=Path, required=True)
    b.add_argument("--workload", required=True)
    b.set_defaults(function=build)
    f = sub.add_parser("finalize")
    f.add_argument("--prepared", type=Path, required=True)
    f.set_defaults(function=finalize)
    args = p.parse_args()
    args.function(args)


if __name__ == "__main__":
    main()
