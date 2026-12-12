"""Closed E1 source/native-only consistency audit, not performance validation.

Reads an externally pinned frozen E1 code tree and sealed capture. Missing,
contradictory or changing evidence is INCONCLUSIVE. No imports from campaign
execution code, no network/GPU, no modification of frozen arithmetic programs.
"""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re

VERSION="e1-capture-identity-0.1.2"
SIF_SHA="9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0"
DEPLOYMENTS=[{"id":f"E1/arm{i}","ordinal":i,"pair":1 if i<3 else 2,"native_mode":mode}
             for i,mode in enumerate(("on","off","off","on"),1)]
ROLES={("encoder",1),("pd",1),("pd",2),("pd",3)}
WORKLOADS=("N4","cold_mmmu")
PATCH_NAMES={"vllm/entrypoints/openai/chat_completion/serving.py","vllm/v1/worker/mm_encoder_model_runner.py",
             "vllm/epd_profiling.py","vllm/v1/worker/gpu/mm/encoder_runner.py","vllm/multimodal/media/connector.py",
             "vllm/renderers/base.py","vllm/v1/worker/gpu_worker.py","vllm/distributed/ec_transfer/ec_connector/example_connector.py","vllm/epd_selection.py"}
REQUEST=re.compile(r"((?:sel4|warm4|probe4)-[A-Za-z0-9_.-]+-[0-9]{6})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?")


def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):h.update(block)
    return h.hexdigest()


def same(a,b):
    try:return json.dumps(a,sort_keys=True,allow_nan=False,separators=(",",":"))==json.dumps(b,sort_keys=True,allow_nan=False,separators=(",",":"))
    except (TypeError,ValueError):return False


def number(value):return type(value) in (int,float) and math.isfinite(value)
def valid_sha(value,n=64):return isinstance(value,str) and re.fullmatch(r"[0-9a-f]{"+str(n)+"}",value) is not None
def canonical(value):
    match=REQUEST.fullmatch(value.removeprefix("chatcmpl-")) if isinstance(value,str) else None
    return match[1] if match else None


class Tree:
    def __init__(self,root,alias):self.root=Path(root).resolve();self.alias=alias;self.hashes={};self.issues=[]
    def path(self,label):
        if not isinstance(label,str) or "\\" in label or ":" in label or Path(label).is_absolute() or ".." in Path(label).parts:
            raise ValueError("unsafe evidence path")
        path=self.root/label
        current=path
        while current!=self.root:
            if current.is_symlink():raise ValueError("aliased evidence path")
            current=current.parent
        if not path.resolve().is_relative_to(self.root) or not path.is_file():raise ValueError("missing regular evidence")
        self.hashes[label]=sha(path);return path
    def read(self,label,lines=False,text=False):
        try:
            path=self.path(label)
            if text:return path.read_text(encoding="utf-8")
            if lines:
                rows=[json.loads(line) for line in path.read_bytes().splitlines()]
                if any(not isinstance(r,dict) for r in rows):raise ValueError("JSONL objects required")
                return rows
            value=json.loads(path.read_bytes())
            if not isinstance(value,dict):raise ValueError("JSON object required")
            return value
        except (OSError,ValueError,TypeError):
            public_label=label if isinstance(label,str) and not any(x in label for x in ("\\",":")) and not Path(label).is_absolute() and ".." not in Path(label).parts else "<invalid-relative-label>"
            self.issues.append(self.alias+":"+public_label);return [] if lines else ("" if text else {})
    def jsonl_under(self,label):
        rows=[]
        current=self.root/label
        while current!=self.root:
            if current.is_symlink():
                self.issues.append(self.alias+":"+label);return []
            current=current.parent
        for path in sorted((self.root/label).rglob("*.jsonl")):
            rows.extend(self.read(path.relative_to(self.root).as_posix(),lines=True))
        return rows
    def unchanged(self):
        try:return all(sha(self.root/name)==value for name,value in self.hashes.items())
        except OSError:return False


