# SPDX-License-Identifier: Apache-2.0
"""Prospective single-PD sweep:120s, primary[30,120),90s combined drain.

Adapted from the previously audited PD isolator. Import is inert. The exact
InternVL2.5 single-PD contract requires16 seed entities and forbids raw fallback.

Root-owned runner sequence, inside a calibration_only Pool:
  path = export_seeds(pool, inputs, manifest, serial_run, output_tokens)
  for level in LEVELS:
      directory = prepare_level(pool, path, level, pd_instance=1)
      # Run this module's measure CLI under the two-client-CPU affinity wrapper.
      # Drain all roles by run.drain_deadline_mono_ns/1e9, then:
      deactivate(pool, directory, actual_pool_drain_receipt)
After the Pool closes, summarize(pool.root, path). Output64 is the sole supported
output length; no incomplete level or different output bank substitutes.
Seeds/body templates contain private prompt data; do not automatically publish.
"""

import argparse
import ast
import asyncio
from collections import Counter
import hashlib
import json
import logging
import math
import os
from pathlib import Path, PurePosixPath
import random
import re
import stat
import struct
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime/harness"))
from wire_v2 import encoded
import internvl_epd_contract as iv_contract

VERSION = "iv25-single-pd-sweep-1.0.0"
OUTPUTS = (64,)
IV_MODEL = "OpenGVLab/InternVL2_5-8B"
IV_REVISION = "e9e4c0dc1db56bfab10458671519b7fa3dd29463"
LEVELS = (32, 64, 96, 128, 192, 256)
DURATION_SECONDS = 120
PRIMARY_INTERVAL_SECONDS = (30, 120)
PRIMARY_DURATION_SECONDS = 90
DRAIN_SECONDS = 90
TOTAL_SECONDS = DURATION_SECONDS + DRAIN_SECONDS
SELECTOR_POLICY = "all_six_terminal_two_steps_5percent_min_terminal_triple_v1"
SERVER_MAX_NUM_SEQS = (
    128  # C192/256 are offered closed-loop lanes, not active-sequence claims.
)


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read(path):
    value = json.loads(Path(path).read_bytes())
    if not isinstance(value, dict):
        raise ValueError("Expected JSON object")
    return value


def records(path):
    rows = [
        json.loads(line)
        for line in Path(path).read_bytes().splitlines()
        if line.strip()
    ]
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("Expected JSONL objects")
    return rows


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def owned_file(base, label):
    if (
        type(label) is not str
        or "\\" in label
        or ":" in label
        or not label
        or any(part in ("", ".", "..") for part in label.split("/"))
    ):
        raise ValueError("Unsafe relative source file")
    relative = PurePosixPath(label)
    if relative.is_absolute() or relative.as_posix() != label:
        raise ValueError("Unsafe relative source file")
    base = Path(base).resolve()
    path = base
    for part in relative.parts:
        path = path / part
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Source symlink not allowed")
    if not path.resolve().is_relative_to(base) or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("Source is not an owned regular file")
    return path


def traces(deployment):
    return [
        row
        for path in sorted((Path(deployment) / "traces").rglob("*.jsonl"))
        for row in records(path)
    ]


def select_pd(deployment, instance):
    if type(instance) is not int or instance < 1:
        raise ValueError("Explicit positive PD instance required")
    roles = read(Path(deployment) / "deployment-config.json")["roles"]
    matches = [
        row
        for row in roles
        if row.get("role") == "pd" and row.get("instance") == instance
    ]
    if (
        len(matches) != 1
        or type(matches[0].get("port")) is not int
        or not 1024 <= matches[0]["port"] <= 65535
    ):
        raise ValueError("Declared single PD endpoint missing or ambiguous")
    return matches[0]


def rewrite_function(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in ("rewrite_for_decode", "extract_mm_items")
        or isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id in ("MM_TYPES", "EMBEDS_TYPES")
            for target in node.targets
        )
    ]
    if len(nodes) != 4:
        raise ValueError("Qualified proxy rewrite context differs")
    scope = {
        "logger": logging.getLogger("single_PD"),
        "strict_rewrite": iv_contract.strict_rewrite,
        "content_uuid": lambda _: (_ for _ in ()).throw(
            ValueError("Fresh UUID missing")
        ),
    }
    exec(
        compile(
            ast.Module(body=nodes, type_ignores=[]), "qualified_proxy_helpers", "exec"
        ),
        scope,
    )
    return scope["rewrite_for_decode"]


def embedding_header(path):
    with Path(path).open("rb") as stream:
        count_raw = stream.read(8)
        if len(count_raw) != 8:
            raise ValueError("Truncated safetensors header")
        count = struct.unpack("<Q", count_raw)[0]
        if not 0 < count <= 1048576:
            raise ValueError("Invalid safetensors metadata length")
        header = json.loads(stream.read(count))
    if not isinstance(header, dict) or set(header) - {"ec_cache", "__metadata__"}:
        raise ValueError("Unsupported EC tensor layout")
    tensor = header["ec_cache"]
    shape = tensor["shape"]
    offsets = tensor["data_offsets"]
    sizes = {"BF16": 2, "F16": 2, "F32": 4, "F64": 8, "F8_E4M3": 1, "F8_E5M2": 1}
    if (
        not isinstance(shape, list)
        or len(shape) != 2
        or any(type(n) is not int or n <= 0 for n in shape)
        or tensor.get("dtype") not in sizes
        or not isinstance(offsets, list)
        or len(offsets) != 2
        or any(type(n) is not int for n in offsets)
        or offsets[0] != 0
        or offsets[1] != math.prod(shape) * sizes[tensor["dtype"]]
        or Path(path).stat().st_size != 8 + count + offsets[1]
    ):
        raise ValueError("Invalid/truncated or unsupported EC tensor shape")
    return {"dtype": tensor["dtype"], "shape": shape}


def sse_success(result, rows, expected_input, expected_output):
    done = [r for r in rows if r.get("event") == "sse_done"]
    first = [r for r in rows if r.get("event") == "sse_first_content"]
    last = [r for r in rows if r.get("event") == "final_last_content"]
    usage = [r for r in rows if r.get("event") == "sse_usage"]
    finish = [r.get("finish_reason") for r in rows if r.get("event") == "sse_finish"]
    return (
        result.get("status") == "success"
        and result.get("http_status") == 200
        and len(done) == len(first) == len(last) == 1
        and bool(usage)
        and bool(finish)
        and all(
            value == result.get("finish_reason") and value in ("stop", "length")
            for value in finish
        )
        and result.get("sse_done_marker") is True
        and result.get("done_mono_ns")
        == result.get("sse_done_mono_ns")
        == done[0].get("time_ns")
        and result.get("first_token_mono_ns") == first[0].get("time_ns")
        and result.get("last_token_mono_ns") == last[0].get("last_content_mono_ns")
        and last[0].get("sealed_at_ns") == done[0].get("time_ns")
        and type(result.get("input_tokens")) is int
        and result["input_tokens"] == expected_input
        and type(result.get("output_tokens")) is int
        and result["output_tokens"] == expected_output
        and all(
            type(row.get("input_tokens")) is int
            and row["input_tokens"] == expected_input
            and type(row.get("output_tokens")) is int
            and row["output_tokens"] == expected_output
            for row in usage
        )
        and all(
            type(result.get(key)) is int
            for key in (
                "actual_dispatch_mono_ns",
                "first_token_mono_ns",
                "last_token_mono_ns",
                "done_mono_ns",
                "stream_end_mono_ns",
            )
        )
        and result["actual_dispatch_mono_ns"]
        <= result["first_token_mono_ns"]
        <= result["last_token_mono_ns"]
        <= result["done_mono_ns"]
        <= result["stream_end_mono_ns"]
    )


