"""Reduce raw short profiles only; never read service/isolated validation directories.

Hook schema: ../hook_implementation/TRACE_SCHEMA.md. Native profile is kept
independent of client lifecycle, and both byte identities are retained.
"""
from __future__ import annotations

from collections import defaultdict
import json
from pathlib import Path
import re
from statistics import fmean

from predictor import RULE, finite, integer, sha


def canonical_id(value):
    if not isinstance(value,str):
        raise ValueError("missing request identity")
    value=value.removeprefix("chatcmpl-")
    if not value.startswith("mech3-"):return value
    match=re.fullmatch(r"(mech3-[A-Za-z0-9_-]+-[0-9]+-[0-9]{6})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?",value)
    if match is None:raise ValueError("scientific request ID outside anchored proxy/engine suffix contract")
    return match.group(1)


def load_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def interval_union_ns(events):
    """Union within each serial instance, then sum across distinct instances."""
    groups=defaultdict(list)
    for event in events:
        a,b=event["start_ns"],event["end_ns"]
        if type(a) is not int or type(b) is not int or b<a:
            raise ValueError("invalid ownership interval")
        instance=(event.get("pid"),event.get("tid",event.get("thread")))
        if None in instance:raise ValueError("resource instance identity missing")
        groups[instance].append((a,b))
    total=0
    for intervals in groups.values():
        end=None
        for a,b in sorted(intervals):
            total+=max(0,b-max(a,end if end is not None else a))
            end=max(b,end if end is not None else b)
    return total


def one(rows,description):
    if len(rows)!=1:raise ValueError(f"expected exactly one {description}, found {len(rows)}")
    return rows[0]


def good(event):
    return event.get("status") in ("success","completed","returned")


def contains(parent,event):
    return parent["start_ns"]<=event.get("start_ns",-1)<=event.get("end_ns",-1)<=parent["end_ns"]


