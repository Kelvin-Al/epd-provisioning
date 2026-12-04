"""Continuous, read-only bottleneck diagnostics; never a new performance gate."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import fmean


def integer(value):
    return type(value) is int and value >= 0


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def stats(values):
    values = sorted(value for value in values if finite(value))
    def quantile(p):
        if not values: return None
        at = (len(values)-1)*p; left = math.floor(at); right = math.ceil(at)
        return values[left]+(values[right]-values[left])*(at-left)
    return {"count":len(values), "mean":fmean(values) if values else None,
            "minimum":min(values) if values else None, "maximum":max(values) if values else None,
            "p50":quantile(.5), "p90":quantile(.9), "p99":quantile(.99)}


def union(intervals):
    merged = []
    for a,b in sorted(intervals):
        if b <= a: continue
        if merged and a <= merged[-1][1]: merged[-1][1] = max(b,merged[-1][1])
        else: merged.append([a,b])
    return merged


def area(intervals):
    return sum(b-a for a,b in union(intervals))


def clip(row, lo, hi):
    a,b = row.get("start_ns"),row.get("end_ns")
    return (max(a,lo),min(b,hi)) if integer(a) and integer(b) and a <= b and a < hi and b > lo else None


def occupancy(rows, lo, hi):
    groups = defaultdict(list); invalid=0
    for row in rows:
        span = clip(row,lo,hi)
        if not integer(row.get("pid")) or not integer(row.get("tid",row.get("thread"))):
            invalid+=1; continue
        if span: groups[(row["pid"],row.get("tid",row.get("thread")))].append(span)
    intervals=[interval for values in groups.values() for interval in union(values)]
    changes=[]
    for a,b in intervals: changes.extend([(a,1),(b,-1)])
    active=peak=0
    for _,delta in sorted(changes,key=lambda item:(item[0],item[1])):
        active+=delta;peak=max(peak,active)
    width=hi-lo
    owned=sum(b-a for a,b in intervals)
    return {"observed_serial_instances":len(groups),"sum_per_instance_union_seconds":owned/1e9,
            "mean_effective_concurrency":owned/width,"peak_observed_concurrency":peak,
            "any_owner_active_fraction":area(intervals)/width,"invalid_instance_records":invalid,
            "per_instance":[{"pid":pid,"tid":tid,"union_seconds":area(values)/1e9,
                             "owned_fraction":area(values)/width} for (pid,tid),values in sorted(groups.items())]}


METRIC = re.compile(r'^([A-Za-z_:][A-Za-z0-9_:]*)(?:\{(.*)\})?\s+(\S+)(?:\s+\S+)?$')
LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')


def parse_metrics(lines):
    gauges=defaultdict(list);success=defaultdict(float);preempt=defaultdict(float);bad=0
    for line in lines:
        if not isinstance(line,str):bad+=1;continue
        match=METRIC.fullmatch(line)
        if not match: bad+=1;continue
        name,labels,value=match.groups()
        try: value=float(value)
        except ValueError: bad+=1;continue
        if not math.isfinite(value):bad+=1;continue
        try:pairs={key:json.loads('"'+value+'"') for key,value in LABEL.findall(labels or "")}
        except ValueError:bad+=1;continue
        if name.endswith("num_requests_waiting"): gauges["waiting"].append(value)
        elif name.endswith("num_requests_running"): gauges["running"].append(value)
        elif name.endswith("kv_cache_usage_perc"): gauges["kv_cache_usage"].append(value)
        elif name.endswith("request_success_total"):
            reason=pairs.get("finished_reason",pairs.get("finish_reason"))
            success[reason if reason is not None else "UNKNOWN"]+=value
        elif "num_preemptions" in name: preempt[name]+=value
    out={key:sum(values) for key,values in gauges.items()}
    out["success_by_reason"]=dict(success);out["preemption_series"]=dict(preempt);out["malformed_metric_lines"]=bad
    if success and "UNKNOWN" not in success:
        out["successful_counter"]=sum(value for reason,value in success.items() if reason in ("stop","length"))
    if preempt:out["preemption_counter"]=sum(preempt.values())
    return out


def counter_bounds(samples, field, lo, hi):
    known=[row for row in samples if finite(row["parsed"].get(field))]
    values=[row["parsed"][field] for row in known]
    resets=sum(b<a for a,b in zip(values,values[1:]))
    def before(t):return next((row for row in reversed(known) if row["end_ns"]<=t),None)
    def after(t):return next((row for row in known if row["start_ns"]>=t),None)
    a,b,c,d=before(lo),after(lo),before(hi),after(hi)
    result={"status":"INCONCLUSIVE","observed_counter_resets":resets,"endpoint_brackets_present":all(x is not None for x in (a,b,c,d)),
            "lower_delta":None,"upper_delta":None,"rate_lower_rps":None,"rate_upper_rps":None}
    if resets or any(value<0 for value in values) or not all(x is not None for x in (a,b,c,d)):return result
    lower=max(0,c["parsed"][field]-b["parsed"][field]);upper=d["parsed"][field]-a["parsed"][field]
    if upper<lower:return result
    result.update(status="observed_conservative_bounds",lower_delta=lower,upper_delta=upper,
                  rate_lower_rps=lower*1e9/(hi-lo),rate_upper_rps=upper*1e9/(hi-lo))
    return result


class Capture:
    def __init__(self,base):self.hashes={};self.missing=[];self.issues=[];self.base=Path(base).resolve();self.external=[]
    def read(self,path,label,lines=False,optional=False):
        if not path.exists():
            if not optional:self.missing.append(label)
            return [] if lines else None
        raw=path.read_bytes()
        try:key=path.resolve().relative_to(self.base).as_posix()
        except ValueError:key=label;self.external.append(label)
        self.hashes[key]=hashlib.sha256(raw).hexdigest()
        try:
            if not lines:return json.loads(raw)
            out=[]
            for i,line in enumerate(raw.decode("utf-8-sig").splitlines()):
                if not line.strip():continue
                try:
                    row=json.loads(line)
                    if not isinstance(row,dict):raise ValueError()
                    out.append(row)
                except (ValueError,TypeError):self.issues.append(f"{label}:malformed_record:{i+1}")
            return out
        except (ValueError,UnicodeError):self.issues.append(label+":malformed_json");return [] if lines else None


def request_mapper(run, keys):
    prefix=run["request_id_prefix"]
    pattern=re.compile(re.escape(prefix)+r'(\d{6,})(?::0:([0-9a-f]{6}))?(?:-[0-9a-f]{8})?')
    def identify(value):
        if not isinstance(value,str):return None
        match=pattern.fullmatch(value.removeprefix("chatcmpl-"))
        parent=prefix+f"{int(match[1]):06d}" if match else None
        if parent not in keys:return None
        return parent, parent+(":0:"+match[2] if match[2] else "")
    return identify


def endpoint_chains(hooks, identify):
    per=defaultdict(lambda:defaultdict(list))
    for row in hooks:
        for name in row.get("request_ids",[row.get("request")]):
            key=identify(name)
            if key:per[key][row.get("event")].append(row)
    ready=[];rejected=[]
    for (parent,child),events in per.items():
        api=events["api_span"];workers=events["worker_span"];physical=events["physical_forward"]
        valid=(len(api)==len(workers)==len(physical)==1 and api[0].get("status")=="returned"
               and workers[0].get("status")=="completed" and physical[0].get("status")=="completed"
               and physical[0].get("items")==1 and workers[0].get("successful_forward_items")==1
               and workers[0].get("failed_forward_calls")==0)
        if valid:
            a,w=api[0],workers[0]
            valid=all(integer(x.get(k)) for x in (a,w) for k in ("start_ns","end_ns")) and a["start_ns"]<=w["start_ns"]<=w["end_ns"]<=a["end_ns"]
        if valid:ready.append({"parent":parent,"child":child,"start_ns":api[0]["start_ns"],"end_ns":api[0]["end_ns"],"worker_end_ns":workers[0]["end_ns"],"api_pid":api[0].get("pid"),"wall_ms":(api[0]["end_ns"]-api[0]["start_ns"])/1e6})
        else:rejected.append({"parent":parent,"child":child,"api_spans":len(api),"worker_spans":len(workers),"physical_forwards":len(physical)})
    return ready,rejected


def diagnose(deployment,client_dir=None,isolated_dir=None,consistency_audit=None,bindings=()):
    deployment=Path(deployment);client_dir=Path(client_dir) if client_dir else deployment/"service"
    isolated_dir=Path(isolated_dir) if isolated_dir else deployment/"isolated"
    capture=Capture(deployment)
    run=capture.read(client_dir/"run.json","client/run.json")
    events=capture.read(client_dir/"events.jsonl","client/events.jsonl",lines=True)
    status=capture.read(deployment/"status.json","deployment/status.json") or {}
    hooks=[];native=[]
    for folder,target in (("traces",hooks),("epd-profile",native)):
        files=sorted((deployment/folder).glob("*.jsonl"))
        if not files:capture.missing.append(folder+"/*.jsonl")
        for path in files:target.extend(capture.read(path,f"{folder}/{path.name}",lines=True))
    metrics=capture.read(deployment/"metrics.jsonl","metrics.jsonl",lines=True)
    ec=capture.read(deployment/"ec-audit.jsonl","ec-audit.jsonl",lines=True)
    audit=capture.read(Path(consistency_audit),"consistency-audit.json") if consistency_audit else None
    if not consistency_audit:capture.missing.append("independent_consistency_audit_not_supplied")
    if run is None:
        return {"schema_version":1,"qualification":{"attainment_verdict":"INCONCLUSIVE","capture_complete":False,"missing":capture.missing,"issues":capture.issues},"source_sha256":capture.hashes}
    if run.get("duration_s")!=300 or run.get("primary_start_s")!=60 or run.get("primary_end_s")!=240:
        capture.issues.append("service_window_differs_from_frozen_300_60_240_contract")
    start=run.get("start_mono_ns")
    if not integer(start):raise ValueError("Client monotonic window origin missing")
    terminals={};admissions={}
    for row in events:
        key=row.get("request_id")
        if row.get("event")=="admit":admissions.setdefault(key,[]).append(row)
        if row.get("event") in ("result","not_dispatched"):terminals.setdefault(key,[]).append(row)
    if any(len(rows)!=1 for rows in terminals.values()):capture.issues.append("duplicate_client_terminal")
    results=[rows[0] for rows in terminals.values() if len(rows)==1]
    successful=[row for row in results if row.get("status")=="success" and row.get("finish_reason") in ("stop","length") and row.get("sse_done_marker") is True]
    identify=request_mapper(run,set(admissions)|set(terminals))
    ready,rejected=endpoint_chains(hooks,identify)
    api_pids={row["api_pid"] for row in ready if integer(row.get("api_pid"))}
    output_ready=[row for row in native if row.get("stage")=="output_ready" and row.get("pid") in api_pids and integer(row.get("start_ns")) and row.get("start_ns")==row.get("end_ns")]
    if not output_ready:capture.missing.append("native_output_ready_boundaries")
    if rejected:capture.issues.append("incomplete_or_ambiguous_encoder_completion_chains")
    if any(row.get("event")=="guard_failure" for row in hooks):capture.issues.append("hook_guard_failure_present")
    selected=lambda row:any(identify(value) for value in row.get("request_ids",[row.get("request")]))
    media=[row for row in hooks if row.get("event")=="native_media" and selected(row)]
    frontwork=[row for row in hooks if row.get("event")=="cpu_work" and row.get("placement")=="front_pool" and selected(row)]
    worker=[row for row in hooks if row.get("event")=="worker_span" and selected(row)]
    native_worker=[row for row in native if row.get("stage")=="worker" and selected(row)]
    queue_events=[row for row in hooks if row.get("event") in ("native_media_queued","work_queued") and selected(row)]
    started_keys={(row.get("request"),row.get("submitted_ns")) for row in media+frontwork}
    missing_starts=[row for row in queue_events if (row.get("request"),row.get("submitted_ns")) not in started_keys]
    if missing_starts:capture.missing.append("queued_media_or_probe_without_observed_start;cancel_or_pending_unknown")
    pool_workers=run.get("cell","")[1:]
    pool_workers=int(pool_workers) if str(pool_workers).isdigit() else None
    parsed_metrics=defaultdict(list)
    for row in metrics:
        if row.get("kind")=="host_load":continue
        if row.get("role") not in ("encoder","pd") or not integer(row.get("instance")):
            capture.issues.append("metric_role_or_instance_missing");continue
        if not integer(row.get("start_ns")) or not integer(row.get("end_ns")) or row["end_ns"]<row["start_ns"]:
            capture.issues.append("metric_scrape_interval_invalid");continue
        parsed=parse_metrics(row.get("metrics",[]))
        if parsed["malformed_metric_lines"]:capture.issues.append("malformed_metric_sample_lines")
        parsed_metrics[(row["role"],row["instance"])].append({**row,"parsed":parsed})
    for samples in parsed_metrics.values():samples.sort(key=lambda row:row["start_ns"])
    if len([key for key in parsed_metrics if key[0]=="encoder"])!=1 or len([key for key in parsed_metrics if key[0]=="pd"])!=3:
        capture.missing.append("one_encoder_three_PD_telemetry_instances")
    observed={};resource_diagnostics={};role_diagnostics={}
    for label,a,b in (("full",0,300),("primary",60,240)):
        lo,hi=start+round(a*1e9),start+round(b*1e9);width=b-a
        inwindow=lambda t:integer(t) and lo<=t<hi
        e=[row for row in output_ready if inwindow(row["start_ns"])]
        chains=[row for row in ready if inwindow(row["end_ns"])]
        s=[row for row in successful if inwindow(row.get("done_mono_ns"))]
        r=[row for row in results if inwindow(row.get("done_mono_ns"))]
        raw_api=[row for row in hooks if row.get("event")=="api_span" and row.get("status")=="returned" and selected(row) and inwindow(row.get("end_ns"))]
        foreign_api=[row for row in hooks if row.get("event")=="api_span" and not selected(row) and clip(row,lo,hi)]
        if foreign_api:capture.issues.append(label+":nonservice_API_intersects_service_window")
        cohort=[row for rows in admissions.values() for row in rows if inwindow(row.get("admitted_mono_ns"))]
        observed[label]={"interval_s":[a,b],"fixed_seconds":width,
            "e_ready_completion_count":len(e) if output_ready else None,"e_ready_completion_rps":len(e)/width if output_ready else None,
            "e_ready_boundary":"native_output_ready_aggregate_by_encoder_API_pid; concurrent request IDs unavailable",
            "e_API_chain_completion_count":len(chains),"e_API_chain_unique_parent_count":len({row["parent"] for row in chains}),"e_API_returned_count":len(raw_api),
            "nonservice_API_spans_intersecting_window":len(foreign_api),
            "sse_success_completion_count":len(s) if events else None,"sse_success_completion_rps":len(s)/width if events else None,
            "terminal_status_counts_by_completion_clock":dict(Counter(row.get("status","UNKNOWN") for row in r)),
            "admitted_cohort_count":len(cohort),"arrival_cohort_terminal_status_after_drain":dict(Counter((terminals.get(row["request_id"],[{}])[0]).get("status","MISSING") for row in cohort))}
        pool_rows=media+frontwork
        pool=occupancy(pool_rows,lo,hi);pool["declared_workers"]=pool_workers
        pool["mean_declared_slot_occupancy_fraction"]=pool["mean_effective_concurrency"]/pool_workers if pool_workers else None
        waits=[{"start_ns":row["submitted_ns"],"end_ns":row["start_ns"]} for row in pool_rows if integer(row.get("submitted_ns")) and integer(row.get("start_ns")) and row["submitted_ns"]<=row["start_ns"]]
        clipped_waits=[span for row in waits if (span:=clip(row,lo,hi))]
        pool["observed_queue_positive_fraction"]=area(clipped_waits)/(hi-lo)
        pool["observed_mean_pending_work"]=sum(end-begin for begin,end in clipped_waits)/(hi-lo)
        pool["queue_wait_ms_for_started_work"]=stats((row["start_ns"]-row["submitted_ns"])/1e6 for row in pool_rows if integer(row.get("submitted_ns")) and inwindow(row.get("start_ns")))
        pool["queued_submissions_in_window"]=sum(inwindow(row.get("submitted_ns")) for row in queue_events)
        pool["started_work_in_window"]=sum(inwindow(row.get("start_ns")) for row in pool_rows)
        pool["submissions_without_observed_start_in_window"]=sum(inwindow(row.get("submitted_ns")) for row in missing_starts)
        pool["thread_cpu_seconds_fully_contained_only"]=sum(row["thread_cpu_ns"] for row in pool_rows if finite(row.get("thread_cpu_ns")) and integer(row.get("start_ns")) and integer(row.get("end_ns")) and lo<=row["start_ns"]<=row["end_ns"]<=hi)/1e9
        logical=occupancy(worker,lo,hi);native_owned=occupancy(native_worker,lo,hi)
        gpu_values=[row["gpu_ms"] for row in native_worker if finite(row.get("gpu_ms")) and lo<=row.get("start_ns",-1)<=row.get("end_ns",-1)<=hi]
        gpu_missing=sum(clip(row,lo,hi) is not None and not finite(row.get("gpu_ms")) for row in native_worker)
        gpu_instances=[]
        by_instance=defaultdict(list)
        for row in native_worker:
            if clip(row,lo,hi):by_instance[(row.get("pid"),row.get("thread",row.get("tid")))].append(row)
        for (pid,tid),rows in by_instance.items():
            contained=[row for row in rows if finite(row.get("gpu_ms")) and lo<=row["start_ns"]<=row["end_ns"]<=hi]
            intervals=[span for row in rows if (span:=clip(row,lo,hi))]
            owned=area(intervals)
            gpu_instances.append({"pid":pid,"tid":tid,"native_worker_union_seconds":owned/1e9,
                "ready_CUDA_duration_ms_fully_contained_sum":sum(row["gpu_ms"] for row in contained),
                "boundary_crossing_worker_records":sum(not (lo<=row["start_ns"]<=row["end_ns"]<=hi) for row in rows),
                "host_worker_intervals_nonoverlapping":sum(end-begin for begin,end in intervals)==owned,
                "CUDA_absolute_union_seconds":None})
        resource_diagnostics[label]={"native_media_pool":pool,"logical_E_worker":logical,"native_worker_outer_profile":native_owned,
            "CUDA":{"ready_event_duration_ms_fully_contained_sum":sum(gpu_values) if native_worker else None,
                "ready_event_duration_fraction_fully_contained":sum(gpu_values)/(width*1000) if native_worker else None,
                "missing_ready_duration_records_intersecting_window":gpu_missing,
                "per_worker_instance":gpu_instances,
                "absolute_CUDA_interval_union_fraction":None,"absolute_CUDA_interval_union_status":"INCONCLUSIVE",
                "reason":"Native capture gives elapsed CUDA durations, not absolute GPU event timestamps. Sums are not claimed to be GPU busy time; boundary-crossing events are not prorated."}}
        per=[]
        for (role,instance),samples in sorted(parsed_metrics.items()):
            window=[row for row in samples if row["start_ns"]>=lo and row["end_ns"]<=hi]
            def gauge(field):
                values=[row["parsed"][field] for row in window if finite(row["parsed"].get(field))]
                if not values and (field in ("waiting","running") or role=="pd" and field=="kv_cache_usage"):
                    capture.missing.append(f"{label}:{role}{instance}:{field}_field")
                return {**stats(values),"positive_sample_fraction":sum(value>0 for value in values)/len(values) if values else None}
            successes=counter_bounds(samples,"successful_counter",lo,hi);preempts=counter_bounds(samples,"preemption_counter",lo,hi)
            if not window:capture.missing.append(f"{label}:{role}{instance}:metric_samples")
            if successes["status"]=="INCONCLUSIVE":capture.missing.append(f"{label}:{role}{instance}:success_counter_bounds")
            if preempts["status"]=="INCONCLUSIVE":capture.missing.append(f"{label}:{role}{instance}:preemption_counter_bounds")
            reasons=sorted({reason for row in samples for reason in row["parsed"]["success_by_reason"]})
            per.append({"role":role,"instance":instance,"samples":len(window),"failed_scrapes":sum("error_category" in row for row in window),
                "waiting":gauge("waiting"),"running":gauge("running"),"kv_cache_usage":gauge("kv_cache_usage"),
                "success_stop_or_length_counter":successes,"observed_finished_reasons":reasons,
                "non_success_reason_counter_last":{reason:next((row["parsed"]["success_by_reason"][reason] for row in reversed(samples) if reason in row["parsed"]["success_by_reason"]),None) for reason in reasons if reason not in ("stop","length")},
                "preemptions":preempts,
                "maximum_scrape_gap_s":max((right["start_ns"]-left["end_ns"])/1e9 for left,right in zip(window,window[1:])) if len(window)>1 else None})
        role_diagnostics[label]={"per_instance":per,"aggregation":"Per-instance samples and conservative counter brackets; sequential scrapes are not asserted simultaneous.",
            "PD_headroom_verdict":"INCONCLUSIVE","PD_headroom_basis":"Continuous waiting/running/KV/preemption observations only; no newly invented headroom threshold."}
    isolated_run=capture.read(isolated_dir/"run.json","isolated/run.json")
    isolated_events=capture.read(isolated_dir/"events.jsonl","isolated/events.jsonl",lines=True)
    isolated={"native_output_ready_mean_ms":None,"e_ingress_ready_mean_ms":None,"e_ingress_ready_count":None,"api_elapsed_mean_ms":None,"sse_e2e_mean_ms":None,"sse_success_count":None}
    if isolated_run:
        isolated_keys={row.get("request_id") for row in isolated_events}
        mapper=request_mapper(isolated_run,isolated_keys)
        isolated_ready,bad=endpoint_chains(hooks,mapper)
        good=[row for row in isolated_events if row.get("event")=="result" and row.get("status")=="success" and row.get("finish_reason") in ("stop","length") and row.get("sse_done_marker") is True]
        ev=[];unbound=[]
        for row in isolated_ready:
            candidates=[event for event in native if event.get("stage")=="output_ready" and event.get("pid")==row["api_pid"] and integer(event.get("start_ns")) and row["worker_end_ns"]<=event["start_ns"]<=row["end_ns"]]
            unique=len(candidates)==1 and sum(other["start_ns"]<=candidates[0]["start_ns"]<=other["end_ns"] for other in isolated_ready)==1
            if isolated_run.get("concurrency")==1 and unique:ev.append((candidates[0]["start_ns"]-row["start_ns"])/1e6)
            else:unbound.append(row["parent"])
        if unbound:capture.missing.append("isolated_unique_native_output_ready_mapping")
        sv=[row["e2e_ms"] for row in good if finite(row.get("e2e_ms"))]
        av=[row["wall_ms"] for row in isolated_ready]
        isolated.update(native_output_ready_mean_ms=fmean(ev) if ev else None,e_ingress_ready_mean_ms=fmean(ev) if ev else None,e_ingress_ready_count=len(ev),api_elapsed_mean_ms=fmean(av) if av else None,sse_e2e_mean_ms=fmean(sv) if sv else None,sse_success_count=len(sv),e_ingress_ready_ms=stats(ev),api_elapsed_ms=stats(av),sse_e2e_ms=stats(sv),rejected_encoder_chains=bad,unbound_native_ready_parent_ids=unbound)
    cache={}
    for label,a,b in (("full",0,300),("primary",60,240)):
        window=[row for row in ec if integer(row.get("time_ns")) and start+a*1e9<=row["time_ns"]<start+b*1e9]
        cache[label]={"event_clock_stage_counts":dict(Counter(row.get("stage","UNKNOWN") for row in window)),"successful_visual_forward_items":sum(row.get("items",0) for row in window if row.get("stage")=="visual_forward" and integer(row.get("items")))}
    binding_views=[]
    for binding in bindings:
        resource={"media_pool":"native_media_pool","worker_slot":"logical_E_worker","gpu":"CUDA"}.get(binding)
        binding_views.append({"declared_predicted_binding_resource":binding,"primary_continuous_observations":resource_diagnostics["primary"].get(resource) if resource else None,
            "attainability_verdict":"INCONCLUSIVE","reason":"No numerical bottleneck victory gate is introduced; inspect matching resource queue/ownership together with PD telemetry."})
    if not bindings:capture.missing.append("predicted_binding_resource_not_supplied")
    missing=sorted(set(capture.missing));issues=sorted(set(capture.issues))
    return {"schema_version":1,"analysis_kind":"continuous_attainability_diagnostic_not_new_gate","cell":run.get("cell"),"placement":str(run.get("cell",""))[:1],"pool_workers":pool_workers,"seed":run.get("seed"),"phase":run.get("phase"),
        "qualification":{"attainment_verdict":"INCONCLUSIVE","capture_complete":not missing and not issues,
            "consistency_audit_verdict":audit.get("audit_verdict","INCONCLUSIVE") if audit else "INCONCLUSIVE","missing":missing,"issues":issues},
        "observed":observed,"isolated":isolated,"resource_diagnostics":resource_diagnostics,"server_telemetry":role_diagnostics,"cache_audit":cache,
        "predicted_binding_resource_views":binding_views,"encoder_chain_diagnostics":{"ready_attempts":len(ready),"ready_unique_parents":len({row["parent"] for row in ready}),"rejected":rejected},
        "deployment":{"execution":status.get("execution"),"children_reaped":status.get("children_reaped"),"allocated_gpus_idle_after_cleanup":status.get("allocated_gpus_idle"),"gpu_idle_observations":status.get("gpu_idle_observations"),
            "worker_roles":status.get("worker_roles"),"proxy_source_sha256":status.get("proxy_source_sha256"),"proxy_adapted_source_sha256":status.get("proxy_adapted_source_sha256"),
            "hook_config_sha256_observed":sorted({row["config_sha256"] for row in hooks if isinstance(row.get("config_sha256"),str)}),
            "fixture_sha256_observed":sorted({row["fixture_sha256"] for row in hooks if isinstance(row.get("fixture_sha256"),str)})},
        "source_sha256":capture.hashes,"external_source_labels_without_deployment_relative_path":capture.external,"analysis_source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "limits":["This program never alters frozen validators, hooks, profiles, predictions or run windows and introduces no numeric PASS threshold.",
            "E-ready completion counts native output_ready boundaries by encoder API pid. At concurrent load those boundaries lack per-request IDs; API-return/worker-forward chains are reported separately. Serial native-ready latency requires unique API containment and never substitutes API return time. SSE success is independent.",
            "Queue statistics are sampled observations; counter bounds use GET start/end brackets and do not hide resets or interpolate missing endpoints.",
            "Owned wall-time is unioned within each pid/tid then summed across instances. Thread CPU includes only captured synchronous operations, not whole-system CPU busy time.",
            "Absolute CUDA event timestamps were not captured; exact GPU interval union/busy time remains unknown. Elapsed duration sums and boundary censoring are explicit.",
            "Cleanup GPU-idle probes describe cleanup only, not utilization during service. Observer-off overhead remains unknown and unmeasured.",
            "Clocks are assumed to share the single-node monotonic domain qualified by the deployment. Failure/partial/censored observations are retained."]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deployment",type=Path,required=True)
    parser.add_argument("--client-dir",type=Path)
    parser.add_argument("--isolated-dir",type=Path)
    parser.add_argument("--consistency-audit",type=Path)
    parser.add_argument("--binding",action="append",default=[])
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():raise ValueError("Refuse existing diagnostic output")
    report=diagnose(args.deployment,args.client_dir,args.isolated_dir,args.consistency_audit,args.binding)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes((json.dumps(report,indent=2,allow_nan=False)+"\n").encode())
    print(json.dumps({"cell":report.get("cell"),"qualification":report["qualification"],"observed":report.get("observed")}))


if __name__=="__main__":main()