def source_context(deployment):
    deployment = Path(deployment)
    config = read(deployment / "deployment-config.json")
    qualification = read(deployment / "source-qualification.json")
    if (
        config.get("calibration_only") is not True
        or qualification.get("audit_verdict") != "PASS"
        or qualification.get("config_sha256")
        != sha(deployment / "deployment-config.json")
    ):
        raise ValueError("Calibration-only source/config qualification missing")
    settings = config.get("settings", {})
    if (
        settings.get("model") != IV_MODEL
        or settings.get("revision") != IV_REVISION
        or settings.get("max_model_len") != 8192
        or settings.get("mm_processor_kwargs") != {}
        or settings.get("kv_bytes") is not None
        or settings.get("pd_gpu_memory_utilization") != 0.85
        or config.get("encoder_max_seqs") != 1
        or config.get("pd_max_num_seqs") != 128
    ):
        raise ValueError("Exact IV25 B1/context8192/autoKV/PD128 contract required")
    return config, qualification


def export_seeds(pool, inputs, manifest, serial_run, output_tokens, label=None):
    import client_v2 as client

    if (
        output_tokens not in OUTPUTS
        or type(output_tokens) is not int
        or not pool.calibration_only
    ):
        raise ValueError("Calibration-only InternVL fixed64 output contract required")
    inputs, manifest, serial_run = map(Path, (inputs, manifest, serial_run))
    serial_run = serial_run.resolve()
    if not serial_run.is_relative_to(pool.root.resolve()):
        raise ValueError("Serial producer capture must be inside this deployment")
    document, schedule, payloads, identities = client.prepare_inputs(inputs, manifest)
    if document.get("arrival_policy") != "serial" or not schedule:
        raise ValueError("Explicit strict-serial seed schedule required")
    config, qualification = source_context(pool.root)
    if qualification.get("source_sha256", {}).get("client") != sha(
        Path(client.__file__)
    ) or qualification.get("source_sha256", {}).get("lightweight_hook") != sha(
        pool.code_root / "harness/runtime_hook.py"
    ):
        raise ValueError("Source qualification does not bind actual client/hook")
    run = read(serial_run / "run.json")
    if (
        run.get("status") != "completed"
        or run.get("source_sha256") != identities
        or run.get("events_sha256") != sha(serial_run / "events.jsonl")
    ):
        raise ValueError("Actual serial run differs from frozen inputs/client")
    entities = {
        row["entity_id"]: row
        for row in records(owned_file(inputs, document["entities_file"]))
    }
    if not all(row.get("entity_id") in entities for row in schedule):
        raise ValueError("Seed schedule entity not in source-bound entity bank")
    if (
        len(schedule) != 16
        or len({row["entity_id"] for row in schedule}) != 16
        or any(
            entities[row["entity_id"]].get("source_split") != "PD_calibration"
            or entities[row["entity_id"]].get("generation", {}).get("max_tokens") != 64
            for row in schedule
        )
    ):
        raise ValueError(
            "Exactly16 distinct disjoint PD-calibration output64 sources required"
        )
    events = records(serial_run / "events.jsonl")
    by_request = {}
    for row in events:
        by_request.setdefault(row.get("request_id"), []).append(row)
    light = traces(pool.root)
    label = document["workload_id"] if label is None else label
    if (
        not isinstance(label, str)
        or re.fullmatch(r"[A-Za-z0-9_.-]+", label) is None
        or label in (".", "..")
    ):
        raise ValueError("Unsafe profile label")
    destination = pool.root / "pd_isolation" / label / ("o" + str(output_tokens))
    destination.mkdir(parents=True, exist_ok=False)
    rewrite = rewrite_function(pool.code_root / "source/proxy/disagg_epd_proxy.py")
    seeds = {}
    for request in schedule:
        entity_id, key = request["entity_id"], request["request_id"]
        if entity_id in seeds:
            continue  # Fixed first scheduled occurrence, never first successful occurrence.
        rows = by_request.get(key, [])
        terminal = [row for row in rows if row.get("event") == "result"]
        dispatch = [row for row in rows if row.get("event") == "dispatch"]
        source_rows = [
            row
            for row in light
            if row.get("role") == "encoder" and row.get("request_id") == key
        ]
        metadata = [
            row for row in source_rows if row.get("event") == "encoder_metadata"
        ]
        tokens = [row for row in source_rows if row.get("event") == "actual_tokens"]
        saves = [row for row in source_rows if row.get("event") == "cache_save"]
        if (
            len(terminal) != 1
            or len(dispatch) != 1
            or len(metadata) != 1
            or len(tokens) != 1
            or len(saves) != 1
        ):
            raise ValueError(
                "First source occurrence lacks unique metadata/save/dispatch/terminal"
            )
        terminal, source = terminal[0], saves[0]
        actual_v = tokens[0].get("visual_tokens")
        if (
            type(actual_v) is not int
            or actual_v <= 0
            or type(terminal.get("input_tokens")) is not int
            or not sse_success(
                terminal,
                rows,
                terminal["input_tokens"],
                request["expected_output_tokens"],
            )
            or dispatch[0].get("executed_payload_sha256") != request["payload_sha256"]
        ):
            raise ValueError("Source generation/visual tokens/wire identity incomplete")
        params = metadata[0].get("ec_transfer_params")
        if not isinstance(params, dict) or len(params) != 1:
            raise ValueError("Single-image encoder metadata required")
        mm_hash, reported = next(iter(params.items()))
        if (
            source.get("mm_hash") != mm_hash
            or not isinstance(reported, dict)
            or not reported.get("metadata")
        ):
            raise ValueError("Actual metadata/save hash lineage mismatch")
        file = owned_file(pool.cache, source["cache_file"])
        header = embedding_header(file)
        tiles = iv_contract.tile_count(reported["metadata"])
        if actual_v != 256 * tiles or header["shape"] != [actual_v, 4096]:
            raise ValueError("Saved embedding shape and actual V disagree")
        body = json.loads(payloads[entity_id])
        body["max_tokens"] = output_tokens
        if (
            body.get("model") != config.get("settings", {}).get("model")
            or body.get("stream") is not True
            or body.get("ignore_eos") is not True
            or body.get("stream_options", {}).get("include_usage") is not True
        ):
            raise ValueError("Strict streaming/fixed-generation usage contract missing")
        body["messages"][0]["content"][1]["uuid"] = "predeclared_PD_request_uuid"
        rewritten = rewrite(
            body,
            {
                0: [
                    {
                        "metadata": reported["metadata"],
                        "modality": reported.get("modality", "image"),
                        "mm_hash": mm_hash,
                        "transfer_id": None,
                    }
                ]
            },
        )
        media = [
            item
            for message in rewritten["messages"]
            for item in message.get("content", [])
            if isinstance(item, dict) and item.get("type") != "text"
        ]
        if (
            len(media) != 1
            or media[0].get("type") != "image_embeds"
            or "ec_transfer_params" in rewritten
        ):
            raise ValueError("Proxy did not produce one metadata-only image")
        digest = sha(file)
        name = (
            hashlib.sha256((entity_id + ":" + digest).encode()).hexdigest()
            + ".safetensors"
        )
        anchor = pool.cache / "pd_seed_anchors" / name
        anchor.parent.mkdir(exist_ok=True)
        if anchor.exists():
            if (anchor.stat().st_dev, anchor.stat().st_ino) != (
                file.stat().st_dev,
                file.stat().st_ino,
            ):
                raise ValueError("Source seed anchor collision")
        else:
            os.link(file, anchor)
        retained = destination / "seed_embeddings" / name
        retained.parent.mkdir(exist_ok=True)
        os.link(anchor, retained)
        if (file.stat().st_dev, file.stat().st_ino) != (
            retained.stat().st_dev,
            retained.stat().st_ino,
        ):
            raise ValueError("Retained source is not the verified same inode")
        seeds[entity_id] = {
            "entity_id": entity_id,
            "source_request_id": key,
            "source_mm_hash": mm_hash,
            "source_embedding_file": anchor.relative_to(pool.cache).as_posix(),
            "source_embedding_sha256": digest,
            "source_embedding_bytes": file.stat().st_size,
            "retained_embedding_file": retained.relative_to(destination).as_posix(),
            "embedding_header": header,
            "actual_visual_tokens": actual_v,
            "expected_input_tokens": terminal["input_tokens"],
            "expected_output_tokens": output_tokens,
            "body_template": rewritten,
            "source_event_sha256": {
                name: hashlib.sha256(encoded(row)).hexdigest()
                for name, row in [
                    ("metadata", metadata[0]),
                    ("actual_tokens", tokens[0]),
                    ("cache_save", source),
                ]
            },
        }
        seeds[entity_id]["iv25_binding"] = iv_contract.bind_exported_seed(
            seeds[entity_id],
            {"metadata": metadata[0], "actual_tokens": tokens[0], "cache_save": source},
            model_id=IV_MODEL,
            revision=IV_REVISION,
        )
    result = {
        "schema_version": 1,
        "version": VERSION,
        "kind": "single_PD_verified_embedding_seeds",
        "workload_id": document["workload_id"],
        "output_tokens": output_tokens,
        "seeds": seeds,
        "source_entity_order": [row["entity_id"] for row in schedule],
        "input_identities": identities,
        "PD_runtime_settings": config.get("settings"),
        "source_qualification_sha256": sha(pool.root / "source-qualification.json"),
        "deployment_config_sha256": sha(pool.root / "deployment-config.json"),
        "serial_run_relative": serial_run.relative_to(pool.root).as_posix(),
        "serial_run_source_sha256": {
            "run.json": sha(serial_run / "run.json"),
            "events.jsonl": sha(serial_run / "events.jsonl"),
        },
        "proxy_source_sha256": sha(pool.code_root / "source/proxy/disagg_epd_proxy.py"),
        "external_source_sha256": {
            "helper": sha(__file__),
            "client": sha(Path(client.__file__)),
            "wire": sha(pool.code_root / "harness/wire_v2.py"),
            "runtime_hook": sha(pool.code_root / "harness/runtime_hook.py"),
            "iv_contract": sha(Path(iv_contract.__file__)),
            "proxy": sha(pool.code_root / "source/proxy/disagg_epd_proxy.py"),
        },
        "scope": "Calibration distribution only; exact first frozen occurrence; no raw-image fallback or model/replica-count transfer.",
    }
    path = destination / "seed-manifest.json"
    write_new(path, result)
    return path


