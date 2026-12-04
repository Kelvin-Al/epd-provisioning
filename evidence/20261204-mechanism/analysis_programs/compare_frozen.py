"""Independent freeze replay and post-unsealing comparisons; Python 3.10+, numpy.

Does not import the frozen predictor, execute its source, launch resources, select
models or fit validation outcomes. Replay repeats only frozen calibration arithmetic.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean

import numpy as np

METHODS=("components","trace_operational_same_basis","trace_operational_unrestricted",
         "simple_X","direct_saturation","isolated_elapsed_diagnostic")
CELLS=tuple((p,k) for p in ("N","P","X") for k in (1,4))
SEEDS=(9120401,9120402)
ATOL=1e-8
RTOL=1e-9


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()


def digest(data):return hashlib.sha256(data).hexdigest()


def load(path):
    raw=Path(path).read_bytes()
    return json.loads(raw),{"file":Path(path).name,"sha256":digest(raw)}


def save(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf-8",newline="\n") as stream:
        stream.write(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n")


def number(value):
    if type(value) not in (int,float) or not math.isfinite(value):raise ValueError("non-finite numeric field or bool")
    return float(value)


def identity_cell(row):
    p=row.get("placement");k=row.get("pool_workers")
    if (p,k) not in CELLS or type(k) is not int:raise ValueError("cell outside N/P/X by pool1/4")
    expected=(f"{p.lower()}-pool{k}" if "cell_id" in row else f"{p}{k}")
    if row.get("cell_id",row.get("case_id"))!=expected:raise ValueError("cell label disagrees with placement/pool")
    return p,k


def point(row,method):
    value=row.get("methods",{}).get(method,{}).get("rate_bound_rps")
    if value is None:return None
    value=number(value)
    if value<=0:raise ValueError("nonpositive predicted bound")
    return value


class Checks:
    def __init__(self):self.rows=[]
    def exact(self,label,actual,expected):
        ok=actual==expected
        self.rows.append({"check":label,"matched":ok,**({} if ok else {"actual":actual,"expected":expected})})
        return ok
    def numeric(self,label,actual,expected):
        try:ok=math.isclose(number(actual),number(expected),rel_tol=RTOL,abs_tol=ATOL)
        except (ValueError,TypeError):ok=False
        self.rows.append({"check":label,"matched":ok,"actual":actual,"expected":expected})
        return ok
    def result(self):
        return {"matched":all(r["matched"] for r in self.rows),"check_count":len(self.rows),
                "mismatch_count":sum(not r["matched"] for r in self.rows),"checks":self.rows}


def poly_value(coefficients,v):
    # Horner evaluation independent from numpy Polynomial/production implementation.
    result=0.0
    for coefficient in reversed(coefficients):result=result*v+coefficient
    return float(result)


def poly_sum(a,b):
    out=[0.0]*max(len(a),len(b))
    for values in (a,b):
        for i,x in enumerate(values):out[i]+=x
    return out


def quadratic(xs,ys):
    """Exactly three frozen anchors: Lagrange interpolation, no model search."""
    if len(xs)!=3 or len(set(xs))!=3:raise ValueError("three distinct frozen anchors required")
    result=[0.,0.,0.]
    for i,(x,y) in enumerate(zip(xs,ys)):
        others=[xs[j] for j in range(3) if j!=i]
        a,b=others;scale=y/((x-a)*(x-b))
        result=poly_sum(result,[scale*a*b,-scale*(a+b),scale])
    return result


def affine(xs,ys):
    xm=fmean(xs);ym=fmean(ys)
    slope=sum((x-xm)*(y-ym) for x,y in zip(xs,ys))/sum((x-xm)**2 for x in xs)
    result=[ym-slope*xm,slope]
    if min(poly_value(result,min(xs)),poly_value(result,max(xs)))>=0:return result
    candidates=[]
    for endpoint,direction in ((min(xs),1),(max(xs),-1)):
        basis=[direction*(x-endpoint) for x in xs]
        slope=sum(x*y for x,y in zip(basis,ys))/sum(x*x for x in basis)
        candidates.append([-direction*slope*endpoint,direction*slope])
    return min(candidates,key=lambda c:sum((poly_value(c,x)-y)**2 for x,y in zip(xs,ys)))


def calibration(profile):
    if profile.get("phase")!="short_profile":raise ValueError("only short-profile calibration accepted in replay")
    rows=sorted(profile["anchors"],key=lambda r:r["visual_tokens"])
    if [r["visual_tokens"] for r in rows]!=[1600,3136,5184]:raise ValueError("calibration anchors differ from frozen rule")
    names=list(profile["resources"])
    means=[];serial=[]
    for row in rows:
        if row.get("status")!="qualified" or row.get("serial_n")!=24:raise ValueError("ineligible calibration anchor")
        samples=row.get("samples")
        if samples:
            if len(samples)!=24:raise ValueError("paired calibration sample count mismatch")
            mean={r:fmean(number(s["resource_ms"][r]) for s in samples) for r in names}
            elapsed=fmean(number(s["serial_e_ms"]) for s in samples)
        else:mean={r:number(row["resource_ms"][r]) for r in names};elapsed=number(row["serial_e_ms"])
        if any(v<0 for v in mean.values()) or mean["gpu"]>mean["worker_slot"]+1e-7:raise ValueError("invalid resource demand/nesting")
        means.append(mean);serial.append(elapsed)
    return rows,names,means,serial


def tables(profile):
    rows,names,means,serial=calibration(profile)
    xs=[r["visual_tokens"] for r in rows]
    g=quadratic(xs,[m["gpu"] for m in means])
    component={};unrestricted={}
    for resource in names:
        ys=[m[resource] for m in means]
        unrestricted[resource]=quadratic(xs,ys)
        if resource=="gpu":component[resource]=g
        elif resource=="worker_slot":component[resource]=poly_sum(g,affine(xs,[m["worker_slot"]-m["gpu"] for m in means]))
        else:component[resource]=affine(xs,ys)
    return rows,names,component,unrestricted,quadratic(xs,serial)


def rate(demands,capacities):
    normalized={r:number(demands[r])/number(capacities[r]) for r in demands}
    if any(v<0 for v in normalized.values()) or max(normalized.values())<=0:raise ValueError("invalid normalized demand")
    return 1000/max(normalized.values()),normalized


def replay_b_case(profile,frozen,checks):
    cell=identity_cell(frozen);label=f"B/{cell[0]}{cell[1]}"
    checks.exact(label+"/profile_case",profile["case_id"],frozen["case_id"])
    try:rows,names,component,unrestricted,serial=tables(profile)
    except ValueError:
        checks.exact(label+"/ineligible_status",frozen.get("status"),"ineligible")
        return
    v=2304;caps={r:profile["resources"][r]["capacity"] for r in names}
    checks.exact(label+"/identities",frozen["identities"],profile["identities"])
    checks.exact(label+"/target",frozen["target_visual_tokens"],v)
    for method,table in [("components",component),("trace_operational_same_basis",component),("trace_operational_unrestricted",unrestricted)]:
        d={r:poly_value(table[r],v) for r in names}
        if any(x<0 for x in d.values()) or d["gpu"]>d["worker_slot"]+1e-7:
            checks.exact(label+"/"+method+"/ineligible",frozen["methods"][method]["status"],"ineligible");continue
        expected,normalized=rate(d,caps)
        checks.numeric(label+"/"+method+"/rate",point(frozen,method),expected)
        for r,value in normalized.items():checks.numeric(label+"/"+method+"/"+r,frozen["methods"][method]["normalized_resource_ms"][r],value)
        # Check the stored curve at all calibration anchors and target, not tiny coefficients alone.
        for r in names:
            for token in [1600,2304,3136,5184]:checks.numeric(f"{label}/{method}/curve/{r}/{token}",poly_value(frozen["methods"][method]["coefficients_ms"][r],token),poly_value(table[r],token))
    for method,coeff in [("simple_X",unrestricted["worker_slot"]),("isolated_elapsed_diagnostic",serial)]:
        ms=poly_value(coeff,v)
        if ms<=0:checks.exact(label+"/"+method+"/ineligible",frozen["methods"][method]["status"],"ineligible")
        else:checks.numeric(label+"/"+method+"/rate",point(frozen,method),1000/ms)
    ys=[]
    try:
        for row in rows:
            b=row["backlog"]
            if b.get("status")!="qualified":raise ValueError("ineligible short capture")
            measured=number(b["completion_count"])/number(b["measurement_duration_s"])
            checks.numeric(f"{label}/short_rate/{row['visual_tokens']}",b["completion_rps"],measured)
            ys.append(1000/measured)
        expected_ms=poly_value(quadratic([r["visual_tokens"] for r in rows],ys),v)
        if expected_ms<=0:raise ValueError("nonpositive saturation interpolation")
        checks.numeric(label+"/direct_saturation/rate",point(frozen,"direct_saturation"),1000/expected_ms)
    except (KeyError,ValueError,ZeroDivisionError):
        checks.exact(label+"/direct_saturation/ineligible",frozen["methods"]["direct_saturation"]["status"],"ineligible")


def replay_a(base,unit,frozen,checks):
    rows,names,component,unrestricted,serial=tables(base)
    checks.exact("A/baseline_case",(base["placement"],base["pool_workers"]),("N",1))
    if unit.get("phase")!="unit_work":raise ValueError("standalone unit work required")
    wall=fmean(number(s["wall_ms"]) for s in unit["samples"])
    cpu=fmean(number(s["cpu_ms"]) for s in unit["samples"])
    dc={r:poly_value(component[r],2304) for r in names};du={r:poly_value(unrestricted[r],2304) for r in names}
    raw=(1.5*dc["worker_slot"]-dc["media_pool"])/wall
    selected=max(1,min(256,math.floor(raw+.5)))
    checks.exact("A/selected_repeats",frozen["selected_repeats"],selected)
    checks.numeric("A/repeat_target_raw",frozen["probe_repeat_selection"]["unclipped_nearest_target"],raw)
    checks.numeric("A/unit_wall_ms",frozen["probe_repeat_selection"]["unit_wall_ms"],wall)
    checks.numeric("A/unit_cpu_ms",frozen["probe_repeat_selection"]["unit_cpu_ms"],cpu)
    checks.exact("A/baseline_identities",frozen["baseline_identities"],base["identities"])
    checks.exact("A/unit_identities",frozen["probe_repeat_selection"]["unit_identities"],unit["identities"])
    seen=set()
    for prediction in frozen["predictions"]:
        p,k=identity_cell(prediction);seen.add((p,k));label=f"A/{p}{k}"
        caps={r:base["resources"][r]["capacity"] for r in names};caps["media_pool"]=k
        vectors=[]
        for initial in (dc,du):
            d=dict(initial)
            if p!="N":
                d["media_pool" if p=="P" else "worker_slot"]+=selected*wall
                if "shared_cpu" in d:d["shared_cpu"]+=selected*cpu
            vectors.append(d)
        for r in names:
            checks.numeric(label+"/demand/"+r,prediction["resource_demands_ms"][r],vectors[0][r])
            checks.numeric(label+"/capacity/"+r,prediction["resources"][r],caps[r])
        for method,d in [("components",vectors[0]),("trace_operational_same_basis",vectors[0]),("trace_operational_unrestricted",vectors[1])]:
            expected,_=rate(d,caps);checks.numeric(label+"/"+method,point(prediction,method),expected)
        checks.numeric(label+"/simple_X",point(prediction,"simple_X"),1000/(du["worker_slot"]+(selected*wall if p=="X" else 0)))
        checks.numeric(label+"/isolated_elapsed",point(prediction,"isolated_elapsed_diagnostic"),1000/(poly_value(serial,2304)+(selected*wall if p!="N" else 0)))
        checks.exact(label+"/direct_saturation_abstention",prediction["methods"]["direct_saturation"]["status"],"not_point_identified")
        checks.exact(label+"/direct_saturation_no_point",point(prediction,"direct_saturation"),None)
    checks.exact("A/six_unique_cells",sorted(seen),sorted(CELLS))


def replay(freeze_path,inputs,source_root=None,raw_root=None,expected_sha=None,rule_freeze=None):
    frozen,freeze_identity=load(freeze_path);checks=Checks();sources=[]
    if frozen.get("freeze") not in ("A","B"):raise ValueError("A or B freeze required")
    if expected_sha:checks.exact("freeze/external_expected_sha256",freeze_identity["sha256"],expected_sha)
    checks.exact("freeze/canonical_rule_sha256",digest(canonical(frozen["rule"])),frozen["rule_sha256"])
    if rule_freeze:
        original,ri=load(rule_freeze);sources.append(ri)
        for field in ("rule_sha256","predictor_source_sha256","reducer_source_sha256"):
            checks.exact("freeze/preprofile_rule/"+field,frozen[field],original[field])
    if source_root:
        root=Path(source_root)
        for name,field in [("predictor.py","predictor_source_sha256"),("reduce_profile.py","reducer_source_sha256")]:
            path=root/"predictor_implementation"/name
            checks.exact("source/"+name,digest(path.read_bytes()),frozen[field])
    given={}
    for path in inputs:
        path=Path(path)
        if path.name in given:raise ValueError("duplicate input basename; supply exact frozen input identities")
        given[path.name]=path
    loaded=[]
    for entry in frozen["input_files"]:
        if entry["file"] not in given:raise ValueError("missing exact frozen calibration input: "+entry["file"])
        data,identity=load(given[entry["file"]]);loaded.append(data);sources.append(identity)
        checks.exact("input/"+entry["file"]+"/sha256",identity["sha256"],entry["sha256"])
        if data.get("phase") not in ("short_profile","unit_work"):raise ValueError("validation input forbidden in replay")
        if raw_root and data.get("phase")=="short_profile":
            if data["case_id"]!=f"{data['placement']}{data['pool_workers']}" or (data["placement"],data["pool_workers"]) not in CELLS:
                raise ValueError("raw calibration case locator differs from frozen cell")
            cellroot=Path(raw_root)/data["case_id"]
            for raw in data["source_files"]:
                rel=Path(raw["path"])
                if rel.is_absolute() or ".." in rel.parts:raise ValueError("unsafe raw source locator")
                rawpath=cellroot/rel
                if not rawpath.resolve().is_relative_to(cellroot.resolve()):raise ValueError("raw calibration source escapes cell root")
                checks.exact("raw/"+data["case_id"]+"/"+raw["path"],digest(rawpath.read_bytes()),raw["sha256"])
    if frozen["freeze"]=="A":
        base=next(d for d in loaded if d["phase"]=="short_profile")
        unit=next(d for d in loaded if d["phase"]=="unit_work")
        replay_a(base,unit,frozen,checks)
    else:
        profiles={d["case_id"]:d for d in loaded}
        checks.exact("B/six_unique_cells",sorted(identity_cell(r) for r in frozen["predictions"]),sorted(CELLS))
        for row in frozen["predictions"]:replay_b_case(profiles[row["case_id"]],row,checks)
    return {"schema_version":1,"kind":"independent_frozen_prediction_replay",**checks.result(),
            "freeze":frozen["freeze"],"freeze_file":freeze_identity,"calibration_inputs":sources,
            "source_identity_checked":bool(source_root),"raw_calibration_identity_checked":bool(raw_root),
            "external_freeze_identity_checked":bool(expected_sha),"preprofile_rule_identity_checked":bool(rule_freeze),
            "arithmetic_tolerances":{"absolute":ATOL,"relative":RTOL,"scope":"Floating-point replay only; not scientific win gates."},
            "replay_scope":"All six method point predictions and resource curves/targets; uncertainty bootstrap not independently recomputed here.",
            "comparison_model_fitted_to_validation":False,"validation_outcomes_read":False,
            "scientific_campaign_verdict":"INCONCLUSIVE","analysis_source_sha256":digest(Path(__file__).read_bytes())}


def freeze_index(freeze):
    out={}
    for row in freeze["predictions"]:
        key=identity_cell(row)
        if key in out:raise ValueError("duplicate frozen cell")
        out[key]=row
    if set(out)!=set(CELLS):raise ValueError("freeze must retain exactly six declared cells")
    return out


def compare(freeze_a,freeze_b,arms):
    """Call only after root explicitly unseals outcomes. Tests use synthetic objects."""
    if freeze_a.get("freeze")!="A" or freeze_b.get("freeze")!="B":raise ValueError("A/B freeze identities reversed or absent")
    a=freeze_index(freeze_a);b=freeze_index(freeze_b)
    indexed={}
    for arm in arms["arms"]:
        key=(arm["placement"],arm["pool_workers"],arm["seed"])
        if key[:2] not in CELLS or key[2] not in SEEDS or type(key[1]) is not int or type(key[2]) is not int:raise ValueError("arm outside frozen 12-slot design")
        if key in indexed:raise ValueError("duplicate actual attempt for slot; attempts must be resolved and retained by independent auditor")
        indexed[key]=arm
    rows=[];contrasts=[];equivalence=[]
    for name,table in [("A",a),("B",b)]:
        for cell,case in table.items():
            comp=point(case,"components");trace=point(case,"trace_operational_same_basis")
            equivalence.append({"freeze":name,"placement":cell[0],"pool_workers":cell[1],"components_rps":comp,"trace_rps":trace,
                                "difference_rps":None if comp is None or trace is None else comp-trace})
    for p,k in CELLS:
        for seed in SEEDS:
            arm=indexed.get((p,k,seed))
            observed=None if arm is None else arm.get("primary_completion_rps")
            if observed is not None and number(observed)<0:raise ValueError("negative completion rate")
            qualified=arm is not None and arm.get("eligible") is True
            identity_status="NOT_CHECKED"
            if arm and arm.get("identities"):
                identity=arm["identities"];expected=b[(p,k)].get("identities",{})
                expected_manifests=expected.get("input_manifest_sha256",[])
                if isinstance(expected_manifests,str):expected_manifests=[expected_manifests]
                if identity.get("input_manifest_sha256") not in expected_manifests:raise ValueError("service input manifest differs from frozen calibration identity")
                if identity.get("generation")!=expected.get("generation"):raise ValueError("service generation/model parameters differ from frozen calibration")
                expected_clients=expected.get("client_source_sha256",[])
                if isinstance(expected_clients,str):expected_clients=[expected_clients]
                if identity.get("client_source_sha256") not in expected_clients:raise ValueError("service client source differs from frozen calibration identity")
                for field,expected_value in [("requested_visual_tokens",2304),("concurrency",32),("duration_s",300),("phase","service")]:
                    if identity.get(field)!=expected_value:raise ValueError("service identity differs from frozen validation design: "+field)
                identity_status="MATCH"
            record={"placement":p,"pool_workers":k,"seed":seed,"arm_id":None if arm is None else arm.get("arm_id"),
                    "status":"not_run" if arm is None else arm.get("status"),"eligible":qualified,
                    "qualification_reasons":[] if arm is None else arm.get("qualification_reasons",[]),"primary_completion_rps":observed,
                    "primary_sse_completion_rps":None if arm is None else arm.get("primary_sse_completion_rps"),
                    "observed_endpoint":"Encoder-ready fixed-window completions; SSE separately retained when present.",
                    "qualification":None if arm is None else arm.get("qualification"),
                    "prediction_workload_identity_check":identity_status,
                    "observed_windows":None if arm is None else arm.get("observed_windows"),
                    "isolated_sample_counts":None if arm is None else arm.get("isolated_sample_counts"),
                    "isolated_e_ingress_to_ready_ms":None if arm is None else arm.get("isolated_e_ingress_to_ready_ms"),
                    "isolated_encoder_api_elapsed_ms":None if arm is None else arm.get("isolated_encoder_api_elapsed_ms"),
                    "isolated_sse_e2e_ms":None if arm is None else arm.get("isolated_sse_e2e_ms"),"methods":{}}
            for name,table in [("A",a),("B",b)]:
                record["methods"][name]={}
                for method in METHODS:
                    predicted=point(table[(p,k)],method)
                    defined=predicted is not None and observed is not None and qualified
                    error=None if not defined else predicted-observed
                    record["methods"][name][method]={"predicted_rps":predicted,"frozen_status":table[(p,k)]["methods"][method]["status"],
                        "signed_error_rps":error,"absolute_error_rps":None if error is None else abs(error),
                        "signed_relative_error":None if error is None or observed==0 else error/observed,
                        "absolute_relative_error":None if error is None or observed==0 else abs(error)/observed,
                        "relative_error_undefined_at_zero_observed_rate":observed==0,
                        "interpretation":"Deviation of the declared point/bound from qualified fixed-window completion rate; an ablation/bound does not become an attainable-capacity guarantee."}
                    sse=None if arm is None else arm.get("primary_sse_completion_rps")
                    sse_error=None if not qualified or predicted is None or sse is None else predicted-number(sse)
                    record["methods"][name][method]["against_sse"]={"observed_rps":sse,"signed_error_rps":sse_error,
                        "absolute_error_rps":None if sse_error is None else abs(sse_error),
                        "signed_relative_error":None if sse_error is None or sse==0 else sse_error/sse,
                        "absolute_relative_error":None if sse_error is None or sse==0 else abs(sse_error)/sse,
                        "scope":"Separate full E+PD completion endpoint; not substituted for encoder-ready observations."}
            rows.append(record)
    for seed in SEEDS:
        for k in (1,4):
            pp=indexed.get(("P",k,seed));xx=indexed.get(("X",k,seed))
            entry={"kind":"P_minus_X_isolated","pool_workers":k,"seed":seed,
                   "both_qualified":bool(pp and xx and pp.get("eligible") is True and xx.get("eligible") is True)}
            for field in ("isolated_e_ingress_to_ready_ms","isolated_encoder_api_elapsed_ms","isolated_sse_e2e_ms"):
                entry[field]=None if not pp or not xx or pp.get(field) is None or xx.get(field) is None else pp[field]-xx[field]
            entry["predicted_e_only_ms"]={name:1000/point(table[("P",k)],"isolated_elapsed_diagnostic")-1000/point(table[("X",k)],"isolated_elapsed_diagnostic")
                if point(table[("P",k)],"isolated_elapsed_diagnostic") and point(table[("X",k)],"isolated_elapsed_diagnostic") else None for name,table in [("A",a),("B",b)]}
            entry["predicted_sse_ms"]=None;entry["scope"]="E ingress-to-ready and full E+PD SSE are separate endpoints; no equivalence margin or SSE prediction fabricated."
            contrasts.append(entry)
        for p in ("N","P","X"):
            low=indexed.get((p,1,seed));high=indexed.get((p,4,seed))
            qualified=bool(low and high and low.get("eligible") is True and high.get("eligible") is True)
            observed=None if not low or not high or low.get("primary_completion_rps") is None or high.get("primary_completion_rps") is None else high["primary_completion_rps"]-low["primary_completion_rps"]
            contrasts.append({"kind":"pool4_minus_pool1","placement":p,"seed":seed,"all_qualified":qualified,
                "observed_rate_response_rps":observed,"predicted_rate_response_rps":{
                    name:{m:None if point(table[(p,4)],m) is None or point(table[(p,1)],m) is None else point(table[(p,4)],m)-point(table[(p,1)],m) for m in METHODS}
                    for name,table in [("A",a),("B",b)]}})
        slots=[indexed.get((p,k,seed)) for p,k in [("P",4),("P",1),("X",4),("X",1)]]
        observed=None if any(x is None or x.get("primary_completion_rps") is None for x in slots) else slots[0]["primary_completion_rps"]-slots[1]["primary_completion_rps"]-slots[2]["primary_completion_rps"]+slots[3]["primary_completion_rps"]
        contrasts.append({"kind":"placement_by_pool_interaction","seed":seed,"definition":"(P4-P1)-(X4-X1)",
            "all_qualified":all(x is not None and x.get("eligible") is True for x in slots),"observed_rate_response_rps":observed,
            "predicted_rate_response_rps":{name:{m:None if any(point(table[cell],m) is None for cell in [("P",4),("P",1),("X",4),("X",1)]) else
                 point(table[("P",4)],m)-point(table[("P",1)],m)-point(table[("X",4)],m)+point(table[("X",1)],m) for m in METHODS}
                 for name,table in [("A",a),("B",b)]}})
    summaries=[]
    for entry in contrasts:
        if "predicted_rate_response_rps" in entry:
            actual=entry["observed_rate_response_rps"]
            entry["response_signed_prediction_error_rps"]={phase:{method:None if prediction is None or actual is None else prediction-actual
                   for method,prediction in method_values.items()} for phase,method_values in entry["predicted_rate_response_rps"].items()}
    for name in ("A","B"):
        for method in METHODS:
            values=[r["methods"][name][method]["absolute_relative_error"] for r in rows if r["methods"][name][method]["absolute_relative_error"] is not None]
            signed=[r["methods"][name][method]["signed_relative_error"] for r in rows if r["methods"][name][method]["signed_relative_error"] is not None]
            summaries.append({"freeze":name,"method":method,"qualified_numeric_prediction_slots":len(values),"planned_slots":12,
                              "zero_observed_rate_slots":sum(r["eligible"] and r["primary_completion_rps"]==0 for r in rows),
                              "mean_absolute_relative_error":fmean(values) if values else None,"mean_signed_relative_error":fmean(signed) if signed else None,
                              "sse_mean_absolute_relative_error":fmean([r["methods"][name][method]["against_sse"]["absolute_relative_error"] for r in rows if r["methods"][name][method]["against_sse"]["absolute_relative_error"] is not None])
                                   if any(r["methods"][name][method]["against_sse"]["absolute_relative_error"] is not None for r in rows) else None,
                              "sse_qualified_numeric_slots":sum(r["methods"][name][method]["against_sse"]["absolute_relative_error"] is not None for r in rows)})
    return {"schema_version":1,"kind":"post_unsealing_fixed_prediction_comparison","arms":rows,"contrasts":contrasts,
            "same_basis_equivalence":equivalence,
            "same_basis_max_absolute_difference_rps":max([abs(x["difference_rps"]) for x in equivalence if x["difference_rps"] is not None],default=None),
            "error_summaries":summaries,"planned_slots":12,"actual_slots":len(indexed),
            "replication_unit":"Fresh deployment within each seed block; requests/time bins are not independent repetitions.",
            "statistics":"Per-block descriptive effects and equal-slot error summaries only; no p-values, validation fitting or result-based method selection.",
            "scope":"A conditional baseline-only predictions and B condition-matched profile predictions remain separate. Direct saturation may be best; equivalent trace algebra is reported as equivalent.",
            "scientific_campaign_verdict":"INCONCLUSIVE"}


def audit_to_arm(data):
    """Adapter for qualify_attainment reports; no attainment PASS invented."""
    if data.get("phase")!="service":raise ValueError("comparison requires an audited service arm, not calibration/isolated outcomes")
    qualification=data["qualification"];observed=data["observed"]["primary"];isolated=data.get("isolated",{})
    if observed.get("interval_s")!=[60,240] or observed.get("fixed_seconds")!=180:
        raise ValueError("service primary must be fixed [60,240), 180 seconds")
    for name,window in data["observed"].items():
        for prefix in ("e_ready_completion","sse_success_completion"):
            count=window.get(prefix+"_count");rate_value=window.get(prefix+"_rps")
            if count is not None and rate_value is not None:
                if type(count) is not int or count<0:raise ValueError("invalid fixed-window completion count")
                if not math.isclose(number(rate_value),count/number(window["fixed_seconds"]),rel_tol=RTOL,abs_tol=ATOL):
                    raise ValueError("audited fixed-window rate/count arithmetic mismatch")
    consistent=qualification.get("consistency_audit_verdict")=="PASS"
    eligible=qualification.get("capture_complete") is True and consistent
    # Never substitute API return for the frozen native output_ready boundary.
    native_ready=isolated.get("native_output_ready_mean_ms",isolated.get("e_ingress_native_output_ready_mean_ms"))
    return {"arm_id":data.get("arm_id",f"{data['seed']}-{data['cell']}"),"placement":data["placement"],
            "pool_workers":data["pool_workers"],"seed":data["seed"],"status":data.get("status","terminal_audited"),
            "eligible":eligible,"qualification":qualification,
            "qualification_reasons":qualification.get("missing",[])+qualification.get("issues",[]),
            "primary_completion_rps":observed.get("e_ready_completion_rps"),
            "primary_sse_completion_rps":observed.get("sse_success_completion_rps"),
            "isolated_e_ingress_to_ready_ms":native_ready,
            "isolated_encoder_api_elapsed_ms":isolated.get("api_elapsed_mean_ms",isolated.get("e_ingress_ready_mean_ms")),
            "isolated_sse_e2e_ms":isolated.get("sse_e2e_mean_ms"),
            "isolated_sample_counts":{k:v for k,v in isolated.items() if k.endswith("count")},
            "observed_windows":data["observed"],
            "isolated_boundary_scope":"Native output_ready, API-return elapsed, and full SSE retained separately; unknown native-ready stays null.",
            "source_sha256":data.get("source_sha256",{})}


def load_arm_index(path,artifact_root=None,validation_root=None):
    """Load a canonical synthetic object or a SHA-bound index of audited reports.

    Index arms entries: {file: relative-report-path, sha256: expected digest}.
    Individual reports are never discovered by a glob or selected by results.
    """
    index,index_identity=load(path)
    root=Path(artifact_root) if artifact_root else Path(path).parent
    records=[];identities=[];raw_identities=[]
    for row in index["arms"]:
        if "file" not in row:
            if index.get("synthetic_fixture") is not True:
                raise ValueError("actual comparisons require a SHA-bound audit report index")
            records.append(row);continue
        rel=Path(row["file"])
        if rel.is_absolute() or ".." in rel.parts:raise ValueError("unsafe audit report locator")
        report= root/rel
        if not report.resolve().is_relative_to(root.resolve()):raise ValueError("audit locator escapes artifact root")
        data,identity=load(report)
        if identity["sha256"]!=row["sha256"]:raise ValueError("audit report SHA mismatch")
        identities.append({"file":rel.as_posix(),"sha256":identity["sha256"]})
        if validation_root:
            vr=Path(validation_root);cell=f"{data['placement']}{data['pool_workers']}"
            if data["cell"]!=cell or (data["placement"],data["pool_workers"]) not in CELLS or data["seed"] not in SEEDS:
                raise ValueError("audit source cell/seed identity outside frozen design")
            deployment=vr/f"{data['seed']}-{cell}"
            for label,expected in data.get("source_sha256",{}).items():
                if label.startswith("client/"):mapped="service/"+label.removeprefix("client/")
                elif label.startswith("deployment/"):mapped=label.removeprefix("deployment/")
                elif label.startswith(("traces/","epd-profile/","isolated/","service/")) or label in ("metrics.jsonl","ec-audit.jsonl","status.json"):
                    mapped=label
                else:
                    raw_identities.append({"cell":cell,"seed":data["seed"],"logical_label":label,
                                           "checked":False,"reason":"External/nondeployment artifact; audit-report SHA binds this reference only."})
                    continue
                source=(deployment/mapped)
                if not source.resolve().is_relative_to(deployment.resolve()):raise ValueError("raw source escapes deployment root")
                actual=digest(source.read_bytes())
                if actual!=expected:raise ValueError("audited raw source SHA mismatch: "+label)
                raw_identities.append({"cell":cell,"seed":data["seed"],"logical_label":label,"sha256":actual,"checked":True})
        arm=audit_to_arm(data)
        if validation_root and ("client/run.json" in data.get("source_sha256",{}) or "service/run.json" in data.get("source_sha256",{})):
            run,_=load(deployment/"service/run.json")
            arm["identities"]={"input_manifest_sha256":run["input_manifest_sha256"],"generation":run["generation"],
                "client_source_sha256":run["source_sha256"],"requested_visual_tokens":run["requested_visual_tokens"],
                "concurrency":run["concurrency"],"duration_s":run["duration_s"],"phase":run["phase"]}
        records.append(arm)
    return {"arms":records,"raw_source_identity_checks":raw_identities,"raw_validation_root_supplied":bool(validation_root)},[index_identity,*identities]


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest="command",required=True)
    r=sub.add_parser("replay");r.add_argument("--freeze",required=True);r.add_argument("--inputs",nargs="+",default=[])
    r.add_argument("--input-dir");r.add_argument("--source-root");r.add_argument("--raw-root");r.add_argument("--expected-freeze-sha")
    r.add_argument("--rule-freeze");r.add_argument("--output",required=True)
    c=sub.add_parser("compare");c.add_argument("--freeze-a",required=True);c.add_argument("--freeze-b",required=True);c.add_argument("--arms",required=True);c.add_argument("--artifact-root");c.add_argument("--validation-root");c.add_argument("--output",required=True)
    args=parser.parse_args()
    if args.command=="replay":
        inputs=[Path(p) for p in args.inputs]
        if args.input_dir:
            f,_=load(args.freeze);inputs.extend(Path(args.input_dir)/row["file"] for row in f["input_files"])
        result=replay(args.freeze,inputs,args.source_root,args.raw_root,args.expected_freeze_sha,args.rule_freeze)
    else:
        fa,ia=load(args.freeze_a);fb,ib=load(args.freeze_b);arms,arm_inputs=load_arm_index(args.arms,args.artifact_root,args.validation_root)
        result=compare(fa,fb,arms);result["input_files"]=[ia,ib,*arm_inputs]
        result["raw_source_identity_checks"]=arms.get("raw_source_identity_checks",[])
        result["raw_validation_root_supplied"]=arms.get("raw_validation_root_supplied",False)
        result["analysis_source_sha256"]=digest(Path(__file__).read_bytes())
    result["generated_utc"]=datetime.now(timezone.utc).isoformat()
    save(args.output,result)
    print(json.dumps({"file":Path(args.output).name,"sha256":digest(Path(args.output).read_bytes()),"matched":result.get("matched"),"kind":result["kind"]}))
    if result.get("matched") is False:raise SystemExit(2)


if __name__=="__main__":main()
