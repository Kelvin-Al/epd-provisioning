"""Prepare P2 schedules by reusing exact frozen entity bytes; no image encoding."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import random


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def rows(data):
    return [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]


def schedule(entities, seed, rate, duration, trim):
    arrivals = random.Random(seed)
    order = random.Random(seed ^ 0x5EED)
    offsets = []
    current = 0.0
    while True:
        current += arrivals.expovariate(rate)
        if current >= duration:
            break
        offsets.append(current)
    indices = []
    while len(indices) < len(offsets):
        cycle = list(range(len(entities)))
        order.shuffle(cycle)
        indices.extend(cycle)
    requests = []
    for i, offset in enumerate(offsets):
        entity = entities[indices[i]]
        requests.append({"request_id": f"epd-{seed}-{i:06d}", "entity_id": entity["entity_id"],
                         "planned_offset_s": offset, "in_primary": trim <= offset < duration - trim,
                         "prompt_sha256": entity["prompt_sha256"], "image_sha256": [im["sha256"] for im in entity["images"]],
                         "payload_sha256": entity["payload_sha256"]})
    return requests


def prepare(source_manifest, protocol_path, benchmark_source, output):
    raw_manifest = source_manifest.read_bytes()
    source = json.loads(raw_manifest)
    if sha(raw_manifest) != source_manifest.with_name("manifest.sha256").read_text().strip():
        raise ValueError("Source manifest checksum mismatch")
    entity_bytes = (source_manifest.parent / source["entities_file"]).read_bytes()
    if sha(entity_bytes) != source["entities_sha256"]:
        raise ValueError("Source entity checksum mismatch")
    entities = rows(entity_bytes)
    if len(entities) != source["cohort_count"] or len(entities) != 720 or len({e["entity_id"] for e in entities}) != len(entities):
        raise ValueError("Unexpected cohort count or duplicate entity IDs")
    if source["seed"] != 4120401 or source["image_encoding"] != "jpeg" or source["generation"]["max_tokens"] != 64:
        raise ValueError("Unexpected frozen source identity")
    for entity in entities:
        if sha(entity["prompt"].encode("utf-8")) != entity["prompt_sha256"]:
            raise ValueError("Entity prompt checksum mismatch")
        for value in [entity["payload_sha256"], *(im["sha256"] for im in entity["images"])]:
            if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
                raise ValueError("Invalid source payload/image identity")
    protocol_bytes = protocol_path.read_bytes()
    protocol = json.loads(protocol_bytes)
    optional = protocol["optional_configuration_sensitivity"]
    expected = {"pd_kv_cache_bytes": 8589934592, "pd_chunk_tokens": 512,
                "seeds": [7120401, 7120402], "arrival_seconds": 300,
                "primary_interval_offsets_seconds": [60, 240], "offered_rps": 24.95,
                "execute_only_after_primary_runs": True, "splits": [[1, 3], [2, 2]]}
    if any(optional.get(key) != value for key, value in expected.items()):
        raise ValueError("Optional protocol differs from the declared P2 slice")
    if protocol["model"]["snapshot_revision"] != source["model_revision"]:
        raise ValueError("Model revision differs across source identities")
    provenance = {
        "schema_version": 1, "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
        "activity": "CPU-only schedule preparation; no images decoded or JPEG bytes encoded",
        "source_manifest_sha256": sha(raw_manifest), "source_entities_sha256": sha(entity_bytes),
        "source_protocol_sha256": sha(protocol_bytes), "reference_benchmark_sha256": sha(benchmark_source.read_bytes()),
        "generator_sha256": sha(Path(__file__).read_bytes()),
        "schedule_generation_software": {"implementation": platform.python_implementation(), "python": platform.python_version()},
        "inherited_entity_preparation_software": source["software"],
        "entity_reuse": "byte-for-byte copy of frozen P1 entities, including existing JPEG and body hashes",
        "runtime_requirement": "Unmodified benchmark replay must reconstruct actual image/body bytes and verify their hashes before measurement; this preparer does not verify unavailable image bytes",
        "scientific_results_read": False,
    }
    output.mkdir(parents=True, exist_ok=False)
    (output / "entities.jsonl").write_bytes(entity_bytes)
    (output / "provenance.json").write_bytes(encoded(provenance) + b"\n")
    for seed in optional["seeds"]:
        requests = schedule(entities, seed, optional["offered_rps"], optional["arrival_seconds"], 60)
        data = b"".join(encoded(row) + b"\n" for row in requests)
        destination = output / f"seed-{seed}"
        destination.mkdir()
        (destination / "requests.jsonl").write_bytes(data)
        manifest = {**source, "seed": seed, "rate_rps": optional["offered_rps"],
                    "duration_s": optional["arrival_seconds"], "primary_start_s": 60, "primary_end_s": 240,
                    "request_count": len(requests), "entities_file": "../entities.jsonl", "requests_file": "requests.jsonl",
                    "request_schedule_sha256": sha(data), "schedule_provenance_file": "../provenance.json",
                    "software_scope": "Inherited source entity preparation only; local schedule-generation software is in provenance.json",
                    "input_preparation": "Reuse existing entity/image/payload identities without JPEG encoding"}
        manifest_bytes = encoded(manifest) + b"\n"
        (destination / "manifest.json").write_bytes(manifest_bytes)
        (destination / "manifest.sha256").write_text(sha(manifest_bytes) + "\n", encoding="utf-8")
    plan = {
        "schema_version": 1, "phase": "P2_optional_configuration_sensitivity", "governing_issue": protocol["governing_issue"],
        "source_protocol_sha256": sha(protocol_bytes), "source_optional_protocol": optional,
        "execute_only_after_primary_runs": True, "seeds": optional["seeds"], "orders": [[1, 2], [2, 1]],
        "order_meaning": "encoder GPU count; 4-minus-encoder GPUs assigned to PD",
        "allocated_gpus": 4, "splits": [[1, 3], [2, 2]], "pd_kv_cache_bytes": 8589934592,
        "pd_chunk_tokens": 512, "max_model_len": 8192, "encoder_max_seqs": 1,
        "rate_rps": 24.95, "duration_s": 300, "primary_interval_offsets_seconds": [60, 240],
        "generation": source["generation"], "model_revision": source["model_revision"], "runtime_revision": source["runtime_revision"],
        "reference_slo": source["reference_slo"], "entities_sha256": source["entities_sha256"],
        "execution_deadline_utc": protocol["execution_deadline_utc"],
        "latest_new_serving_dispatch_utc": protocol["latest_new_serving_dispatch_utc"],
        "claim_scope": "Measured sensitivity only; no frozen-model accuracy claim without separate PD calibration",
        "calibration_boundary": "P0 is a new 2-GPU synthetic iid-JPEG calibration with 4-GiB PD KV memory, 2048-token chunking and context 16384. It does not directly drive P1 or P2. P1 tests splits recommended by the previously published frozen model in a 4-GPU MMMU configuration with 1-GiB PD KV memory, chunking 512 and context 8192. P2 changes PD KV memory to 8 GiB and is configuration sensitivity, not a validated calibration transfer.",
        "runtime_verification": "Reconstruct JPEG/body bytes using the frozen replay client and original image root; require exact image and payload SHA-256 matches before starting the measurement clock",
    }
    (output / "plan.json").write_bytes(encoded(plan) + b"\n")
    return {"prepared": True, "entities_sha256": source["entities_sha256"], "seeds": optional["seeds"],
            "requests": {str(seed): json.loads((output / f"seed-{seed}/manifest.json").read_text())["request_count"] for seed in optional["seeds"]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-manifest", "protocol", "benchmark-source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source_manifest, args.protocol, args.benchmark_source, args.output), indent=2))


if __name__ == "__main__":
    main()