def validate_iv_seed_bank(seed):
    external = seed.get("external_source_sha256", {})
    if (
        seed.get("output_tokens") != 64
        or external.get("iv_contract") != sha(Path(iv_contract.__file__))
        or external.get("proxy") != seed.get("proxy_source_sha256")
    ):
        raise ValueError("InternVL seed contract/proxy source identity changed")
    settings = seed.get("PD_runtime_settings", {})
    if settings.get("model") != IV_MODEL or settings.get("revision") != IV_REVISION:
        raise ValueError("InternVL seed model/revision differs")
    for row in seed.get("seeds", {}).values():
        binding = row.get("iv25_binding", {})
        raw = {key: value for key, value in row.items() if key != "iv25_binding"}
        items = iv_contract.media_items(row.get("body_template"))
        if len(items) != 1:
            raise ValueError("InternVL seed must contain one metadata-only image")
        tiles = iv_contract.tile_count(items[0].get("image_embeds"))
        iv_contract.validate_pd_body(row["body_template"], items[0]["image_embeds"])
        if (
            row.get("expected_output_tokens") != 64
            or row["body_template"].get("max_tokens") != 64
            or row.get("actual_visual_tokens") != 256 * tiles
            or type(row.get("expected_input_tokens")) is not int
            or not 256 * tiles <= row["expected_input_tokens"] <= 8192 - 64
            or row.get("embedding_header", {}).get("shape") != [256 * tiles, 4096]
            or binding.get("seed_record_sha256") != iv_contract.digest(raw)
            or binding.get("image_num_patches") != tiles
            or binding.get("model_id") != IV_MODEL
            or binding.get("revision") != IV_REVISION
        ):
            raise ValueError(
                "InternVL seed metadata/native/header/source binding differs"
            )
    if (
        len(seed.get("seeds", {})) != 16
        or len(seed.get("source_entity_order", [])) != 16
        or set(seed["source_entity_order"]) != set(seed["seeds"])
    ):
        raise ValueError("Exactly16 qualified InternVL seed entities required")


def prepare_level(pool, seed_manifest_path, level, pd_instance=1):
    if level not in LEVELS or type(level) is not int:
        raise ValueError("Exact prospective six-level PD sweep required")
    source_context(pool.root)
    role = select_pd(pool.root, pd_instance)
    if (pool.root / "pd-clone-gate.json").exists():
        raise ValueError("Deactivate the previous owned gate after its bounded drain")
    path = Path(seed_manifest_path).resolve()
    if not path.is_relative_to(pool.root.resolve()):
        raise ValueError("Seed manifest outside deployment")
    seed = read(path)
    validate_iv_seed_bank(seed)
    order = list(seed["source_entity_order"])
    if (
        seed.get("deployment_config_sha256")
        != sha(pool.root / "deployment-config.json")
        or seed.get("source_qualification_sha256")
        != sha(pool.root / "source-qualification.json")
        or seed.get("external_source_sha256", {}).get("helper") != sha(__file__)
    ):
        raise ValueError("Seed source/config/helper identity changed")
    if (
        not order
        or set(order) != set(seed["seeds"])
        or seed["output_tokens"] not in OUTPUTS
    ):
        raise ValueError("Frozen seed order/coverage invalid")
    if any(
        row.get("expected_output_tokens") != seed["output_tokens"]
        or row.get("body_template", {}).get("max_tokens") != seed["output_tokens"]
        for row in seed["seeds"].values()
    ):
        raise ValueError("Seed output policy is inconsistent")
    random.Random(71212033 + pd_instance).shuffle(
        order
    )  # Same weighted cycle at both levels and outputs.
    directory = path.parent / ("level" + str(level))
    directory.mkdir(exist_ok=False)
    prefix = f"sel4-pdiso-s{sha(path)[:12]}-o{seed['output_tokens']}-c{level}-pd{pd_instance}-"
    gate = {
        "schema_version": 1,
        "enabled": True,
        "mapping_dir": "pd_actual_hash_routes",
        "level": level,
        "max_requests_per_instance": 1000000,
        "request_prefixes": {str(pd_instance): prefix},
        "entity_order_by_instance": {str(pd_instance): order},
        "seeds": seed["seeds"],
        "seed_manifest_sha256": sha(path),
        "seed_manifest_relative": path.relative_to(pool.root).as_posix(),
        "workload_id": seed["workload_id"],
        "PD_instance": pd_instance,
        "PD_port": role["port"],
        "output_tokens": seed["output_tokens"],
        "duration_seconds": DURATION_SECONDS,
        "primary_interval_seconds": list(PRIMARY_INTERVAL_SECONDS),
        "primary_duration_seconds": PRIMARY_DURATION_SECONDS,
        "drain_seconds": DRAIN_SECONDS,
        "selector_policy": SELECTOR_POLICY,
        "server_max_num_seqs": SERVER_MAX_NUM_SEQS,
        "deployment_config_sha256": sha(pool.root / "deployment-config.json"),
        "scope": "One PD endpoint;120s closed loop,30s fill then90s primary,90s shared drain. Concurrency is client lanes; server max_num_seqs remains128.",
    }
    write_new(directory / "gate.json", gate)
    write_new(
        pool.root / "pd-clone-gate.json", gate
    )  # Explicit deactivate+verified drain before another level.
    return directory


def request_body(gate, request_id):
    instance = str(gate["PD_instance"])
    prefix = gate["request_prefixes"][instance]
    match = re.fullmatch(re.escape(prefix) + r"([0-9]{6})", request_id or "")
    if match is None or int(match[1]) >= gate["max_requests_per_instance"]:
        raise ValueError("Request outside the frozen single-PD generator")
    order = gate["entity_order_by_instance"][instance]
    entity_id = order[int(match[1]) % len(order)]
    seed = gate["seeds"][entity_id]
    body = json.loads(json.dumps(seed["body_template"]))
    media = [
        item
        for message in body["messages"]
        for item in message.get("content", [])
        if isinstance(item, dict) and item.get("type") == "image_embeds"
    ]
    if len(media) != 1 or body.get("max_tokens") != gate["output_tokens"]:
        raise ValueError("Generator body/output contract changed")
    media[0]["uuid"] = hashlib.sha256(
        ("selection_PD:" + request_id).encode()
    ).hexdigest()
    iv_contract.validate_pd_body(body, media[0].get("image_embeds"))
    payload = encoded(body)
    return entity_id, payload, hashlib.sha256(payload).hexdigest()


