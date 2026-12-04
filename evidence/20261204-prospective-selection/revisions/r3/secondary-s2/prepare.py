"""Freeze an optional calibration-informed S2; read no heldout outcomes."""
import argparse
import hashlib
import json
import random
import shutil
from pathlib import Path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, indent=2, allow_nan=False) + "\n").encode())


def prepare(prepared, candidate, output):
    if output.exists():
        raise ValueError("S2 requires a new independent input root")
    frozen = json.loads(candidate.read_bytes())
    workload = next(w for w in frozen["workloads"] if w["workload_id"] == "frontend_png_o8")
    method = workload["methods"]["components_joint"]
    if method["recommended_config"] != "e2m4" or method["status"] != "conditional_recommendation":
        raise ValueError("S2 requires the already frozen declared component recommendation")
    score = next(r["conditional_score_rps"] for r in method["ranking"] if r["config_id"] == "e2m4")
    if sha(candidate) != "7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a":
        raise ValueError("S2 is bound to the existing pre-validation candidate")
    output.mkdir(parents=True)
    original_inventory = json.loads((prepared / "input-manifest.json").read_bytes())
    # Copy exact static leaves only, never original dynamic arrivals or outcomes.
    for entry in original_inventory["files"]:
        source = (prepared / entry["path"]).resolve()
        if not source.is_relative_to(prepared.resolve()) or sha(source) != entry["sha256"] or source.stat().st_size != entry["bytes"]:
            raise ValueError("Original static input identity differs")
        target = output / entry["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    shutil.copyfile(prepared / "input-manifest.json", output / "input-manifest.json")
    # Warm/profile schedule identity is required by the unchanged native harness.
    profile_inventory = json.loads((prepared / "profile-schedules-manifest.json").read_bytes())
    for entry in profile_inventory["files"]:
        source = prepared / entry["path"]
        if sha(source) != entry["sha256"]:
            raise ValueError("Original warm/profile schedule identity differs")
        target = output / entry["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    shutil.copyfile(prepared / "profile-schedules-manifest.json", output / "profile-schedules-manifest.json")
    entity_file = "entities/frontend_png_o8/heldout.jsonl"
    entities = [json.loads(line) for line in (output / entity_file).read_bytes().splitlines()]
    if len(entities) != 32:
        raise ValueError("S2 must retain exactly the original32 heldout entities")
    windows = []
    slo = {"ttft_ms": 2000, "tpot_ms": 50, "e2e_ms": None, "ttft_clock": "planned_offer"}
    for block in (1, 2):
        for li, (label, factor) in enumerate((("low", .8), ("high", 1.1))):
            seed = 22124000 + block * 10 + li
            rate = score * factor
            rng, entity_rng = random.Random(seed), random.Random(seed ^ 0x5EED)
            elapsed, offsets = 0., []
            while True:
                elapsed += rng.expovariate(rate)
                if elapsed >= 300:
                    break
                offsets.append(round(elapsed * 1e9))
            schedule = []
            while len(schedule) < len(offsets):
                cycle = list(entities)
                entity_rng.shuffle(cycle)
                for entity in cycle:
                    index = len(schedule)
                    if index == len(offsets):
                        break
                    schedule.append({"index": index, "offset_ns": offsets[index], "entity_id": entity["entity_id"],
                                     "request_id": f"sel4-service-frontend_png_o8-b{block}-{label}-{index:06d}", "payload_sha256": entity["payload_sha256"]})
            directory = output / f"windows/frontend_png_o8/b{block}/{label}"
            directory.mkdir(parents=True)
            schedule_path = directory / "requests.jsonl"
            schedule_path.write_bytes(b"".join((json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode() for row in schedule))
            manifest = {"schema_version": 1, "workload_id": "frontend_png_o8", "block": block, "load_id": label, "phase": "service", "duration_s": 300,
                        "primary_start_s": 60, "primary_end_s": 240, "entities_file": entity_file, "entities_sha256": sha(output / entity_file),
                        "schedule_file": schedule_path.relative_to(output).as_posix(), "schedule_sha256": sha(schedule_path), "arrival_policy": "absolute_open_loop",
                        "rate_rps": rate, "slo": slo, "max_inflight": 256}
            write(directory / "manifest.json", manifest)
            windows.append({"block": block, "load_id": label, "seed": seed, "rate_rps": rate, "requests": len(schedule), "manifest": (directory / "manifest.json").relative_to(output).as_posix(), "manifest_sha256": sha(directory / "manifest.json"), "schedule_sha256": sha(schedule_path)})
    plan = {"schema_version": 1, "kind": "OPTIONAL_calibration_informed_secondary_S2", "original_primary_unchanged": True, "declared_after_common_calibration_before_other_config_probes_and_all_heldout": True,
            "candidate_sha256": sha(candidate), "rate_basis": {"method": "components_joint", "workload_id": "frontend_png_o8", "config_id": "e2m4", "conditional_score_rps": score, "factors": [.8, 1.1], "score_is_attainable_forecast": False},
            "orders": [{"block": 1, "configs": ["e2m1", "e2m4"]}, {"block": 2, "configs": ["e2m4", "e2m1"]}], "load_order": ["low", "high"], "windows": windows,
            "duration_s": 300, "primary_interval_s": [60, 240], "deployment_cap_seconds": 900, "complete_four_deployments_seconds": 3600, "admission_required_seconds": 3660,
            "prerequisites": {"all_original_24_main_completed": True, "all_original_6_diagnostics_completed": True, "full_stage_plus_cleanup_fits_remaining_whole_grant_and_calendar": True, "selection_depends_on_main_outcomes": False},
            "input_policy": "Exact original static image/entity bytes and generation; same32 frontend heldout sources. New Poisson schedules and fresh deployment/cache roots. Legal native b1/b2 IDs are reused only in this independent S2 input/result namespace; never join S2 to primary by request_id alone.",
            "arrival_RNG": "random.Random(22124000+block*10+load_index).expovariate(rate); round cumulative seconds*1e9", "entity_RNG": "independent Random(seed XOR0x5EED) shuffled cycles", "same_schedule_across_pair": True,
            "scope": "Secondary pre-validation calibration-informed stress comparison; not original-primary evidence, no new superiority threshold or p-value, no outcome-dependent retry/shortening. All incomplete/failed observations retained; NOT_RUN if admission fails before sampling.",
            "source_program_sha256": sha(__file__), "original_static_input_manifest_sha256": sha(prepared / "input-manifest.json"), "heldout_entities_sha256": sha(output / entity_file)}
    write(output / "s2-plan.json", plan)
    files = [{"path": p.relative_to(output).as_posix(), "bytes": p.stat().st_size, "sha256": sha(p)} for p in sorted(output.rglob("*")) if p.is_file()]
    write(output / "prepared-manifest.json", {"schema_version": 1, "kind": "pre_validation_secondary_S2_inputs", "files": files})
    return plan


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("prepared", "candidate", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    plan = prepare(a.prepared, a.candidate, a.output)
    print(json.dumps({"score": plan["rate_basis"]["conditional_score_rps"], "windows": plan["windows"], "prepared_manifest_sha256": sha(a.output / "prepared-manifest.json")}))
