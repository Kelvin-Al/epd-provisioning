"""CPU-only contracts and negative cases; no model, SSH, Slurm or GPU calls."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import shutil
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import driver
import ownership
import pd_profile
import pool
import runtime_adapter
import runtime_hook as hook

CODE = Path(__file__).resolve().parents[1]
SETTINGS = {"model": "frozen-model", "revision": "frozen-revision", "kv_bytes": 8589934592,
            "chunk_tokens": 512, "max_model_len": 8192, "mm_processor_kwargs": {"min_pixels": 784, "max_pixels": 1254400}}


def row(event, **fields):
    return {"event": event, "pid": 12, "time_ns": time.monotonic_ns(), **fields}


class SourceTests(unittest.TestCase):
    def test_actual_captured_sources_compile_all_eight_patches(self):
        sources, verified = runtime_adapter.patches(CODE / "source", CODE / "harness/runtime_hook.py")
        self.assertEqual(len(sources), 8); self.assertEqual(len(verified), 35)
        serving = sources["entrypoints/openai/chat_completion/serving.py"]
        self.assertIn("engine_inputs, lora_request)", serving)
        self.assertIn("selection.placeholder_tokens(item)", serving)
        ec = sources["distributed/ec_transfer/ec_connector/example_connector.py"]
        self.assertIn('selection.cache_event("cache_query", mm_hash, found=found)', ec)
        self.assertIn('selection.cache_event("cache_allocation"', ec)

    def test_replace_refuses_unknown_or_duplicate_context(self):
        for value in ("absent", "xx"):
            with self.assertRaises(ValueError): runtime_adapter.replace_once(value, "x", "y")

    def test_actual_PD_counter_family_name_and_zero(self):
        lines = ['vllm:num_preemptions_total{engine="0"} 4.0', 'vllm:num_requests_waiting{engine="0"} 0.0']
        self.assertEqual(pd_profile.counter(lines, "vllm:num_preemptions_total"), 4)
        self.assertEqual(sum(pool.metric_values(lines, "vllm:num_requests_waiting")), 0)
        self.assertIsNone(pd_profile.counter(lines, "vllm:num_preemptions"))

    def test_literal_qualified_rewrite_rejects_raw_fallback(self):
        function = pd_profile.rewrite_function(CODE / "source/proxy/disagg_epd_proxy.py")
        body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AA"}, "uuid": "fresh"}]}]}
        good = function(body, {0: [{"metadata": {"image_grid_thw": [[1, 80, 80]]}, "modality": "image", "mm_hash": "actual"}]})
        self.assertEqual(good["messages"][0]["content"][0]["type"], "image_embeds")
        self.assertNotIn("data:", json.dumps(good))
        self.assertEqual(function(body, {}), body)  # helper itself can fallback; exporter must guard


class HookTests(unittest.TestCase):
    def test_exact_canonical_request_grammar(self):
        key = "sel4-profile-frontend_png_o8-serial-000007"
        for value in (key, "chatcmpl-" + key + ":0:abcdef", "chatcmpl-" + key + ":0:abcdef-1234abcd", key + "-1234abcd"):
            self.assertEqual(hook.canonical(value), key)
        for value in ("prefix" + key, key + ":0:abc", key + "-oops", key[:-1], key + "_0"):
            self.assertIsNone(hook.canonical(value))

    def test_visual_tokens_CPU_only_no_GPU_sync(self):
        self.assertEqual(hook.placeholder_tokens(SimpleNamespace(is_embed=None, length=1456)), 1456)
        mask = SimpleNamespace(device=SimpleNamespace(type="cuda"))
        with patch.object(hook, "emit"), self.assertRaises(RuntimeError):
            hook.placeholder_tokens(SimpleNamespace(is_embed=mask, length=5))

    def test_actual_render_hash_routes_distinct_ids_to_verified_inode(self):
        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp); source = cache / "seed.safetensors"; source.write_bytes(b"fixed embedding source")
            template = {"stream": True, "messages": [{"role": "user", "content": [{"type": "image_embeds", "image_embeds": {"image_grid_thw": [1, 80, 80]}, "uuid": "placeholder"}]}]}
            seed = {"body_template": template, "source_embedding_file": source.name, "source_embedding_sha256": pool.sha(source),
                    "source_embedding_bytes": source.stat().st_size, "actual_visual_tokens": 1600}
            gate = {"enabled": True, "mapping_dir": "routes", "request_prefixes": {"1": "sel4-pdiso-W-c64-pd1-"},
                    "entity_order_by_instance": {"1": ["e0"]}, "seeds": {"e0": seed}, "max_requests_per_instance": 1000000}
            gate_path = cache / "gate.json"; pool.write(gate_path, gate)
            config = {"role": "pd", "instance": 1, "calibration_only": True, "cache_dir": str(cache), "pd_clone_gate": str(gate_path)}
            events = []
            with patch.object(hook, "state", return_value=config), patch.object(hook, "emit", side_effect=lambda e, **k: events.append(row(e, **k))):
                for index, mm_hash in enumerate(("actual_rendered_A", "actual_rendered_B")):
                    key = gate["request_prefixes"]["1"] + f"{index:06d}"
                    spec = hook.pd_request_spec(key, gate, config)
                    token = hook._pd_spec.set(spec)
                    hook.bind_pd_hashes(key, [{"mm_hashes": {"image": [mm_hash]}, "mm_placeholders": {"image": [SimpleNamespace(is_embed=None, length=1600)]}}])
                    hook._pd_spec.reset(token)
                    target = cache / mm_hash / "encoder_cache.safetensors"
                    hook.ensure_pd_clone(mm_hash, target)
                    self.assertEqual(target.stat().st_ino, source.stat().st_ino)
                self.assertEqual(len([e for e in events if e["event"] == "pd_rendered_hash_binding"]), 2)
                self.assertNotEqual(hook.pd_request_spec(gate["request_prefixes"]["1"] + "000000", gate, config)["payload_sha256"],
                                    hook.pd_request_spec(gate["request_prefixes"]["1"] + "000001", gate, config)["payload_sha256"])
                with self.assertRaises((FileNotFoundError, RuntimeError)):
                    hook.ensure_pd_clone("unguessed_unknown_hash", cache / "unknown/encoder_cache.safetensors")
            hook.verified_seed.cache_clear()

    def test_PD_API_stays_active_until_stream_finally(self):
        config = {"role": "pd", "mode": "off", "calibration_only": False}
        seen = []
        async def base(self, request, raw):
            async def generator():
                yield "one"
            return generator()
        async def exercise():
            method = hook.api_scope(base)
            model = SimpleNamespace(model_config=SimpleNamespace(multimodal_config=SimpleNamespace(mm_encoder_only=False)))
            result = await method(model, SimpleNamespace(stream=True), SimpleNamespace(headers={"x-request-id": "sel4-W-low-000001"}))
            self.assertEqual([e["event"] for e in seen], ["api_started"])
            self.assertEqual([value async for value in result], ["one"])
        with patch.object(hook, "state", return_value=config), patch.object(hook, "emit", side_effect=lambda e, **k: seen.append(row(e, **k))):
            asyncio.run(exercise())
        self.assertEqual([e["event"] for e in seen], ["api_started", "api_finished"])

    def test_cancelled_HTTP_cannot_hide_running_media(self):
        seen = []; started = threading.Event(); release = threading.Event()
        def work(): started.set(); release.wait(2); return 7
        async def exercise():
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = hook.submit_media(asyncio.get_running_loop(), executor, work)
                await asyncio.to_thread(started.wait, 1)
                future.cancel(); await asyncio.sleep(.01)
                self.assertFalse(any(e["event"] == "media_finished" for e in seen))
                release.set()
                await asyncio.sleep(.05)
        with patch.object(hook, "state", return_value={"mode": "off"}), patch.object(hook, "emit", side_effect=lambda e, **k: seen.append(row(e, **k))):
            asyncio.run(exercise())
        self.assertEqual(sum(e["event"] == "media_submitted" for e in seen), 1)
        self.assertEqual(sum(e["event"] in ("media_finished", "media_cancelled") for e in seen), 1)


class OwnershipAndDrainTests(unittest.TestCase):
    def test_snapshot_crossing_absolute_drain_deadline_cannot_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            clock = [0.0]
            p = object.__new__(pool.Pool); p.root = Path(temp); p.arm_deadline = 10
            p.healthy = lambda: None
            def snapshot(deadline):
                clock[0] += 6
                return [{"metrics": ['vllm:num_requests_running{engine="0"} 0', 'vllm:num_requests_waiting{engine="0"} 0']} for _ in range(4)]
            p.snapshot = snapshot
            with patch.object(pool.time, "monotonic", side_effect=lambda: clock[0]), \
                 patch.object(pool.time, "monotonic_ns", side_effect=lambda: int(clock[0] * 1e9)), patch.object(pool.time, "sleep"), \
                 patch.object(pool, "light_balance", return_value={"complete": True}), patch.object(pool, "proxy_balance", return_value={"complete": True}):
                with self.assertRaises(TimeoutError): p.drain(10, "crossed")
            capture = driver.load(p.root / "drains/crossed.json")
            self.assertFalse(capture["complete"])
            self.assertFalse(capture["observations"][-1]["observed_before_deadline"])

    def test_PID_reuse_never_owns_unrelated_tree(self):
        known = {40: 100}
        snapshot = {40: {"starttime": 999, "ppid": 1, "pgid": 40}, 41: {"starttime": 1000, "ppid": 40, "pgid": 41}}
        self.assertEqual(ownership.discover_owned(snapshot, known), set())

    def test_pending_work_and_malformed_light_refuse_drain(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "trace.jsonl"
            path.write_text(json.dumps(row("media_submitted", work_id="12-0")) + "\n")
            self.assertFalse(pool.light_balance([path])["complete"])
            with path.open("a") as stream: stream.write(json.dumps(row("media_finished", work_id="12-0")) + "\n")
            self.assertTrue(pool.light_balance([path])["complete"])
            with path.open("a") as stream: stream.write("{partial\n")
            self.assertFalse(pool.light_balance([path])["complete"])

    def test_proxy_zero_requires_actual_counter_capture(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "proxy.jsonl"
            self.assertFalse(pool.proxy_balance(path)["complete"])
            path.write_text(json.dumps(row("proxy_started", request_id="r")) + "\n")
            self.assertFalse(pool.proxy_balance(path)["complete"])
            with path.open("a") as stream: stream.write(json.dumps(row("proxy_finished", request_id="r")) + "\n")
            self.assertTrue(pool.proxy_balance(path)["complete"])

    def test_cpu_partition_is_logical32_with_disjoint2_and30(self):
        policy = pool.cpu_partition(range(32, 64))
        self.assertEqual(len(policy["client_logical_ids"]), 2)
        self.assertFalse(set(policy["client_logical_ids"]) & set(policy["server_logical_ids"]))
        with self.assertRaises(ValueError): pool.cpu_partition(range(31))

    def test_two_actual_layouts_lock_flags_roles_and_affinity_without_spawn(self):
        for config in ("e1m1", "e2m4"):
            with self.subTest(config=config), tempfile.TemporaryDirectory() as temp:
                commands = []; fake = SimpleNamespace(poll=lambda: None)
                p = pool.Pool(Path(temp) / "deployment", temp, CODE, config, "frontend_png_o8", SETTINGS, pool.cpu_partition(range(32)),
                              time.monotonic() + 180, time.monotonic() + 900)
                def start(label, command, environment, cpus):
                    commands.append((label, command, environment, cpus)); return fake
                with patch.dict(os.environ, {"CUDA_VISIBLE_DEVICES": "0,1,2,3"}), patch.object(p, "start", side_effect=start), \
                     patch.object(p, "ready"), patch.object(p, "metrics"), patch.object(pool.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout="")):
                    p.__enter__(); p.metric_stop.set(); p.metric_thread.join()
                self.assertEqual(len(commands), 5)
                self.assertEqual(sum(r["role"] == "encoder" for r in p.roles), pool.CONFIGS[config][0])
                for label, command, environment, cpus in commands[:4]:
                    self.assertEqual(len(cpus), 30)
                    self.assertEqual(json.loads(command[command.index("--mm-processor-kwargs") + 1]), SETTINGS["mm_processor_kwargs"])
                    if label.startswith("pd"):
                        self.assertEqual(command[command.index("--kv-cache-memory-bytes") + 1], "8589934592")
                    else:
                        self.assertEqual(environment["VLLM_MEDIA_LOADING_THREAD_COUNT"], str(pool.CONFIGS[config][2]))


class ControllerTests(unittest.TestCase):
    def test_empirical_after_candidate_also_pins_final_schedule_inventory(self):
        with tempfile.TemporaryDirectory() as temp:
            prepared = Path(temp); (prepared / "input-manifest.json").write_bytes(b"static")
            complete = prepared / "prepared-manifest.json"; complete.write_bytes(b"original")
            c = object.__new__(driver.Controller); c.prepared = prepared; c.code = CODE
            c.frozen_artifacts = {}; c.frozen_prepared_sha256 = pool.sha(complete)
            c.args = SimpleNamespace(code_manifest=Path(temp) / "code.json", code_manifest_sha256="code", input_manifest_sha256=pool.sha(prepared / "input-manifest.json"))
            c.runtime = {"source_sha256": {"client": pool.sha(CODE / "harness/client_v2.py")}}
            with patch.object(driver, "verify_inventory"), patch.object(driver, "profile_inputs_check"):
                c.inputs_check(final=False)
                complete.write_bytes(b"changed together with prospective empirical schedules")
                with self.assertRaises(ValueError): c.inputs_check(final=False)

    def test_actual_profile_serial_schedule_tamper_refused_before_profiling(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); code = root / "code"; prepared = root / "prepared"
            (code / "input-identities").mkdir(parents=True); prepared.mkdir()
            original = CODE / "prepared-v2/profile-schedules-manifest.json"
            shutil.copyfile(original, prepared / original.name)
            shutil.copyfile(original, code / "input-identities" / original.name)
            document = json.loads(original.read_bytes())
            for entry in document["files"]:
                target = prepared / entry["path"]; target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(CODE / "prepared-v2" / entry["path"], target)
            self.assertEqual(driver.profile_inputs_check(code, prepared, document["source_input_manifest_sha256"]), 12)
            wrong = prepared / "profiles/frontend_png_o8/serial/requests.jsonl"
            wrong.write_bytes(wrong.read_bytes() + b"\n")
            with self.assertRaises(ValueError): driver.profile_inputs_check(code, prepared, document["source_input_manifest_sha256"])

    def test_PD_success_requires_replayable_DONE_usage_milestones(self):
        result = {"status": "success", "finish_reason": "length", "sse_done_marker": True, "done_mono_ns": 100,
                  "sse_done_mono_ns": 100, "first_token_mono_ns": 70, "last_token_mono_ns": 90,
                  "input_tokens": 42, "output_tokens": 8}
        events = [{"event": "sse_done", "time_ns": 100}, {"event": "sse_usage", "input_tokens": 42, "output_tokens": 8},
                  {"event": "sse_first_content", "time_ns": 70}, {"event": "final_last_content", "sealed_at_ns": 100, "last_content_mono_ns": 90},
                  {"event": "sse_finish", "finish_reason": "length"}]
        seed = {"expected_input_tokens": 42, "expected_output_tokens": 8}
        self.assertTrue(pd_profile.successful_SSE_replays(result, events, seed))
        self.assertFalse(pd_profile.successful_SSE_replays({**result, "done_mono_ns": 99}, events, seed))
        self.assertFalse(pd_profile.successful_SSE_replays(result, [r for r in events if r["event"] != "sse_usage"], seed))

    def test_PD_zero_window_count_waiting0_positive_preemption_are_retained(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); directory = root / "pd_isolation"; directory.mkdir()
            anchor = directory / "anchor.bin"; anchor.write_bytes(b"verified seed")
            seed = {"expected_input_tokens": 42, "expected_output_tokens": 8, "retained_embedding_file": "anchor.bin", "source_embedding_sha256": pool.sha(anchor)}
            raw = []; metrics = []
            for level in (32, 64):
                start = level * 1_000_000_000_000; cutoff = start + 20_000_000_000
                for instance in (1, 2, 3):
                    run_dir = directory / f"level{level}/pd{instance}"; run_dir.mkdir(parents=True)
                    key = f"sel4-pdiso-W-c{level}-pd{instance}-000000"; mm_hash = f"actual{level}_{instance}"; done = cutoff + 1 if instance == 3 else cutoff - 1
                    result = {"event": "result", "request_id": key, "entity_id": "e", "status": "success", "transport_success": True,
                              "generation_contract_met": True, "finish_reason": "length", "sse_done_marker": True,
                              "done_mono_ns": done, "sse_done_mono_ns": done, "actual_dispatch_mono_ns": start + 1,
                              "first_token_mono_ns": start + 10, "last_token_mono_ns": done - 1, "input_tokens": 42, "output_tokens": 8}
                    events = [{"event": "offered", "request_id": key}, {"event": "dispatch", "request_id": key, "actual_dispatch_mono_ns": start + 1, "executed_payload_sha256": "wire"},
                              {"event": "sse_done", "request_id": key, "time_ns": done}, {"event": "sse_first_content", "request_id": key, "time_ns": start + 10},
                              {"event": "final_last_content", "request_id": key, "sealed_at_ns": done, "last_content_mono_ns": done - 1},
                              {"event": "sse_usage", "request_id": key, "input_tokens": 42, "output_tokens": 8},
                              {"event": "sse_finish", "request_id": key, "finish_reason": "length"}, result]
                    (run_dir / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
                    pool.write(run_dir / "run.json", {"start_mono_ns": start, "cutoff_mono_ns": cutoff, "end_mono_ns": cutoff + 2,
                               "duration_s": 20, "primary_interval_s": [0, 20], "target_concurrency": level,
                               "configured_closed_loop_lanes": level, "maximum_inflight": 1, "errors": []})
                    for event in ("pd_rendered_hash_binding", "cache_load", "pd_embedding_clone", "cache_query"):
                        raw.append({"event": event, "role": "pd", "instance": instance, "time_ns": start + 2, "request_id": key,
                                    "mm_hash": mm_hash, "same_verified_inode": True, "found": True, "payload_sha256": "wire"})
                    for timestamp, preemptions in ((start - 2, 2), (start + 3, 3), (cutoff + 1, 5)):
                        metrics.append({"role": "pd", "instance": instance, "start_ns": timestamp, "end_ns": timestamp + 1,
                            "metrics": ['vllm:num_requests_running{engine="0"} 1', 'vllm:num_requests_waiting{engine="0"} 0',
                                        f'vllm:num_preemptions_total{{engine="0"}} {preemptions}', 'vllm:kv_cache_usage_perc{engine="0"} 0.2']})
            (root / "metrics.jsonl").write_text("".join(json.dumps(r) + "\n" for r in metrics))
            trace = root / "traces/pd-1/selection-1.jsonl"; trace.parent.mkdir(parents=True)
            trace.write_text("".join(json.dumps(r) + "\n" for r in raw))
            fake_pool = SimpleNamespace(root=root, roles=[{"role": "encoder"}, *[{"role": "pd"} for _ in range(3)]], code_root=CODE, workload_id="W")
            report = pd_profile.summarize(fake_pool, {"seeds": {"e": seed}, "calibration_entities_sha256": "entities", "proxy_source_sha256": "proxy"}, {32: True, 64: True})
            primary = report["levels"][1]
            self.assertEqual(primary["qualification"]["status"], "qualified")
            self.assertEqual(primary["instances"][2]["completion_count"], 0)
            self.assertEqual(primary["instances"][0]["preemptions"], 3)
            self.assertFalse(primary["instances"][0]["backlog_observed"])

    def test_actual_policy_all_slots_and_reversed_diagnostic_block2(self):
        policy = driver.load(CODE / "plan/campaign-policy.json")
        order = driver.validate_order(policy)
        self.assertEqual(len(order), 24)
        self.assertTrue(all(r["diagnostic_position"] == "before_prediction_selected_main" for r in order if r["block"] == 2))

    def test_window_policy_rejects_legacy8192_open_manifest(self):
        policy = driver.load(CODE / "plan/campaign-policy.json")
        doc = {"phase": "calibration_open", "arrival_policy": "absolute_open_loop", "duration_s": 30,
               "primary_start_s": 0, "primary_end_s": 30, "max_inflight": 256,
               "slo": {"ttft_ms": 2000, "tpot_ms": 50, "e2e_ms": None, "ttft_clock": "planned_offer"}}
        self.assertEqual(driver.validate_window(doc, policy), "calibration_open")
        doc["max_inflight"] = 8192
        with self.assertRaises(ValueError): driver.validate_window(doc, policy)

    def test_one_second_rounding_reduces_reserve_not_science(self):
        authority = driver.load(CODE / "plan/authority.json")
        allocation = {"state": "RUNNING", "gpu_count": 4, "cpu_count": 32, "start_utc": "2026-12-04T17:00:00Z", "end_utc": "2026-12-05T02:59:59Z"}
        ledger = {"all_prior_allocations_terminal": True, "cap_reserved_gpu_hours": 40, "charged_reserved_gpu_hours": 1 / 900,
                  "remaining_reserved_gpu_hours": 40 - 1 / 900}
        result = driver.resource_deadline(authority, allocation, ledger, authority["gpu_hard_stop_utc"], authority["latest_full_budget_actual_start_utc"], 40, 36000,
                                          now=driver.epoch(allocation["start_utc"]) + 1)
        self.assertEqual(result, driver.epoch(allocation["end_utc"]))

    def test_outer_postflight_deadline_is_an_actual_admission_boundary(self):
        now = driver.epoch("2026-12-04T17:00:00Z")
        resource_end = driver.epoch("2026-12-05T03:00:00Z")
        self.assertEqual(driver.execution_end(resource_end, "2026-12-05T02:50:00Z", now=now), resource_end - 600)
        with self.assertRaises(ValueError): driver.execution_end(resource_end, "2026-12-05T03:00:01Z", now=now)
        with self.assertRaises(ValueError): driver.execution_end(resource_end, "2026-12-05T01:34:59Z", now=now)

    def test_resource_clock_counts_failed_reserved_time_and_unknown_fails_closed(self):
        authority = {"max_simultaneous_h800_gpus": 4, "max_cumulative_reserved_gpu_hours": 40,
                     "allocation_minutes_total_max": 600, "gpu_hard_stop_utc": "2026-12-05T03:30:00Z",
                     "deadline_utc": "2026-12-05T04:00:00Z", "latest_full_budget_actual_start_utc": "2026-12-04T17:30:00Z"}
        allocation = {"state": "RUNNING", "gpu_count": 4, "cpu_count": 32, "start_utc": "2026-12-04T17:00:00Z", "end_utc": "2026-12-05T03:00:00Z"}
        ledger = {"all_prior_allocations_terminal": True, "cap_reserved_gpu_hours": 40, "charged_reserved_gpu_hours": 0, "remaining_reserved_gpu_hours": 40}
        args = (authority, allocation, ledger, authority["gpu_hard_stop_utc"], authority["latest_full_budget_actual_start_utc"], 40, 36000)
        self.assertEqual(driver.resource_deadline(*args, now=driver.epoch(allocation["start_utc"]) + 1), driver.epoch(allocation["end_utc"]))
        ledger.update(charged_reserved_gpu_hours=1, remaining_reserved_gpu_hours=39)
        self.assertLess(driver.resource_deadline(*args, now=driver.epoch(allocation["start_utc"]) + 1), driver.epoch(allocation["end_utc"]))
        ledger.update(charged_reserved_gpu_hours=8, remaining_reserved_gpu_hours=32)
        with self.assertRaises(ValueError): driver.resource_deadline(*args, now=driver.epoch(allocation["start_utc"]) + 1)
        ledger["all_prior_allocations_terminal"] = False
        with self.assertRaises(ValueError): driver.resource_deadline(*args, now=driver.epoch(allocation["start_utc"]) + 1)

    def test_full_PD_window_not_drain_cohort_count(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "run.json"
            pool.write(file, {"duration_s": 20, "primary_interval_s": [0, 20], "start_mono_ns": 100,
                             "cutoff_mono_ns": 20_000_000_100, "end_mono_ns": 23_000_000_100})
            self.assertTrue(pd_profile.load_window(file))
            value = driver.load(file); value["cutoff_mono_ns"] -= 1; pool.write(file, value)
            self.assertFalse(pd_profile.load_window(file))


if __name__ == "__main__": unittest.main()