def cpu_policy(value):
    if not isinstance(value,dict):return False
    groups=[value.get(k) for k in ("allocated_logical_ids","client_logical_ids","server_logical_ids")]
    if any(not isinstance(g,list) or any(type(i) is not int or i<0 for i in g) or len(g)!=len(set(g)) for g in groups):return False
    allocated,client,server=map(set,groups)
    return len(allocated)==32 and len(client)==2 and len(server)==30 and not client&server and client|server==allocated


def metrics_zero(rows):
    if not isinstance(rows,list) or {(r.get("role"),r.get("instance")) for r in rows}!=ROLES or len(rows)!=4:return False
    for row in rows:
        if row.get("error_category"):return False
        for family in ("vllm:num_requests_running","vllm:num_requests_waiting"):
            try:
                values=[float(s.split()[-1]) for s in row.get("metrics",[]) if s.startswith(family+" ") or s.startswith(family+"{")]
            except (ValueError,TypeError,AttributeError):return False
            if not values or any(not math.isfinite(v) or v!=0 for v in values):return False
    return True


def drain_ok(document,earliest,latest):
    observations=document.get("observations",[])
    if document.get("complete") is not True or not isinstance(observations,list) or len(observations)<2:return False
    last=observations[-2:]
    return (all(type(r.get("time_ns")) is int and r.get("queues_zero") is True and r.get("observed_before_deadline") is True
                and r.get("light",{}).get("complete") is True and r.get("proxy",{}).get("complete") is True
                and metrics_zero(r.get("metrics")) for r in last)
            and earliest<=last[-1]["time_ns"]<=latest and last[0]["time_ns"]<=last[-1]["time_ns"]
            and type(last[-1].get("consecutive_empty_observations")) is int and last[-1]["consecutive_empty_observations"]>=2)


def frozen_code(code,freeze_sha):
    manifest=code.read("freeze.json");ok=code.hashes.get("freeze.json")==freeze_sha
    seen=set()
    for row in manifest.get("files",[]):
        label=row.get("path")
        try:
            path=code.path(label)
            ok=ok and label not in seen and path.stat().st_size==row.get("bytes") and code.hashes[label]==row.get("sha256")
            seen.add(label)
        except (OSError,ValueError,TypeError):ok=False
    observed={p.relative_to(code.root).as_posix() for p in code.root.rglob("*") if p.is_file() and p.relative_to(code.root).as_posix()!="freeze.json"}
    return ok and bool(seen) and observed==seen


