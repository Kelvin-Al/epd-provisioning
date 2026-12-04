"""Independent, local-only resource predictor. Requires Python 3.10+ and numpy.

No runtime, HTTP, SSH or scheduler imports. Calibration inputs, never validation
outcomes, are accepted. Units: milliseconds per work item; capacities: slots.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import re
from pathlib import Path
from statistics import fmean
import time

import numpy as np
from numpy.polynomial import Polynomial

RULE = {
    "schema_version": 1,
    "rule_id": "mechanism-resource-predictor-v1",
    "calibration_visual_tokens": [1600, 3136, 5184],
    "target_visual_tokens": 2304,
    "serial_target_n": 24,
    "resource_names": ["media_pool", "processor_slot", "worker_slot", "gpu", "shared_cpu"],
    "required_resources": ["media_pool", "worker_slot", "gpu"],
    "component_family": "gpu quadratic; worker=gpu+endpoint-nonnegative affine(worker-gpu); other resources endpoint-nonnegative affine",
    "trace_same_basis": "independently reduce same fitted demand table; equality is expected and disclosed",
    "trace_unrestricted": "independent unrestricted quadratic per resource",
    "simple_x": "unrestricted quadratic CPU-inclusive worker slot",
    "direct_saturation": "unrestricted quadratic milliseconds=1000/short-capture-completion-rps; same captures",
    "isolated_diagnostic": "unrestricted quadratic ingress-to-durable-E-output elapsed milliseconds; not a strong capacity baseline",
    "aggregation": "union intervals separately within each serial instance, then sum across instances; divide by capacity once",
    "capacity_rule": "1000/max_r(mean_demand_ms_r/capacity_r)",
    "nested_gpu": "GPU is nested in worker_slot; separate constraints, never add full GPU and worker as disjoint time",
    "freeze_A": {
        "permitted_inputs": "N pool1 short profile, standalone operation unit costs, qualified static metadata only",
        "repeat_target_media_to_base_worker_ratio": 1.5,
        "repeat_min": 1,
        "repeat_max": 256,
        "repeat_rounding": "floor(raw+0.5), then clip to frozen min/max",
        "N": "unchanged resource demand; only media capacity becomes declared pool count",
        "P": "add repeat_count*unit_wall to media_pool and repeat_count*unit_cpu to shared_cpu if declared",
        "X": "add repeat_count*unit_wall to worker_slot and repeat_count*unit_cpu to shared_cpu if declared; gpu unchanged",
        "assumptions": [
            "Native per-item demands invariant under pool change and added work except declared additive terms",
            "Pool slot count is nominal capacity; GIL/core/affinity/interference may falsify attainability",
            "Probe is outside GPU interval and model inputs are identical",
            "One actual forward and one work item per request; no batching transfer",
        ],
    },
    "bootstrap": {"replicates": 256, "seed": 9120499,
                  "unit": "paired per-request resource/serial vector within each anchor",
                  "scope": "descriptive calibration-sampling sensitivity, not deployment/seed confidence intervals"},
    "rate_semantics": "necessary encoder load bound; attainability, E backlog and PD headroom require independent validation",
    "no_numerical_scientific_win_gate": True,
}
METHODS = ["components", "trace_operational_same_basis", "trace_operational_unrestricted",
           "simple_X", "direct_saturation", "isolated_elapsed_diagnostic"]


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def finite(value, *, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("expected finite numeric value, excluding bool")
    if value < 0 or (positive and value <= 0):
        raise ValueError("expected positive value" if positive else "expected nonnegative value")
    return float(value)


def integer(value, *, positive=True):
    if type(value) is not int or value < (1 if positive else 0):
        raise ValueError("expected integer")
    return value


def read_json(path):
    raw = Path(path).read_bytes()
    return json.loads(raw), {"file": Path(path).name, "sha256": sha(raw)}


def exclusive_write(path, value):
    """Never silently replace a previously frozen artifact."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(data)
        stream.flush()
    return sha(target.read_bytes())