def reduce_cell(root,cell,placement,pool):
    root=Path(root)
    # Explicit allowlist. No glob of service result trees or validation outcomes.
    hook_files=sorted((root/"traces").glob("*.jsonl"))
    native_files=sorted((root/"epd-profile").glob("*.jsonl"))
    if not hook_files or not native_files:raise ValueError("hook/native short-profile captures missing")
    hooks=[e for p in hook_files for e in load_lines(p)]
    native=[e for p in native_files for e in load_lines(p)]
    source_paths=list(hook_files)+list(native_files)
    audit_path=root/"ec-audit.jsonl"
    ec=load_lines(audit_path) if audit_path.exists() else []
    if audit_path.exists():source_paths.append(audit_path)
    for event in hooks:
        if event.get("schema")!="epd-mechanism-v1":raise ValueError("unknown hook schema")
        if event.get("case")!=placement or event.get("pool_workers")!=pool:raise ValueError("mixed treatment trace")
        if event.get("phase") in ("service","isolated"):raise ValueError("validation hook phases forbidden in short-profile directory")
    by_request=defaultdict(list)
    for event in hooks:
        ids=event.get("request_ids") or ([event["request"]] if event.get("request") else [])
        for request in ids:by_request[canonical_id(request)].append(event)
    native_by_request=defaultdict(list)
    for event in native:
        ids=event.get("request_ids") or ([event["request_id"]] if event.get("request_id") else [])
        for request in ids:native_by_request[canonical_id(request)].append(event)
    ec_by_request=defaultdict(list)
    for event in ec:
        if event.get("request"):ec_by_request[canonical_id(event["request"])].append(event)
    anchors=[];runs=[];problems=[];sample_ids=set()
    for tokens in RULE["calibration_visual_tokens"]:
        samples=[];errors=[];statuses={}
        serial_dir=root/f"profile-serial-{tokens}"
        backlog_dir=root/f"profile-backlog-{tokens}"
        for path in (serial_dir/"run.json",serial_dir/"events.jsonl",backlog_dir/"run.json",backlog_dir/"events.jsonl"):
            if not path.exists():raise ValueError(f"required short-profile file missing: {path.name}")
            source_paths.append(path)
        sr=json.loads((serial_dir/"run.json").read_text())
        br=json.loads((backlog_dir/"run.json").read_text())
        if sr.get("phase") in ("service","isolated") or br.get("phase") in ("service","isolated"):
            raise ValueError("validation phase supplied as calibration")
        if sr.get("status")!="completed":errors.append("serial_client_incomplete")
        if sr.get("concurrency")!=1 or br.get("concurrency")!=32:errors.append("profile_concurrency_mismatch")
        if sr.get("requested_visual_tokens")!=tokens or br.get("requested_visual_tokens")!=tokens:errors.append("requested_anchor_mismatch")
        if br.get("duration_s")!=20:errors.append("backlog_duration_not_20_seconds")
        runs.extend([sr,br])
        se=load_lines(serial_dir/"events.jsonl")
        dispatch=[e for e in se if e.get("event")=="dispatch"]
        terminal=[e for e in se if e.get("event") in ("result","not_dispatched")]
        resultmap={e["request_id"]:e for e in terminal}
        if len(dispatch)!=24 or len(terminal)!=24 or len(resultmap)!=24:errors.append("serial_24_complete_requests_required")
        for event in terminal:statuses[event.get("status","unknown")]=statuses.get(event.get("status","unknown"),0)+1
        for request in dispatch:
            rid=request["request_id"]
            try:
                if rid in sample_ids:raise ValueError("duplicate calibration request id")
                sample_ids.add(rid)
                result=resultmap[rid]
                if result.get("status")!="success" or result.get("finish_reason") not in ("stop","length"):
                    raise ValueError("serial request did not successfully finish")
                if result.get("output_tokens")!=8 or result.get("usage_known") is not True:raise ValueError("serial output/usage mismatch")
                events=by_request[rid]
                if any(e["event"]=="guard_failure" for e in events):raise ValueError("hook guard failure")
                api=one([e for e in events if e["event"]=="api_span"],"encoder API span")
                if not good(api):raise ValueError("encoder API failed")
                worker=one([e for e in events if e["event"]=="worker_span"],"logical worker span")
                if not good(worker) or worker.get("successful_forward_items")!=1 or worker.get("successful_forward_calls")!=1 or worker.get("failed_forward_calls")!=0:
                    raise ValueError("physical forward/item conservation failed")
                forwards=[e for e in events if e["event"]=="physical_forward"]
                if sum(e.get("items",0) for e in forwards if good(e))!=1:raise ValueError("successful physical forward item mismatch")
                media=[e for e in events if e["event"]=="native_media"]
                if len(media)!=1 or not good(media[0]):raise ValueError("one successful native media event required")
                work=[e for e in events if e["event"]=="cpu_work"]
                if len(work)!=(0 if placement=="N" else 1):raise ValueError("auxiliary operation count mismatch")
                for w in work:
                    if not good(w) or w.get("completed_repeats")!=w.get("repeats"):raise ValueError("auxiliary operation incomplete")
                    if w.get("placement")!=("front_pool" if placement=="P" else "worker"):raise ValueError("auxiliary work placement mismatch")
                    if placement=="X" and not contains(worker,w):raise ValueError("X work not inside owning worker span")
                ne=native_by_request[rid]
                native_worker=one([e for e in ne if e.get("stage")=="worker"],"native CUDA-measured worker")
                gpu=finite(native_worker.get("gpu_ms"),positive=True)
                token_event=one([e for e in ne if e.get("stage")=="tokens"],"actual visual-token event")
                if token_event.get("visual_tokens")!=tokens:raise ValueError("actual visual tokens differ from frozen anchor")
                # Native processor has no request ID; serial API containment is unambiguous.
                processors=[e for e in native if e.get("stage")=="processor" and contains(api,e)]
                if len(processors)!=1:raise ValueError("one serial native processor span required")
                ready=one([e for e in native if e.get("stage")=="output_ready" and contains(api,e)],"durable encoder output boundary")
                if ready["start_ns"]<worker["end_ns"]:raise ValueError("encoder ready before logical worker release")
                resource={"media_pool":interval_union_ns(media+([work[0]] if placement=="P" else []))/1e6,
                          "processor_slot":interval_union_ns(processors)/1e6,
                          "worker_slot":interval_union_ns([worker])/1e6,"gpu":gpu}
                if gpu>resource["worker_slot"]+1e-7:raise ValueError("GPU exceeds worker ownership")
                cache=ec_by_request.get(rid,[])
                if any(e.get("stage")=="ec_hit" for e in cache):raise ValueError("EC cache hit in calibration")
                samples.append({"request_id":rid,"resource_ms":resource,"serial_e_ms":(ready["start_ns"]-api["start_ns"])/1e6,
                    "api_elapsed_ms":(api["end_ns"]-api["start_ns"])/1e6,
                    "thread_cpu_ms":{"native_media":sum(finite(e["thread_cpu_ns"]) for e in media)/1e6,
                                     "auxiliary":sum(finite(e["thread_cpu_ns"]) for e in work)/1e6},
                    "visual_tokens":tokens,"payload_sha256":request.get("executed_payload_sha256"),"image_sha256":request.get("image_sha256")})
            except (KeyError,ValueError,TypeError) as exc:
                errors.append(f"{rid}: {exc}")
        be=load_lines(backlog_dir/"events.jsonl")
        bresults=[e for e in be if e.get("event") in ("result","not_dispatched")]
        start=integer(br["start_mono_ns"]);end=start+20_000_000_000
        count=sum(e.get("status")=="success" and type(e.get("done_mono_ns")) is int and start<=e["done_mono_ns"]<end for e in bresults)
        bdispatch=[e for e in be if e.get("event")=="dispatch"]
        berrors=[]
        if br.get("status")!="completed" or br.get("end_mono_ns",0)<end:berrors.append("short_capture_incomplete")
        if len(bdispatch)!=len(bresults) or len({e["request_id"] for e in bresults})!=len(bresults):berrors.append("backlog_request_terminal_conservation")
        if any(e.get("status")!="success" for e in bresults):berrors.append("backlog_unsuccessful_requests")
        if any(e.get("output_tokens")!=8 or e.get("usage_known") is not True for e in bresults):berrors.append("backlog_usage_or_output_mismatch")
        bids={e["request_id"] for e in bdispatch}
        if any(e.get("finish_reason") not in ("stop","length") for e in bresults):berrors.append("backlog_invalid_finish_reason")
        if any(e.get("event")=="guard_failure" for rid in bids for e in by_request[rid]):berrors.append("backlog_hook_guard_failure")
        # This is a calibration qualification, not a service-outcome reader.
        # Every admitted short-profile request, including drain, remains audited.
        for rid in sorted(bids):
            try:
                events=by_request[rid];ne=native_by_request[rid]
                api=one([e for e in events if e["event"]=="api_span"],"backlog encoder API span")
                worker=one([e for e in events if e["event"]=="worker_span"],"backlog logical worker")
                if not good(api) or not good(worker):raise ValueError("failed encoder span")
                if worker.get("successful_forward_items")!=1 or worker.get("successful_forward_calls")!=1 or worker.get("failed_forward_calls")!=0:
                    raise ValueError("backlog physical item conservation")
                if sum(e.get("items",0) for e in events if e["event"]=="physical_forward" and good(e))!=1:raise ValueError("backlog forward count")
                tok=one([e for e in ne if e.get("stage")=="tokens"],"backlog actual V")
                if tok.get("visual_tokens")!=tokens:raise ValueError("backlog actual V mismatch")
                work=[e for e in events if e["event"]=="cpu_work"]
                if len(work)!=(0 if placement=="N" else 1):raise ValueError("backlog auxiliary call count")
                if any(not good(w) or w.get("completed_repeats")!=w.get("repeats") for w in work):raise ValueError("backlog auxiliary incomplete")
                if placement=="X" and any(not contains(worker,w) for w in work):raise ValueError("backlog X outside owning slot")
                if any(e.get("stage")=="ec_hit" for e in ec_by_request[rid]):raise ValueError("backlog EC hit")
            except (KeyError,ValueError,TypeError) as exc:berrors.append(f"{rid}: {exc}")
        if not count:berrors.append("no_in_window_completion")
        anchor={"visual_tokens":tokens,"serial_n":len(samples),"status":"qualified" if not errors else "ineligible",
                "status_counts":statuses,"errors":errors,"samples":samples,
                "backlog":{"completion_count":count,"measurement_duration_s":20,"completion_rps":count/20,
                    "status":"qualified" if not berrors else "ineligible","errors":berrors,
                    "window_start_mono_ns":start,"window_end_mono_ns":end,"window_convention":"[start,start+20s)",
                    "all_terminal_count_including_drain":len(bresults),"concurrency":32,
                    "qualification_scope":"Client conservation plus request-bound actual V, forward/item, work ownership and cache-hit guards. Full cache-miss/queue/PD/source/observer qualification remains external."}}
        if samples:
            anchor["resource_ms"]={r:fmean(s["resource_ms"][r] for s in samples) for r in samples[0]["resource_ms"]}
            anchor["serial_e_ms"]=fmean(s["serial_e_ms"] for s in samples)
        anchors.append(anchor)
        problems.extend(errors+berrors)
    configs=sorted({e["config_sha256"] for e in hooks})
    fixtures=sorted({e["fixture_sha256"] for e in hooks})
    if len(configs)!=1 or len(fixtures)!=1:raise ValueError("mixed immutable hook configuration/fixture")
    source_files=[{"path":p.relative_to(root).as_posix(),"sha256":sha(p.read_bytes())} for p in source_paths]
    return {"schema_version":1,"phase":"short_profile","case_id":cell,"placement":placement,"pool_workers":pool,
            "resources":{"media_pool":{"capacity":pool,"ownership":"native data-URL decode plus P work, per-instance interval union"},
                         "processor_slot":{"capacity":1,"ownership":"source-qualified serial MM processor executor"},
                         "worker_slot":{"capacity":1,"ownership":"whole logical E worker envelope, including X auxiliary work"},
                         "gpu":{"capacity":1,"ownership":"CUDA event duration nested inside worker; no extra addition"}},
            "identities":{"config_sha256":configs[0],"fixture_sha256":fixtures[0],
                "input_manifest_sha256":sorted({r["input_manifest_sha256"] for r in runs}),
                "client_source_sha256":sorted({r["source_sha256"] for r in runs}),
                "generation":runs[0]["generation"],"runtime_identity_scope":"Hook config/source/outer campaign manifest supplies checkpoint+runtime pins; see source_files."},
            "source_files":source_files,"anchors":anchors,"qualification_problems":problems,
            "scientific_qualification":"INCONCLUSIVE_UNTIL_INDEPENDENT_RUNTIME_CACHE_QUEUE_PD_OBSERVER_AUDIT",
            "scope":"Strict-serial per-request resource demands; transfer to backlog is an explicit assumption. Native thread CPU is not invented as a total-machine CPU capacity.",
            "selected_input_scope":"Only profile-serial/backlog at three frozen anchors plus common hook/native/audit logs; no service lifecycle read."}