async def measure(deployment, level_dir, cpu_affinity, deadline_utc):
    import aiohttp
    import client_v2 as client
    from runtime_hook import pd_request_spec

    deployment, directory = Path(deployment).resolve(), Path(level_dir).resolve()
    if not directory.is_relative_to(deployment):
        raise ValueError("Level outside deployment")
    gate = read(directory / "gate.json")
    active = deployment / "pd-clone-gate.json"
    if (
        sha(active) != sha(directory / "gate.json")
        or gate["level"] not in LEVELS
        or gate.get("duration_seconds") != DURATION_SECONDS
        or gate.get("primary_interval_seconds") != list(PRIMARY_INTERVAL_SECONDS)
        or gate.get("primary_duration_seconds") != PRIMARY_DURATION_SECONDS
        or gate.get("drain_seconds") != DRAIN_SECONDS
        or gate.get("selector_policy") != SELECTOR_POLICY
        or gate.get("server_max_num_seqs") != SERVER_MAX_NUM_SEQS
    ):
        raise ValueError("Active single-PD gate changed")
    role = select_pd(deployment, gate["PD_instance"])
    source_context(deployment)
    if (
        role["port"] != gate["PD_port"]
        or sha(deployment / "deployment-config.json")
        != gate["deployment_config_sha256"]
    ):
        raise ValueError("PD endpoint/config identity changed")
    cpus = sorted({int(value) for value in cpu_affinity.split(",")})
    if len(cpus) != 2 or any(value < 0 for value in cpus):
        raise ValueError("Two explicit logical client CPUs required")
    inherited = sorted(os.sched_getaffinity(0))
    os.sched_setaffinity(0, cpus)
    if sorted(os.sched_getaffinity(0)) != cpus:
        raise ValueError("Client affinity does not match")
    if time.time() + TOTAL_SECONDS >= client.epoch(deadline_utc):
        raise TimeoutError(
            "Full120s observation plus90s combined client/backend drain does not fit"
        )
    events_path = directory / "events.jsonl"
    if events_path.exists() or (directory / "run.json").exists():
        raise FileExistsError("Do not repeat or overwrite a level")
    journal = client.Journal(events_path)
    start = time.monotonic_ns()
    cutoff = start + DURATION_SECONDS * 1_000_000_000
    drain = cutoff + DRAIN_SECONDS * 1_000_000_000
    index = 0
    inflight = 0
    peak = 0
    errors = []
    timeout = (drain - time.monotonic_ns()) / 1e9
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(limit=0), trust_env=False
    ) as session:

        async def lane():
            nonlocal index, inflight, peak
            while time.monotonic_ns() < cutoff:
                current = index
                index += 1
                key = gate["request_prefixes"][str(role["instance"])] + f"{current:06d}"
                spec = pd_request_spec(key, gate, {"instance": role["instance"]})
                body = json.loads(json.dumps(spec["body_template"]))
                for message in body["messages"]:
                    for item in message.get("content", []):
                        if (
                            isinstance(item, dict)
                            and item.get("type") == "image_embeds"
                        ):
                            item["uuid"] = hashlib.sha256(
                                ("selection_PD:" + key).encode()
                            ).hexdigest()
                payload = encoded(body)
                if hashlib.sha256(payload).hexdigest() != spec["payload_sha256"]:
                    raise ValueError(
                        "Independent client/hook body reconstruction mismatch"
                    )
                now = time.monotonic_ns()
                if now >= cutoff:
                    break
                request = {
                    "request_id": key,
                    "index": current,
                    "entity_id": spec["entity_id"],
                    "expected_output_tokens": spec["expected_output_tokens"],
                    "payload_sha256": spec["payload_sha256"],
                    "admitted": True,
                    "admitted_mono_ns": now,
                    "workload_id": gate["workload_id"],
                }
                journal.write(
                    {"event": "offered", **request, "planned_dispatch_mono_ns": now}
                )
                inflight += 1
                peak = max(peak, inflight)
                try:
                    await client.send(
                        session,
                        f"http://127.0.0.1:{role['port']}/v1/chat/completions",
                        request,
                        payload,
                        journal,
                        now,
                        cutoff,
                        drain,
                        {"ttft_ms": 2000, "tpot_ms": 50, "e2e_ms": None},
                    )
                finally:
                    inflight -= 1

        tasks = [asyncio.create_task(lane()) for _ in range(gate["level"])]
        try:
            results = await asyncio.wait_for(
                asyncio.gather(*tasks, return_exceptions=True), timeout=timeout
            )
            errors = [
                type(value).__name__
                for value in results
                if isinstance(value, BaseException)
            ]
        except BaseException as error:
            errors.append(type(error).__name__)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            journal.close()
            run = {
                "schema_version": 1,
                "kind": "single_PD_finite_closed_loop_reference",
                "version": VERSION,
                "status": "completed"
                if not errors and time.monotonic_ns() >= cutoff
                else "failed_or_incomplete",
                "PD_instance": role["instance"],
                "PD_port": role["port"],
                "level": gate["level"],
                "output_tokens": gate["output_tokens"],
                "duration_s": DURATION_SECONDS,
                "primary_interval_s": list(PRIMARY_INTERVAL_SECONDS),
                "duration_seconds": DURATION_SECONDS,
                "primary_interval_seconds": list(PRIMARY_INTERVAL_SECONDS),
                "primary_duration_seconds": PRIMARY_DURATION_SECONDS,
                "drain_seconds": DRAIN_SECONDS,
                "selector_policy": SELECTOR_POLICY,
                "server_max_num_seqs": SERVER_MAX_NUM_SEQS,
                "start_mono_ns": start,
                "cutoff_mono_ns": cutoff,
                "drain_deadline_mono_ns": drain,
                "end_mono_ns": time.monotonic_ns(),
                "configured_closed_loop_lanes": gate["level"],
                "offered_count": journal.counts.get("offered", 0),
                "dispatch_count": journal.counts.get("dispatch", 0),
                "terminal_count": len(journal.results),
                "generated_index_count": index,
                "maximum_inflight": peak,
                "final_inflight": inflight,
                "errors": errors,
                "cpu_affinity": {"inherited": inherited, "effective": cpus},
                "source_sha256": {
                    "gate": sha(directory / "gate.json"),
                    "client": sha(Path(client.__file__)),
                    "helper": sha(__file__),
                    "events": sha(events_path),
                    "deployment_config": sha(deployment / "deployment-config.json"),
                },
            }
            write_new(directory / "run.json", run)
    return run


def deactivate(pool, level_dir, drain_record):
    directory = Path(level_dir).resolve()
    drain_record = Path(drain_record).resolve()
    if not directory.is_relative_to(
        pool.root.resolve()
    ) or not drain_record.is_relative_to(pool.root.resolve()):
        raise ValueError("Level/drain outside this deployment")
    run = read(directory / "run.json")
    receipt = read(drain_record)
    observations = receipt.get("observations", [])
    last = observations[-1].get("time_ns") if observations else None
    if (
        receipt.get("complete") is not True
        or type(last) is not int
        or not max(run["cutoff_mono_ns"], run["end_mono_ns"])
        <= last
        <= run["drain_deadline_mono_ns"]
    ):
        raise ValueError("Same-window bounded backend drain not established")
    active = pool.root / "pd-clone-gate.json"
    if active.is_symlink() or sha(active) != sha(directory / "gate.json"):
        raise ValueError("Active gate does not belong to this completed level")
    write_new(
        directory / "drain.json",
        {
            "receipt_sha256": sha(drain_record),
            "receipt": receipt,
            "receipt_file": drain_record.relative_to(pool.root).as_posix(),
        },
    )
    active.unlink()


def counter(lines, prefix):
    values = [
        float(line.split()[-1])
        for line in lines
        if line.startswith(prefix + "{") or line.startswith(prefix + " ")
    ]
    if not values or any(not math.isfinite(value) or value < 0 for value in values):
        return None
    return sum(values)