def global_identity(capture,code,freeze_sha,commit):
    checks={"frozen_code_inventory":frozen_code(code,freeze_sha)}
    plan=code.read("plan/protocol.json");expected=code.read("plan/expected-environment.json")
    checks["E1_frozen_matrix"]=plan.get("module")=="E1" and same(plan.get("deployment_order"),DEPLOYMENTS)
    identity=capture.read("source-identity.json");receipt=capture.read("submission-receipt.json")
    checks["source_receipts"]=identity.get("public_commit")==commit and identity.get("freeze_sha256")==freeze_sha and receipt.get("public_source_commit")==commit
    allocation=capture.read("allocation.json")
    try:
        end=datetime.fromisoformat(allocation["allocation_ends_utc"]);hard=datetime.fromisoformat(plan["hard_stop_utc"])
        checks["allocation"]=allocation.get("gpu_count")==4 and allocation.get("CPU_count")==32 and type(allocation.get("job_id")) is int and allocation["job_id"]>0 and end<=hard and allocation.get("time_limit_seconds")==plan.get("requested_job_seconds")
    except (KeyError,ValueError,TypeError):checks["allocation"]=False
    final=capture.read("controller-final.json");host=capture.read("host-finished.json")
    checks["closed_controller_and_host"]=final.get("execution")=="completed" and same(final.get("completed"),[r["id"] for r in DEPLOYMENTS]) and host.get("container_returncode")==0 and host.get("stop_reason")=="container_exit"
    runtime=capture.read("qualification/runtime.json");environment=capture.read("qualification/environment.json");resolution=capture.read("qualification/module-resolution.json")
    patch=capture.read("runtime/selection/selection-patch-manifest.json")
    checks["runtime_record"]=runtime.get("audit_verdict")=="PASS" and runtime.get("environment_sha256")==capture.hashes.get("qualification/environment.json") and runtime.get("module_resolution_sha256")==capture.hashes.get("qualification/module-resolution.json") and runtime.get("runtime_manifest_sha256")==capture.hashes.get("runtime/selection/selection-patch-manifest.json")
    checks["model_and_source_environment"]=all(key in expected and same(environment.get(key),expected[key]) for key in ("model_revision","model_manifest","source_manifest","torch","vllm","cuda_runtime")) and environment.get("model_repository")==plan.get("settings",{}).get("model") and runtime.get("model_revision")==plan.get("settings",{}).get("revision")
    gpus=environment.get("gpus",[])
    checks["four_H800_32_logical"]=environment.get("gpu_count")==4 and environment.get("cpu_affinity_count")==32 and len(gpus)==4 and all("H800" in r.get("name","") for r in gpus)
    cpus=runtime.get("cpu_policy",{});checks["CPU_2_plus30"]=cpu_policy(cpus)
    hook_sha=code.hashes.get("patch/harness/runtime_hook.py")
    checks["SIF_and_hook"]=capture.read("container.sha256",text=True).strip()==SIF_SHA and patch.get("sif_sha256")==SIF_SHA and patch.get("runtime_hook_sha256")==hook_sha and runtime.get("hook_sha256")==hook_sha
    files=patch.get("files",[]);module_expected={}
    patch_ok=len(files)==9 and {r.get("path") for r in files}==PATCH_NAMES
    for row in files:
        try:
            label="runtime/selection/"+row["path"];path=capture.path(label)
            patch_ok=patch_ok and path.stat().st_size==row["bytes"] and capture.hashes[label]==row["sha256"]
            name=".".join(Path(row["path"]).with_suffix("").parts)
            module_expected[name]=row["sha256"]
        except (KeyError,OSError,TypeError,ValueError):patch_ok=False
    actual={r.get("module"):r for r in resolution.get("modules",[])}
    checks["patched_files_and_origins"]=patch_ok and resolution.get("all_verified") is True and set(actual)==set(module_expected) and all(actual[k].get("sha256")==v and actual[k].get("resolved_in_task_package") is True for k,v in module_expected.items())
    return checks,plan,cpus,runtime


def run_identity(capture,code,spec,workload,phase,client_cpus):
    base=spec["id"]+"/"+workload+"/"+phase
    run=capture.read(base+"/run.json");events=capture.read(base+"/events.jsonl",lines=True)
    relative=f"e1/prepared/pairs/pair{spec['pair']}/{workload}/{phase}/manifest.json"
    manifest=code.read(relative);schedule=code.read("e1/prepared/"+manifest.get("schedule_file","missing"),lines=True)
    expected_sources={"manifest":code.hashes.get(relative),"entities":manifest.get("entities_sha256"),"schedule":manifest.get("schedule_sha256"),"client":code.hashes.get("patch/harness/client_v2.py"),"wire":code.hashes.get("patch/harness/wire_v2.py")}
    checks={"run_source_binding":same(run.get("source_sha256"),expected_sources) and run.get("events_sha256")==capture.hashes.get(base+"/events.jsonl"),
            "frozen_manifest_data_binding":manifest.get("entities_sha256")==code.hashes.get("e1/prepared/entities.jsonl") and manifest.get("schedule_sha256")==code.hashes.get("e1/prepared/"+manifest.get("schedule_file","missing")),
            "phase_identity":run.get("deployment_id")==spec["id"] and run.get("workload_id")==workload and run.get("block")==f"pair{spec['pair']}" and run.get("phase")==phase,
            "client_CPU_affinity":all(same(run.get("cpu_affinity",{}).get(key),client_cpus) for key in ("requested_logical_ids","inherited_logical_ids","effective_logical_ids")),
            "client_completed":run.get("status")=="completed" and not run.get("worker_exception_types")}
    for field in ("duration_s","primary_start_s","primary_end_s","arrival_policy","max_inflight"):
        checks["protocol_"+field]=same(run.get(field),manifest.get(field))
    offered=[r for r in events if r.get("event")=="offered"];dispatch=[r for r in events if r.get("event")=="dispatch"];terminal=[r for r in events if r.get("event")=="result"]
    ids={r.get("request_id") for r in offered};scheduled={r.get("request_id"):r for r in schedule}
    checks["request_identity_conservation"]=(len(ids)==len(offered)>0 and len({r.get('request_id') for r in dispatch})==len(dispatch)
        and len({r.get('request_id') for r in terminal})==len(terminal)==len(schedule)
        and {r.get('request_id') for r in terminal}==set(scheduled) and ids<=set(scheduled)
        and {r.get('request_id') for r in dispatch}<=ids
        and all(r.get('status')=='not_dispatched_deadline' for r in terminal if r.get('request_id') not in ids)
        and all(r.get('executed_payload_sha256')==scheduled.get(r.get('request_id'),{}).get('payload_sha256') for r in dispatch)
        and len(scheduled)==len(schedule) and run.get('planned_count')==len(schedule)
        and run.get('offered_count')==len(offered) and run.get('dispatch_count')==len(dispatch) and run.get('terminal_count')==len(terminal))
    if phase=="service":
        start=run.get("start_mono_ns");cutoff=run.get("admission_cutoff_mono_ns");end=run.get("end_mono_ns");drain=run.get("drain_deadline_mono_ns")
        checks["full240_original30_clock"]=all(type(v) is int for v in (start,cutoff,end,drain)) and cutoff-start==240_000_000_000 and drain-cutoff==30_000_000_000 and cutoff<=end<=drain
    else:checks["warm_fixed12"]=len(schedule)==len(offered)==len(dispatch)==12
    return checks,run,ids


