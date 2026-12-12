"""Synthetic known-answer reducer fixtures; no model, network or GPU calls."""
import copy
import argparse
import json
from pathlib import Path
import tempfile
import unittest

import reduce_profile as r


def fixture(multi_E=False):
    start = 1_000_000_000_000
    ns = lambda s: start+round(s*1e9)
    run = {"start_mono_ns": start, "admission_cutoff_mono_ns": ns(40), "end_mono_ns": ns(41),
           "drain_deadline_mono_ns": ns(60), "primary_start_s": 5, "primary_end_s": 35,
           "duration_s": 40, "arrival_policy": "closed_loop", "max_inflight": 64,
           "offered_count": 2, "dispatch_count": 2, "terminal_count": 3,
           "slo": {"ttft_ms": 2000, "tpot_ms": 50, "e2e_ms": None}}
    ids = ["sel4-e2-batch-000000", "sel4-e2-batch-000001"]
    known = {rid: {} for rid in ids+["sel4-e2-batch-000002"]}
    events = []
    def event(kind, rid, **values):
        row = {"record_seq": len(events), "event": kind, "request_id": rid, **values}
        events.append(row)
        return row
    for i, rid in enumerate(ids):
        event("offered", rid, planned_dispatch_mono_ns=ns(6))
        event("dispatch", rid, actual_dispatch_mono_ns=ns(6), planned_dispatch_mono_ns=ns(6))
        event("sse_first_content", rid, time_ns=ns(6.3))
        event("sse_usage", rid, input_tokens=(1, 7744)[i]+64, output_tokens=8)
        event("sse_finish", rid, finish_reason="length")
        sealed = event("final_last_content", rid, time_ns=ns(6.5), last_content_mono_ns=ns(6.37),
                       content_chunk_count=8, text_sha256="c"*64)
        event("sse_done", rid, time_ns=ns(6.5))
        event("result", rid, actual_dispatch_mono_ns=ns(6), planned_dispatch_mono_ns=ns(6), done_mono_ns=ns(6.5), first_token_mono_ns=ns(6.3),
              last_token_mono_ns=ns(6.37), sse_done_mono_ns=ns(6.5), status="success", http_status=200,
              sse_done_marker=True, finish_reason="length", input_tokens=(1, 7744)[i]+64, output_tokens=8,
              text_sha256="c"*64, content_chunk_count=8,
              last_content_milestone={"record_seq": sealed["record_seq"], "sha256": r.digest(r.encoded(sealed))})
    event("result", list(known)[-1], status="not_dispatched_deadline")
    roles = {("encoder", 1): {"pool_workers": 4}, ("pd", 1): {"pool_workers": 1},
             (("encoder", 2) if multi_E else ("pd", 2)): {"pool_workers": 4 if multi_E else 1},
             ("pd", 3 if not multi_E else 2): {"pool_workers": 1}}
    light, native = [], []
    def light_event(role, name, pid, **values):
        row = {"role": role[0], "instance": role[1], "event": name, "pid": pid, "tid": pid,
               "time_ns": ns(6.2), **values}
        light.append(row)
        return row
    groups = [[0], [1]] if multi_E else [[0, 1]]
    for gi, indices in enumerate(groups):
        role = ("encoder", gi+1)
        api_pid, worker_pid = 11+20*gi, 12+20*gi
        bid, fid = f"w{worker_pid}-b1", f"w{worker_pid}-b1-f0"
        members = [{"request_id": ids[i], "image_index": 0, "modality": "image",
                    "actual_visual_tokens": (1, 7744)[i], "mm_hash": f"hash{i}"} for i in indices]
        physical = light_event(role, "physical_forward", worker_pid, forward_id=fid, call_id=fid,
            batch_id=bid, resource_id=f"worker:{role[1]}", members=members, items=len(members),
            start_ns=ns(6.02), end_ns=ns(6.2), status="completed")
        light_event(role, "worker_span", worker_pid, batch_id=bid, resource_id=f"worker:{role[1]}",
            request_ids=[ids[i] for i in indices], successful_forward_calls=1, successful_forward_items=len(indices),
            failed_forward_calls=0, auxiliary_work_calls=0, capacity=1, start_ns=ns(6.01), end_ns=ns(6.21), status="completed")
        gpu = {k: physical[k] for k in ("forward_id", "call_id", "batch_id", "resource_id", "members", "items")}
        gpu["gpu_ms"] = 100.0
        native.append({"_role": role, "stage": "worker", "pid": worker_pid, "thread": worker_pid,
                       "start_ns": ns(6.01), "end_ns": ns(6.21), "gpu_forwards": [gpu]})
        for i in indices:
            rid = ids[i]
            light_event(role, "api_span", api_pid, request_id=rid, start_ns=ns(6), end_ns=ns(6.3), status="returned")
            for name, capacity, duration in (("native_media", 4, .02), ("native_processor", 1, .02)):
                # Distinct media threads overlap; processor tasks do not overlap.
                a = 6+i*.025 if name == "native_processor" else 6
                light_event(role, name, api_pid, tid=api_pid+i+1 if name == "native_media" else api_pid+3,
                    request_id=rid, resource_id=f"{name}:{role[1]}", capacity=capacity,
                    start_ns=ns(a), end_ns=ns(a+duration), status="completed")
            light_event(role, "actual_tokens", api_pid, request_id=rid, visual_tokens=(1, 7744)[i])
            light_event(role, "cache_decision", worker_pid, request_id=rid, stage="ec_miss")
            light_event(role, "cache_query", worker_pid, mm_hash=f"hash{i}", found=False)
            metadata = {"cache_file": f"item{i}.pt", "embedding_bytes": 4096, "inode": 10+i, "device": 1}
            light_event(role, "cache_save", worker_pid, mm_hash=f"hash{i}", members=[next(m for m in members if m["request_id"] == rid)], **metadata)
            light_event(("pd", 1), "cache_allocation", 22, request_id=rid, mm_hash=f"hash{i}", num_encoder_token=(1, 7744)[i])
            light_event(("pd", 1), "pd_prompt_metadata", 22, request_id=rid, visual_tokens=(1, 7744)[i])
            light_event(("pd", 1), "cache_query", 22, mm_hash=f"hash{i}", found=True)
            light_event(("pd", 1), "cache_load", 22, mm_hash=f"hash{i}", **metadata)
            native.append({"_role": role, "stage": "tokens", "request_id": rid, "visual_tokens": (1, 7744)[i],
                           "pid": api_pid, "thread": api_pid, "start_ns": ns(6.005), "end_ns": ns(6.005)})
            native.append({"_role": role, "stage": "output_ready", "pid": api_pid, "thread": api_pid,
                           "start_ns": ns(6.23+i*.01), "end_ns": ns(6.23+i*.01)})
    return run, events, known, {rid: 8 for rid in known}, light, native, roles