def metric_sample(row):
    values = {
        name: counter(row.get("metrics", []), prefix)
        for name, prefix in [
            ("running", "vllm:num_requests_running"),
            ("waiting", "vllm:num_requests_waiting"),
            ("preemptions", "vllm:num_preemptions_total"),
            ("KV_usage_native", "vllm:kv_cache_usage_perc"),
        ]
    }
    if values["preemptions"] is None:
        values["preemptions"] = counter(row.get("metrics", []), "vllm:num_preemptions")
    return values


def api_overlap(rows, predicate, start, end):
    active = Counter()
    for row in sorted(
        (r for r in rows if predicate(r)), key=lambda r: r.get("time_ns", -1)
    ):
        event = row.get("event")
        when = row.get("time_ns", -1)
        if event not in ("api_started", "api_finished"):
            continue
        if when >= start:
            if any(value > 0 for value in active.values()) or when <= end:
                return True
            break
        key = (row.get("pid"), row.get("raw_request_id", row.get("request_id")))
        active[key] += 1 if event == "api_started" else -1
    return any(value > 0 for value in active.values())


def producer_identity(deployment, seed, light_rows=None):
    """Recheck original producer evidence, rather than trusting its seed copy."""
    checks = {
        "serial_file_identities": False,
        "serial_internal_binding": False,
        "unique_source_events": False,
        "iv25_seed_bindings": False,
    }
    source_files = []
    try:
        root = Path(deployment).resolve()
        label = seed["serial_run_relative"]
        run_file = owned_file(root, (Path(label) / "run.json").as_posix())
        source_files.append(run_file)
        event_file = owned_file(root, (Path(label) / "events.jsonl").as_posix())
        source_files.append(event_file)
        expected = seed["serial_run_source_sha256"]
        checks["serial_file_identities"] = (
            set(expected) == {"run.json", "events.jsonl"}
            and sha(run_file) == expected["run.json"]
            and sha(event_file) == expected["events.jsonl"]
        )
        run = read(run_file)
        checks["serial_internal_binding"] = (
            run.get("status") == "completed"
            and run.get("events_sha256") == sha(event_file)
            and run.get("source_sha256") == seed.get("input_identities")
        )
        raw = traces(root) if light_rows is None else light_rows
        unique = True
        for entry in seed["seeds"].values():
            key = entry["source_request_id"]
            fingerprints = entry["source_event_sha256"]
            for kind, event in [
                ("metadata", "encoder_metadata"),
                ("actual_tokens", "actual_tokens"),
                ("cache_save", "cache_save"),
            ]:
                observed = [
                    row
                    for row in raw
                    if row.get("role") == "encoder"
                    and row.get("request_id") == key
                    and row.get("event") == event
                ]
                unique = (
                    unique
                    and len(observed) == 1
                    and hashlib.sha256(encoded(observed[0])).hexdigest()
                    == fingerprints.get(kind)
                )
        checks["unique_source_events"] = unique and bool(seed["seeds"])
        validate_iv_seed_bank(seed)
        bound = True
        for entry in seed["seeds"].values():
            events = {}
            for name, event in (
                ("metadata", "encoder_metadata"),
                ("actual_tokens", "actual_tokens"),
                ("cache_save", "cache_save"),
            ):
                observed = [
                    row
                    for row in raw
                    if row.get("role") == "encoder"
                    and row.get("request_id") == entry["source_request_id"]
                    and row.get("event") == event
                ]
                if len(observed) != 1:
                    bound = False
                    break
                events[name] = observed[0]
            if bound:
                original = {
                    key: value for key, value in entry.items() if key != "iv25_binding"
                }
                bound = (
                    iv_contract.bind_exported_seed(
                        original, events, model_id=IV_MODEL, revision=IV_REVISION
                    )
                    == entry["iv25_binding"]
                )
        checks["iv25_seed_bindings"] = bound
    except (KeyError, ValueError, TypeError, OSError):
        pass
    return {
        "complete": all(checks.values()),
        "checks": checks,
        "source_files": source_files,
    }


def select_reference(levels):
    """Fixed prospective policy; all six captures, final two steps, never max.

    This function is self-contained except math so the predictor can re-execute
    its exact hash-bound AST without importing serving or helper module state.
    """
    expected = (32, 64, 96, 128, 192, 256)
    policy = "all_six_terminal_two_steps_5percent_min_terminal_triple_v1"
    result = {
        "policy": policy,
        "status": "ABSTAIN",
        "all_levels_measured": False,
        "primary_level": None,
        "primary_reference_rps": None,
        "primary_qualification": "INCONCLUSIVE",
        "plateau_qualification": "INCONCLUSIVE",
        "adjacent_steps": [],
        "candidate_plateau_triples": [],
        "monotonic_anomalies": [],
        "reason": "complete_source_qualified_six_level_sweep_required",
    }
    if (
        not isinstance(levels, list)
        or len(levels) != len(expected)
        or not all(isinstance(row, dict) for row in levels)
        or [row.get("level") for row in levels] != list(expected)
    ):
        return result
    for row in levels:
        rate = row.get("qualified_reference_rps")
        count = row.get("primary_completion_count")
        checks = row.get("checks")
        if (
            type(row.get("level")) is not int
            or row.get("qualification") != "PASS"
            or not isinstance(checks, dict)
            or not checks
            or not all(v is True for v in checks.values())
            or type(count) is not int
            or count < 0
            or row.get("primary_duration_seconds") != 90
            or row.get("duration_seconds") != 120
            or row.get("primary_interval_seconds") != [30, 120]
            or type(rate) not in (int, float)
            or not math.isfinite(rate)
            or rate < 0
            or rate != count / 90
            or row.get("raw_primary_completion_rps") != rate
        ):
            return result
    result["all_levels_measured"] = True
    rates = [row["qualified_reference_rps"] for row in levels]
    for i, (before, after) in enumerate(zip(rates, rates[1:])):
        change = (after - before) / before if before > 0 else None
        step = {
            "from_level": expected[i],
            "to_level": expected[i + 1],
            "relative_change": change,
            "within_five_percent": change is not None and abs(change) <= 0.05,
        }
        result["adjacent_steps"].append(step)
        if after < before:
            result["monotonic_anomalies"].append(step)
    for i in range(2, len(expected)):
        result["candidate_plateau_triples"].append(
            {
                "levels": list(expected[i - 2 : i + 1]),
                "two_steps_within_five_percent": all(
                    row["within_five_percent"]
                    for row in result["adjacent_steps"][i - 2 : i]
                ),
            }
        )
    if result["candidate_plateau_triples"][-1]["two_steps_within_five_percent"]:
        selected = min(range(3, 6), key=lambda i: (rates[i], expected[i]))
        result.update(
            status="qualified_prospective_plateau",
            primary_level=expected[selected],
            primary_reference_rps=rates[selected],
            primary_qualification="PASS",
            plateau_qualification="PASS",
            reason="terminal_C128_C192_C256_two_adjacent_steps_within_five_percent_min_of_three",
        )
    else:
        result.update(
            status="finite_highest_level_fallback",
            primary_level=256,
            primary_reference_rps=rates[-1],
            reason="no_terminal_plateau_finite_C256_fallback_only",
        )
    return result


