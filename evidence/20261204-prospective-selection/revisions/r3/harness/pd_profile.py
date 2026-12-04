"""Calibration-only, actual-render-hash-routed cached embedding PD reference.

The fixed C64 level is a finite empirical reference, never physical capacity.
All sixteen calibration entities are retained. No raw-image fallback is allowed.
"""
import argparse
import ast
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import random
import re
import struct
import time

from pool import sha, write, metric_values
from wire_v2 import encoded, payload_bytes


def records(path):
    return [json.loads(line) for line in Path(path).read_bytes().splitlines() if line.strip()]


def traces(deployment):
    return [row for path in sorted((Path(deployment) / "traces").rglob("*.jsonl")) for row in records(path)]


def rewrite_function(path):
    """Execute only three pinned, CPU-only helper functions and their constants."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    names = {"rewrite_for_decode", "extract_mm_items"}
    nodes = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            nodes.append(node)
        elif isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("MM_TYPES", "EMBEDS_TYPES") for t in node.targets):
            nodes.append(node)
    if len(nodes) != 4:
        raise ValueError("Qualified proxy rewrite helper context differs")
    namespace = {"logger": logging.getLogger("PD_calibration"), "content_uuid": lambda _: (_ for _ in ()).throw(ValueError("fresh UUID missing"))}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
    return namespace["rewrite_for_decode"]


def embedding_header(path):
    with Path(path).open("rb") as stream:
        count = struct.unpack("<Q", stream.read(8))[0]
        if count <= 0 or count > 1048576:
            raise ValueError("Invalid safetensors metadata length")
        header = json.loads(stream.read(count))
    shape = header["ec_cache"]["shape"]
    if len(shape) != 2 or any(type(n) is not int or n <= 0 for n in shape):
        raise ValueError("Unsupported embedding tensor shape")
    return {"dtype": header["ec_cache"]["dtype"], "shape": shape}


def export_seeds(pool, prepared, workload):
    prepared = Path(prepared)
    destination = pool.root / "pd_isolation"
    destination.mkdir(exist_ok=False)
    entities_path = prepared / "entities" / workload / "calibration.jsonl"
    entities = {row["entity_id"]: row for row in records(entities_path)}
    manifest = json.loads((prepared / "profiles" / workload / "serial/manifest.json").read_bytes())
    schedule = records(prepared / manifest["schedule_file"])
    events = traces(pool.root)
    metadata = {row["request_id"]: row for row in events if row.get("event") == "encoder_metadata" and row.get("role") == "encoder"}
    tokens = {row["request_id"]: row["visual_tokens"] for row in events if row.get("event") == "actual_tokens" and row.get("role") == "encoder"}
    saves = {row.get("request_id"): row for row in events if row.get("event") == "cache_save" and row.get("role") == "encoder"}
    terminals = {row["request_id"]: row for row in records(pool.root / "profile_serial/events.jsonl") if row.get("event") == "result"}
    rewrite = rewrite_function(pool.code_root / "source/proxy/disagg_epd_proxy.py")
    seeds = {}
    for request in schedule:
        entity_id, key = request["entity_id"], request["request_id"]
        if entity_id in seeds:
            continue  # deterministic first occurrence, never latency-selected
        terminal = terminals.get(key, {})
        if terminal.get("status") != "success" or terminal.get("generation_contract_met") is not True:
            raise ValueError("Every calibration entity requires a successful source occurrence")
        source = saves.get(key)
        params = metadata.get(key, {}).get("ec_transfer_params")
        if not source or not isinstance(params, dict) or len(params) != 1:
            raise ValueError("Actual E metadata/save binding missing")
        mm_hash, reported = next(iter(params.items()))
        if source["mm_hash"] != mm_hash or not reported.get("metadata"):
            raise ValueError("Actual E source metadata and saved embedding disagree")
        actual_v = tokens.get(key)
        if type(actual_v) is not int or not 0 < actual_v <= 1600:
            raise ValueError("Actual E visual token metadata unavailable")
        file = (pool.cache / source["cache_file"]).resolve()
        if not file.is_relative_to(pool.cache.resolve()) or file.is_symlink():
            raise ValueError("Embedding source escaped owned cache")
        header = embedding_header(file)
        if header["shape"][0] != actual_v:
            raise ValueError("Saved embedding first dimension differs from actual V")
        entity = entities[entity_id]
        body = json.loads(payload_bytes(entity, (prepared / entity["image_relative_path"]).read_bytes()))
        body["messages"][0]["content"][1]["uuid"] = "predeclared_PD_request_uuid"
        feature = {"metadata": reported["metadata"], "modality": reported.get("modality", "image"), "mm_hash": mm_hash, "transfer_id": None}
        rewritten = rewrite(body, {0: [feature]})
        media = [item for msg in rewritten["messages"] for item in msg.get("content", []) if isinstance(item, dict) and item.get("type", "").startswith("image")]
        if len(media) != 1 or media[0].get("type") != "image_embeds" or "data:" in json.dumps(rewritten) or "ec_transfer_params" in rewritten:
            raise ValueError("Qualified helper did not produce metadata-only no-transfer-handle request")
        digest = sha(file)
        anchor = destination / "seed_embeddings" / (hashlib.sha256(entity_id.encode()).hexdigest() + ".safetensors")
        anchor.parent.mkdir(exist_ok=True)
        os.link(file, anchor)
        if (file.stat().st_dev, file.stat().st_ino) != (anchor.stat().st_dev, anchor.stat().st_ino):
            raise ValueError("Retained source anchor is not same inode")
        seeds[entity_id] = {"entity_id": entity_id, "source_request_id": key, "source_mm_hash": mm_hash,
                            "source_embedding_file": source["cache_file"], "source_embedding_sha256": digest,
                            "source_embedding_bytes": file.stat().st_size, "retained_embedding_file": anchor.relative_to(destination).as_posix(),
                            "embedding_header": header, "actual_visual_tokens": actual_v,
                            "expected_input_tokens": terminal["input_tokens"], "expected_output_tokens": entity["generation"]["max_tokens"],
                            "body_template": rewritten, "encoder_metadata": reported}
    if len(seeds) != 16 or set(seeds) != set(entities):
        raise ValueError("PD isolation does not cover the frozen sixteen-entity calibration distribution")
    result = {"schema_version": 1, "workload_id": workload, "seeds": seeds, "calibration_entities_sha256": sha(entities_path),
              "proxy_source_sha256": sha(pool.code_root / "source/proxy/disagg_epd_proxy.py"),
              "scope": "Actual E-produced features, metadata and files; metadata-only rewrite, fresh render-derived hash per request"}
    write(destination / "seed-manifest.json", result)
    return result


def prepare_level(pool, seed_manifest, level):
    if level not in (32, 64):
        raise ValueError("Frozen PD levels are32 and64")
    directory = pool.root / "pd_isolation" / ("level" + str(level))
    directory.mkdir(exist_ok=False)
    workload = pool.workload_id
    orders = {}; prefixes = {}
    for instance in (1, 2, 3):
        order = sorted(seed_manifest["seeds"])
        random.Random(12124500 + level * 10 + instance).shuffle(order)
        orders[str(instance)] = order
        prefixes[str(instance)] = f"sel4-pdiso-{workload}-c{level}-pd{instance}-"
    gate = {"schema_version": 1, "enabled": True, "mapping_dir": "pd_actual_hash_routes", "level": level,
            "max_requests_per_instance": 1000000, "request_prefixes": prefixes, "entity_order_by_instance": orders,
            "seeds": seed_manifest["seeds"], "seed_manifest_sha256": sha(pool.root / "pd_isolation/seed-manifest.json"),
            "scope": "Finite closed-loop generator; same16 calibration entities; fresh request-scoped UUID; no fallback"}
    write(directory / "gate.json", gate)
    write(pool.root / "pd-clone-gate.json", gate)
    return directory


async def measure(args):
    import aiohttp
    import client_v2 as client
    from runtime_hook import pd_request_spec
    deployment = args.deployment.resolve(); directory = deployment / "pd_isolation" / ("level" + str(args.level))
    gate = json.loads((directory / "gate.json").read_bytes())
    active_gate = deployment / "pd-clone-gate.json"
    if sha(active_gate) != sha(directory / "gate.json"):
        raise ValueError("Active PD level gate differs from prepared level")
    status = json.loads((deployment / "status.json").read_bytes())
    roles = [r for r in status["roles"] if r["role"] == "pd"]
    if len(roles) != 3 or args.level != gate["level"]:
        raise ValueError("PD-only reference requires exactly three replicas")
    cpus = [int(value) for value in args.cpu_affinity.split(",")]
    initial = sorted(os.sched_getaffinity(0)); os.sched_setaffinity(0, cpus)
    if sorted(os.sched_getaffinity(0)) != sorted(cpus) or len(cpus) != 2:
        raise ValueError("PD reference client CPU partition differs")
    until = client.epoch(args.deadline_utc)
    if time.time() + 50 > until:
        raise TimeoutError("Full20s PD reference and30s drain no longer fit")
    journals = {}; run_paths = {}; indexes = {r["instance"]: 0 for r in roles}
    for role in roles:
        d = directory / ("pd" + str(role["instance"])); d.mkdir(exist_ok=False)
        journals[role["instance"]] = client.Journal(d / "events.jsonl"); run_paths[role["instance"]] = d / "run.json"
    start = time.monotonic_ns(); cutoff = start + 20_000_000_000; drain = cutoff + 30_000_000_000
    actual = {r["instance"]: {"maximum_inflight": 0, "inflight": 0} for r in roles}
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0)) as session:
        async def lane(role):
            instance = role["instance"]; journal = journals[instance]
            while time.monotonic_ns() < cutoff:
                index = indexes[instance]
                if index >= gate["max_requests_per_instance"]:
                    raise RuntimeError("Frozen PD generator exhausted")
                indexes[instance] += 1
                key = gate["request_prefixes"][str(instance)] + f"{index:06d}"
                spec = pd_request_spec(key, gate, {"instance": instance})
                body = json.loads(json.dumps(spec["body_template"]))
                for msg in body["messages"]:
                    for item in msg.get("content", []):
                        if isinstance(item, dict) and item.get("type") == "image_embeds":
                            item["uuid"] = hashlib.sha256(("selection_PD:" + key).encode()).hexdigest()
                payload = encoded(body)
                if hashlib.sha256(payload).hexdigest() != spec["payload_sha256"]:
                    raise ValueError("Independent PD client/header body builders disagree")
                now = time.monotonic_ns()
                if now >= cutoff:
                    break
                request = {"request_id": key, "index": index, "entity_id": spec["entity_id"], "expected_output_tokens": spec["expected_output_tokens"],
                           "payload_sha256": spec["payload_sha256"], "admitted": True, "admitted_mono_ns": now}
                journal.write({"event": "offered", **request, "planned_dispatch_mono_ns": now})
                actual[instance]["inflight"] += 1
                actual[instance]["maximum_inflight"] = max(actual[instance]["maximum_inflight"], actual[instance]["inflight"])
                try:
                    await client.send(session, f"http://127.0.0.1:{role['port']}/v1/chat/completions", request, payload, journal, now, cutoff, drain,
                                      {"ttft_ms": 2000, "tpot_ms": 50, "e2e_ms": None})
                finally:
                    actual[instance]["inflight"] -= 1
        tasks = [asyncio.create_task(lane(role)) for role in roles for _ in range(args.level)]
        gathered = await asyncio.gather(*tasks, return_exceptions=True)
    end = time.monotonic_ns()
    errors = [type(item).__name__ for item in gathered if isinstance(item, BaseException)]
    for role in roles:
        instance = role["instance"]; journals[instance].close()
        write(run_paths[instance], {"schema_version": 1, "kind": "PD_only_closed_loop_reference", "level": args.level, "pd_instance": instance,
              "start_mono_ns": start, "cutoff_mono_ns": cutoff, "drain_end_mono_ns": drain, "end_mono_ns": end,
              "duration_s": 20, "primary_interval_s": [0, 20], "target_concurrency": args.level, **actual[instance],
              "offered_requests": journals[instance].counts.get("offered", 0), "generated_index_count": indexes[instance],
              "configured_closed_loop_lanes": args.level, "errors": errors, "cpu_affinity": {"initial": initial, "effective": sorted(cpus)},
              "source_sha256": {"client_parser": sha(Path(client.__file__)), "PD_controller": sha(__file__), "gate": sha(directory / "gate.json")}})
    if errors:
        raise RuntimeError("PD reference lane failure retained")


def counter(lines, prefix):
    values = []
    for line in lines:
        if line.startswith(prefix + "{") or line.startswith(prefix + " "):
            value = float(line.split()[-1])
            if not math.isfinite(value) or value < 0:
                return None
            values.append(value)
    return sum(values) if values else None


def load_window(path):
    value = json.loads(Path(path).read_bytes())
    return (value.get("duration_s") == 20 and value.get("primary_interval_s") == [0, 20]
            and value.get("cutoff_mono_ns", 0) - value.get("start_mono_ns", 0) == 20_000_000_000
            and value.get("end_mono_ns", 0) >= value.get("cutoff_mono_ns", 0))


def successful_SSE_replays(result, event_rows, seed):
    if result.get("status") != "success":
        return False
    done = [r for r in event_rows if r.get("event") == "sse_done"]
    usage = [r for r in event_rows if r.get("event") == "sse_usage"]
    first = [r for r in event_rows if r.get("event") == "sse_first_content"]
    last = [r for r in event_rows if r.get("event") == "final_last_content"]
    finishes = [r.get("finish_reason") for r in event_rows if r.get("event") == "sse_finish"]
    return (len(done) == len(first) == len(last) == 1 and bool(usage) and bool(finishes)
            and all(v == result.get("finish_reason") and v in ("stop", "length") for v in finishes)
            and result.get("sse_done_marker") is True
            and result.get("done_mono_ns") == result.get("sse_done_mono_ns") == done[0].get("time_ns")
            and result.get("first_token_mono_ns") == first[0].get("time_ns")
            and result.get("last_token_mono_ns") == last[0].get("last_content_mono_ns")
            and last[0].get("sealed_at_ns") == done[0].get("time_ns")
            and type(result.get("input_tokens")) is int and result["input_tokens"] == seed["expected_input_tokens"]
            and type(result.get("output_tokens")) is int and result["output_tokens"] == seed["expected_output_tokens"]
            and all(r.get("input_tokens") == result["input_tokens"] and r.get("output_tokens") == result["output_tokens"] for r in usage))


def summarize(pool, seed_manifest, level_drains):
    destination = pool.root / "pd_isolation"; raw = traces(pool.root)
    metric_rows = records(pool.root / "metrics.jsonl")
    levels = []
    for level in (32, 64):
        directory = destination / ("level" + str(level)); instances = []; starts = []
        for instance in (1, 2, 3):
            runfile = directory / f"pd{instance}/run.json"
            if not runfile.exists():
                instances.append({"pd_instance": instance, "qualification_missing": True}); continue
            run = json.loads(runfile.read_bytes()); starts.append(run["start_mono_ns"])
            events = records(runfile.with_name("events.jsonl")); results = [r for r in events if r.get("event") == "result"]
            offered = [r for r in events if r.get("event") == "offered"]
            grouped_events = {}
            for r in events:
                grouped_events.setdefault(r.get("request_id"), []).append(r)
            ids = {r["request_id"] for r in offered}
            per = [r for r in raw if r.get("role") == "pd" and r.get("instance") == instance]
            bindings = {r["request_id"]: r for r in per if r.get("event") == "pd_rendered_hash_binding" and r.get("request_id") in ids}
            completed = [r for r in results if successful_SSE_replays(r, grouped_events.get(r["request_id"], []), seed_manifest["seeds"][r["entity_id"]])
                         and type(r.get("done_mono_ns")) is int and run["start_mono_ns"] <= r["done_mono_ns"] < run["cutoff_mono_ns"]]
            success = [r for r in results if r.get("status") == "success"]
            transport = [r for r in results if r.get("transport_success") is True]
            hashes = {r["mm_hash"] for r in bindings.values()}
            queries = [r for r in per if r.get("event") == "cache_query" and r.get("mm_hash") in hashes]
            loads = [r for r in per if r.get("event") == "cache_load" and r.get("mm_hash") in hashes]
            clones = [r for r in per if r.get("event") == "pd_embedding_clone" and r.get("mm_hash") in hashes]
            resident = [r for r in per if r.get("event") == "cache_resident" and r.get("mm_hash") in hashes]
            usage = all(type(r.get("input_tokens")) is int and type(r.get("output_tokens")) is int for r in transport)
            input_ok = all(r.get("input_tokens") == seed_manifest["seeds"][r["entity_id"]]["expected_input_tokens"] for r in transport)
            # Fresh actual hashes must produce an external load for every HTTP-success request.
            success_hashes = {bindings[r["request_id"]]["mm_hash"] for r in success if r["request_id"] in bindings}
            load_hashes = {r["mm_hash"] for r in loads}
            clone_hashes = {r["mm_hash"] for r in clones if r.get("same_verified_inode") is True}
            dispatched_ids = {r["request_id"] for r in events if r.get("event") == "dispatch"}
            cache_ok = (len(success_hashes) == len(success) and success_hashes <= load_hashes & clone_hashes
                        and set(bindings) == dispatched_ids and not resident and bool(queries)
                        and all(r.get("found") is True for r in queries))
            cache_ok = cache_ok and all(r.get("executed_payload_sha256") == bindings[r["request_id"]].get("payload_sha256")
                                       for r in events if r.get("event") == "dispatch" and r["request_id"] in bindings)
            metrics = [r for r in metric_rows if r.get("role") == "pd" and r.get("instance") == instance and not r.get("error_category")]
            in_window = [r for r in metrics if run["start_mono_ns"] <= r.get("end_ns", -1) < run["cutoff_mono_ns"]]
            parsed = []
            for row in in_window:
                try:
                    parsed.append({"running": sum(metric_values(row["metrics"], "vllm:num_requests_running")),
                                   "waiting": sum(metric_values(row["metrics"], "vllm:num_requests_waiting")),
                                   "preemptions": counter(row["metrics"], "vllm:num_preemptions_total"),
                                   "KV_cache_usage_fraction": counter(row["metrics"], "vllm:kv_cache_usage_perc")})
                except ValueError:
                    pass
            # Endpoints outside the window bound counter changes. Never reset/drop negative deltas.
            before = [r for r in metrics if r.get("end_ns", 0) <= run["start_mono_ns"]]
            after = [r for r in metrics if r.get("start_ns", 0) >= run["cutoff_mono_ns"]]
            first = counter(before[-1]["metrics"], "vllm:num_preemptions_total") if before else None
            last = counter(after[0]["metrics"], "vllm:num_preemptions_total") if after else None
            delta = last - first if first is not None and last is not None and last >= first else None
            conservation = (len(results) == len(offered) and len({r["request_id"] for r in results}) == len(offered)
                            and {r["request_id"] for r in results} == {r["request_id"] for r in offered}
                            and all(successful_SSE_replays(r, grouped_events[r["request_id"]], seed_manifest["seeds"][r["entity_id"]]) for r in success))
            fixed_output = all(r.get("output_tokens") == seed_manifest["seeds"][r["entity_id"]]["expected_output_tokens"] for r in transport)
            lifecycle = sorted([(r["actual_dispatch_mono_ns"], 1) for r in events if r.get("event") == "dispatch"]
                               + [(r["done_mono_ns"], -1) for r in results if type(r.get("actual_dispatch_mono_ns")) is int and type(r.get("done_mono_ns")) is int])
            inflight = 0; actual_peak = 0; actual_minimum = 0; inflight_observations = []; duration_by_inflight = {}
            previous_time = run["start_mono_ns"]
            for timestamp, change in lifecycle:
                clipped = min(run["cutoff_mono_ns"], max(run["start_mono_ns"], timestamp))
                duration_by_inflight[inflight] = duration_by_inflight.get(inflight, 0) + max(0, clipped - previous_time)
                previous_time = clipped
                inflight += change; actual_peak = max(actual_peak, inflight)
                actual_minimum = min(actual_minimum, inflight)
                inflight_observations.append([timestamp, inflight])
            instances.append({"pd_instance": instance, "completion_count": len(completed), "completion_rps": len(completed) / 20,
                "offered_requests": len(offered), "terminal_counts": {s: sum(r.get("status") == s for r in results) for s in sorted({r.get("status") for r in results})},
                "cache_queries": len(queries), "cache_hits": sum(r.get("found") is True for r in queries),
                "fresh_actual_hash_count": len(hashes), "resident_count": len(resident), "cache_loads_observed": len(loads),
                "preemptions": delta, "queue_running_coverage": {"samples": len(parsed), "waiting_positive": sum(r["waiting"] > 0 for r in parsed),
                  "running_values": [r["running"] for r in parsed], "waiting_values": [r["waiting"] for r in parsed]},
                "backlog_observed": any(r["waiting"] > 0 for r in parsed), "input_tokens_verified": input_ok and bool(transport),
                "KV_cache_usage_fraction": [r["KV_cache_usage_fraction"] for r in parsed],
                "waiting_samples": [r["waiting"] for r in parsed], "running_samples": [r["running"] for r in parsed],
                "KV_samples": [r["KV_cache_usage_fraction"] for r in parsed],
                "inflight_distribution": {"primary_time_ns_by_inflight": duration_by_inflight, "peak": actual_peak},
                "client_inflight": {"peak": actual_peak, "terminal_balance": inflight, "event_observations": inflight_observations},
                "usage_known": usage and bool(transport), "cache_protocol_verified": cache_ok and bool(success),
                "fixed_output_verified": fixed_output and bool(transport), "capture_complete": conservation and not run["errors"],
                "load_protocol_verified": run["target_concurrency"] == level and run.get("configured_closed_loop_lanes") == level and not run["errors"]
                  and conservation and inflight == 0 and actual_minimum >= 0 and actual_peak <= level and run["end_mono_ns"] >= run["cutoff_mono_ns"],
                "metrics_parseable": bool(parsed) and delta is not None,
                "source_sha256": {runfile.relative_to(destination).as_posix(): sha(runfile), runfile.with_name("events.jsonl").relative_to(destination).as_posix(): sha(runfile.with_name("events.jsonl"))}})
        if starts:
            lo, hi = starts[0], starts[0] + 20_000_000_000
            forwards = [r for r in raw if r.get("event") == "physical_forward" and lo <= r["time_ns"] < hi]
            no_E = not any(r.get("role") == "encoder" and r.get("event") in ("api_started", "physical_forward") and lo <= r["time_ns"] < hi for r in raw)
            no_PD_forward = not any(r.get("role") == "pd" for r in forwards)
        else:
            no_E = no_PD_forward = False
        flags = {"capture_complete": len(instances) == 3 and all(r.get("capture_complete") for r in instances),
                 "all3_simultaneous": len(starts) == 3 and len(set(starts)) == 1,
                 "no_E_calls_during_measurement": no_E, "no_PD_physical_forward": no_PD_forward,
                 "fixed_output_verified": all(r.get("fixed_output_verified") for r in instances),
                 "load_protocol_verified": all(r.get("load_protocol_verified") for r in instances),
                 "metrics_parseable": all(r.get("metrics_parseable") for r in instances),
                 "backend_drain_verified": level_drains.get(level) is True,
                 "cache_identity_verified": all(r.get("cache_protocol_verified") for r in instances),
                 "role_route_verified": len(pool.roles) == 4 and sum(r["role"] == "encoder" for r in pool.roles) == 1 and no_PD_forward,
                 "window_verified": len(starts) == 3 and all((directory / f"pd{i}/run.json").exists() and load_window(directory / f"pd{i}/run.json") for i in (1, 2, 3))}
        flags["status"] = "qualified" if all(flags.values()) else "INCONCLUSIVE"
        levels.append({"per_pd_concurrency": level, "duration_s": 20, "primary_interval_s": [0, 20], "instances": instances, "qualification": flags})
    for seed in seed_manifest["seeds"].values():
        if sha(destination / seed["retained_embedding_file"]) != seed["source_embedding_sha256"]:
            raise ValueError("Retained seed bytes changed after PD reference")
    source = {p.relative_to(destination).as_posix(): sha(p) for p in destination.rglob("*") if p.is_file() and p.name != "pdprofile.json"}
    # Cross-phase worker/cache/metrics and drains are bound relative to common/A/pd_isolation.
    extra = {}
    for p in [*pool.root.glob("metrics.jsonl"), *pool.root.glob("source-qualification.json"), *pool.root.glob("deployment-config.json"),
              *pool.root.glob("status.json"), *pool.root.glob("configs/*.json"), *pool.root.rglob("selection-*.jsonl"), *pool.root.glob("drains/pd*.json")]:
        target = destination / "source_captures" / p.relative_to(pool.root)
        target.parent.mkdir(parents=True, exist_ok=True); os.link(p, target)
        extra[target.relative_to(destination).as_posix()] = sha(target)
    source.update(extra)
    result = {"schema_version": 1, "kind": "baseline_cached_embedding_PD_isolation", "workload_id": pool.workload_id,
        "baseline_config_id": "e1m1", "timing_mode": "E_on_PD_off", "primary_per_pd_concurrency": 64,
        "PD_runtime": {"kv_cache_bytes": 8589934592, "chunk_tokens": 512, "max_model_len": 8192},
        "calibration_entities_sha256": seed_manifest["calibration_entities_sha256"], "levels": levels,
        "source_root_relative_to_common": "A/pd_isolation", "source_sha256": source,
        "external_source_sha256": {"harness/pd_profile.py": sha(__file__), "harness/client_v2.py": sha(pool.code_root / "harness/client_v2.py"),
                                   "source/proxy/disagg_epd_proxy.py": seed_manifest["proxy_source_sha256"]},
        "limits": ["Finite20s C64 empirical reference; waiting and preemption values do not gate qualification",
                   "Metadata-only calibration distribution; fresh hardlink name/EC load per request; CPU/filesystem clone and observer cost included",
                   "Transfer to headline cold mixed E/PD deployment and shared CPU is a conditional model assumption"]}
    write(destination / "pdprofile.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deployment", type=Path, required=True)
    parser.add_argument("--level", type=int, choices=(32, 64), required=True)
    parser.add_argument("--cpu-affinity", required=True)
    parser.add_argument("--deadline-utc", required=True)
    asyncio.run(measure(parser.parse_args()))