def _audit(capture_root,code_root,freeze_sha,source_commit):
    if not valid_sha(freeze_sha) or not valid_sha(source_commit,40):raise ValueError("explicit external source identity pins required")
    capture,code=Tree(capture_root,"capture"),Tree(code_root,"code")
    global_checks,plan,cpus,runtime=global_identity(capture,code,freeze_sha,source_commit)
    arms=[];cache_roots=[];previous_finish=None
    for spec in DEPLOYMENTS:
        dep=spec["id"];checks={};config=capture.read(dep+"/deployment-config.json");q=capture.read(dep+"/source-qualification.json");status=capture.read(dep+"/status.json")
        expected_native={"encoder":spec["native_mode"],"pd":"off"}
        checks["deployment_settings_and_modes"]=(config.get("deployment_id")==dep and config.get("config_id")=="e1m4" and config.get("encoders")==1 and config.get("pd")==3 and config.get("media_pool_per_encoder")==4 and config.get("encoder_max_seqs")==1 and config.get("calibration_only") is False and same(config.get("settings"),plan.get("settings")) and same(config.get("role_modes"),{"encoder":"on","pd":"off"}) and same(config.get("native_profile_roles"),expected_native) and same(config.get("cpu_policy"),cpus))
        checks["source_qualification_binding"]=(q.get("audit_verdict")=="PASS" and q.get("config_sha256")==capture.hashes.get(dep+"/deployment-config.json") and q.get("runtime_qualification_sha256")==capture.hashes.get("qualification/runtime.json") and q.get("source_sha256",{}).get("client")==code.hashes.get("patch/harness/client_v2.py") and q.get("source_sha256",{}).get("lightweight_hook")==code.hashes.get("patch/harness/runtime_hook.py") and same(q.get("native_profile_roles"),expected_native) and same(q.get("cpu_policy"),cpus))
        contract=q.get("capture_contract",{})
        checks["declared_capture_contract"]=contract.get("schema")=="epd-selection-batching-v1" and all(contract.get(k) is True for k in ("actual_tokens","physical_forward","cache_decisions","one_image_per_request","canonical_request_ids")) and q.get("config_id")=="e1m4" and q.get("mode")=="on"
        ready_rows=capture.jsonl_under(dep+"/traces");checks["no_runtime_guard_failure"]=not any(r.get("event")=="guard_failure" for r in ready_rows)
        role_map={(r.get("role"),r.get("instance")):r for r in config.get("roles",[])}
        q_map={(r.get("role"),r.get("instance")):r for r in q.get("roles",[])}
        roles_ok=len(config.get("roles",[]))==len(q.get("roles",[]))==4 and set(role_map)==set(q_map)==ROLES
        case_caches=set();native_rows=capture.jsonl_under(dep+"/epd-profile/encoder-1")
        checks["PD_native_logs_absent"]=not any(capture.jsonl_under(dep+f"/epd-profile/pd-{i}") for i in (1,2,3))
        for key in ROLES:
            row=role_map.get(key,{});qrow=q_map.get(key,{})
            role,instance=key;enabled=role=="encoder" and spec["native_mode"]=="on";selection="on" if role=="encoder" else "off"
            role_config=capture.read(dep+"/"+row.get("config_file","missing"));role_sha=capture.hashes.get(dep+"/"+row.get("config_file","missing"))
            current=[r for r in ready_rows if r.get("event")=="runtime_ready" and (r.get("role"),r.get("instance"))==key]
            roles_ok=roles_ok and bool(current) and row.get("config_sha256")==qrow.get("config_sha256")==role_sha
            roles_ok=roles_ok and row.get("mode")==qrow.get("mode")==role_config.get("mode")==selection
            roles_ok=roles_ok and all(type(r.get("native_profile_enabled")) is bool and r["native_profile_enabled"] is enabled for r in (row,qrow,role_config,*current))
            roles_ok=roles_ok and role_config.get("role")==role and role_config.get("instance")==instance and role_config.get("calibration_only") is False
            roles_ok=roles_ok and role_config.get("deployment_id")==dep and role_config.get("config_id")=="e1m4"
            roles_ok=roles_ok and all(r.get("hook_source_sha256")==code.hashes.get("patch/harness/runtime_hook.py") and r.get("config_sha256")==role_sha and r.get("mode")==selection and r.get("deployment_id")==dep and r.get("config_id")=="e1m4" and type(r.get("pid")) is int and r["pid"]>0 and isinstance(r.get("effective_logical_cpu_ids"),list) and bool(r["effective_logical_cpu_ids"]) and set(r["effective_logical_cpu_ids"]).issubset(set(cpus.get("server_logical_ids",[]))) for r in current)
            if isinstance(role_config.get("cache_dir"),str):case_caches.add(role_config["cache_dir"])
        checks["actual_role_ready_flags_and_CPU"]=roles_ok
        checks["fresh_shared_EC_store"]=len(case_caches)==1 and not cache_roots.count(next(iter(case_caches),None))
        cache_roots.extend(case_caches)
        initial=capture.read(dep+"/initial-gpu-idle.json")
        checks["initial_allocated_GPU_idle"]=initial.get("returncode")==0 and initial.get("process_count")==0
        cleanup_keys=("children_reaped","allocated_gpus_idle","ec_directory_removed","metrics_collector_stopped")
        checks["closed_fresh_cleanup"]=status.get("execution")=="completed" and all(status.get(k) is True for k in cleanup_keys) and status.get("cleanup_deadline_reached") is False and any(r.get("returncode")==0 and r.get("process_count")==0 for r in status.get("gpu_idle_observations",[]))
        checks["deployment_cap900"]=number(status.get("started_mono_ns")) and number(status.get("finished_mono_ns")) and 0<=(status["finished_mono_ns"]-status["started_mono_ns"])/1e9<=900
        checks["ABBA_order_nonoverlap"]=spec["ordinal"]==1 or number(previous_finish) and number(status.get("started_mono_ns")) and status["started_mono_ns"]>=previous_finish
        previous_finish=status.get("finished_mono_ns")
        proxy_config=capture.read(dep+"/configs/proxy.json");proxy_rows=capture.read(dep+"/proxy-observer.jsonl",lines=True)
        proxy_ready=[r for r in proxy_rows if r.get("event")=="proxy_runtime_ready"]
        checks["proxy_source_identity"]=proxy_config.get("deployment_id")==dep and proxy_config.get("config_id")=="e1m4" and bool(proxy_ready) and all(r.get("observer_source_sha256")==code.hashes.get("patch/harness/proxy_observer.py") and r.get("config_sha256")==capture.hashes.get(dep+"/configs/proxy.json") and r.get("deployment_id")==dep for r in proxy_ready) and q.get("proxy_observer",{}).get("source_sha256")==code.hashes.get("patch/harness/proxy_observer.py")
        previous_workload_finish=None
        for workload in WORKLOADS:
            row_checks=dict(checks);warm_checks,warm,_=run_identity(capture,code,spec,workload,"warm",cpus.get("client_logical_ids"));service_checks,run,ids=run_identity(capture,code,spec,workload,"service",cpus.get("client_logical_ids"))
            row_checks.update({"warm:"+k:v for k,v in warm_checks.items()});row_checks.update({"service:"+k:v for k,v in service_checks.items()})
            warm_drain=capture.read(dep+"/drains/warm-"+workload+".json")
            service_drain=capture.read(dep+"/drains/service-"+workload+".json")
            try:
                row_checks["warm_backend_drain"]=drain_ok(warm_drain,warm["end_mono_ns"],run["start_mono_ns"])
                row_checks["service_backend_original30_drain"]=drain_ok(service_drain,max(run["admission_cutoff_mono_ns"],run["end_mono_ns"]),run["drain_deadline_mono_ns"])
                chain=[status["started_mono_ns"],warm["start_mono_ns"],warm["end_mono_ns"],warm_drain["observations"][-1]["time_ns"],
                       run["start_mono_ns"],run["admission_cutoff_mono_ns"],run["end_mono_ns"],service_drain["observations"][-1]["time_ns"],status["finished_mono_ns"]]
                row_checks["owned_deployment_clock_containment"]=all(type(t) is int for t in chain) and chain==sorted(chain)
                row_checks["N4_then_Cold_nonoverlap"]=workload==WORKLOADS[0] or type(previous_workload_finish) is int and type(warm.get("start_mono_ns")) is int and previous_workload_finish<=warm["start_mono_ns"]
                previous_workload_finish=service_drain["observations"][-1]["time_ns"]
            except (KeyError,TypeError,IndexError):
                row_checks["warm_backend_drain"]=row_checks["service_backend_original30_drain"]=False
                row_checks["owned_deployment_clock_containment"]=row_checks["N4_then_Cold_nonoverlap"]=False
                previous_workload_finish=None
            encoder_pids={r.get("pid") for r in ready_rows if r.get("event")=="runtime_ready" and r.get("role")=="encoder" and r.get("instance")==1 and type(r.get("pid")) is int}
            scientific_native=[r for r in native_rows if r.get("stage")=="worker" and any(canonical(key) in ids for key in (r.get("request_ids") or []))
                               and type(r.get("pid")) is int and r["pid"] in encoder_pids
                               and all(type(r.get(k)) is int for k in ("start_ns","end_ns"))
                               and type(run.get("start_mono_ns")) is int and type(run.get("drain_deadline_mono_ns")) is int
                               and run["start_mono_ns"]<=r["start_ns"]<=r["end_ns"]<=run["drain_deadline_mono_ns"]
                               and type(status.get("finished_mono_ns")) is int and r["end_ns"]<=status["finished_mono_ns"]]
            row_checks["native_mode_log_corroboration"]=bool(scientific_native) if spec["native_mode"]=="on" else not native_rows
            dep_issues=any(item.startswith("capture:"+dep+"/") for item in capture.issues)
            complete=all(global_checks.values()) and all(row_checks.values()) and not dep_issues and not code.issues
            arms.append({"ordinal":spec["ordinal"],"pair":spec["pair"],"workload_id":workload,"native_mode":spec["native_mode"],
                "qualification":"PASS" if complete else "INCONCLUSIVE","checks":row_checks,
                "native_only_identity":{"source_qualification_verdict":"PASS" if complete else "INCONCLUSIVE",
                    "source_qualification_sha256":capture.hashes.get(dep+"/source-qualification.json"),"E_selection_mode":"on" if roles_ok else None,
                    "PD_selection_mode":"off" if roles_ok else None,"E_native_profile_enabled":spec["native_mode"]=="on" if roles_ok else None,
                    "PD_native_profile_enabled":False if roles_ok else None,"fresh_deployment":checks["fresh_shared_EC_store"] and checks["initial_allocated_GPU_idle"] and checks["closed_fresh_cleanup"]},
                "scope":"Source/native-only consistency only; raw arithmetic and application failures remain separate."})
    unchanged=code.unchanged() and capture.unchanged()
    if not unchanged or code.issues:
        for row in arms:row["qualification"]=row["native_only_identity"]["source_qualification_verdict"]="INCONCLUSIVE"
    return {"schema_version":1,"version":VERSION,"source_identity_verdict":"PASS" if all(r["qualification"]=="PASS" for r in arms) else "INCONCLUSIVE",
        "scientific_verdict":"INCONCLUSIVE","expected_source_commit":source_commit,"expected_freeze_sha256":freeze_sha,
        "global_checks":global_checks,"arms":arms,"source_sha256":{"code/"+k:v for k,v in code.hashes.items()}|{"capture/"+k:v for k,v in capture.hashes.items()},
        "missing_or_malformed_evidence":sorted(set(code.issues+capture.issues)),"all_consumed_evidence_unchanged":unchanged,
        "limits":["Consistency against externally supplied frozen source and sealed capture, not hardware attestation.","PASS concerns source/native-mode identity only; no overhead/equivalence, quality, SLO or gain PASS.","Does not replace per-request native actualV/cold-cache/physical-forward or SSE arithmetic audits.","Native-off retains selection wall/light, metrics, proxy and client observers; off native-ready is not reconstructed.","CPU assurance covers captured role/client partitions and frozen controller code; watchdog/proxy thread affinity is not independently attested by runtime_ready."]}