def validate_run_clock(run, gate, level, output_tokens):
    """Full exact clock/status validation; no reporting-field-only bypass."""
    keys = ("start_mono_ns", "cutoff_mono_ns", "end_mono_ns", "drain_deadline_mono_ns")
    if not all(type(run.get(key)) is int for key in keys):
        return False
    start, cutoff, end, drain = (run[key] for key in keys)
    return (
        run.get("status") == "completed"
        and run.get("errors") == []
        and run.get("duration_s")
        == run.get("duration_seconds")
        == gate.get("duration_seconds")
        == 120
        and run.get("primary_interval_s")
        == run.get("primary_interval_seconds")
        == gate.get("primary_interval_seconds")
        == [30, 120]
        and run.get("primary_duration_seconds")
        == gate.get("primary_duration_seconds")
        == 90
        and run.get("drain_seconds") == gate.get("drain_seconds") == 90
        and run.get("selector_policy") == gate.get("selector_policy") == SELECTOR_POLICY
        and run.get("server_max_num_seqs")
        == gate.get("server_max_num_seqs")
        == SERVER_MAX_NUM_SEQS
        and cutoff - start == 120_000_000_000
        and drain - cutoff == 90_000_000_000
        and cutoff <= end <= drain
        and type(level) is int
        and level in LEVELS
        and run.get("level") == gate.get("level") == level
        and run.get("PD_instance") == gate.get("PD_instance")
        and run.get("output_tokens") == gate.get("output_tokens") == output_tokens
        and output_tokens in OUTPUTS
        and run.get("configured_closed_loop_lanes") == level
        and type(run.get("final_inflight")) is int
        and run["final_inflight"] == 0
        and type(run.get("maximum_inflight")) is int
        and 0 < run["maximum_inflight"] <= level
    )


def completion_intervals(successful, start):
    def rows(intervals):
        result = []
        for lo, hi in intervals:
            count = sum(
                start + lo * 1_000_000_000
                <= row["done_mono_ns"]
                < start + hi * 1_000_000_000
                for row in successful
            )
            result.append(
                {
                    "interval_seconds": [lo, hi],
                    "completion_count": count,
                    "duration_seconds": hi - lo,
                    "SSE_DONE_rps": count / (hi - lo),
                }
            )
        return result

    primary = rows(((30, 60), (60, 90), (90, 120)))
    return {
        "primary_thirds": primary,
        "run_thirds": rows(((0, 40), (40, 80), (80, 120))),
        "primary_third_monotonic_anomalies": [
            {
                "from_interval": a["interval_seconds"],
                "to_interval": b["interval_seconds"],
                "delta_rps": b["SSE_DONE_rps"] - a["SSE_DONE_rps"],
            }
            for a, b in zip(primary, primary[1:])
            if b["SSE_DONE_rps"] < a["SSE_DONE_rps"]
        ],
    }


def journal_status_checks(events, run):
    """Keep failures and nondispatches; reject malformed/unclosed statuses."""
    offered = [row for row in events if row.get("event") == "offered"]
    dispatch = [row for row in events if row.get("event") == "dispatch"]
    terminal = [row for row in events if row.get("event") == "result"]
    by_offer = {row.get("request_id"): row for row in offered}
    by_dispatch = {row.get("request_id"): row for row in dispatch}
    by_terminal = {row.get("request_id"): row for row in terminal}
    start, cutoff, drain = (
        run[key]
        for key in ("start_mono_ns", "cutoff_mono_ns", "drain_deadline_mono_ns")
    )
    valid = (
        bool(offered)
        and None not in by_offer
        and len(by_offer) == len(offered) == len(terminal) == len(by_terminal)
        and set(by_terminal) == set(by_offer)
        and len(by_dispatch) == len(dispatch)
        and set(by_dispatch) <= set(by_offer)
    )
    for key, row in by_terminal.items():
        status = row.get("status")
        valid = valid and status in (
            "success",
            "failed",
            "timeout",
            "unfinished",
            "not_dispatched_deadline",
        )
        offered_row = by_offer.get(key, {})
        valid = valid and all(
            row.get(field) == offered_row.get(field)
            for field in (
                "entity_id",
                "index",
                "payload_sha256",
                "expected_output_tokens",
            )
        )
        done = row.get("done_mono_ns")
        valid = valid and type(done) is int and start <= done <= drain
        if key in by_dispatch:
            when = by_dispatch[key].get("actual_dispatch_mono_ns")
            valid = (
                valid
                and type(when) is int
                and start <= when < cutoff
                and row.get("actual_dispatch_mono_ns") == when
                and when <= done
            )
            valid = valid and status != "not_dispatched_deadline"
        else:
            valid = (
                valid
                and status == "not_dispatched_deadline"
                and row.get("actual_dispatch_mono_ns") is None
            )
        if status == "success":
            valid = (
                valid
                and row.get("http_status") == 200
                and row.get("sse_done_marker") is True
            )
    return valid


