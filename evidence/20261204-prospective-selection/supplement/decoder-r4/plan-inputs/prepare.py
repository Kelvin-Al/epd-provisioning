"""Once-only preparation of the locked independent decoder logical block4.

No remote/GPU work, new fit, codec conversion, tail filtering or seed search.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import random
import shutil

EXPECTED_PLAN = "e7b5451ce1724d9b1f45fa686ff21d40a2fd260087f119f7c5b5d604f99420e3"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_bytes())


def safe(root, label):
    if not isinstance(label, str) or not label or "\\" in label or ":" in label:
        raise ValueError("Unsafe input label")
    parts = PurePosixPath(label).parts
    if PurePosixPath(label).is_absolute() or any(x in ("", ".", "..") for x in label.split("/")):
        raise ValueError("Unsafe input path")
    root = root.resolve(); cursor = root
    for part in parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("Input symlink not allowed")
    if not cursor.resolve().is_relative_to(root):
        raise ValueError("Input path escaped root")
    return cursor


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write((json.dumps(value, indent=2, allow_nan=False) + "\n").encode())


def draw(entities, rate, seed):
    arrivals, images = random.Random(seed), random.Random(seed ^ 0x5EED)
    elapsed, offsets = 0., []
    while True:
        elapsed += arrivals.expovariate(rate)
        if elapsed >= 300:
            break
        offsets.append(round(elapsed * 1e9))
    order = []
    while len(order) < len(offsets):
        cycle = list(entities); images.shuffle(cycle); order.extend(cycle)
    return offsets, order[:len(offsets)]


def prepare(original, plan_path, output):
    original, output = original.resolve(), output.resolve()
    if output.exists() or output.is_relative_to(original) or original.is_relative_to(output):
        raise ValueError("Require fresh separate supplemental prepared root")
    if sha(plan_path) != EXPECTED_PLAN:
        raise ValueError("The pre-generation locked R4 plan changed")
    plan = load(plan_path)
    if (plan["logical_block"], plan["native_block"], plan["seeds"]) != (4, 1, {"low": 12125040, "high": 12125041}):
        raise ValueError("Fixed block4 seed/namespace policy differs")
    if sha(original / "input-manifest.json") != plan["source_original_static_manifest_sha256"] or sha(original / "prepared-manifest.json") != plan["source_original_complete_manifest_sha256"]:
        raise ValueError("Original static/complete frozen input identity differs")
    complete = {r["path"]: r for r in load(original / "prepared-manifest.json")["files"]}
    static = load(original / "input-manifest.json")
    profile_path = original / "profile-schedules-manifest.json"
    if sha(profile_path) != complete["profile-schedules-manifest.json"]["sha256"]:
        raise ValueError("Original profile inventory changed")
    profile = load(profile_path)
    if profile["source_input_manifest_sha256"] != plan["source_original_static_manifest_sha256"]:
        raise ValueError("Original warm/profile source identity differs")
    copy_labels = {r["path"] for r in static["files"]} | {r["path"] for r in profile["files"]} | {"input-manifest.json", "profile-schedules-manifest.json"}
    # Verify all selected bytes before creating the once-only output directory.
    for label in copy_labels:
        source = safe(original, label)
        expected = complete.get(label)
        if expected and (source.stat().st_size != expected["bytes"] or sha(source) != expected["sha256"]):
            raise ValueError("Original selected source bytes differ")
        if not source.is_file():
            raise ValueError("Original selected leaf is not a regular file")
    output.mkdir(parents=True)
    for label in sorted(copy_labels):
        source, target = safe(original, label), safe(output, label)
        target.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(source, target)
        if sha(source) != sha(target):
            raise ValueError("Physical input copy differs")
    shutil.copyfile(plan_path, output / "plan.json")
    entity_file = "entities/decoder_jpeg_o64/heldout.jsonl"
    if sha(output / entity_file) != plan["source_original_heldout_entities_sha256"]:
        raise ValueError("Supplement must retain the exact original decoder heldout entities")
    entities = [json.loads(line) for line in (output / entity_file).read_bytes().splitlines()]
    if len(entities) != 32 or any(e["generation"]["max_tokens"] != 64 for e in entities):
        raise ValueError("Require original32 decoder entities and output64")
    windows = []
    for label in ("low", "high"):
        original_manifest = load(original / f"windows/decoder_jpeg_o64/b1/{label}/manifest.json")
        if original_manifest["rate_rps"] != plan["rates_rps"][label] or original_manifest["slo"] != plan["slo"]:
            raise ValueError("Original rate/SLO changed")
        offsets, order = draw(entities, plan["rates_rps"][label], plan["seeds"][label])
        directory = output / f"windows/decoder_jpeg_o64/b1/{label}"
        directory.mkdir(parents=True)
        requests = [{"index": i, "offset_ns": offset, "entity_id": entity["entity_id"],
                     "request_id": f"sel4-service-decoder_jpeg_o64-b1-{label}-{i:06d}", "payload_sha256": entity["payload_sha256"]}
                    for i, (offset, entity) in enumerate(zip(offsets, order))]
        request_path = directory / "requests.jsonl"
        with request_path.open("xb") as stream:
            for row in requests:
                stream.write((json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode())
        manifest = {"schema_version": 1, "workload_id": "decoder_jpeg_o64", "block": 1, "logical_block": 4,
                    "supplement_namespace": "supplement-decoder-r4", "load_id": label, "phase": "service", "duration_s": 300,
                    "primary_start_s": 60, "primary_end_s": 240, "entities_file": entity_file, "entities_sha256": sha(output / entity_file),
                    "schedule_file": request_path.relative_to(output).as_posix(), "schedule_sha256": sha(request_path),
                    "arrival_policy": "absolute_open_loop", "rate_rps": plan["rates_rps"][label], "slo": plan["slo"], "max_inflight": 256}
        write(directory / "manifest.json", manifest)
        windows.append({"load_id": label, "logical_block": 4, "native_block": 1, "seed": plan["seeds"][label],
                        "count": len(requests), "manifest_file": (directory / "manifest.json").relative_to(output).as_posix(),
                        "manifest_sha256": sha(directory / "manifest.json"), "schedule_sha256": sha(request_path),
                        "outside_0_300_count": sum(not 0 <= x < 300_000_000_000 for x in offsets),
                        "tail_requests_removed_or_shifted": 0})
    provenance = {"schema_version": 1, "kind": "R4_once_generated_inputs", "generated_utc": datetime.now(timezone.utc).isoformat(),
                  "source_program_sha256": sha(Path(__file__)), "locked_before_generation_plan_sha256": EXPECTED_PLAN,
                  "source_original_complete_manifest_sha256": plan["source_original_complete_manifest_sha256"],
                  "physical_image_bytes_and_entity_payloads_reused_exactly": True, "images_reencoded": False,
                  "frozen_windows": windows, "same_manifest_reused_across_all_five_fresh_deployments": True,
                  "seed_draw_count_per_load": 1, "headroom_or_performance_selection": False}
    write(output / "input-provenance.json", provenance)
    files = [{"path": p.relative_to(output).as_posix(), "bytes": p.stat().st_size, "sha256": sha(p)} for p in sorted(output.rglob("*")) if p.is_file()]
    write(output / "prepared-manifest.json", {"schema_version": 1, "kind": "independent_decoder_logical_block4_inputs",
          "plan_sha256": EXPECTED_PLAN, "logical_block": 4, "native_block": 1, "files": files})
    return provenance


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "plan", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    args = p.parse_args()
    result = prepare(args.original, args.plan, args.output)
    print(json.dumps({"prepared_manifest_sha256": sha(args.output / "prepared-manifest.json"), "frozen_windows": result["frozen_windows"]}))
