"""Add explicit service-ready conservation and audit binding to preserved v1.

No frozen measurement/checker/hook is changed. No numeric victory gate.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import heapq
import json
from pathlib import Path
import re

import qualify_attainment as legacy

V1_SHA256 = "94ef5f7442278cd86ff15310573c778baaec4699af624897dbd84a17fc85cc1f"
CHECKER_SHA256 = "10cff6ad429fce194cde2fc01bf3209d1de0d0f41e97ed884c2e8d98ce25c17d"
SUPPLEMENT_SHA256 = "925fc095baa3a30ac5dba31995f5b5ce6187ce49ebdae9bcead32cfca56be563"
CLIENT_SHA256 = "2ab947aef3df1815f0415536a8333309091b7198c430a3b35a32229dfd8df8cc"
REPLACED_CHECK = "frozen_images_and_executed_payloads"
CHECKS = {"actual_output_budget", "actual_visual_tokens", "admission_cutoff_and_concurrency", "admitted_identity_contract",
    "client_jsonl", "client_source_binding", "client_worker_exceptions", "cold_cache_first_decisions", "complete_observation",
    REPLACED_CHECK, "latency_recomputation", "lifecycle_and_contiguous_indices", "mechanism_trace_schema_and_guards",
    "native_gpu_duration_coverage", "native_media_pool_observation", "one_actual_forward_per_success", "per_admitted_id_accounting",
    "phase_and_load_contract", "probe_work_and_ownership", "run_clock_contract", "symmetric_stop_observation"}


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def consistency_binding(audit, run, client_dir):
    reasons=[]
    actual={"run.json":sha(client_dir/"run.json"),"events.jsonl":sha(client_dir/"events.jsonl"),
            "input_manifest":run.get("input_manifest_sha256"),"client_source":run.get("source_sha256")}
    if not isinstance(audit,dict):return {"verdict":"INCONCLUSIVE","reasons":["consistency_audit_missing"],"kind":"missing"}
    composed=audit.get("kind")=="explicit_wire_contract_supplement_composition"
    if composed:
        kind="additive_wire_contract_composition"
        verdict=audit.get("composed_consistency_verdict","INCONCLUSIVE")
        wire=audit.get("wire_supplement",{})
        source=wire.get("source_sha256",{})
        checks=audit.get("all_other_base_checks_retained",[])
        original=audit.get("original_check_retained",[])
        if audit.get("supplement_source_sha256")!=SUPPLEMENT_SHA256 or audit.get("base_validator_sha256")!=CHECKER_SHA256:
            reasons.append("unrecognized_supplement_or_base_source")
        if not re.fullmatch(r"[0-9a-f]{64}",str(audit.get("base_report_sha256",""))):reasons.append("base_report_identity_missing")
        if (audit.get("replaced_check_id_only")!=REPLACED_CHECK or len(original)!=1 or original[0].get("id")!=REPLACED_CHECK
                or original[0].get("verdict")!="FAIL" or audit.get("base_audit_verdict_retained")!="FAIL"):
            reasons.append("original_false_wire_FAIL_not_retained")
        if len(checks)!=20 or {row.get("id") for row in checks}!=CHECKS-{REPLACED_CHECK} or any(row.get("verdict")!="PASS" for row in checks):
            reasons.append("other_frozen_checks_not_retained_as_complete_PASS_set")
        if wire.get("wire_verdict")!="PASS" or audit.get("composition_reasons") or audit.get("campaign_verdict")!="INCONCLUSIVE":
            reasons.append("composition_not_the_supported_explicit_correction")
        source={**source,"client_source":source.get("actual_frozen_client")}
    else:
        kind="immutable_base_audit"
        verdict=audit.get("audit_verdict","INCONCLUSIVE")
        source=audit.get("source_sha256",{})
        if audit.get("validator_sha256")!=CHECKER_SHA256:reasons.append("unrecognized_base_validator_source")
    if verdict not in ("PASS","FAIL","INCONCLUSIVE"):reasons.append("invalid_consistency_verdict");verdict="INCONCLUSIVE"
    for name,value in actual.items():
        if value is None or source.get(name)!=value:reasons.append("current_"+name+"_binding_mismatch")
    if actual["client_source"]!=CLIENT_SHA256:reasons.append("run_client_not_the_frozen_actual_client")
    return {"kind":kind,"verdict":verdict if not reasons else "INCONCLUSIVE","reasons":reasons,
            "original_base_audit_verdict_retained":audit.get("base_audit_verdict_retained",audit.get("audit_verdict")),
            "base_report_sha256":audit.get("base_report_sha256"),
            "binding_scope":"Current run/events bytes plus their frozen input-manifest/client-source identities; external underlying images/client are independently checked by the bound frozen audit/supplement."}


def readiness_conservation(chains, native, run, api_pids):
    """Feasible aggregate point/interval matching, never claimed per-ID proof."""
    start=run.get("start_mono_ns");end=run.get("end_mono_ns")
    if not legacy.integer(start) or not legacy.integer(end) or end<start:
        return {"status":"INCONCLUSIVE","reasons":["complete_service_capture_boundary_missing"],"expected_completed_E_attempts":len(chains)}
    end=max([end]+[row["end_ns"] for row in chains])
    points=[row for row in native if row.get("stage")=="output_ready" and row.get("pid") in api_pids
            and legacy.integer(row.get("start_ns")) and row.get("start_ns")==row.get("end_ns") and start<=row["start_ns"]<=end]
    matched=0;unmatched=[];groups=defaultdict(list)
    for row in chains:groups[row["api_pid"]].append(row)
    for pid in api_pids:
        intervals=sorted((row["worker_end_ns"],row["end_ns"],i) for i,row in enumerate(groups[pid]))
        pending=[];index=0
        for point in sorted(row["start_ns"] for row in points if row["pid"]==pid):
            while index<len(intervals) and intervals[index][0]<=point:
                lo,hi,key=intervals[index];heapq.heappush(pending,(hi,key));index+=1
            while pending and pending[0][0]<point:heapq.heappop(pending)
            if pending:heapq.heappop(pending);matched+=1
            else:unmatched.append({"pid":pid,"time_ns":point})
    missing=len(chains)-matched
    reasons=[]
    if not chains:reasons.append("no_completed_service_E_chain_for_coverage")
    if missing:reasons.append("completed_E_chains_without_feasible_native_ready")
    if unmatched:reasons.append("extra_or_temporally_impossible_native_ready_points")
    return {"status":"observed_aggregate_conservation" if not reasons else "INCONCLUSIVE","reasons":reasons,
            "coverage_start_ns":start,"coverage_end_ns":end,"expected_completed_E_attempts":len(chains),
            "observed_service_native_ready_points":len(points),"feasibly_matched_points":matched,
            "missing_or_impossible_E_ready_matches":missing,"unmatched_native_ready_points":unmatched,
            "matching_rule":"Same API pid, native point in [completed logical worker end, API end]; earliest-deadline feasible interval matching.",
            "limit":"Existence of a one-to-one time matching establishes aggregate coverage, not actual per-request identities or a unique matching. Failed/unfinished SSE requests remain included when their E chains completed."}


def diagnose(deployment,client_dir=None,isolated_dir=None,consistency_audit=None,bindings=()):
    if sha(legacy.__file__)!=V1_SHA256:raise ValueError("Preserved v1 analysis source changed")
    deployment=Path(deployment);client_dir=Path(client_dir) if client_dir else deployment/"service"
    report=legacy.diagnose(deployment,client_dir,isolated_dir,consistency_audit,bindings)
    report["analysis_version"]="2.0.0"
    report["schema_version"]=2
    report["base_analysis_source_sha256"]=V1_SHA256
    report["analysis_source_sha256"]=sha(__file__)
    if "observed" not in report:return report
    capture=legacy.Capture(deployment)
    run=capture.read(client_dir/"run.json","client/run.json")
    events=capture.read(client_dir/"events.jsonl","client/events.jsonl",lines=True)
    hooks=[];native=[]
    for folder,target in (("traces",hooks),("epd-profile",native)):
        for path in sorted((deployment/folder).glob("*.jsonl")):target.extend(capture.read(path,f"{folder}/{path.name}",lines=True))
    keys={row.get("request_id") for row in events if row.get("event") in ("admit","result","not_dispatched")}
    identify=legacy.request_mapper(run,keys)
    chains,rejected=legacy.endpoint_chains(hooks,identify)
    api_pids={row.get("pid") for row in hooks if row.get("event") in ("api_span","api_observed") and identify(row.get("request")) and legacy.integer(row.get("pid"))}
    coverage=readiness_conservation(chains,native,run,api_pids)
    missing=report["qualification"]["missing"]
    issues=report["qualification"]["issues"]
    if coverage["status"]!="observed_aggregate_conservation":
        missing.append("service_native_output_ready_aggregate_conservation")
        for window in report["observed"].values():
            window["unqualified_native_ready_completion_count"]=window.get("e_ready_completion_count")
            window["unqualified_native_ready_completion_rps"]=window.get("e_ready_completion_rps")
            window["e_ready_completion_count"]=None;window["e_ready_completion_rps"]=None
            window["native_ready_coverage_verdict"]="INCONCLUSIVE"
    else:
        for window in report["observed"].values():window["native_ready_coverage_verdict"]="observed_aggregate_conservation"
    audit=capture.read(Path(consistency_audit),"consistency-audit.json") if consistency_audit else None
    for name,value in capture.hashes.items():
        if report["source_sha256"].get(name)!=value:issues.append("capture_changed_during_analysis:"+name)
    if capture.issues:issues.extend(capture.issues)
    binding=consistency_binding(audit,run,client_dir)
    report["consistency_binding"]=binding
    report["qualification"]["consistency_audit_verdict"]=binding["verdict"]
    if binding["reasons"]:missing.append("current_capture_consistency_binding")
    report["service_native_ready_coverage"]=coverage
    report["capabilities"]={"service_readiness_conservation_checked":True,
        "service_readiness_conservation_complete":coverage["status"]=="observed_aggregate_conservation",
        "current_capture_consistency_binding_checked":True,
        "current_capture_consistency_binding_complete":not binding["reasons"]}
    report["qualification"].update(missing=sorted(set(missing)),issues=sorted(set(issues)),capture_complete=not missing and not issues)
    report["limits"].extend([
        "Version2 requires aggregate native-ready conservation for completed admitted E child chains across the whole capture including drain. Isolated ready points cannot substitute for service coverage; no positive-throughput threshold is used.",
        "Original base audit FAIL is retained under explicit pinned wire composition. A composed consistency PASS is not a rewrite to base PASS or scientific acceptance."])
    return report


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
    print(json.dumps({"cell":report.get("cell"),"qualification":report["qualification"],"native_ready_coverage":report.get("service_native_ready_coverage")}))


if __name__=="__main__":main()