def summarize_level(deployment, directory, seed):
    deployment, directory = Path(deployment), Path(directory)
    if not (directory / "run.json").exists():
        return {
            "level": int(directory.name.removeprefix("level")),
            "qualification": "INCONCLUSIVE",
            "reason": "NOT_RUN_or_incomplete_run",
        }
    for name in ("run.json", "gate.json", "events.jsonl"):
        owned_file(deployment, (directory / name).relative_to(deployment).as_posix())
    run = read(directory / "run.json")
    gate = read(directory / "gate.json")
    events = records(directory / "events.jsonl")
    raw = traces(deployment)
    metrics = records(deployment / "metrics.jsonl")
    role = select_pd(deployment, run["PD_instance"])
    producer = producer_identity(deployment, seed, raw)
    grouped = {}
    for row in events:
        grouped.setdefault(row.get("request_id"), []).append(row)
    offered = [row for row in events if row.get("event") == "offered"]
    dispatch = [row for row in events if row.get("event") == "dispatch"]
    terminal = [row for row in events if row.get("event") == "result"]
    ids = {row["request_id"] for row in offered}
    bound = [
        row
        for row in raw
        if row.get("role") == "pd" and row.get("instance") == role["instance"]
    ]
    bindings = [
        row
        for row in bound
        if row.get("event") == "pd_rendered_hash_binding"
        and row.get("request_id") in ids
    ]
    binding = {row["request_id"]: row for row in bindings}
    dispatch_ids = {row["request_id"] for row in dispatch}
    start, cutoff, end = run["start_mono_ns"], run["cutoff_mono_ns"], run["end_mono_ns"]
    successful = [
        row
        for row in terminal
        if sse_success(
            row,
            grouped[row["request_id"]],
            seed["seeds"][row["entity_id"]]["expected_input_tokens"],
            seed["output_tokens"],
        )
    ]
    primary_start = start + PRIMARY_INTERVAL_SECONDS[0] * 1_000_000_000
    primary = [
        row for row in successful if primary_start <= row["done_mono_ns"] < cutoff
    ]
    hashes = {row.get("mm_hash") for row in bindings}
    loads = [
        row
        for row in bound
        if row.get("event") == "cache_load" and row.get("mm_hash") in hashes
    ]
    clones = [
        row
        for row in bound
        if row.get("event") == "pd_embedding_clone" and row.get("mm_hash") in hashes
    ]
    queries = [
        row
        for row in bound
        if row.get("event") == "cache_query" and row.get("mm_hash") in hashes
    ]
    cold = not any(
        row.get("event") == "cache_resident" and row.get("mm_hash") in hashes
        for row in bound
    )
    before = [
        row
        for row in metrics
        if row.get("role") == "pd"
        and row.get("instance") == role["instance"]
        and row.get("end_ns", -1) <= start
        and not row.get("error_category")
    ]
    after = [
        row
        for row in metrics
        if row.get("role") == "pd"
        and row.get("instance") == role["instance"]
        and row.get("start_ns", -1) >= cutoff
        and not row.get("error_category")
    ]
    samples = [
        metric_sample(row)
        for row in metrics
        if row.get("role") == "pd"
        and row.get("instance") == role["instance"]
        and start <= row.get("end_ns", -1) < cutoff
        and not row.get("error_category")
    ]
    first = metric_sample(before[-1])["preemptions"] if before else None
    last = metric_sample(after[0])["preemptions"] if after else None
    delta = (
        last - first
        if first is not None and last is not None and last >= first
        else None
    )
    no_E = not api_overlap(
        raw, lambda row: row.get("role") == "encoder", start, end
    ) and not any(
        row.get("role") == "encoder"
        and (
            row.get("event") == "physical_forward"
            and start <= row.get("time_ns", -1) <= end
            or type(row.get("start_ns")) is int
            and type(row.get("end_ns")) is int
            and row["start_ns"] < end
            and row["end_ns"] > start
        )
        for row in raw
    )
    no_PD_forward = not any(
        row.get("role") == "pd"
        and row.get("event") == "physical_forward"
        and start <= row.get("time_ns", -1) <= end
        for row in raw
    )
    no_other_PD = not api_overlap(
        raw,
        lambda row: row.get("role") == "pd" and row.get("instance") != role["instance"],
        start,
        end,
    )
    lifecycle = sorted(
        [(row["actual_dispatch_mono_ns"], 1) for row in dispatch]
        + [
            (row["done_mono_ns"], -1)
            for row in terminal
            if type(row.get("actual_dispatch_mono_ns")) is int
            and type(row.get("done_mono_ns")) is int
        ]
    )
    active = 0
    peak = 0
    minimum = 0
    for _, change in lifecycle:
        active += change
        peak = max(peak, active)
        minimum = min(minimum, active)
    observed_source = {row["request_id"]: row for row in terminal}
    generator_ok = True
    for row in offered + dispatch:
        try:
            entity_id, _payload, digest = request_body(gate, row["request_id"])
            generator_ok = (
                generator_ok
                and row.get("entity_id") == entity_id
                and row.get("payload_sha256") == digest
            )
            generator_ok = (
                generator_ok
                and row.get("expected_output_tokens") == seed["output_tokens"]
            )
            generator_ok = generator_ok and row.get("index") == int(
                row["request_id"][-6:]
            )
            if row.get("event") == "dispatch":
                generator_ok = (
                    generator_ok and row.get("executed_payload_sha256") == digest
                )
        except (KeyError, ValueError, TypeError):
            generator_ok = False
    source_hashes = run.get("source_sha256", {})
    drain = (
        read(directory / "drain.json") if (directory / "drain.json").exists() else {}
    )
    receipt = drain.get("receipt", {})
    observations = receipt.get("observations", [])
    drain_time = observations[-1].get("time_ns") if observations else None
    original_drain_ok = False
    if drain.get("receipt_file"):
        original = owned_file(deployment, drain["receipt_file"])
        original_drain_ok = (
            sha(original) == drain.get("receipt_sha256") and read(original) == receipt
        )
    flags = {
        "producer_source": producer["complete"],
        "window": validate_run_clock(
            run, gate, int(directory.name.removeprefix("level")), seed["output_tokens"]
        ),
        "typed_terminal_clock_and_status": journal_status_checks(events, run),
        "complete_capture": bool(offered)
        and len(ids) == len(offered) == len(terminal)
        and set(observed_source) == ids
        and len(dispatch_ids) == len(dispatch)
        and dispatch_ids <= ids
        and not run.get("errors")
        and run.get("status") == "completed"
        and run.get("offered_count") == len(offered)
        and run.get("dispatch_count") == len(dispatch)
        and run.get("terminal_count") == len(terminal)
        and all(
            type(run.get(key)) is int
            for key in ("offered_count", "dispatch_count", "terminal_count")
        )
        and sorted(row.get("index", -1) for row in offered)
        == list(range(len(offered))),
        "fixed_usage": all(
            row in successful
            for row in terminal
            if row.get("transport_success") is True or row.get("status") == "success"
        ),
        "single_route": role["port"] == run.get("PD_port") == gate.get("PD_port")
        and no_other_PD,
        "no_E_calls": no_E,
        "no_PD_physical_forward": no_PD_forward,
        "clone_and_cache_lineage": len(bindings) == len(binding) == len(dispatch_ids)
        and set(binding) == dispatch_ids
        and len(hashes) == len(dispatch_ids)
        and cold
        and hashes <= {row["mm_hash"] for row in loads}
        and hashes
        <= {row["mm_hash"] for row in clones if row.get("same_verified_inode") is True}
        and bool(queries)
        and all(row.get("found") is True for row in queries)
        and all(
            row.get("executed_payload_sha256")
            == binding[row["request_id"]].get("payload_sha256")
            for row in dispatch
            if row["request_id"] in binding
        ),
        "load_protocol": run.get("level") in LEVELS
        and run.get("configured_closed_loop_lanes") == run.get("level")
        and active == 0
        and minimum >= 0
        and peak <= run.get("level", -1)
        and generator_ok,
        "metrics": bool(samples)
        and delta is not None
        and all(all(value is not None for value in row.values()) for row in samples),
        "combined_drain": original_drain_ok
        and receipt.get("complete") is True
        and type(drain_time) is int
        and max(cutoff, end) <= drain_time <= run["drain_deadline_mono_ns"],
        "source_identity": source_hashes.get("gate") == sha(directory / "gate.json")
        and source_hashes.get("events") == sha(directory / "events.jsonl")
        and source_hashes.get("deployment_config")
        == sha(deployment / "deployment-config.json")
        and seed.get("deployment_config_sha256")
        == sha(deployment / "deployment-config.json")
        and sha(deployment / "source-qualification.json")
        == seed.get("source_qualification_sha256")
        and gate.get("seed_manifest_sha256")
        == sha(directory.parent / "seed-manifest.json")
        and source_hashes.get("helper")
        == seed.get("external_source_sha256", {}).get("helper")
        == sha(__file__)
        and source_hashes.get("client")
        == seed.get("external_source_sha256", {}).get("client"),
    }
    return {
        "level": run["level"],
        "qualification": "PASS" if all(flags.values()) else "INCONCLUSIVE",
        "checks": flags,
        "PD_instance": role["instance"],
        "PD_port": role["port"],
        "duration_seconds": DURATION_SECONDS,
        "primary_interval_seconds": list(PRIMARY_INTERVAL_SECONDS),
        "drain_seconds": DRAIN_SECONDS,
        "selector_policy": SELECTOR_POLICY,
        "server_max_num_seqs": SERVER_MAX_NUM_SEQS,
        "producer_source_checks": producer["checks"],
        "primary_completion_count": len(primary),
        "primary_duration_seconds": PRIMARY_DURATION_SECONDS,
        "raw_primary_completion_rps": len(primary) / PRIMARY_DURATION_SECONDS,
        "qualified_reference_rps": len(primary) / PRIMARY_DURATION_SECONDS
        if all(flags.values())
        else None,
        "offered": len(offered),
        "dispatched": len(dispatch),
        "terminals": len(terminal),
        "strict_success_full_capture": len(successful),
        "warmup_completion_count": sum(
            start <= row["done_mono_ns"] < primary_start for row in successful
        ),
        "drain_completion_count": sum(
            row["done_mono_ns"] >= cutoff for row in successful
        ),
        "terminal_statuses": dict(Counter(str(row.get("status")) for row in terminal)),
        **completion_intervals(successful, start),
        "completed_by_entity": dict(Counter(row["entity_id"] for row in primary)),
        "inflight_peak": peak,
        "cache_counts": {
            "bindings": len(bindings),
            "fresh_unique_hashes": len(hashes),
            "queries": len(queries),
            "loads": len(loads),
            "clones": len(clones),
        },
        "preemptions": delta,
        "metrics_samples": samples,
        "PD_backlog_observed": any(
            row["waiting"] is not None and row["waiting"] > 0 for row in samples
        ),
        "capacity_attainment": "INCONCLUSIVE",
        "SLO_safe_rate": None,
    }