def resource_means(row, names):
    samples = row.get("samples")
    if samples:
        identifiers = [sample["request_id"] for sample in samples]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("duplicate request_id within anchor")
        vectors = [{r: finite(s["resource_ms"][r]) for r in names} for s in samples]
        means = {r: fmean(v[r] for v in vectors) for r in names}
        serial = fmean(finite(s["serial_e_ms"], positive=True) for s in samples)
        if "resource_ms" in row:
            for r in names:
                if not math.isclose(finite(row["resource_ms"][r]), means[r], rel_tol=1e-9, abs_tol=1e-9):
                    raise ValueError("aggregate/sample resource mean mismatch")
        if "serial_e_ms" in row and not math.isclose(finite(row["serial_e_ms"]), serial, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError("aggregate/sample serial mean mismatch")
        if len(samples) != row["serial_n"]:
            raise ValueError("sample count differs from serial_n")
        return means, serial
    return {r: finite(row["resource_ms"][r]) for r in names}, finite(row["serial_e_ms"], positive=True)


def validate_profile(data):
    if data.get("schema_version") != 1 or data.get("phase") != "short_profile":
        raise ValueError("only normalized schema1 short_profile inputs accepted; validation outcomes forbidden")
    if data.get("placement") not in ("N", "P", "X") or data.get("pool_workers") not in (1, 4):
        raise ValueError("case outside frozen N/P/X by pool1/4 design")
    if not isinstance(data.get("case_id"), str) or not data["case_id"]:
        raise ValueError("case_id required")
    if not data.get("identities") or not data.get("source_files"):
        raise ValueError("runtime/model/input identities and source file hashes required")
    names = list(data["resources"])
    if not set(RULE["required_resources"]) <= set(names) or not set(names) <= set(RULE["resource_names"]):
        raise ValueError("resource graph names outside frozen supported mapping")
    caps = {r: finite(data["resources"][r]["capacity"], positive=True) for r in names}
    if caps["media_pool"] != data["pool_workers"] or caps["worker_slot"] != 1 or caps["gpu"] != 1:
        raise ValueError("expected source-qualified media pool, one worker slot and one encoder GPU")
    if sorted(row["visual_tokens"] for row in data["anchors"]) != RULE["calibration_visual_tokens"]:
        raise ValueError("must retain all three frozen calibration anchors, exactly once")
    rows = []
    all_ids = set()
    for row in sorted(data["anchors"], key=lambda x: x["visual_tokens"]):
        integer(row["visual_tokens"])
        if integer(row["serial_n"]) != RULE["serial_target_n"] or row.get("status") != "qualified":
            raise ValueError("incomplete/unqualified calibration anchor; retain it as ineligible")
        means, serial = resource_means(row, names)
        if means["gpu"] > means["worker_slot"] + 1e-7:
            raise ValueError("GPU duration exceeds owning worker envelope")
        for sample in row.get("samples", []):
            if sample["request_id"] in all_ids:
                raise ValueError("request_id reused across anchors")
            all_ids.add(sample["request_id"])
            if sample["resource_ms"]["gpu"] > sample["resource_ms"]["worker_slot"] + 1e-7:
                raise ValueError("sample GPU duration exceeds worker envelope")
        rows.append({**row, "resource_ms": means, "serial_e_ms": serial})
    return names, caps, rows


def polynomial(xs, ys, degree, *, constrained_affine=False):
    p = Polynomial.fit(xs, ys, degree).convert()
    if constrained_affine and min(float(p(min(xs))), float(p(max(xs)))) < 0:
        candidates = []
        for endpoint, direction in ((min(xs), 1), (max(xs), -1)):
            basis = [direction * (x - endpoint) for x in xs]
            slope = sum(x * y for x, y in zip(basis, ys)) / sum(x*x for x in basis)
            candidates.append(Polynomial([-direction*slope*endpoint, direction*slope]))
        p = min(candidates, key=lambda q: sum((float(q(x))-y)**2 for x,y in zip(xs,ys)))
    return [float(v) for v in p.coef]


def evaluate(coefficients, v):
    return finite(float(Polynomial(coefficients)(v)))


def fit_tables(rows, names):
    xs = [row["visual_tokens"] for row in rows]
    component = {}
    for r in names:
        ys = [row["resource_ms"][r] for row in rows]
        if r == "worker_slot":
            g = polynomial(xs, [row["resource_ms"]["gpu"] for row in rows], 2)
            cpu = polynomial(xs, [row["resource_ms"][r]-row["resource_ms"]["gpu"] for row in rows], 1, constrained_affine=True)
            component[r] = (Polynomial(g)+Polynomial(cpu)).coef.tolist()
        else:
            component[r] = polynomial(xs, ys, 2 if r == "gpu" else 1, constrained_affine=r != "gpu")
    unrestricted = {r: polynomial(xs, [row["resource_ms"][r] for row in rows], 2) for r in names}
    return component, unrestricted


def component_reduce(demands, capacities):
    normalized = {r: finite(demands[r])/capacities[r] for r in demands}
    largest = max(normalized.values())
    if largest <= 0:
        raise ValueError("zero total modeled demand")
    return {"rate_bound_rps": 1000/largest, "normalized_resource_ms": normalized,
            "nominal_bottleneck_set": [r for r in normalized if math.isclose(normalized[r],largest,rel_tol=1e-12,abs_tol=1e-12)]}


def operational_reduce(demands, capacities):
    """Independent algebra: each resource imposes mu*d_r <= 1000*c_r."""
    inequalities = [(r, math.inf if demands[r] == 0 else 1000*capacities[r]/finite(demands[r])) for r in demands]
    bound = min(v for _,v in inequalities)
    return {"rate_bound_rps": bound,
            "normalized_resource_ms": {r: finite(demands[r])/capacities[r] for r in demands},
            "nominal_bottleneck_set": [r for r,v in inequalities if math.isclose(v,bound,rel_tol=1e-12,abs_tol=1e-12)]}


def predict_tables(rows, names, caps, target):
    component, unrestricted = fit_tables(rows, names)
    methods = {}
    for name,table,reducer in [("components",component,component_reduce),
                               ("trace_operational_same_basis",component,operational_reduce),
                               ("trace_operational_unrestricted",unrestricted,operational_reduce)]:
        try:
            demands={r:evaluate(table[r],target) for r in names}
            if demands["gpu"]>demands["worker_slot"]+1e-7:raise ValueError("fitted GPU exceeds worker envelope")
            methods[name]={"status":"predicted",**reducer(demands,caps),"coefficients_ms":table}
        except ValueError as exc:
            methods[name]={"status":"ineligible","rate_bound_rps":None,"reason":str(exc),"coefficients_ms":table}
    methods["trace_operational_same_basis"]["equivalence_note"]="Same resource graph and demand basis; independent inequality reduction, not an independent accuracy win."
    xs = [row["visual_tokens"] for row in rows]
    for method, ys in [("simple_X",[row["resource_ms"]["worker_slot"] for row in rows]),
                       ("isolated_elapsed_diagnostic",[row["serial_e_ms"] for row in rows])]:
        coeff = polynomial(xs,ys,2)
        try:
            demand = evaluate(coeff,target)
            methods[method] = {"status":"predicted", "rate_bound_rps":1000/finite(demand,positive=True),
                               "coefficients_ms":coeff, "target_ms":demand}
        except ValueError as exc:
            methods[method]={"status":"ineligible","rate_bound_rps":None,"reason":str(exc),"coefficients_ms":coeff}
    methods["simple_X"]["scope"] = "Worker-only bound; may omit a newly binding frontend or shared resource."
    methods["isolated_elapsed_diagnostic"]["scope"] = "Inverse isolated elapsed time is a diagnostic, not an attainable pipeline-capacity claim."
    try:
        ys=[]
        for row in rows:
            backlog = row["backlog"]
            if backlog.get("status") != "qualified":
                raise ValueError("short backlog capture unqualified")
            count=integer(backlog["completion_count"])
            duration=finite(backlog["measurement_duration_s"],positive=True)
            rate=count/duration
            if "completion_rps" in backlog and not math.isclose(finite(backlog["completion_rps"]),rate,rel_tol=1e-9,abs_tol=1e-9):
                raise ValueError("short backlog count/rate mismatch")
            ys.append(1000/rate)
        coeff=polynomial(xs,ys,2)
        demand=evaluate(coeff,target)
        methods["direct_saturation"]={"status":"predicted","rate_bound_rps":1000/finite(demand,positive=True),
            "coefficients_ms":coeff,"target_ms":demand,
            "scope":"Empirical short-capture inverse completion demand; same calibration exposure, fresh validation withheld."}
    except (KeyError,ValueError) as exc:
        methods["direct_saturation"]={"status":"ineligible","reason":str(exc),"rate_bound_rps":None}
    return methods


def bootstrap_profile(rows, names, caps, target, reps=None):
    reps=RULE["bootstrap"]["replicates"] if reps is None else reps
    if not all(row.get("samples") for row in rows):
        return {"status":"unknown","reason":"Paired per-request vectors absent; no covariance or interval fabricated.",
                "possible_bottleneck_set":names}
    rng=np.random.default_rng(RULE["bootstrap"]["seed"])
    rates={m:[] for m in METHODS if m!="direct_saturation"}
    lanes={m:{r:0 for r in names} for m in rates if m not in ("simple_X","isolated_elapsed_diagnostic")}
    invalid=0
    for _ in range(reps):
        sampled=[]
        for row in rows:
            ss=row["samples"]
            selected=[ss[int(i)] for i in rng.integers(0,len(ss),len(ss))]
            sampled.append({**row,"samples":selected,"resource_ms":{r:fmean(s["resource_ms"][r] for s in selected) for r in names},
                            "serial_e_ms":fmean(s["serial_e_ms"] for s in selected)})
        try:
            prediction=predict_tables(sampled,names,caps,target)
            for m in rates:
                if prediction[m]["status"]!="predicted":continue
                rates[m].append(prediction[m]["rate_bound_rps"])
                if m in lanes:
                    for r in prediction[m]["nominal_bottleneck_set"]:lanes[m][r]+=1
        except ValueError:
            invalid+=1
    return {"status":"descriptive_sampling_sensitivity","scope":RULE["bootstrap"]["scope"],
        "requested_replicates":reps,"invalid_replicates":invalid,"paired_vectors_preserve_covariance":True,
        "methods":{m:{"rate_percentile_2_5_97_5_rps":[float(v) for v in np.quantile(values,[.025,.975])] if values else None,
                       "valid_replicates":len(values),"invalid_replicates":reps-len(values),"nominal_bottleneck_frequency":lanes.get(m),
                       "possible_bottleneck_set":[r for r,n in lanes.get(m,{}).items() if n>0]} for m,values in rates.items()},
        "direct_saturation_uncertainty":{"status":"unknown","reason":"One short backlog window per anchor; no independent deployment interval."}}


def predict_case(data):
    start=time.perf_counter_ns()
    try:
        names,caps,rows=validate_profile(data)
        target=RULE["target_visual_tokens"]
        methods=predict_tables(rows,names,caps,target)
        uncertainty=bootstrap_profile(rows,names,caps,target)
        difference=(methods["components"]["rate_bound_rps"]-methods["trace_operational_same_basis"]["rate_bound_rps"]
                    if methods["components"]["status"]=="predicted" else None)
        return {"case_id":data["case_id"],"placement":data["placement"],"pool_workers":data["pool_workers"],
                "seed":data.get("seed"),"status":"predicted","identities":data["identities"],
                "target_visual_tokens":target,"resources":data["resources"],"methods":methods,
                "uncertainty":uncertainty,"same_basis_rate_difference_rps":difference,
                "analysis_cpu_wall_ms":(time.perf_counter_ns()-start)/1e6}
    except (KeyError,TypeError,ValueError) as exc:
        return {"case_id":data.get("case_id"),"placement":data.get("placement"),"pool_workers":data.get("pool_workers"),
                "seed":data.get("seed"),"status":"ineligible","reason":str(exc),
                "methods":{m:{"status":"ineligible","rate_bound_rps":None} for m in METHODS}}


def unit_means(unit):
    if unit.get("phase")!="unit_work" or not unit.get("samples") or not unit.get("identities"):
        raise ValueError("standalone unit_work with samples and operation/JPEG/RGB identities required")
    if type(unit.get("repeats_per_sample")) is not int or unit["repeats_per_sample"]!=1:
        raise ValueError("unit observation must measure exactly one operation")
    for key in ("operation_source_sha256","fixture_sha256","fixture_rgb_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}",unit["identities"].get(key,"")):
            raise ValueError("unit operation/fixture identity missing")
    if any(s.get("rgb_digest")!=unit["identities"]["fixture_rgb_sha256"] for s in unit["samples"]):
        raise ValueError("unit decoded RGB identity mismatch")
    return fmean(finite(s["wall_ms"],positive=True) for s in unit["samples"]), fmean(finite(s["cpu_ms"]) for s in unit["samples"])


def bootstrap_a(rows,names,caps,unit,repeat):
    if not all(row.get("samples") for row in rows):
        return {"status":"unknown","reason":"No paired baseline vectors; counterfactual uncertainty cannot be identified.",
                "possible_bottleneck_set":names}
    rng=np.random.default_rng(RULE["bootstrap"]["seed"])
    collected={f"{p.lower()}-pool{k}":{"rates":[],"lanes":{r:0 for r in names}} for p in ("N","P","X") for k in (1,4)}
    invalid=0;reps=RULE["bootstrap"]["replicates"]
    for _ in range(reps):
        sampled=[]
        for row in rows:
            ss=row["samples"];selected=[ss[int(i)] for i in rng.integers(0,len(ss),len(ss))]
            sampled.append({**row,"resource_ms":{r:fmean(s["resource_ms"][r] for s in selected) for r in names}})
        us=unit["samples"];selected_units=[us[int(i)] for i in rng.integers(0,len(us),len(us))]
        wall=fmean(s["wall_ms"] for s in selected_units);cpu=fmean(s["cpu_ms"] for s in selected_units)
        try:
            component,_=fit_tables(sampled,names)
            demands={r:evaluate(component[r],RULE["target_visual_tokens"]) for r in names}
            for p in ("N","P","X"):
                for k in (1,4):
                    d=dict(demands);capacity={**caps,"media_pool":float(k)}
                    if p!="N":
                        d["media_pool" if p=="P" else "worker_slot"]+=repeat*wall
                        if "shared_cpu" in d:d["shared_cpu"]+=repeat*cpu
                    out=component_reduce(d,capacity);collector=collected[f"{p.lower()}-pool{k}"]
                    collector["rates"].append(out["rate_bound_rps"])
                    for r in out["nominal_bottleneck_set"]:collector["lanes"][r]+=1
        except ValueError:invalid+=1
    return {"status":"descriptive_sampling_sensitivity","scope":RULE["bootstrap"]["scope"],
        "paired_baseline_and_unit_vectors":True,"fixed_selected_repeats_not_retuned":repeat,
        "requested_replicates":reps,"invalid_replicates":invalid,
        "cells":{key:{"components_and_same_basis_trace_rate_percentile_2_5_97_5_rps":
                         [float(v) for v in np.quantile(c["rates"],[.025,.975])] if c["rates"] else None,
                      "valid_replicates":len(c["rates"]),"nominal_bottleneck_frequency":c["lanes"],
                      "possible_bottleneck_set":names if invalid else [r for r,n in c["lanes"].items() if n>0]}
                  for key,c in collected.items()},
        "scope_limit":"Does not quantify unmodeled resource effects or multiplicity/invariance errors; no deployment-level confidence claim."}


def freeze_a(base,unit):
    names,caps,rows=validate_profile(base)
    if base["placement"]!="N" or base["pool_workers"]!=1:
        raise ValueError("Freeze A accepts native low-pool baseline only")
    wall,cpu=unit_means(unit)
    if base["identities"].get("fixture_sha256",unit["identities"]["fixture_sha256"])!=unit["identities"]["fixture_sha256"]:
        raise ValueError("native baseline and standalone unit use different work fixtures")
    ct,ut=fit_tables(rows,names)
    v=RULE["target_visual_tokens"]
    base_c={r:evaluate(ct[r],v) for r in names}
    base_u={r:evaluate(ut[r],v) for r in names}
    base_serial=evaluate(polynomial([row["visual_tokens"] for row in rows],[row["serial_e_ms"] for row in rows],2),v)
    raw=(RULE["freeze_A"]["repeat_target_media_to_base_worker_ratio"]*base_c["worker_slot"]-base_c["media_pool"])/wall
    repeat=max(RULE["freeze_A"]["repeat_min"],min(RULE["freeze_A"]["repeat_max"],math.floor(raw+.5)))
    predictions=[]
    for placement in ("N","P","X"):
        for pool in (1,4):
            capacity={**caps,"media_pool":float(pool)}
            vectors=[]
            for original in (base_c,base_u):
                d=dict(original)
                if placement!="N":
                    d["media_pool" if placement=="P" else "worker_slot"]+=repeat*wall
                    if "shared_cpu" in d:d["shared_cpu"]+=repeat*cpu
                vectors.append(d)
            dc,du=vectors
            simple_x=base_u["worker_slot"]+(repeat*wall if placement=="X" else 0)
            predictions.append({"cell_id":f"{placement.lower()}-pool{pool}","placement":placement,"pool_workers":pool,
                "resource_demands_ms":dc,"resources":capacity,"methods":{
                    "components":{"status":"conditional_prediction",**component_reduce(dc,capacity)},
                    "trace_operational_same_basis":{"status":"conditional_prediction",**operational_reduce(dc,capacity)},
                    "trace_operational_unrestricted":{"status":"conditional_prediction",**operational_reduce(du,capacity)},
                    "simple_X":{"status":"incomplete_resource_bound","rate_bound_rps":1000/simple_x,
                                "scope":"Same added-work metadata; cannot rule out an unmodeled frontend constraint."},
                    "isolated_elapsed_diagnostic":{"status":"diagnostic_prediction","rate_bound_rps":1000/(base_serial+(repeat*wall if placement!="N" else 0)),
                                "scope":"Same added wall-cost metadata, same P/X isolated elapsed prediction; inverse elapsed is not a capacity claim."},
                    "direct_saturation":{"status":"not_point_identified","rate_bound_rps":None,
                                "reason":"A scalar native capacity alone does not identify post-placement slack. It receives the same knob metadata; no fabricated point or failure score."}}})
    return {"freeze":"A","permitted_data_scope":"N low only + standalone unit costs + static graph",
        "selected_repeats":repeat,
        "probe_repeat_selection":{"repeat_count":repeat,"unclipped_nearest_target":raw,"unit_wall_ms":wall,"unit_cpu_ms":cpu,
                                  "target_is_construction_not_win_gate":True,"unit_identities":unit["identities"]},
        "baseline_identities":base["identities"],"assumptions":RULE["freeze_A"]["assumptions"],"predictions":predictions,
        "uncertainty":bootstrap_a(rows,names,caps,unit,repeat)}


def provenance():
    return {"rule_sha256":sha(canonical(RULE)),"predictor_source_sha256":sha(Path(__file__).read_bytes()),
            "reducer_source_sha256":sha(Path(__file__).with_name("reduce_profile.py").read_bytes()),
            "python":platform.python_version(),"numpy":np.__version__,"generated_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),
            "resource_operations":{"remote":0,"gpu":0},"rule":RULE}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="command",required=True)
    rule=subs.add_parser("freeze-rule");rule.add_argument("--output",required=True)
    aa=subs.add_parser("freeze-a");aa.add_argument("--baseline",required=True);aa.add_argument("--unit-work","--unit-cost",dest="unit_work",required=True);aa.add_argument("--output",required=True)
    bb=subs.add_parser("freeze-b");bb.add_argument("--profiles",nargs="+",required=True);bb.add_argument("--output",required=True)
    red=subs.add_parser("reduce");red.add_argument("--cell-dir",required=True);red.add_argument("--cell",required=True)
    red.add_argument("--placement",choices=["N","P","X"],required=True);red.add_argument("--pool-workers",type=int,choices=[1,4],required=True)
    red.add_argument("--output",required=True)
    args=parser.parse_args(argv)
    if args.command=="freeze-rule":result={"freeze":"rule-before-profiles",**provenance()}
    elif args.command=="reduce":
        from reduce_profile import reduce_cell
        result=reduce_cell(Path(args.cell_dir),args.cell,args.placement,args.pool_workers)
        result["provenance"]=provenance()
    elif args.command=="freeze-a":
        baseline,bs=read_json(args.baseline);unit,us=read_json(args.unit_work)
        result={**freeze_a(baseline,unit),**provenance(),"input_files":[bs,us]}
    else:
        cases=[];inputs=[];ids=set()
        paths=[]
        for item in args.profiles:
            path=Path(item)
            paths.extend(sorted(path.glob("*.json")) if path.is_dir() else [path])
        for path in paths:
            data,identity=read_json(path)
            if data.get("phase")!="short_profile":raise ValueError("profiles directory must contain only normalized short profiles; validation outcomes forbidden")
            if data.get("case_id") in ids:raise ValueError("duplicate case id")
            ids.add(data.get("case_id"));cases.append(predict_case(data));inputs.append(identity)
        expected={(p,k) for p in ("N","P","X") for k in (1,4)}
        observed={(c.get("placement"),c.get("pool_workers")) for c in cases}
        if len(cases)!=6 or observed!=expected:
            raise ValueError("Freeze B requires exactly the six predeclared N/P/X by pool1/4 short-profile cells; retain missing cells in campaign accounting")
        result={"freeze":"B","predictions":cases,"input_files":inputs,**provenance(),
                "scope":"All case short profiles frozen before any fresh validation; not unknown-intervention zero-shot evidence.",
                "all_cases_retained":True}
    digest=exclusive_write(args.output,result)
    print(json.dumps({"output":Path(args.output).name,"sha256":digest,"freeze":result.get("freeze",result.get("phase"))}))


if __name__=="__main__":main()
