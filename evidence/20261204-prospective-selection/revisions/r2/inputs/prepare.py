"""CPU-only frozen MMMU inputs. Reads verified local parquet; never downloads.

Dependencies: Pillow and pyarrow. Wire bytes use the separately reviewed client.
"""
import argparse
from collections import defaultdict
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import random
import sys

from PIL import Image

VERSION = "selection-inputs-1.0.0"
REVISION = "876ce5cb130f7f7e290ce4d9984357737d4db5cf"
NORMALIZER_SHA = "a80f2691c0e89b181a84c89be57f17be1ac48587c6a8cc6cbeb2f60ba4c9972c"
WORKLOADS = (("vision5184_o8", 5184, 8), ("decode1600_o64", 1600, 64))
SLO = {"ttft_ms": 2000, "tpot_ms": 50, "e2e_ms": None, "ttft_clock": "planned_offer"}


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(encoded(value) + b"\n")


def jsonl(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        for value in values:
            f.write(encoded(value) + b"\n")


def grid_shape(width, height, target):
    # Resize the real source pixels once, preserving aspect approximately on28px grid.
    wu = max(1, round(math.sqrt(target * width / height)))
    hu = max(1, target // wu)
    if wu * hu > target:
        raise ValueError("grid area exceeds frozen target")
    return wu * 28, hu * 28


def inventory(root):
    return [{"path": p.relative_to(root).as_posix(), "bytes": p.stat().st_size, "sha256": sha(p.read_bytes())}
            for p in sorted(root.rglob("*")) if p.is_file()]


def build(args):
    import pyarrow.parquet as pq
    if args.output.exists():
        raise ValueError("new output directory required")
    normalizer_path = Path(__file__).parent / "vendor/cluster_data.py"
    if sha(normalizer_path.read_bytes()) != NORMALIZER_SHA:
        raise ValueError("pinned public normalization source differs")
    normalize = module(normalizer_path, "selection_mmmu_normalizer").normalize
    client = module(args.client_source, "selection_client_wire")
    old = load(args.old_rows)
    if old["revision"] != REVISION:
        raise ValueError("old exclusion manifest revision differs")
    old_ids = {r["public_row_id"] for r in old["rows"]}
    old_sha = {r["raw_public_image_sha256"] for r in old["rows"]}
    catalog = load(args.catalog)
    files = [r for r in catalog if r["type"] == "file" and "/validation-" in r["path"]]
    if len(files) != 30:
        raise ValueError("expected exactly30 immutable validation parquet files")
    candidates = []
    for entry in sorted(files, key=lambda e: e["path"]):
        subset = entry["path"].split("/")[0]
        path = args.parquet_cache / (subset + ".parquet")
        if path.stat().st_size != entry["size"] or sha(path.read_bytes()) != entry["lfs"]["oid"]:
            raise ValueError("local public parquet identity differs")
        columns = ["id", "question", "options", *[f"image_{i}" for i in range(1, 8)]]
        for row in pq.read_table(path, columns=columns).to_pylist():
            if row["id"] in old_ids:
                continue
            result = normalize("mmmu", row)
            if result is None or len(result[1]) != 1:
                continue
            prompt, images = result
            raw = images[0]["bytes"]
            raw_sha = sha(raw)
            if raw_sha in old_sha:
                continue
            with Image.open(io.BytesIO(raw)) as im:
                width, height = im.size
            # Input-domain restrictions, fixed before profiles; not performance filters.
            if min(width, height) < 1 or max(width / height, height / width) > 10 or len(prompt) > 6000:
                continue
            column = next(f"image_{i}" for i in range(1, 8) if row.get(f"image_{i}") is images[0])
            candidates.append({"row_id": row["id"], "subset": subset, "image_column": column,
                               "raw": raw, "raw_sha": raw_sha, "prompt": prompt,
                               "original_size": [width, height]})
    # Deduplicate by original image bytes, choose smallest public identity for ties.
    candidates.sort(key=lambda r: (r["raw_sha"], r["subset"], r["row_id"], r["image_column"]))
    unique = {r["raw_sha"]: r for r in reversed(candidates)}
    ordered = sorted(unique.values(), key=lambda r: sha(("selection4-source-order-v1:" + r["raw_sha"]).encode()))
    if len(ordered) < 96:
        raise ValueError("insufficient unused unique real images; no silent fallback")
    args.output.mkdir(parents=True)
    public_rows = []
    workload_records = []
    all_sources = set()
    all_payloads = set()
    for wi, (wid, target, output) in enumerate(WORKLOADS):
        selected = ordered[wi:96:2]
        split_groups = {"calibration": selected[:16], "heldout": selected[16:]}
        groups = {}
        for split, images in split_groups.items():
            entities = []
            for index, row in enumerate(images):
                eid = f"{wid}-{split}-{index:03d}"
                if row["raw_sha"] in all_sources:
                    raise ValueError("source image crosses frozen groups")
                all_sources.add(row["raw_sha"])
                with Image.open(io.BytesIO(row["raw"])) as im:
                    image = im.convert("RGB")
                    width, height = grid_shape(*image.size, target)
                    image = image.resize((width, height), Image.Resampling.LANCZOS)
                    preencode_rgb = sha(image.tobytes())
                    data = io.BytesIO()
                    image.save(data, format="JPEG", quality=93, subsampling=2, optimize=False, progressive=False)
                jpeg = data.getvalue()
                image_path = f"images/{wid}/{split}/{index:03d}.jpg"
                destination = args.output / image_path
                destination.parent.mkdir(parents=True, exist_ok=True)
                with destination.open("xb") as f:
                    f.write(jpeg)
                with Image.open(io.BytesIO(jpeg)) as persisted:
                    rgb_sha = sha(persisted.convert("RGB").tobytes())
                generation = {"model": "Qwen/Qwen2.5-VL-3B-Instruct", "max_tokens": output,
                              "ignore_eos": True, "temperature": 0, "seed": 121204,
                              "stream": True, "stream_options": {"include_usage": True}}
                source = {"dataset": "MMMU/MMMU", "revision": REVISION, "split": "validation",
                          "subset": row["subset"], "row_id": row["row_id"], "image_column": row["image_column"],
                          "raw_image_sha256": row["raw_sha"], "original_size": row["original_size"]}
                entity = {"entity_id": eid, "workload_id": wid, "split": split, "source": source,
                          "prompt": row["prompt"], "prompt_sha256": sha(row["prompt"].encode()),
                          "image_relative_path": image_path, "source_jpeg_sha256": sha(jpeg),
                          "rgb_sha256": rgb_sha, "preencode_rgb_sha256": preencode_rgb,
                          "width": width, "height": height, "requested_visual_tokens": target,
                          "geometry_visual_tokens": width * height // 784, "actual_visual_tokens": None,
                          "generation": generation}
                entity["payload_sha256"] = sha(client.payload_bytes(entity, jpeg))
                if entity["payload_sha256"] in all_payloads:
                    raise ValueError("duplicate wire payload across groups")
                all_payloads.add(entity["payload_sha256"])
                entities.append(entity)
                public_rows.append({k: v for k, v in entity.items() if k != "prompt"})
            relative = f"entities/{wid}/{split}.jsonl"
            jsonl(args.output / relative, entities)
            groups[split] = {"entities_file": relative, "entities_sha256": sha((args.output / relative).read_bytes()), "count": len(entities)}
        workload_records.append({"workload_id": wid, "target_visual_tokens": target, "output_tokens": output, "groups": groups})
    jsonl(args.output / "public-image-identities.jsonl", public_rows)
    plan = {"schema_version": 1, "input_version": VERSION, "phase": "INPUTS_FROZEN_BEFORE_PROFILE",
            "dataset": "MMMU/MMMU", "dataset_revision": REVISION, "workloads": workload_records,
            "source_candidate_unique_after_fixed_domain_filters": len(ordered),
            "selection": "Sort unique source SHA by SHA256('selection4-source-order-v1:'+sourceSHA); first96; alternate workloads; first16 per workload calibration, next32 heldout.",
            "source_exclusion": {"old_public_row_manifest_sha256": sha(args.old_rows.read_bytes()), "old_row_id_count": len(old_ids), "old_source_SHA_count": len(old_sha), "overlap_row_ids": 0, "overlap_original_image_SHA": 0},
            "source_sha256": {"builder": sha(Path(__file__).read_bytes()), "normalizer": NORMALIZER_SHA, "catalog": sha(args.catalog.read_bytes()), "shared_client_builder": sha(args.client_source.read_bytes())},
            "jpeg_policy": {"quality": 93, "subsampling": 2, "optimize": False, "progressive": False, "resize": "LANCZOS, approximate aspect on28px grid not exceeding targetV"},
            "runtime_processor_policy": {"min_pixels": 784, "max_pixels": 4064256},
            "actual_visual_token_policy": "null until new runtime per-request native token qualification; geometry is an expectation, never substituted for observed tokens",
            "scope": "Real MMMU image content with fixed experimental resize/output policies; not original dataset resolution distribution, answer quality, or untouched blind scientific population."}
    write(args.output / "input-plan.json", plan)
    write(args.output / "input-manifest.json", {"schema_version": 1, "kind": "static_real_image_inputs", "files": inventory(args.output)})
    print(json.dumps({"output": "input-manifest.json", "SHA256": sha((args.output / "input-manifest.json").read_bytes()), "entities": 96, "source_unique_candidates": len(ordered)}))


def schedule(root, entities_file, directory, wid, block, load_id, phase, policy, duration, trim, rows, rate=None):
    entities_path = root / entities_file
    jsonl(root / directory / "requests.jsonl", rows)
    value = {"schema_version": 1, "workload_id": wid, "block": block, "load_id": load_id, "phase": phase,
             "duration_s": duration, "primary_start_s": trim, "primary_end_s": duration - trim,
             "entities_file": entities_file, "entities_sha256": sha(entities_path.read_bytes()),
             "schedule_file": (Path(directory) / "requests.jsonl").as_posix(),
             "schedule_sha256": sha((root / directory / "requests.jsonl").read_bytes()),
             "arrival_policy": policy, "rate_rps": rate, "slo": SLO,
             "max_inflight": 1 if policy == "serial" else (32 if policy == "closed_loop" else 8192)}
    write(root / directory / "manifest.json", value)
    return value


def profile_schedules(args):
    root = args.prepared
    plan = load(root / "input-plan.json")
    for wi, workload in enumerate(plan["workloads"]):
        wid = workload["workload_id"]
        entities_file = workload["groups"]["calibration"]["entities_file"]
        entities = [json.loads(line) for line in (root / entities_file).read_bytes().splitlines()]
        for name, n, duration, policy in (("warm", 8, 90, "serial"), ("serial", 24, 120, "serial"), ("backlog", 8192, 20, "closed_loop")):
            rng = random.Random(12120401 + wi)
            ids = []
            while len(ids) < n:
                cycle = list(entities)
                rng.shuffle(cycle)
                ids.extend(cycle)
            rows = [{"index": i, "offset_ns": 0, "entity_id": e["entity_id"], "request_id": f"sel4-profile-{wid}-{name}-{i:06d}", "payload_sha256": e["payload_sha256"]} for i, e in enumerate(ids[:n])]
            schedule(root, entities_file, f"profiles/{wid}/{name}", wid, 0, name, "warm" if name == "warm" else "profile_" + name, policy, duration, 0, rows)
    write(root / "profile-schedules-manifest.json", {"schema_version": 1, "source_input_manifest_sha256": sha((root / "input-manifest.json").read_bytes()), "source_program_sha256": sha(Path(__file__).read_bytes()), "files": [r for r in inventory(root) if r["path"].startswith("profiles/")]})


def arrivals(args):
    root = args.prepared
    plan = load(root / "input-plan.json")
    rates = load(args.rates)
    for wi, workload in enumerate(plan["workloads"]):
        wid = workload["workload_id"]
        base = rates["workloads"][wid]["common_cold_baseline_sse_rps"]
        if not math.isfinite(base) or base <= 0:
            raise ValueError("qualified positive common baseline rate required; no fallback")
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
    write(root / "arrival-freeze.json", {"schema_version": 1, "source_program_sha256": sha(Path(__file__).read_bytes()), "common_rate_artifact_sha256": sha(args.rates.read_bytes()), "static_input_manifest_sha256": sha((root / "input-manifest.json").read_bytes()), "policy": {"rate_factors": [.8, 1.1], "arrival_RNG": "random.Random(seed).expovariate(rate)", "entity_RNG": "independent Random(seed XOR0x5EED); reshuffle complete cycles", "configuration_dependent_ID_or_arrivals": False}, "files": [r for r in inventory(root) if r["path"].startswith("windows/") or "/open-" in r["path"]]})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="command", required=True)
    b = subs.add_parser("build")
    for key in ("parquet-cache", "catalog", "old-rows", "client-source", "output"):
        b.add_argument("--" + key, type=Path, required=True)
    b.set_defaults(func=build)
    pr = subs.add_parser("profiles")
    pr.add_argument("--prepared", type=Path, required=True)
    pr.set_defaults(func=profile_schedules)
    ar = subs.add_parser("arrivals")
    ar.add_argument("--prepared", type=Path, required=True)
    ar.add_argument("--rates", type=Path, required=True)
    ar.set_defaults(func=arrivals)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