def summarize(deployment, seed_manifest_path, output=None):
    deployment, path = Path(deployment).resolve(), Path(seed_manifest_path).resolve()
    if not path.is_relative_to(deployment):
        raise ValueError("Seed manifest outside deployment")
    actual_levels = {
        child.name
        for child in path.parent.iterdir()
        if child.name.startswith("level") and child.is_dir()
    }
    if not actual_levels <= {"level" + str(level) for level in LEVELS}:
        raise ValueError("Undeclared PD sweep level directory")
    status = read(deployment / "status.json")
    seed = read(path)
    source_context(deployment)
    if (
        status.get("execution") != "completed"
        or status.get("cleanup_deadline_reached") is not False
        or any(
            status.get(key) is not True
            for key in (
                "children_reaped",
                "allocated_gpus_idle",
                "ec_directory_removed",
                "metrics_collector_stopped",
            )
        )
    ):
        raise ValueError(
            "Summarize only after the calibration Pool is closed and cleanup verified"
        )
    levels = []
    for level in LEVELS:
        try:
            levels.append(
                summarize_level(deployment, path.parent / f"level{level}", seed)
            )
        except (KeyError, ValueError, TypeError, OSError) as error:
            levels.append(
                {
                    "level": level,
                    "qualification": "INCONCLUSIVE",
                    "reason": "malformed_or_missing_capture",
                    "error_category": type(error).__name__,
                    "qualified_reference_rps": None,
                }
            )
    for row in seed["seeds"].values():
        retained = owned_file(path.parent, row["retained_embedding_file"])
        if sha(retained) != row["source_embedding_sha256"]:
            raise ValueError("Retained seed bytes changed")
    destination = path.parent / "pd-reference.json" if output is None else Path(output)
    if not destination.resolve().is_relative_to(path.parent):
        raise ValueError("Summary output outside owned seed bank")
    if destination.exists():
        raise FileExistsError("No summary overwrite")
    source_files = [
        path,
        deployment / "status.json",
        deployment / "deployment-config.json",
        deployment / "source-qualification.json",
        deployment / "metrics.jsonl",
        *sorted((deployment / "traces").rglob("*.jsonl")),
        *sorted((deployment / "configs").glob("*.json")),
        *sorted((deployment / "drains").glob("*.json")),
        *sorted(path.parent.glob("level*/*.json")),
        *sorted(path.parent.glob("level*/*.jsonl")),
        *sorted(path.parent.glob("seed_embeddings/*")),
    ]
    producer = producer_identity(deployment, seed)
    source_files.extend(producer["source_files"])
    source = {}
    for file in source_files:
        if file.is_file():
            label = file.relative_to(deployment).as_posix()
            verified = owned_file(deployment, label)
            source[label] = {"sha256": sha(verified), "bytes": verified.stat().st_size}
    selection = select_reference(levels)
    result = {
        "schema_version": 2,
        "version": VERSION,
        "kind": "single_PD_sweep_reference_iv25_v1",
        "workload_id": seed["workload_id"],
        "output_tokens": seed["output_tokens"],
        "primary_level": selection["primary_level"],
        "levels": levels,
        "duration_seconds": DURATION_SECONDS,
        "primary_interval_seconds": list(PRIMARY_INTERVAL_SECONDS),
        "primary_duration_seconds": PRIMARY_DURATION_SECONDS,
        "drain_seconds": DRAIN_SECONDS,
        "server_max_num_seqs": SERVER_MAX_NUM_SEQS,
        "primary_reference_rps": selection["primary_reference_rps"],
        "primary_qualification": selection["primary_qualification"],
        "selection": selection,
        "plateau_qualification": selection["plateau_qualification"],
        "source_sweep_qualification": "PASS"
        if selection["all_levels_measured"]
        else "INCONCLUSIVE",
        "PD_runtime_settings": seed["PD_runtime_settings"],
        "producer_source_verified": producer["complete"],
        "producer_source_checks": producer["checks"],
        "input_identities": seed["input_identities"],
        "runtime_qualification_sha256": read(
            deployment / "source-qualification.json"
        ).get("runtime_qualification_sha256"),
        "source_sha256": source,
        "external_source_sha256": seed["external_source_sha256"],
        "scientific_verdict": "INCONCLUSIVE",
        "limits": [
            "Prospective finite90s primary after30s fill in120s closed loop; terminal two 5percent steps are a predeclared plateau diagnostic, not peak capacity or SLO safety.",
            "All120s offered requests, failures and lineage retained; completion clock alone selects primary[30,120), followed by at most90s combined client/backend drain.",
            "All six levels required; absent/unqualified levels ABSTAIN. Without terminal plateau, only finite C256 fallback is reported INCONCLUSIVE.",
            "C192/256 count client lanes and queue pressure; unchanged PD server max_num_seqs128 does not imply 256 active sequences.",
            "Calibration-only verified hardlink aliases and exact rendered hashes; clone/filesystem overhead included.",
            "Single endpoint only; transfer to colocated E/PD pool scaling is a conditional model assumption.",
        ],
    }
    write_new(destination, result)
    return result


def kv_metadata(log):
    raw = Path(log).read_bytes()
    text = raw.decode("utf-8", errors="replace")

    def numbers(pattern, conversion=float):
        return list(
            dict.fromkeys(
                conversion(value.replace(",", ""))
                for value in re.findall(pattern, text)
            )
        )

    return {
        "kind": "reported_PD_KV_metadata",
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "available_KV_GiB_rounded": numbers(
            r"Available KV cache memory:\s*([0-9.]+) GiB"
        ),
        "GPU_cache_tokens_native": numbers(
            r"GPU KV cache size:\s*([0-9,]+) tokens", int
        ),
        "num_gpu_blocks_reported": numbers(r"\bnum_gpu_blocks\s*[=:]\s*([0-9]+)", int),
        "block_size_reported": numbers(r"\bblock_size\s*[=:]\s*([0-9]+)", int),
        "available_KV_exact_bytes_reported": numbers(
            r"\bavailable_kv_cache_memory_bytes\s*[=:]\s*([0-9]+)", int
        ),
        "scope": "Only literally reported values. Rounded GiB is not converted into exact allocated bytes; hybrid group/state meaning must be qualified separately.",
        "runtime_qualification": "INCONCLUSIVE",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export")
    export.add_argument("--deployment", type=Path, required=True)
    export.add_argument("--code-root", type=Path, required=True)
    export.add_argument("--inputs", type=Path, required=True)
    export.add_argument("--manifest", type=Path, required=True)
    export.add_argument("--serial-run", type=Path, required=True)
    export.add_argument("--output-tokens", type=int, choices=OUTPUTS, required=True)
    export.add_argument("--label")
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--deployment", type=Path, required=True)
    prepare.add_argument("--seed-manifest", type=Path, required=True)
    prepare.add_argument("--level", type=int, choices=LEVELS, required=True)
    prepare.add_argument("--pd-instance", type=int, default=1)
    measure_parser = sub.add_parser("measure")
    measure_parser.add_argument("--deployment", type=Path, required=True)
    measure_parser.add_argument("--level-dir", type=Path, required=True)
    measure_parser.add_argument("--cpu-affinity", required=True)
    measure_parser.add_argument("--deadline-utc", required=True)
    disable = sub.add_parser("deactivate")
    disable.add_argument("--deployment", type=Path, required=True)
    disable.add_argument("--level-dir", type=Path, required=True)
    disable.add_argument("--drain-record", type=Path, required=True)
    summary = sub.add_parser("summarize")
    summary.add_argument("--deployment", type=Path, required=True)
    summary.add_argument("--seed-manifest", type=Path, required=True)
    summary.add_argument("--output", type=Path)
    kv = sub.add_parser("kv-metadata")
    kv.add_argument("--pd-log", type=Path, required=True)
    kv.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "export":
        from types import SimpleNamespace

        deployment = args.deployment.resolve()
        config = read(deployment / "deployment-config.json")
        view = SimpleNamespace(
            root=deployment,
            cache=deployment / "ec-cache",
            code_root=args.code_root,
            calibration_only=config.get("calibration_only"),
        )
        export_seeds(
            view,
            args.inputs,
            args.manifest,
            args.serial_run,
            args.output_tokens,
            args.label,
        )
    elif args.command == "prepare":
        from types import SimpleNamespace

        prepare_level(
            SimpleNamespace(root=args.deployment.resolve()),
            args.seed_manifest,
            args.level,
            args.pd_instance,
        )
    elif args.command == "measure":
        run = asyncio.run(
            measure(
                args.deployment, args.level_dir, args.cpu_affinity, args.deadline_utc
            )
        )
        gate = read(args.level_dir / "gate.json")
        if not validate_run_clock(run, gate, gate["level"], gate["output_tokens"]):
            raise ValueError(
                "PD measure did not complete the full exact clock/status contract"
            )
    elif args.command == "deactivate":
        from types import SimpleNamespace

        deactivate(
            SimpleNamespace(root=args.deployment.resolve()),
            args.level_dir,
            args.drain_record,
        )
    elif args.command == "summarize":
        summarize(args.deployment, args.seed_manifest, args.output)
    elif args.command == "kv-metadata":
        write_new(args.output, kv_metadata(args.pd_log))


if __name__ == "__main__":
    main()
