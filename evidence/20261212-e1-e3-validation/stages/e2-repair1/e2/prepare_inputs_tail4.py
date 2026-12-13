"""Issue7 E2 pre-GPU tail4 calibration reserve, separate immutable recipe.

Only this new E2 subtree is written. No network, runtime measurement, or GPU.
The shared wire/manifest helper functions are copied from the SHA-pinned E1
adapter; E1 bytes are read-only. Expected visual targets never assert actual V.
"""
import argparse
import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import random
import shutil
import sys
sys.dont_write_bytecode = True

E1_MANIFEST_SHA = "e7b90d608e0279be08ebb1908709bcef9d705e4c152481207aa8345fc808cdbc"
E1_ADAPTER_SHA = "18347252152fab9b9de96e9cbb3c9718dbd2607723a186662cadf647595fab1f"
CLIENT_SHA = "d1538ea1427e013c46b7c93abcae5a7e38ee4005b8ecb98cae68f21a6f91d6c4"
WIRE_SHA = "7a39d316fa86b862ecfd84bb92853480da4be2b30d28638dc84fe132f1ae4f02"
ANCHORS = ((1,28),(100,280),(1600,1120),(4096,1792),(7744,2464))
HELDOUT = ((196,392),(2304,1344),(6084,2184))
CALIBRATION_SEED_BASE = 612120100
HELDOUT_SEED_BASE = 612120200
RESERVED_REQUESTS = 16384
CAL_RESERVED_REQUESTS = 65536
GENERATION = {"model":"Qwen/Qwen2.5-VL-3B-Instruct","ignore_eos":True,"temperature":0,"seed":0,"stream":True,"stream_options":{"include_usage":True}}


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


def sequence(entity_ids, seed, count):
    rng = random.Random(seed ^ 0x5EED)
    result = []
    while len(result) < count:
        batch = list(entity_ids)
        rng.shuffle(batch)
        result.extend(batch)
    return result[:count]


def safe_relative(root, name):
    require(isinstance(name, str) and "\\" not in name and ":" not in name, "safe relative path required")
    path = Path(name)
    require(not path.is_absolute() and ".." not in path.parts, "unsafe inventory path")
    target = root / path
    require(target.resolve().is_relative_to(root.resolve()), "source path escaped input root")
    current = target
    while current != root:
        require(not current.is_symlink(), "source aliases/symlinks prohibited")
        current = current.parent
    return target


def verify_inventory(root, expected):
    manifest = root / "prepared-manifest.json"
    require(manifest.is_file() and not manifest.is_symlink() and sha(manifest) == expected, "E1 prepared manifest changed")
    seen = set()
    for row in json.loads(manifest.read_bytes())["files"]:
        require(row["path"] not in seen, "duplicate E1 inventory path")
        seen.add(row["path"])
        path = safe_relative(root, row["path"])
        require(path.is_file() and path.stat().st_size == row["bytes"] and sha(path) == row["sha256"], "E1 inventory leaf changed")
    return seen