class ReducerTests(unittest.TestCase):
    def account(self, data=None):
        run, events, known, outputs, light, native, roles = data or fixture()
        j = r.journal_account(run, events, known, outputs, "backlog")
        a = r.resource_account(run, j, light, native, roles, 4, {})
        return j, a

    def test_native_V1_and_heterogeneous_real_members_no_4096_constant(self):
        _, a = self.account()
        self.assertEqual(a["actual_native_V_histogram"], {"1": 1, "7744": 1})
        self.assertTrue(a["physical_forward_histograms"]["B4_multirequest_demonstrated_in_primary"])

    def test_one_whole_X_batch_and_one_GPU_FID_divided_by_two_images(self):
        _, a = self.account()
        self.assertEqual(a["normalized_lane_ms"]["worker_X"], 100)
        self.assertEqual(a["GPU_elapsed_ms_per_image"], 50)
        self.assertEqual(a["CUDA"]["unique_forward_count"], 1)

    def test_media_per_thread_union_sum_then_capacity_not_whole_pool_union(self):
        _, a = self.account()
        self.assertEqual(a["normalized_lane_ms"]["media_pool"], 5)

    def test_same_lane_independent_resources_take_max_not_average(self):
        data = fixture()
        extra = [copy.deepcopy(e) for e in data[4] if e["event"] == "native_media"]
        for e in extra:
            e["resource_id"] += ":second-resource"
            e["end_ns"] = e["start_ns"]+10_000_000
        data[4].extend(extra)
        _, a = self.account(data)
        self.assertEqual(a["normalized_lane_ms"]["media_pool"], 5)

    def test_two_Es_never_cross_instance_union_and_report_replica_assumption(self):
        _, a = self.account(fixture(multi_E=True))
        self.assertEqual(a["counts"]["encoded_images"], 2)
        self.assertEqual(a["CUDA"]["unique_forward_count"], 2)
        self.assertFalse(a["resource_means_are_per_replica_transfer_evidence"])

    def test_reserved_unoffered_tail_is_not_failed_attempt(self):
        j, _ = self.account()
        self.assertEqual(j["counts"]["actual_offered"], 2)
        self.assertEqual(j["counts"]["reserved_unoffered_tail"], 1)
        self.assertEqual(j["counts"]["terminal_status_counts"], {"success": 2})

    def test_PD_waiting_one_preserves_data_and_only_encoder_interpretation_fails(self):
        run, _, _, _, _, _, roles = fixture()
        metric = []
        for role in roles:
            for offset in (4, 6, 20, 36):
                metric.append({"role": role[0], "instance": role[1], "end_ns": run["start_mono_ns"]+offset*10**9,
                    "metrics": [f'vllm:num_requests_waiting {1 if role[0]=="pd" else 2}', 'vllm:num_requests_running 1']})
        q = r.queue_summary(metric, roles, run["start_mono_ns"]+5*10**9, run["start_mono_ns"]+35*10**9)
        self.assertEqual(q["capture_qualification"], "PASS")
        self.assertEqual(q["qualification"], "INCONCLUSIVE")
        self.assertFalse(q["global_heldout_stop"])

    def test_unbound_PD_vision_during_phase_cannot_be_called_zero(self):
        data = fixture()
        data[4].append({"event": "physical_forward", "role": "pd", "instance": 1,
                        "time_ns": data[0]["start_mono_ns"]+6*10**9, "items": 1, "members": []})
        _, a = self.account(data)
        self.assertIn("unbound_PD_vision_forward_during_phase", a["resource_integrity_issues"])

    def test_missing_ready_is_unknown_not_API_endpoint_fallback(self):
        data = fixture()
        data[5][:] = [n for n in data[5] if n["stage"] != "output_ready"]
        _, a = self.account(data)
        self.assertFalse(a["native_E_ready"]["capture_coverage_complete"])
        self.assertIsNone(a["native_E_ready"]["primary_rps"])

    def test_missing_G_is_not_zero(self):
        data = fixture()
        data[5][0]["gpu_forwards"] = None
        with self.assertRaisesRegex(r.InvalidEvidence, "CUDA_coverage"):
            self.account(data)

    def test_duplicate_G_FID_and_wrong_cache_inode_are_rejected(self):
        data = fixture()
        data[5][0]["gpu_forwards"] *= 2
        with self.assertRaises(r.InvalidEvidence):
            self.account(data)
        data = fixture()
        next(e for e in data[4] if e["event"] == "cache_load")["inode"] = 999
        with self.assertRaisesRegex(r.InvalidEvidence, "file_identity"):
            self.account(data)

    def test_failed_terminal_remains_in_attempt_cohort_and_SLO_denominator(self):
        data = fixture()
        next(e for e in data[1] if e["event"] == "result")["status"] = "failed"
        j, _ = self.account(data)
        self.assertEqual(j["counts"]["actual_offered"], 2)
        self.assertEqual(j["counts"]["terminal_status_counts"], {"failed": 1, "success": 1})
        self.assertEqual(j["SLO_reference"]["violation_or_unknown"], 1)

    def test_sealed_token_milestone_mutation_rejected(self):
        data = fixture()
        next(e for e in data[1] if e["event"] == "result")["last_token_mono_ns"] += 1
        with self.assertRaisesRegex(r.InvalidEvidence, "seal_mismatch"):
            self.account(data)

    def test_canonical_only_exact_known_parent_with_anchored_child_suffix(self):
        known = {"sel4-e2-000001"}
        self.assertEqual(r.canonical("chatcmpl-sel4-e2-000001:0:abcdef-deadbeef", known), "sel4-e2-000001")
        self.assertIsNone(r.canonical("prefix-sel4-e2-000001:0:abcdef", known))

    def test_primary_completion_window_not_arrival_cohort_or_drain(self):
        j, _ = self.account()
        self.assertEqual(j["windows"]["primary"]["seconds"], 30)
        self.assertEqual(j["windows"]["primary"]["SSE_success_DONE_count"], 2)
        self.assertAlmostEqual(j["windows"]["primary"]["SSE_success_DONE_rps"], 2/30)

    def test_declared_serial_with_overlapping_requests_is_rejected(self):
        run, events, known, outputs, *_ = fixture()
        with self.assertRaisesRegex(r.InvalidEvidence, "serial_requests_overlap"):
            r.journal_account(run, events, known, outputs, "serial")

    def test_e3_whitelist_clock_and_concurrency(self):
        run = {"duration_s": 120, "primary_start_s": 20, "primary_end_s": 100,
               "arrival_policy": "absolute_open_loop", "max_inflight": 128}
        r.validate_window(run, "e3", "heldout")
        for update in ({"duration_s": 119}, {"primary_start_s": 15}, {"max_inflight": 256}, {"arrival_policy": "closed_loop"}):
            with self.assertRaises(r.InvalidEvidence):
                r.validate_window({**run, **update}, "e3", "heldout")

    def test_e3_low_anchor_C4_rejected_high_anchor_C4_accepted(self):
        run = {"duration_s": 40, "primary_start_s": 5, "primary_end_s": 35,
               "arrival_policy": "closed_loop", "max_inflight": 4}
        r.validate_window(run, "e3", "backlog", 16384)
        with self.assertRaises(r.InvalidEvidence):
            r.validate_window(run, "e3", "backlog", 1024)
        with self.assertRaises(r.InvalidEvidence):
            r.validate_window(run, "e3", "backlog", None)
        self.assertEqual(r.window_contract("e2", "heldout"), (90, 15, 75, "closed_loop", 64))

    def test_e3_settings_require_external_frozen_SHA_and_no_tiny_KV(self):
        s = {"model": "Qwen/Qwen3.5-9B", "revision": "a"*40, "kv_bytes": None,
             "pd_gpu_memory_utilization": .85, "chunk_tokens": 4096,
             "max_model_len": 32768, "mm_processor_kwargs": {}}
        r.validate_settings(s, "e3", r.digest(r.encoded(s)))
        for expected in (None, "b"*64):
            with self.assertRaises(r.InvalidEvidence):
                r.validate_settings(s, "e3", expected)
        changed = {**s, "kv_bytes": 1024}
        with self.assertRaises(r.InvalidEvidence):
            r.validate_settings(changed, "e3", r.digest(r.encoded(changed)))

    def test_open_unoffered_arrivals_are_not_a_free_reserved_tail(self):
        run, events, known, outputs, *_ = fixture()
        run.update(arrival_policy="absolute_open_loop", duration_s=120, primary_start_s=20, primary_end_s=100,
                   admission_cutoff_mono_ns=run["start_mono_ns"]+120*10**9,
                   end_mono_ns=run["start_mono_ns"]+121*10**9)
        for i, row in enumerate(known.values()):row["offset_ns"] = (6 if i < 2 else 30)*10**9
        j = r.journal_account(run, events, known, outputs, "heldout")
        self.assertEqual(j["counts"]["reserved_unoffered_tail"], 0)
        self.assertEqual(j["counts"]["unoffered_frozen_open_arrivals"], 1)
        self.assertEqual(j["SLO_reference"]["primary_arrival_cohort_n"], 1)
        self.assertEqual(j["SLO_reference"]["violation_or_unknown"], 1)

    def test_missing_HCR_native_stages_stay_null_not_zero(self):
        _, a = self.account()
        self.assertFalse(a["H_C_R_availability"]["H"]["available"])
        self.assertIsNone(a["H_C_R_availability"]["H"]["aggregate_thread_union_ms"])

    def test_three_E_role_map_with_idle_instance_is_explicit(self):
        data = fixture(multi_E=True)
        data[6].pop(("pd", 2))
        data[6]["encoder", 3] = {"pool_workers": 4}
        _, a = self.account(data)
        self.assertEqual(a["traffic_by_role"]["encoded_images_per_E"], {"1": 1, "2": 1, "3": 0})

    def test_missing_one_request_processor_cannot_bias_per_image_mean(self):
        data = fixture()
        data[4][:] = [e for e in data[4] if not (e["event"] == "native_processor" and e.get("request_id", "").endswith("000001"))]
        with self.assertRaisesRegex(r.InvalidEvidence, "role_coverage"):
            self.account(data)

    def test_CPU_span_outside_own_API_is_not_a_valid_demand_sample(self):
        data = fixture()
        next(e for e in data[4] if e["event"] == "native_media")["end_ns"] += 10**9
        with self.assertRaisesRegex(r.InvalidEvidence, "M_P_span_outside"):
            self.account(data)

    def test_executing_an_unoffered_reserved_slot_is_rejected(self):
        data = fixture()
        e = next(e for e in data[4] if e["event"] == "physical_forward")
        e["members"][0]["request_id"] = list(data[2])[-1]
        with self.assertRaisesRegex(r.InvalidEvidence, "unoffered_reserved"):
            self.account(data)


