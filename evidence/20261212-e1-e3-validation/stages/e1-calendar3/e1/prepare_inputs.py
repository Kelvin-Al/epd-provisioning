"""Issue7 E1 exact-byte input adapter. Pure CPU; writes only this E1 subtree.

Old image/prompt sources remain read-only. The new schedules are paired across
fresh deployments, not across modes in one cache/process lifetime.
"""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import random
import shutil

N4_MANIFEST_SHA = "bf1ab0707d71241c52eac91d15c9c0af916f3b2a60a9fc193aa53a5c8a346988"
MMMU_ENTITIES_SHA = "3412534a66e342570271895fb6a65f9406489d990b7826e1d9a17b36a409c0ae"
CLIENT_SHA = "d1538ea1427e013c46b7c93abcae5a7e38ee4005b8ecb98cae68f21a6f91d6c4"
WIRE_SHA = "7a39d316fa86b862ecfd84bb92853480da4be2b30d28638dc84fe132f1ae4f02"
IMAGE_ADAPTER_SHA = "3b00e0b9e5da339a918c5ab941f6903d5e314267a4bc772ba10c44f2cda75291"
PAIR_SEEDS = {1: 1212201, 2: 1212202}
SERVICE_REQUESTS = 16384


def encoded(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def sha(path):
    return digest(Path(path).read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def body(entity, raw):
    require(raw.startswith(b"\xff\xd8\xff"), "JPEG signature required")
    require(digest(raw) == entity["image_sha256"], "image SHA mismatch")
    return encoded({**entity["generation"], "messages": [{"role": "user", "content": [
        {"type": "text", "text": entity["prompt"]},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")}},
    ]}]})


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(encoded(value) + b"\n")


def source_file(path):
    require(path.is_file() and not path.is_symlink(), "regular source file required")
    return path.read_bytes()


def sequence(entity_ids, seed, count):
    rng = random.Random(seed ^ 0x5EED)
    result = []
    while len(result) < count:
        batch = list(entity_ids)
        rng.shuffle(batch)
        result.extend(batch)
    return result[:count]


def legacy_wire_image(raw):
    # Exact original prospective_serving.benchmark.image_bytes(...,'jpeg').
    # Expected wire SHA and byte count below are authoritative, not this recipe.
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as image:
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="JPEG")
        return buffer.getvalue()


def build(n4_root, mmmu_entities, mmmu_images, client_source, wire_source, output,
          expected_n4=N4_MANIFEST_SHA, expected_mmmu=MMMU_ENTITIES_SHA,
          expected_client=CLIENT_SHA, expected_wire=WIRE_SHA, mmmu_count=720,
          image_adapter_source=None):
    n4_root, mmmu_entities, mmmu_images = map(Path, (n4_root, mmmu_entities, mmmu_images))
    client_source, wire_source, output = map(Path, (client_source, wire_source, output))
    own_root = Path(__file__).resolve().parent
    require(not output.exists() and output.resolve().is_relative_to(own_root), "fresh output inside E1 required")
    require(sha(client_source) == expected_client and sha(wire_source) == expected_wire, "frozen client/wire source changed")
    n4_path = n4_root / "manifest.json"
    n4_raw, old_mmmu_raw = source_file(n4_path), source_file(mmmu_entities)
    require(digest(n4_raw) == expected_n4 and digest(old_mmmu_raw) == expected_mmmu, "old source metadata identity changed")
    n4 = json.loads(n4_raw)
    old_mmmu = [json.loads(line) for line in old_mmmu_raw.splitlines()]
    require(len(old_mmmu) == mmmu_count, "MMMU entity count differs")
    entities, copies = [], []
    selected = [row for row in n4["entries"] if row.get("visual_tokens") == 2304 and row.get("index") in (4, 5, 6, 7)]
    require(len(selected) == 4 and sorted(row["index"] for row in selected) == [4, 5, 6, 7], "four original N4 images required")
    for row in sorted(selected, key=lambda row: row["index"]):
        require(row["path"] == f"image-2304-{row['index']}.jpg", "unsafe N4 source path")
        path = n4_root / row["path"]
        raw = source_file(path)
        require(digest(raw) == row["sha256"] and len(raw) == row["bytes"], "N4 exact image identity failed")
        entity = {"entity_id": f"n4-{row['index']:04d}", "workload_id": "N4", "image_mime_type": "image/jpeg",
                  "image_relative_path": f"images/N4/{row['index']:04d}.jpg", "image_sha256": row["sha256"],
                  "image_bytes": len(raw), "prompt": n4["prompt"], "generation": n4["generation"],
                  "requested_visual_tokens": 2304, "actual_visual_tokens": None}
        require(entity["generation"].get("max_tokens") == 8 and entity["generation"].get("ignore_eos") is True, "N4 output8/ignoreEOS required")
        entity["payload_sha256"] = digest(body(entity, raw))
        entity["payload_bytes"] = len(body(entity, raw))
        entities.append(entity); copies.append((path, entity["image_relative_path"], entity["image_sha256"], entity["image_sha256"], False))
    mmmu_generation = {"model": "Qwen/Qwen2.5-VL-3B-Instruct", "max_tokens": 64, "ignore_eos": True,
                       "temperature": 0, "seed": 0, "stream": True, "stream_options": {"include_usage": True}}
    for index, row in enumerate(old_mmmu):
        require(row["entity_id"] == f"entity-{index:04d}" and len(row["images"]) == 1, "ordered single-image MMMU entities required")
        image = row["images"][0]
        require(image["path"] == f"cohort/images/{index:04d}.jpg" and image["mime"] == "image/jpeg", "MMMU source image path/MIME changed")
        require(digest(row["prompt"].encode()) == row["prompt_sha256"], "MMMU prompt identity failed")
        path = mmmu_images / f"{index:04d}.jpg"
        source_raw = source_file(path)
        reconstructed = digest(source_raw) != image["sha256"]
        if reconstructed:
            require(image_adapter_source is not None and sha(image_adapter_source) == IMAGE_ADAPTER_SHA, "original wire-image adapter SHA required")
            require(digest(source_raw) == image.get("source_sha256"), "MMMU persisted-source SHA differs")
            raw = legacy_wire_image(source_raw)
        else:
            raw = source_raw
        require(digest(raw) == image["sha256"] and len(raw) == image["byte_count"], "MMMU exact wire-image identity failed")
        entity = {"entity_id": f"mmmu-{index:04d}", "workload_id": "cold_mmmu", "image_mime_type": "image/jpeg",
                  "image_relative_path": f"images/cold_mmmu/{index:04d}.jpg", "image_sha256": image["sha256"],
                  "image_bytes": len(raw), "prompt": row["prompt"], "prompt_sha256": row["prompt_sha256"],
                  "source_image_sha256": digest(source_raw), "image_reconstructed_from_original_source": reconstructed,
                  "generation": mmmu_generation, "requested_visual_tokens": None, "actual_visual_tokens": None}
        entity["payload_sha256"] = digest(body(entity, raw)); entity["payload_bytes"] = len(body(entity, raw))
        entities.append(entity); copies.append((path, entity["image_relative_path"], entity["image_sha256"], digest(source_raw), reconstructed))
    # All sources have been verified before creating a fresh, complete staging tree.
    output.mkdir(parents=True, exist_ok=False)
    for source, relative, expected, expected_source, reconstruct in copies:
        target = output / relative; target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            if reconstruct:
                stream.write(legacy_wire_image(source_file(source)))
            else:
                with source.open("rb") as original:
                    shutil.copyfileobj(original, stream)
        require(sha(target) == expected and sha(source) == expected_source, "source/copy changed during preparation")
    with (output / "entities.jsonl").open("xb") as stream:
        for entity in entities:
            stream.write(encoded(entity) + b"\n")
    entities_sha = sha(output / "entities.jsonl")
    entity_map = {row["entity_id"]: row for row in entities}
    manifests = []
    for pair, seed in PAIR_SEEDS.items():
        for workload_index, workload in enumerate(("N4", "cold_mmmu")):
            ids = [row["entity_id"] for row in entities if row["workload_id"] == workload]
            for phase, count in (("warm", 12), ("service", SERVICE_REQUESTS)):
                relative = Path("pairs") / f"pair{pair}" / workload / phase
                schedule = output / relative / "schedule.jsonl"; schedule.parent.mkdir(parents=True, exist_ok=True)
                phase_seed = seed + workload_index * 10000 + (1000 if phase == "warm" else 0)
                with schedule.open("xb") as stream:
                    for index, entity_id in enumerate(sequence(ids, phase_seed, count)):
                        request = {"index": index, "request_id": f"sel4-e1-{workload}-pair{pair}-{phase}-{index:06d}",
                                   "entity_id": entity_id, "offset_ns": 0, "payload_sha256": entity_map[entity_id]["payload_sha256"]}
                        stream.write(encoded(request) + b"\n")
                manifest = {"schema_version": 1, "arrival_policy": "serial" if phase == "warm" else "closed_loop",
                            "duration_s": 120 if phase == "warm" else 240, "max_inflight": 1 if phase == "warm" else 32,
                            "primary_start_s": 0 if phase == "warm" else 30, "primary_end_s": 120 if phase == "warm" else 210,
                            "workload_id": workload, "block": f"pair{pair}", "load_id": "warm12" if phase == "warm" else "closed32",
                            "phase": phase, "entities_file": "entities.jsonl", "entities_sha256": entities_sha,
                            "schedule_file": (relative / "schedule.jsonl").as_posix(), "schedule_sha256": sha(schedule),
                            "slo": {"ttft_ms": 2000, "tpot_ms": 50, "scope": "Descriptive only; not an E1 overhead/equivalence/SLO victory gate."}}
                write_json(output / relative / "manifest.json", manifest)
                manifests.append({"pair": pair, "workload_id": workload, "phase": phase, "path": (relative / "manifest.json").as_posix(), "requests": count})
    memory = {}
    for workload in ("N4", "cold_mmmu"):
        selected = [entity for entity in entities if entity["workload_id"] == workload]
        memory[workload] = {"entity_count": len(selected), "image_bytes": sum(e["image_bytes"] for e in selected),
                            "unique_wire_payload_bytes": sum(e["payload_bytes"] for e in selected),
                            "service_schedule_bytes_per_pair": (output / f"pairs/pair1/{workload}/service/schedule.jsonl").stat().st_size,
                            "scope": "Byte totals, not measured RSS. Client preloads all used entity payloads and schedule objects; interpreter/allocator/JSON/journal objects add memory. Preparation is charged outside the fixed service clock."}
    write_json(output / "provenance.json", {"schema_version": 1, "kind": "E1_paired_exact_byte_input_adapter",
        "adapter_source_sha256": sha(__file__), "external_source_sha256": {"N4_original_manifest": expected_n4, "MMMU_original_entities": expected_mmmu,
        "client_v2": expected_client, "wire_v2": expected_wire}, "all_image_bytes_verified_and_copied": True,
        "original_images_reencoded": any(row[-1] for row in copies), "wire_image_reconstruction": "When source differs from old wire bytes: exact SHA-pinned old image_bytes JPEG decode/convertRGB/default-save, then all expected wire SHA/byte_count must match. No new image-content policy.",
        "wire_image_adapter_sha256": IMAGE_ADAPTER_SHA if any(row[-1] for row in copies) else None,
        "MMMU_prompt_bytes_preserved": True, "actual_visual_tokens": "Runtime evidence required; never inferred from geometry.",
        "pair_seeds": PAIR_SEEDS, "order_rng": "Random(phase_seed xor0x5EED); reshuffle all workload entities each cycle",
        "generation_scope": "N4 original generation retained; MMMU original output64/ignoreEOS/seed0 contract reconstructed in new URL-only canonical wire schema.",
        "warm_requests": 12, "service_reserved_requests": SERVICE_REQUESTS, "reserved_tail_scope": "16384 allows68.2667 offers/s for240s, not a guarantee; any early schedule exhaustion makes full-window evidence INCONCLUSIVE. No result-dependent growth or retry.",
        "preload_byte_estimates": memory, "scientific_verdict": "INCONCLUSIVE"})
    write_json(output / "input-plan.json", {"schema_version": 1, "kind": "E1_ABBA_paired_inputs",
        "deployment_order": [{"ordinal": 1, "pair": 1, "native_mode": "on"}, {"ordinal": 2, "pair": 1, "native_mode": "off"},
                             {"ordinal": 3, "pair": 2, "native_mode": "off"}, {"ordinal": 4, "pair": 2, "native_mode": "on"}],
        "workloads_in_each_deployment": ["N4", "cold_mmmu"], "manifests": manifests, "pair_input_reuse": "The exact same manifest/IDs/body/order is replayed only in separate fresh paired deployments.",
        "native_only": {"E_selection_mode": "on", "E_native_profile_dir": "set only in native-on", "PD_selection_mode": "off", "PD_native_profile_dir": "unset"},
        "mm_processor_kwargs": {"min_pixels": 784, "max_pixels": 4064256}})
    files = [{"path": path.relative_to(output).as_posix(), "bytes": path.stat().st_size, "sha256": sha(path)}
             for path in sorted(output.rglob("*")) if path.is_file()]
    write_json(output / "prepared-manifest.json", {"schema_version": 1, "kind": "E1_complete_prepared_inventory", "files": files})
    return {"prepared_manifest_sha256": sha(output / "prepared-manifest.json"), "inventory_files_excluding_manifest": len(files),
            "physical_image_count": len(copies), "total_stored_bytes": sum(row["bytes"] for row in files), "preload_byte_estimates": memory}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("n4-input-root", "mmmu-entities", "mmmu-image-root", "client-source", "wire-source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--image-adapter-source", type=Path, help="SHA-pinned original benchmark.py when rebuilding old wire JPEG bytes")
    args = parser.parse_args()
    print(json.dumps(build(args.n4_input_root, args.mmmu_entities, args.mmmu_image_root, args.client_source, args.wire_source, args.output, image_adapter_source=args.image_adapter_source), sort_keys=True))


if __name__ == "__main__":
    main()