def audit(capture_root,code_root,freeze_sha,source_commit):
    if not valid_sha(freeze_sha) or not valid_sha(source_commit,40):raise ValueError("explicit external source identity pins required")
    try:return _audit(capture_root,code_root,freeze_sha,source_commit)
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError):
        arms=[]
        for spec in DEPLOYMENTS:
            for workload in WORKLOADS:
                arms.append({"ordinal":spec["ordinal"],"pair":spec["pair"],"workload_id":workload,"native_mode":spec["native_mode"],"qualification":"INCONCLUSIVE", "checks":{"capture_schema_valid":False},
                    "native_only_identity":{"source_qualification_verdict":"INCONCLUSIVE","source_qualification_sha256":None,"E_selection_mode":None,"PD_selection_mode":None,"E_native_profile_enabled":None,"PD_native_profile_enabled":None,"fresh_deployment":False}})
        return {"schema_version":1,"version":VERSION,"source_identity_verdict":"INCONCLUSIVE","scientific_verdict":"INCONCLUSIVE","arms":arms,"reason":"missing_or_malformed_capture_schema","expected_freeze_sha256":freeze_sha,"expected_source_commit":source_commit,"limits":["No performance inference. Raw arithmetic remains separate and unchanged."]}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("capture-root","code-root","output"):p.add_argument("--"+name,type=Path,required=True)
    for name in ("freeze-sha256","source-commit"):p.add_argument("--"+name,required=True)
    args=p.parse_args()
    output=args.output.resolve()
    if args.output.exists() or output.is_relative_to(args.capture_root.resolve()) or output.is_relative_to(args.code_root.resolve()):raise ValueError("fresh output outside sealed code/capture required")
    report=audit(args.capture_root,args.code_root,args.freeze_sha256,args.source_commit)
    report["checker_source_sha256"]=sha(__file__)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as stream:json.dump(report,stream,indent=2,allow_nan=False);stream.write("\n")
    print(json.dumps({"source_identity_verdict":report["source_identity_verdict"],"scientific_verdict":"INCONCLUSIVE","report_sha256":sha(args.output)}))


if __name__=="__main__":main()