def file_fixture(base):
    """Write only a task-local synthetic file tree, no real dataset/runtime."""
    run, events, known, outputs, light, native, roles = fixture(multi_E=True)
    run.update(duration_s=90, primary_start_s=15, primary_end_s=75,
               admission_cutoff_mono_ns=run["start_mono_ns"]+90*10**9,
               end_mono_ns=run["start_mono_ns"]+91*10**9,
               drain_deadline_mono_ns=run["start_mono_ns"]+105*10**9,
               status="completed", worker_exception_types=[], phase="service", workload_id="synthetic_fixture", block=1, load_id="service")
    dep, prep = base/"dep", base/"inputs"
    for p in (dep/"service", prep/"images", dep/"configs", base/"qualification"):
        p.mkdir(parents=True)
    code = Path(__file__).resolve().parents[1]
    def raw(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    def doc(path, value):raw(path, r.encoded(value))
    def sha(path):return r.digest(path.read_bytes())
    entities = []
    for i in range(2):
        image = b"\xff\xd8\xffsynthetic-"+str(i).encode()
        raw(prep/f"images/{i}.jpg", image)
        e = {"entity_id": f"e{i}", "workload_id": "synthetic_fixture", "image_mime_type": "image/jpeg",
             "image_relative_path": f"images/{i}.jpg", "image_sha256": r.digest(image),
             "requested_visual_tokens": (1, 7744)[i], "prompt": "synthetic fixture",
             "generation": {"model": "synthetic/model", "max_tokens": 8, "stream": True, "ignore_eos": True,
                            "temperature": 0, "stream_options": {"include_usage": True}}}
        entities.append(e)
    # Same canonical body recipe; the reducer imports and rehashes the actual
    # frozen wire builder independently when analyzing this file fixture.
    def body(e):
        import base64
        im = (prep/e["image_relative_path"]).read_bytes()
        return r.encoded({**e["generation"], "messages": [{"role": "user", "content": [{"type": "text", "text": e["prompt"]},
              {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,"+base64.b64encode(im).decode()}}]}]})
    schedule = []
    for i, rid in enumerate(known):
        e = entities[i % 2]
        schedule.append({"index": i, "request_id": rid, "offset_ns": 0, "entity_id": e["entity_id"], "payload_sha256": r.digest(body(e))})
    raw(prep/"entities.jsonl", b"\n".join(r.encoded(e) for e in entities)+b"\n")
    raw(prep/"schedule.jsonl", b"\n".join(r.encoded(e) for e in schedule)+b"\n")
    manifest = {k: run[k] for k in ("arrival_policy", "duration_s", "primary_start_s", "primary_end_s", "max_inflight", "phase", "workload_id", "block", "load_id")}
    manifest.update(entities_file="entities.jsonl", schedule_file="schedule.jsonl", entities_sha256=sha(prep/"entities.jsonl"), schedule_sha256=sha(prep/"schedule.jsonl"))
    doc(prep/"manifest.json", manifest)
    doc(prep/"prepared-manifest.json", {"files": [{"path": p.relative_to(prep).as_posix(), "sha256": sha(p), "bytes": p.stat().st_size}
                                                for p in sorted(prep.rglob("*")) if p.is_file()]})
    smap = {q["request_id"]: q for q in schedule}
    for event in events:
        if event["event"] in ("offered", "dispatch", "result"):
            event.update({k: smap[event["request_id"]][k] for k in ("entity_id", "payload_sha256")})
            if event["event"] == "dispatch":event["executed_payload_sha256"] = event["payload_sha256"]
    raw(dep/"service/events.jsonl", b"\n".join(r.encoded(e) for e in events)+b"\n")
    run.update(events_sha256=sha(dep/"service/events.jsonl"), source_sha256={"manifest": sha(prep/"manifest.json"),
        "entities": sha(prep/"entities.jsonl"), "schedule": sha(prep/"schedule.jsonl"),
        "client": sha(code/"patch/harness/client_v2.py"), "wire": sha(code/"patch/harness/wire_v2.py")})
    doc(dep/"service/run.json", run)
    state = {"encoders": 2, "pd": 2, "encoder_max_seqs": 4, "execution": "completed", "deployment_id": "synthetic",
             "finished_mono_ns": run["end_mono_ns"]+10**9,
             **{k: True for k in ("children_reaped", "allocated_gpus_idle", "ec_directory_removed", "metrics_collector_stopped")}}
    doc(dep/"status.json", state)
    doc(dep/"deployment-config.json", {"settings": {"model": "synthetic/model", "revision": "a"*40,
        "kv_bytes": 8589934592, "chunk_tokens": 512, "max_model_len": 16384,
        "mm_processor_kwargs": {"min_pixels": 784, "max_pixels": 6071296}}})
    doc(base/"qualification/runtime.json", {"audit_verdict": "PASS", "scope": "synthetic fixture only"})
    q = {"audit_verdict": "PASS", "config_sha256": sha(dep/"deployment-config.json"), "capture_contract": {"schema": r.SCHEMA},
         "source_sha256": {"client": sha(code/"patch/harness/client_v2.py"), "lightweight_hook": sha(code/"patch/harness/runtime_hook.py")},
         "runtime_qualification_sha256": sha(base/"qualification/runtime.json"), "roles": []}
    pidmap = {("encoder", 1): [11, 12], ("encoder", 2): [31, 32], ("pd", 1): [22], ("pd", 2): [42]}
    for role in roles:
        name = f"{role[0]}-{role[1]}"
        cfg = {"role": role[0], "instance": role[1], "encoder_max_seqs": 4, "mode": "on" if role[0]=="encoder" else "off",
               "pool_workers": 4 if role[0]=="encoder" else 1, "auxiliary_work_calls": 0, "native_profile_enabled": role[0]=="encoder"}
        doc(dep/f"configs/{name}.json", cfg)
        identity = {**cfg, "config_file": f"configs/{name}.json", "config_sha256": sha(dep/f"configs/{name}.json"), "observed_pids": pidmap[role]}
        q["roles"].append(identity)
        selected = [e for e in light if (e["role"], e["instance"]) == role]
        selected += [{"event": "runtime_ready", "pid": pid, "role": role[0], "instance": role[1], "native_profile_enabled": cfg["native_profile_enabled"],
                      "hook_source_sha256": q["source_sha256"]["lightweight_hook"]} for pid in pidmap[role]]
        for e in selected:e.update(schema=r.SCHEMA, deployment_id="synthetic", config_sha256=identity["config_sha256"], mode=cfg["mode"])
        raw(dep/f"traces/{name}/events.jsonl", b"\n".join(r.encoded(e) for e in selected)+b"\n")
        selected_n = [{k:v for k,v in e.items() if k != "_role"} for e in native if e["_role"] == role]
        if selected_n:raw(dep/f"epd-profile/{name}/events.jsonl", b"\n".join(r.encoded(e) for e in selected_n)+b"\n")
    doc(dep/"source-qualification.json", q)
    metric = []
    for role in roles:
        for t in (14, 16, 30, 76):
            metric.append({"role": role[0], "instance": role[1], "end_ns": run["start_mono_ns"]+t*10**9,
                           "metrics": ["vllm:num_requests_waiting 1", "vllm:num_requests_running 1"]})
    raw(dep/"metrics.jsonl", b"\n".join(r.encoded(e) for e in metric)+b"\n")
    return argparse.Namespace(deployment=dep, run_dir=dep/"service", inputs=prep, manifest=prep/"manifest.json", phase="heldout",
                              expected_v=None, code_root=code, runtime_qualification=base/"qualification/runtime.json")


class FileTests(unittest.TestCase):
    def token_log(self, base, args):
        entities = [json.loads(x) for x in (args.inputs/"entities.jsonl").read_bytes().splitlines()]
        schedule = [json.loads(x) for x in (args.inputs/"schedule.jsonl").read_bytes().splitlines()]
        by_entity = {e["entity_id"]: e for e in entities}
        features = {q["entity_id"]: {"visual_tokens": by_entity[q["entity_id"]]["requested_visual_tokens"],
                    "image_sha256": by_entity[q["entity_id"]]["image_sha256"], "payload_sha256": q["payload_sha256"], "error": None} for q in schedule}
        path = base/"features/features.json"
        path.parent.mkdir()
        value = {"kind": "CPU_processor_traffic_feature_log", "actual_native_V_populated": False, "GPU_calls": 0,
                 "prepared_manifest_sha256": r.digest((args.inputs/"prepared-manifest.json").read_bytes()),
                 "entities_sha256": r.digest((args.inputs/"entities.jsonl").read_bytes()), "entities": features}
        path.write_bytes(r.encoded(value))
        args.token_log = path
        return path, value

    def test_CPU_token_log_hash_and_frozen_target_must_match(self):
        owner = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=owner) as temp:
            base = Path(temp)
            args = file_fixture(base)
            path, value = self.token_log(base, args)
            out = r.analyze(args)
            self.assertEqual(out["expected_V_source"], "CPU_processor_traffic_feature_log")
            self.assertEqual(out["token_log_sha256"], r.digest(path.read_bytes()))
            value["entities"]["e0"]["payload_sha256"] = "b"*64
            path.write_bytes(r.encoded(value))
            with self.assertRaisesRegex(r.InvalidEvidence, "token_log_image_or_body"):
                r.analyze(args)

    def test_token_log_binds_static_manifest_not_dynamic_inventory(self):
        owner = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=owner) as temp:
            base = Path(temp)
            args = file_fixture(base)
            self.token_log(base, args)
            path = args.inputs/"runtime-inputs-manifest.json"
            value = {"files": [{"path": p.relative_to(args.inputs).as_posix(), "sha256": r.digest(p.read_bytes()), "bytes": p.stat().st_size}
                               for p in sorted(args.inputs.rglob("*")) if p.is_file()]}
            path.write_bytes(r.encoded(value))
            args.input_inventory = path
            args.expected_inputs_sha256 = r.digest(path.read_bytes())
            out = r.analyze(args)
            self.assertNotEqual(out["static_inputs_sha256"], out["input_inventory_sha256"])
            self.assertEqual(out["qualification"]["source_capture_protocol"], "PASS")

    def test_full_file_source_wire_role_closure_and_PD_waiting_is_separate(self):
        owner = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=owner) as temp:
            base = Path(temp).resolve()
            self.assertTrue(base.is_relative_to(owner))
            args = file_fixture(base)
            out = r.analyze(args)
            self.assertEqual(out["qualification"]["source_capture_protocol"], "PASS")
            self.assertEqual(out["encoder_only_interpretation"]["qualification"], "INCONCLUSIVE")
            self.assertFalse(out["qualification"]["calibration_fit_eligible"])
            self.assertEqual(out["counts"]["encoded_images"], 2)
            (args.inputs/"images/0.jpg").write_bytes(b"changed-image")
            with self.assertRaisesRegex(r.InvalidEvidence, "inventory_leaf"):
                r.analyze(args)

    def test_wrong_manifest_clock_is_not_adapted_to_actual_capture(self):
        owner = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=owner) as temp:
            args = file_fixture(Path(temp))
            value = json.loads(args.manifest.read_bytes())
            value["primary_start_s"] = 14
            args.manifest.write_bytes(r.encoded(value))
            with self.assertRaisesRegex(r.InvalidEvidence, "clock_identity"):
                r.analyze(args)

    def test_missing_GPU_preserves_validated_all_attempt_counts_and_response(self):
        owner = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=owner) as temp:
            args = file_fixture(Path(temp))
            for path in (args.deployment/"epd-profile").rglob("*.jsonl"):
                rows = [json.loads(x) for x in path.read_bytes().splitlines()]
                for row in rows:
                    if row.get("stage") == "worker":row["gpu_forwards"] = None
                path.write_bytes(b"\n".join(r.encoded(x) for x in rows)+b"\n")
            out = r.analyze(args)
            self.assertEqual(out["qualification"]["source_capture_protocol"], "INCONCLUSIVE")
            self.assertEqual(out["counts"]["actual_offered"], 2)
            self.assertEqual(out["completion_windows"]["full"]["SSE_fixed_output_DONE_count"], 2)
            self.assertIsNone(out["GPU_elapsed_ms_per_image"])


if __name__ == "__main__":
    unittest.main()