def synthetic_image(target_v, side, seed):
    import numpy as np
    from PIL import Image
    require(side % 28 == 0 and (side // 28) ** 2 == target_v, "target V/side recipe differs")
    array = np.random.Generator(np.random.PCG64(seed)).integers(0, 256, size=(side, side, 3), dtype=np.uint8)
    rgb_sha = digest(array.tobytes())
    image = Image.fromarray(array)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85, subsampling=2, progressive=False, optimize=False)
    raw = buffer.getvalue()
    with Image.open(io.BytesIO(raw)) as decoded:
        decoded_rgb_sha = digest(decoded.convert("RGB").tobytes())
    return raw, rgb_sha, decoded_rgb_sha


def new_entity(entity_id, workload, image_path, raw, target_v, prompt="Describe this image briefly.", output=8, **extra):
    entity = {"entity_id": entity_id, "workload_id": workload, "image_relative_path": image_path,
              "image_mime_type": "image/jpeg", "image_sha256": digest(raw), "image_bytes": len(raw),
              "prompt": prompt, "prompt_sha256": digest(prompt.encode()),
              "generation": {**GENERATION, "max_tokens": output}, "requested_visual_tokens": target_v,
              "actual_visual_tokens": None, "actual_V_scope": "Requested target/CPU geometry is not actual native token evidence.", **extra}
    payload = body(entity, raw)
    entity.update(payload_sha256=digest(payload), payload_bytes=len(payload))
    return entity


def phase(output, entities_sha, entity_map, relative, workload, phase_name, entity_order,
          request_count, seed, policy, duration, primary, maximum, block, drain):
    relative = Path(relative)
    directory = output / relative; directory.mkdir(parents=True, exist_ok=True)
    prefix = "sel4-e2-" + "-".join(relative.parts)
    order = sequence(entity_order, seed, request_count)
    schedule = directory / "schedule.jsonl"
    with schedule.open("xb") as stream:
        for index, entity_id in enumerate(order):
            row = {"index": index, "request_id": f"{prefix}-{index:06d}", "entity_id": entity_id,
                   "offset_ns": 0, "payload_sha256": entity_map[entity_id]["payload_sha256"]}
            stream.write(encoded(row) + b"\n")
    manifest = {"schema_version": 1, "workload_id": workload, "block": block, "load_id": phase_name,
                "phase": phase_name, "arrival_policy": policy, "duration_s": duration,
                "primary_start_s": primary[0], "primary_end_s": primary[1], "max_inflight": maximum,
                "recommended_drain_s": drain, "entities_file": "entities.jsonl", "entities_sha256": entities_sha,
                "schedule_file": (relative / "schedule.jsonl").as_posix(), "schedule_sha256": sha(schedule),
                "slo": {"ttft_ms": 2000, "tpot_ms": 50, "scope": "Descriptive reference only, not prediction accuracy/gain or SLO PASS threshold."}}
    write_json(directory / "manifest.json", manifest)
    return {"path": (relative / "manifest.json").as_posix(), "sha256": sha(directory / "manifest.json"),
            "workload_id": workload, "phase": phase_name, "request_count": request_count, "entity_count": len(set(entity_order)),
            "serial_actual_prefix_counts": {key: order.count(key) for key in sorted(set(order))} if policy == "serial" else None,
            "request_namespace": prefix, "duration_s": duration, "primary_interval_s": list(primary), "max_inflight": maximum}


def client_compatibility(client_source, wire_source, output, manifests):
    prior_wire = sys.modules.get("wire_v2")
    spec = importlib.util.spec_from_file_location("wire_v2", wire_source)
    wire = importlib.util.module_from_spec(spec); spec.loader.exec_module(wire)
    sys.modules["wire_v2"] = wire
    try:
        spec = importlib.util.spec_from_file_location("e2_frozen_selection_client", client_source)
        client = importlib.util.module_from_spec(spec); spec.loader.exec_module(client)
        checked = []
        for row in manifests:
            manifest, requests, payloads, identities = client.prepare_inputs(output, output / row["path"])
            require(len(requests) == row["request_count"], "client schedule count differs")
            checked.append({"manifest": row["path"], "requests": len(requests), "unique_entities": len(payloads),
                            "preloaded_wire_bytes": sum(map(len, payloads.values())), "source_sha256": identities, "status": "PASS"})
        return checked
    finally:
        if prior_wire is None:
            del sys.modules["wire_v2"]
        else:
            sys.modules["wire_v2"] = prior_wire


def build(e1_prepared, e1_adapter_source, client_source, wire_source, output,
          calibration_images_per_anchor=1, heldout_images_per_V=1):
    import numpy as np
    import PIL
    e1_prepared, e1_adapter_source, client_source, wire_source, output = map(Path,
        (e1_prepared, e1_adapter_source, client_source, wire_source, output))
    require(not output.exists() and output.resolve().is_relative_to(Path(__file__).resolve().parent), "fresh output inside E2 required")
    require(calibration_images_per_anchor in (1, 16) and heldout_images_per_V in (1, 32), "preselected image-bank sizes required")
    require(sha(e1_adapter_source) == E1_ADAPTER_SHA, "copied E1 helper origin changed")
    require(sha(client_source) == CLIENT_SHA and sha(wire_source) == WIRE_SHA, "frozen client/wire source changed")
    verify_inventory(e1_prepared, E1_MANIFEST_SHA)
    old_rows = [json.loads(line) for line in (e1_prepared / "entities.jsonl").read_bytes().splitlines()]
    old_real = [row for row in old_rows if row["workload_id"] == "cold_mmmu"]
    require(len(old_real) == 720 and [row["entity_id"] for row in old_real] == [f"mmmu-{i:04d}" for i in range(720)], "original ordered720 real rows required")
    train_real, heldout_real = old_real[:16], old_real[16:]
    require(not ({r["image_sha256"] for r in train_real} & {r["image_sha256"] for r in heldout_real}), "real PD-calibration and heldout image SHA overlap")
    output.mkdir(parents=True, exist_ok=False)
    entities, banks, seeds, manifests = [], {}, set(), []
    for split, anchors, count, base in (("calibration", ANCHORS, calibration_images_per_anchor, CALIBRATION_SEED_BASE),
                                       ("heldout", HELDOUT, heldout_images_per_V, HELDOUT_SEED_BASE)):
        for ordinal, (target_v, side) in enumerate(anchors):
            bank = []
            for index in range(count):
                seed = base + ordinal * 1000 + index
                require(seed not in seeds, "synthetic train/heldout seed collision"); seeds.add(seed)
                raw, rgb_sha, decoded_rgb_sha = synthetic_image(target_v, side, seed)
                relative = f"images/{split}/V{target_v}/{index:04d}.jpg"
                target = output / relative; target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream: stream.write(raw)
                entity_id = f"e2-{split}-V{target_v}-{index:04d}"
                workload = "calibration_o8" if split == "calibration" else "mixed_resolution_o8"
                row = new_entity(entity_id, workload, relative, raw, target_v, source_split=split,
                    synthetic_seed=seed, source_RGB_sha256=rgb_sha, decoded_JPEG_RGB_sha256=decoded_rgb_sha,
                    width=side, height=side, expected_visual_tokens=target_v)
                entities.append(row); bank.append(entity_id)
            banks[(split, target_v)] = bank
    # Synthetic PD seed aliases point to calibration bytes only, never heldout V.
    pd_synthetic = []
    for entity in list(entities):
        if entity["source_split"] != "calibration":
            continue
        alias = {**entity, "entity_id": "e2-pdseed-" + entity["entity_id"], "workload_id": "mixed_resolution_o8",
                 "source_split": "PD_calibration", "source_entity_id": entity["entity_id"]}
        entities.append(alias); pd_synthetic.append(alias["entity_id"])
    for index, old in enumerate(old_real):
        source = safe_relative(e1_prepared, old["image_relative_path"])
        raw = source.read_bytes()
        require(digest(raw) == old["image_sha256"] and len(raw) == old["image_bytes"], "E1 wire JPEG changed")
        require(digest(old["prompt"].encode()) == old["prompt_sha256"], "E1 prompt changed")
        relative = f"images/cold_mmmu_o64/{index:04d}.jpg"
        target = output / relative; target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream: stream.write(raw)
        row = new_entity(old["entity_id"], "cold_mmmu_o64", relative, raw, None,
            prompt=old["prompt"], output=64, source_split="PD_calibration" if index < 16 else "heldout",
            source_entity_id=f"entity-{index:04d}", E1_source_entity_id=old["entity_id"],
            E1_source_payload_sha256=old["payload_sha256"], expected_visual_tokens=None)
        require(row["payload_sha256"] == old["payload_sha256"], "exact original real wire body differs")
        entities.append(row)
    cal_synthetic = [r for r in entities if r["source_split"] == "calibration"]
    held_synthetic = [r for r in entities if r["source_split"] == "heldout" and r["workload_id"] == "mixed_resolution_o8"]
    require(not ({r["image_sha256"] for r in cal_synthetic} & {r["image_sha256"] for r in held_synthetic}), "synthetic JPEG split overlap")
    require(not ({r["source_RGB_sha256"] for r in cal_synthetic} & {r["source_RGB_sha256"] for r in held_synthetic}), "synthetic source RGB split overlap")
    entity_map = {r["entity_id"]: r for r in entities}
    require(len(entity_map) == len(entities), "duplicate E2 entity ID")
    with (output / "entities.jsonl").open("xb") as stream:
        for entity in entities: stream.write(encoded(entity) + b"\n")
    entities_sha = sha(output / "entities.jsonl")
    calibration_index = []
    for ordinal, (target_v, side) in enumerate(ANCHORS):
        ids = banks[("calibration", target_v)]; phases = {}
        for phase_name, count, policy, duration, primary, concurrency in (
                ("warm", 12, "serial", 120, (0, 120), 1), ("serial", 24, "serial", 120, (0, 120), 1),
                ("backlog", CAL_RESERVED_REQUESTS, "closed_loop", 40, (5, 35), 64)):
            row = phase(output, entities_sha, entity_map, f"calibration/shared/V{target_v}/{phase_name}",
                "calibration_o8", phase_name, ids, count, 612121000 + ordinal * 100 + {"warm": 1, "serial": 2, "backlog": 3}[phase_name],
                policy, duration, primary, concurrency, f"calibration/V{target_v}", 20)
            manifests.append(row); phases[phase_name] = row["path"]
        calibration_index.append({"target_V": target_v, "side": side, "entity_ids": ids, "phases": phases, "shared_by": ["B1", "B4"], "actual_native_V": None})
    heldout_index = []
    for workload, ids, seed in (
            ("mixed_resolution_o8", [r["entity_id"] for r in held_synthetic], 612120301),
            ("cold_mmmu_o64", [r["entity_id"] for r in entities if r["workload_id"] == "cold_mmmu_o64" and r["source_split"] == "heldout"], 612120302)):
        phases = {}
        for phase_name, count, policy, duration, primary, concurrency in (
                ("warm", 12, "serial", 120, (0, 120), 1),
                ("service", RESERVED_REQUESTS, "closed_loop", 90, (15, 75), 64)):
            row = phase(output, entities_sha, entity_map, f"validation/shared/{workload}/{phase_name}", workload,
                phase_name, ids, count, seed + (1000 if phase_name == "warm" else 0), policy, duration, primary,
                concurrency, "heldout1", 15)
            manifests.append(row); phases[phase_name] = row["path"]
        heldout_index.append({"workload_id": workload, "entity_ids": ids, "phases": phases,
                              "shared_by": [f"B{b}-{split}" for b in (1, 4) for split in ("1e3pd", "2e2pd", "3e1pd")]})
    # Sixteen fixed, stratified synthetic calibration seed requests. Every
    # training V is represented even if the bank contains >16 distinct images.
    pd_synthetic_order = []
    for index in range(16):
        target_v = ANCHORS[index % len(ANCHORS)][0]
        bank = banks[("calibration", target_v)]
        pd_synthetic_order.append("e2-pdseed-" + bank[(index // len(ANCHORS)) % len(bank)])
    pd_seed_index = []
    for workload, order in (("mixed_resolution_o8", pd_synthetic_order), ("cold_mmmu_o64", [r["entity_id"] for r in train_real])):
        # phase() shuffles cycles; these16 identities define the fixed pool,
        # including declared duplicates in the synthetic five-anchor pool.
        row = phase(output, entities_sha, entity_map, f"pd_calibration/{workload}/seeds", workload,
            "pd_seed", order, 16, 612120401 + (0 if workload == "mixed_resolution_o8" else 1),
            "serial", 120, (0, 120), 1, "PD_calibration", 20)
        manifests.append(row); pd_seed_index.append(row)
    splits = {"synthetic_calibration": {"entity_ids": [r["entity_id"] for r in cal_synthetic], "JPEG_sha256": [r["image_sha256"] for r in cal_synthetic]},
              "synthetic_heldout": {"entity_ids": [r["entity_id"] for r in held_synthetic], "JPEG_sha256": [r["image_sha256"] for r in held_synthetic]},
              "real_PD_calibration": {"entity_ids": [r["entity_id"] for r in train_real], "original_source_ids": [f"entity-{i:04d}" for i in range(16)], "JPEG_sha256": [r["image_sha256"] for r in train_real]},
              "real_heldout": {"entity_ids": [r["entity_id"] for r in heldout_real], "original_source_ids": [f"entity-{i:04d}" for i in range(16,720)], "JPEG_sha256": [r["image_sha256"] for r in heldout_real]},
              "checks": {"real_source_ID_overlap": False, "real_JPEG_SHA_overlap": False, "synthetic_seed_overlap": False, "synthetic_source_RGB_overlap": False, "synthetic_JPEG_SHA_overlap": False},
              "repeated_real_entities_preserved": {"original_entities":720, "original_unique_JPEG_SHA":len({r["image_sha256"] for r in old_real}), "heldout_entities":704, "heldout_unique_JPEG_SHA":len({r["image_sha256"] for r in heldout_real})}}
    write_json(output / "train-heldout-split.json", splits)
    plan = {"schema_version":1,"kind":"E2_shared_static_inputs","calibration_B_order":["B1","B4"],
            "calibration":calibration_index,"heldout":heldout_index,"PD_seed_manifests":pd_seed_index,
            "requested_runtime_proposal_not_qualification":{"mm_processor_kwargs":{"min_pixels":784,"max_pixels":6071296},"max_model_len":16384},
            "heldout_cells":12,"fresh_heldout_deployments":6,"deployment_replication":"One fresh deployment per B-by-layout, two workload windows each; no second replicate or CI.",
            "pairing":"Identical manifest/order/request IDs/body within a phase are reused across fresh B/layout deployments. Phase/workload IDs are disjoint. Per-deployment caches must be fresh.",
            "counts":{"calibration_images_per_anchor":calibration_images_per_anchor,"heldout_images_per_synthetic_V":heldout_images_per_V,"real_PD_calibration":16,"real_heldout":704},
            "no_E1_rates_or_observations_used":True,"no_forecast_fit_in_input_builder":True,"actual_visual_tokens":"Null until separately source-qualified CPU-processor/native evidence. Requested targets are not measured truth."}
    write_json(output / "input-plan.json", plan)
    checked = client_compatibility(client_source, wire_source, output, manifests)
    write_json(output / "client-compatibility.json", {"schema_version":1,"scope":"Unchanged client.prepare_inputs CPU only; no client.run, endpoint or GPU","manifests":checked,"scientific_verdict":"INCONCLUSIVE"})
    memory = {row["manifest"]:{"preloaded_wire_bytes":row["preloaded_wire_bytes"],"unique_entities":row["unique_entities"],"scope":"Byte components, not RSS; schedule objects/JSON/allocator/journal memory add overhead."} for row in checked}
    write_json(output / "provenance.json", {"schema_version":1,"adapter_source_sha256":sha(__file__),
        "copied_helper_origin":{"artifact":"E1/prepare_inputs.py","sha256":E1_ADAPTER_SHA,"functions":["encoded","digest","sha","require","body","write_json","sequence"]},
        "external_source_sha256":{"E1_prepared_manifest":E1_MANIFEST_SHA,"client_v2":CLIENT_SHA,"wire_v2":WIRE_SHA},
        "synthetic_generator":{"algorithm":"NumPy Generator(PCG64(seed)).integers(0,256,(side,side,3),dtype=uint8)","numpy":np.__version__,"pillow":PIL.__version__,"JPEG":{"quality":85,"subsampling":2,"progressive":False,"optimize":False},"PNG_generated":False,"source_RGB_and_decoded_JPEG_RGB_SHA_recorded":True,"calibration_seed_base":CALIBRATION_SEED_BASE,"heldout_seed_base":HELDOUT_SEED_BASE,"seed_formula":"base+anchor_ordinal*1000+image_index"},
        "real_images":"All720 E1 wire JPEGs copied exact; prompts and full canonical bodies unchanged. Fixed first16 source IDs for PD calibration; remaining704 heldout. No heldout GPU observations used.",
        "PD_synthetic_transfer_scope":"PD seed fixtures use training anchors only, fixed16requests; their response transfers conditionally to the unseen-V heldout mixture, not measured per-heldout true demand.",
        "source_disjointness":"Synthetic training/heldout seed, sourceRGB and JPEG hashes disjoint. Real first16/remaining704 source IDs and JPEG hashes disjoint. Original duplicate real rows retained.",
        "scope":"Synthetic mechanism inputs, not image-quality or content-distribution generalization; historical real images are not a blind new dataset.",
        "reserved_requests_per_calibration_backlog":CAL_RESERVED_REQUESTS,"reserved_requests_per_service":RESERVED_REQUESTS,
        "reserved_tail":"Pre-GPU calibration reserve65536, service reserve unchanged16384. No throughput guarantee. Full-clock exhaustion/early termination remains INCONCLUSIVE; never lengthen schedules or alter load after seeing results.",
        "preload_byte_components":memory,"scientific_verdict":"INCONCLUSIVE"})
    files=[{"path":p.relative_to(output).as_posix(),"bytes":p.stat().st_size,"sha256":sha(p)} for p in sorted(output.rglob("*")) if p.is_file()]
    write_json(output / "prepared-manifest.json", {"schema_version":1,"kind":"E2_complete_prepared_inventory","files":files})
    return {"prepared_manifest_sha256":sha(output / "prepared-manifest.json"),"inventory_files_excluding_manifest":len(files),
            "physical_image_files":sum(row["path"].endswith(".jpg") for row in files),"total_stored_bytes":sum(row["bytes"] for row in files),
            "client_manifests_checked":len(checked),"calibration_images_per_anchor":calibration_images_per_anchor,"heldout_images_per_V":heldout_images_per_V,
            "real_PD_calibration_entities":16,"real_heldout_entities":704}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("e1-prepared","e1-adapter-source","client-source","wire-source","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--calibration-images-per-anchor",type=int,choices=(1,16),default=1)
    parser.add_argument("--heldout-images-per-V",type=int,choices=(1,32),default=1)
    args=parser.parse_args()
    print(json.dumps(build(args.e1_prepared,args.e1_adapter_source,args.client_source,args.wire_source,args.output,
                          args.calibration_images_per_anchor,args.heldout_images_per_V),sort_keys=True))


if __name__ == "__main__":
    main()
