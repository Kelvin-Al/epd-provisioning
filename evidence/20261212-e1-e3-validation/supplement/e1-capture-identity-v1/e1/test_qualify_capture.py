"""Synthetic consistency fixtures only; no server, GPU or hardware attestation."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("e1_capture_checker",HERE/"qualify_capture.py")
q=importlib.util.module_from_spec(spec);spec.loader.exec_module(q)
COMMIT="a"*40
NS=10**9


def write(root,label,value):
    p=root/label;p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(value,sort_keys=True)+"\n",encoding="utf-8")
    return q.sha(p)


def lines(root,label,rows):
    p=root/label;p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text("".join(json.dumps(x,sort_keys=True)+"\n" for x in rows),encoding="utf-8")
    return q.sha(p)


def load(root,label):return json.loads((root/label).read_bytes())


def fixture(base):
    code=base/"code";capture=base/"capture";code.mkdir();capture.mkdir()
    cpus={"allocated_logical_ids":list(range(32)),"client_logical_ids":[30,31],"server_logical_ids":list(range(30))}
    settings={"model":"synthetic/model","revision":"b"*40}
    write(code,"plan/protocol.json",{"module":"E1","deployment_order":q.DEPLOYMENTS,"settings":settings,"requested_job_seconds":4080,"hard_stop_utc":"2026-12-12T22:00:00+00:00"})
    environment={"model_revision":settings["revision"],"model_manifest":{},"source_manifest":{},"torch":"synthetic","vllm":"synthetic","cuda_runtime":"synthetic"}
    write(code,"plan/expected-environment.json",environment)
    for name in ("client_v2","wire_v2","runtime_hook","proxy_observer"):
        p=code/f"patch/harness/{name}.py";p.parent.mkdir(parents=True,exist_ok=True);p.write_text("# synthetic "+name+"\n")
    entitysha=lines(code,"e1/prepared/entities.jsonl",[{"entity_id":"synthetic"}])
    for pair in (1,2):
        for workload in q.WORKLOADS:
            for phase in ("warm","service"):
                prefix=f"pairs/pair{pair}/{workload}/{phase}"
                n=12 if phase=="warm" else 2
                schedule=[{"request_id":f"sel4-{workload}-pair{pair}-{phase}-{i:06d}","payload_sha256":"e"*64} for i in range(n)]
                ss=lines(code,"e1/prepared/"+prefix+"/requests.jsonl",schedule)
                write(code,"e1/prepared/"+prefix+"/manifest.json",{"entities_sha256":entitysha,"schedule_file":prefix+"/requests.jsonl","schedule_sha256":ss,"duration_s":120 if phase=="warm" else 240,"primary_start_s":0 if phase=="warm" else 30,"primary_end_s":120 if phase=="warm" else 210,"arrival_policy":"serial" if phase=="warm" else "closed_loop","max_inflight":1 if phase=="warm" else 32})
    inventory=[{"path":p.relative_to(code).as_posix(),"sha256":q.sha(p),"bytes":p.stat().st_size} for p in sorted(code.rglob("*")) if p.is_file()]
    freeze=write(code,"freeze.json",{"files":inventory})
    write(capture,"source-identity.json",{"public_commit":COMMIT,"freeze_sha256":freeze})
    write(capture,"submission-receipt.json",{"public_source_commit":COMMIT})
    write(capture,"allocation.json",{"job_id":123,"gpu_count":4,"CPU_count":32,"allocation_ends_utc":"2026-12-12T20:00:00+00:00","time_limit_seconds":4080})
    write(capture,"controller-final.json",{"execution":"completed","completed":[x["id"] for x in q.DEPLOYMENTS]})
    write(capture,"host-finished.json",{"container_returncode":0,"stop_reason":"container_exit"})
    (capture/"container.sha256").write_text(q.SIF_SHA+"\n")
    envsha=write(capture,"qualification/environment.json",environment|{"model_repository":settings["model"],"gpu_count":4,"cpu_affinity_count":32,"gpus":[{"name":"synthetic H800"}]*4})
    files=[]
    for label in sorted(q.PATCH_NAMES):
        p=capture/"runtime/selection"/label;p.parent.mkdir(parents=True,exist_ok=True);p.write_text("# synthetic "+label+"\n")
        files.append({"path":label,"sha256":q.sha(p),"bytes":p.stat().st_size})
    hook=q.sha(code/"patch/harness/runtime_hook.py")
    ps=write(capture,"runtime/selection/selection-patch-manifest.json",{"files":files,"sif_sha256":q.SIF_SHA,"runtime_hook_sha256":hook})
    rs=write(capture,"qualification/module-resolution.json",{"all_verified":True,"modules":[{"module":".".join(Path(f["path"]).with_suffix("").parts),"sha256":f["sha256"],"resolved_in_task_package":True} for f in files]})
    runtime_sha=write(capture,"qualification/runtime.json",{"audit_verdict":"PASS","environment_sha256":envsha,"module_resolution_sha256":rs,"runtime_manifest_sha256":ps,"cpu_policy":cpus,"hook_sha256":hook,"model_revision":settings["revision"]})
    metrics=[{"role":r,"instance":i,"metrics":["vllm:num_requests_running{model=\"synthetic\"} 0","vllm:num_requests_waiting{model=\"synthetic\"} 0"]} for r,i in sorted(q.ROLES)]
    def drain(label,end):
        write(capture,label,{"complete":True,"observations":[{"time_ns":end+j*NS,"queues_zero":True,"observed_before_deadline":True,"light":{"complete":True},"proxy":{"complete":True},"metrics":metrics,"consecutive_empty_observations":j} for j in (1,2)]})
    for deployment in q.DEPLOYMENTS:
        dep=deployment["id"];start=deployment["ordinal"]*1000*NS
        enabled=deployment["native_mode"]=="on";native={"encoder":deployment["native_mode"],"pd":"off"};roles=[];ready=[]
        for role,instance in sorted(q.ROLES):
            flag=role=="encoder" and enabled;mode="on" if role=="encoder" else "off";label=f"configs/{role}-{instance}.json"
            cs=write(capture,dep+"/"+label,{"role":role,"instance":instance,"mode":mode,"native_profile_enabled":flag,"calibration_only":False,"deployment_id":dep,"config_id":"e1m4","cache_dir":"/synthetic/private/"+dep})
            roles.append({"role":role,"instance":instance,"config_file":label,"config_sha256":cs,"mode":mode,"native_profile_enabled":flag})
            ready.append({"event":"runtime_ready","role":role,"instance":instance,"pid":100+instance,"mode":mode,"native_profile_enabled":flag,"config_sha256":cs,"hook_source_sha256":hook,"deployment_id":dep,"config_id":"e1m4","effective_logical_cpu_ids":cpus["server_logical_ids"]})
        config={"deployment_id":dep,"config_id":"e1m4","encoders":1,"pd":3,"media_pool_per_encoder":4,"encoder_max_seqs":1,"calibration_only":False,"settings":settings,"role_modes":{"encoder":"on","pd":"off"},"native_profile_roles":native,"cpu_policy":cpus,"roles":roles}
        cs=write(capture,dep+"/deployment-config.json",config)
        write(capture,dep+"/source-qualification.json",{"audit_verdict":"PASS","config_sha256":cs,"runtime_qualification_sha256":runtime_sha,"source_sha256":{"client":q.sha(code/"patch/harness/client_v2.py"),"lightweight_hook":hook},"native_profile_roles":native,"cpu_policy":cpus,"roles":roles,"config_id":"e1m4","mode":"on","capture_contract":{"schema":"epd-selection-batching-v1",**{k:True for k in ("actual_tokens","physical_forward","cache_decisions","one_image_per_request","canonical_request_ids")}},"proxy_observer":{"source_sha256":q.sha(code/"patch/harness/proxy_observer.py")}})
        lines(capture,dep+"/traces/ready.jsonl",ready)
        write(capture,dep+"/initial-gpu-idle.json",{"returncode":0,"process_count":0})
        write(capture,dep+"/status.json",{"execution":"completed","children_reaped":True,"allocated_gpus_idle":True,"ec_directory_removed":True,"metrics_collector_stopped":True,"cleanup_deadline_reached":False,"gpu_idle_observations":[{"returncode":0,"process_count":0}],"started_mono_ns":start,"finished_mono_ns":start+580*NS})
        proxy=write(capture,dep+"/configs/proxy.json",{"deployment_id":dep,"config_id":"e1m4"})
        lines(capture,dep+"/proxy-observer.jsonl",[{"event":"proxy_runtime_ready","observer_source_sha256":q.sha(code/"patch/harness/proxy_observer.py"),"config_sha256":proxy,"deployment_id":dep}])
        native_rows=[]
        for wi,workload in enumerate(q.WORKLOADS):
            for phase in ("warm","service"):
                relative=f"e1/prepared/pairs/pair{deployment['pair']}/{workload}/{phase}/manifest.json"
                manifest=load(code,relative);schedule=[json.loads(x) for x in (code/"e1/prepared"/manifest["schedule_file"]).read_text().splitlines()]
                clock=start+(wi*290+(2 if phase=="warm" else 10))*NS
                offers=schedule if phase=="warm" else schedule[:1];events=[]
                for req in offers:
                    events.extend([{"event":"offered",**req},{"event":"dispatch",**req,"executed_payload_sha256":req["payload_sha256"]}])
                events.extend({"event":"result",**req,"status":"success" if req in offers else "not_dispatched_deadline"} for req in schedule)
                base=dep+"/"+workload+"/"+phase;es=lines(capture,base+"/events.jsonl",events)
                end=clock+(1 if phase=="warm" else 241)*NS
                write(capture,base+"/run.json",{k:manifest[k] for k in ("duration_s","primary_start_s","primary_end_s","arrival_policy","max_inflight")}|{"source_sha256":{"manifest":q.sha(code/relative),"entities":entitysha,"schedule":manifest["schedule_sha256"],"client":q.sha(code/"patch/harness/client_v2.py"),"wire":q.sha(code/"patch/harness/wire_v2.py")},"events_sha256":es,"deployment_id":dep,"workload_id":workload,"block":f"pair{deployment['pair']}","phase":phase,"status":"completed","worker_exception_types":[],"cpu_affinity":{k:cpus["client_logical_ids"] for k in ("requested_logical_ids","inherited_logical_ids","effective_logical_ids")},"planned_count":len(schedule),"offered_count":len(offers),"dispatch_count":len(offers),"terminal_count":len(schedule),"start_mono_ns":clock,"admission_cutoff_mono_ns":clock+manifest["duration_s"]*NS,"end_mono_ns":end,"drain_deadline_mono_ns":clock+(manifest["duration_s"]+30)*NS})
                drain(dep+"/drains/"+phase+"-"+workload+".json",end)
                if phase=="service" and enabled:native_rows.append({"stage":"worker","pid":101,"start_ns":clock+NS,"end_ns":clock+2*NS,"request_ids":["chatcmpl-"+offers[0]["request_id"]+":0:abcdef-12345678"]})
        if native_rows:lines(capture,dep+"/epd-profile/encoder-1/native.jsonl",native_rows)
    return code,capture,freeze


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.code,self.capture,self.freeze=fixture(Path(self.temp.name))
    def tearDown(self):self.temp.cleanup()
    def audit(self):return q.audit(self.capture,self.code,self.freeze,COMMIT)
    def mutate(self,label,fn):
        value=load(self.capture,label);fn(value);write(self.capture,label,value)
    def assert_incl(self,report,ordinal=None,workload=None):
        self.assertEqual(report["source_identity_verdict"],"INCONCLUSIVE")
        self.assertEqual(report["scientific_verdict"],"INCONCLUSIVE")
        if ordinal:self.assertTrue(all(x["qualification"]=="INCONCLUSIVE" for x in report["arms"] if x["ordinal"]==ordinal and (workload is None or x["workload_id"]==workload)))
    def test_complete_known_answer_and_public_metadata(self):
        r=self.audit();self.assertEqual(r["source_identity_verdict"],"PASS",r)
        self.assertEqual(len(r["arms"]),8);self.assertEqual(r["scientific_verdict"],"INCONCLUSIVE")
        self.assertNotIn(self.temp.name,json.dumps(r));self.assertNotIn("/synthetic/private/",json.dumps(r))
        self.assertEqual([x["native_only_identity"]["E_native_profile_enabled"] for x in r["arms"]],[True,True,False,False,False,False,True,True])
    def test_missing_arm_is_not_zero_or_global_pass(self):
        (self.capture/"E1/arm2/source-qualification.json").unlink();r=self.audit();self.assert_incl(r,2)
        self.assertTrue(all(x["qualification"]=="PASS" for x in r["arms"] if x["ordinal"]!=2))
        self.assertEqual(len(r["arms"]),8)
    def test_native_off_cannot_emit_native_rows(self):
        lines(self.capture,"E1/arm2/epd-profile/encoder-1/stale.jsonl",[{"stage":"worker"}]);self.assert_incl(self.audit(),2)
    def test_native_on_missing_scientific_worker(self):
        (self.capture/"E1/arm1/epd-profile/encoder-1/native.jsonl").unlink();self.assert_incl(self.audit(),1)
    def test_native_worker_PID_must_be_actual_encoder_ready_PID(self):
        label="E1/arm1/epd-profile/encoder-1/native.jsonl"
        rows=[json.loads(x) for x in (self.capture/label).read_text().splitlines()]
        for row in rows:row["pid"]=999999999
        lines(self.capture,label,rows);self.assert_incl(self.audit(),1)
    def test_native_worker_clock_must_be_current_service_epoch(self):
        label="E1/arm1/epd-profile/encoder-1/native.jsonl"
        rows=[json.loads(x) for x in (self.capture/label).read_text().splitlines()]
        for row in rows:row.update(start_ns=-2,end_ns=-1)
        lines(self.capture,label,rows);self.assert_incl(self.audit(),1)
    def test_native_worker_cannot_finish_after_actual_pool_close(self):
        self.mutate("E1/arm1/status.json",lambda x:x.update(finished_mono_ns=1544*NS))
        label="E1/arm1/epd-profile/encoder-1/native.jsonl"
        rows=[json.loads(x) for x in (self.capture/label).read_text().splitlines()]
        rows[1].update(start_ns=1560*NS,end_ns=1561*NS)
        lines(self.capture,label,rows);r=self.audit();self.assert_incl(r,1,"cold_mmmu")
        self.assertEqual(next(x for x in r["arms"] if x["ordinal"]==1 and x["workload_id"]=="N4")["qualification"],"PASS")
    def test_selection_off_is_not_native_only(self):
        self.mutate("E1/arm1/deployment-config.json",lambda x:x["role_modes"].update(encoder="off"));self.assert_incl(self.audit(),1)
    def test_ready_native_flag_and_CPU_are_actual_evidence(self):
        p=self.capture/"E1/arm2/traces/ready.jsonl";rows=[json.loads(x) for x in p.read_text().splitlines()];rows[0]["native_profile_enabled"]=True
        lines(self.capture,"E1/arm2/traces/ready.jsonl",rows);self.assert_incl(self.audit(),2)
    def test_CPU_partition_missing_or_overlap(self):
        self.mutate("qualification/runtime.json",lambda x:x["cpu_policy"]["client_logical_ids"].__setitem__(0,0));self.assert_incl(self.audit())
    def test_patched_file_missing(self):
        (self.capture/"runtime/selection"/next(iter(q.PATCH_NAMES))).unlink();self.assert_incl(self.audit())
    def test_frozen_code_or_receipt_mutation(self):
        (self.code/"patch/harness/client_v2.py").write_text("# changed\n");self.assert_incl(self.audit())
    def test_cleanup_unknown_or_late_drain_is_incomplete(self):
        self.mutate("E1/arm3/status.json",lambda x:x.update(allocated_gpus_idle=False));self.assert_incl(self.audit(),3)
        self.mutate("E1/arm4/drains/service-N4.json",lambda x:x["observations"][-1].update(time_ns=10**30));self.assert_incl(self.audit(),4,"N4")
    def test_run_source_or_full_clock_mismatch(self):
        self.mutate("E1/arm1/N4/service/run.json",lambda x:x["source_sha256"].update(client="f"*64));self.assert_incl(self.audit(),1,"N4")
        self.mutate("E1/arm2/N4/service/run.json",lambda x:x.update(end_mono_ns=x["start_mono_ns"]+NS));self.assert_incl(self.audit(),2,"N4")
    def test_request_tail_conservation_not_success_gate(self):
        self.mutate("E1/arm1/N4/service/run.json",lambda x:x.update(terminal_count=0));self.assert_incl(self.audit(),1,"N4")
    def test_application_failure_is_not_identity_or_gain_gate(self):
        label="E1/arm1/N4/service/events.jsonl"
        rows=[json.loads(x) for x in (self.capture/label).read_text().splitlines()]
        next(x for x in rows if x.get("event")=="result" and x.get("status")=="success")["status"]="failed"
        es=lines(self.capture,label,rows)
        self.mutate("E1/arm1/N4/service/run.json",lambda x:x.update(events_sha256=es))
        self.assertEqual(self.audit()["source_identity_verdict"],"PASS")
    def test_ABBA_deployment_overlap(self):
        self.mutate("E1/arm3/status.json",lambda x:x.update(started_mono_ns=2000*NS));self.assert_incl(self.audit(),3)
    def test_windows_must_be_owned_by_deployment_interval(self):
        self.mutate("E1/arm1/status.json",lambda x:x.update(started_mono_ns=1600*NS,finished_mono_ns=1900*NS))
        r=self.audit();self.assert_incl(r,1)
        self.assertTrue(all(not x["checks"]["owned_deployment_clock_containment"] for x in r["arms"] if x["ordinal"]==1))
        self.assertTrue(all(x["qualification"]=="PASS" for x in r["arms"] if x["ordinal"]!=1))
    def test_Cold_warm_must_follow_N4_backend_drain(self):
        self.mutate("E1/arm1/cold_mmmu/warm/run.json",lambda x:x.update(start_mono_ns=1200*NS))
        r=self.audit();self.assert_incl(r,1,"cold_mmmu")
        self.assertFalse(next(x for x in r["arms"] if x["ordinal"]==1 and x["workload_id"]=="cold_mmmu")["checks"]["N4_then_Cold_nonoverlap"])
        self.assertEqual(next(x for x in r["arms"] if x["ordinal"]==1 and x["workload_id"]=="N4")["qualification"],"PASS")
    def test_malformed_capture_is_explicit_eight_unknown_rows(self):
        write(self.capture,"E1/arm1/source-qualification.json",{"roles":None});r=self.audit();self.assert_incl(r)
        self.assertEqual(len(r["arms"]),8)
    def test_drain_requires_two_empty_roles_and_deadline(self):
        d=load(self.capture,"E1/arm1/drains/service-N4.json");end=d["observations"][-1]["time_ns"]
        self.assertTrue(q.drain_ok(d,0,end));d["observations"][-1]["metrics"][0]["metrics"][0]="vllm:num_requests_running 1"
        self.assertFalse(q.drain_ok(d,0,end))


if __name__=="__main__":unittest.main()
