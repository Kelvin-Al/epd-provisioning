"""Semantics-corrected comparison; does not modify frozen predictions or v1.

Python 3.10+. Uses the exact pinned v1 analysis module for slot/identity plumbing,
then reports modeled bounds, empirical forecasts and diagnostic surrogates separately.
Actual validation remains unopened until root explicitly unseals it.
"""
from __future__ import annotations

import argparse
from datetime import datetime,timezone
import hashlib
from pathlib import Path
from statistics import fmean

import compare_frozen as original

ORIGINAL_SOURCE_SHA256="12caaaec5aeb5c4ba6747c796c34af3158e4e8a29f6801686bf9f7ad828e2010"
BOUND_METHODS=("components","trace_operational_same_basis","trace_operational_unrestricted","simple_X")
DIAGNOSTIC="isolated_elapsed_diagnostic"
EMPIRICAL="direct_saturation"


def check_original_source():
    actual=hashlib.sha256(Path(original.__file__).read_bytes()).hexdigest()
    if actual!=ORIGINAL_SOURCE_SHA256:raise ValueError("pinned read-only v1 analysis dependency differs")


def semantics(phase,method,status):
    if method in BOUND_METHODS:
        return {"kind":"modeled_partial_worker_bound" if method=="simple_X" else "modeled_declared_resource_bound",
                "point_forecast":False,"constraint_coverage":"worker_only" if method=="simple_X" else "declared_resource_graph_only",
                "meaning":"Necessary modeled load constraint conditional on demand transfer and resource assumptions; not an attainable-throughput point forecast.",
                "incomplete_status_preserved":status=="incomplete_resource_bound"}
    if method==DIAGNOSTIC:
        return {"kind":"inverse_isolated_elapsed_diagnostic","point_forecast":False,
                "meaning":"Inverse isolated encoder elapsed time is a diagnostic capacity surrogate; not an attainable-throughput point forecast."}
    if method==EMPIRICAL and phase=="B":
        return {"kind":"conditioned_empirical_sse_forecast","point_forecast":True,
                "forecast_target":"Client SSE completion rate; calibrated from fixed20s short windows and checked against fixed180s validation windows.",
                "meaning":"Condition-matched empirical finite-window throughput forecast, not a stationary-capacity or SLO guarantee."}
    return {"kind":"not_point_identified","point_forecast":False,
            "meaning":"No point prediction; absent scalar identification is an abstention, not an accuracy failure."}


def deviation(predicted,observed,qualified):
    available=predicted is not None and observed is not None and qualified
    gap=None if not available else predicted-observed
    return {"observed_rps":observed,"reference_capture_qualified":qualified,
            "signed_gap_rps":gap,"absolute_gap_rps":None if gap is None else abs(gap),
            "signed_relative_gap":None if gap is None or observed==0 else gap/observed,
            "absolute_relative_gap":None if gap is None or observed==0 else abs(gap)/observed,
            "ratio_to_observed":None if gap is None or observed==0 else predicted/observed,
            "relative_gap_undefined_at_zero_rate":observed==0}


def forecast_error(gap):
    return {"observed_rps":gap["observed_rps"],"reference_capture_qualified":gap["reference_capture_qualified"],
            "signed_error_rps":gap["signed_gap_rps"],"absolute_error_rps":gap["absolute_gap_rps"],
            "signed_relative_error":gap["signed_relative_gap"],"absolute_relative_error":gap["absolute_relative_gap"],
            "relative_error_undefined_at_zero_rate":gap["relative_gap_undefined_at_zero_rate"]}


def mean_or_none(values):return fmean(values) if values else None


def compare_semantics(freeze_a,freeze_b,arms):
    """Pure function. Call with real validation only after explicit unsealing."""
    check_original_source()
    if arms.get("synthetic_fixture") is not True:
        checked=[]
        for arm in arms["arms"]:
            capability=arm.get("audit_capabilities",{})
            if capability.get("service_readiness_conservation_checked") is not True or capability.get("current_capture_consistency_binding_checked") is not True:
                raise ValueError("actual comparison requires the checked v2 audit contract")
            if capability.get("service_readiness_conservation_complete") is not True or capability.get("current_capture_consistency_binding_complete") is not True:
                arm={**arm,"eligible":False}
            checked.append(arm)
        arms={**arms,"arms":checked}
    plumbing=original.compare(freeze_a,freeze_b,arms)
    source_index={(a["placement"],a["pool_workers"],a["seed"]):a for a in arms["arms"]}
    output=[]
    for old_arm in plumbing["arms"]:
        arm={k:v for k,v in old_arm.items() if k!="methods"};arm["methods"]={}
        source=source_index.get((arm["placement"],arm["pool_workers"],arm["seed"]),{})
        arm["audit_capabilities"]=source.get("audit_capabilities")
        arm["audit_readiness_coverage"]=source.get("audit_readiness_coverage")
        for phase in ("A","B"):
            arm["methods"][phase]={}
            for method in original.METHODS:
                old=old_arm["methods"][phase][method];predicted=old["predicted_rps"]
                meaning=semantics(phase,method,old["frozen_status"])
                e_gap=deviation(predicted,old_arm["primary_completion_rps"],old_arm["eligible"])
                sse_gap=deviation(predicted,old_arm.get("primary_sse_completion_rps"),old_arm["eligible"])
                row={"frozen_value_rps":predicted,"frozen_status":old["frozen_status"],"semantics":meaning,
                     "numeric_value_available":predicted is not None,
                     "attainment_verdict":(old_arm.get("qualification") or {}).get("attainment_verdict","INCONCLUSIVE"),
                     "point_accuracy_eligible":meaning["point_forecast"] and predicted is not None and old_arm["eligible"] and sse_gap["observed_rps"] is not None}
                if method in BOUND_METHODS:
                    row["bound_tightness"]={"encoder_ready":e_gap,"sse":sse_gap,
                        "interpretation":"Descriptive bound minus finite-window observation. A loose or incomplete necessary bound is not a failed attainable-point forecast. Attainability is not established by this gap."}
                elif method==DIAGNOSTIC:
                    row["diagnostic_reference_deviation"]={"encoder_ready":e_gap,"sse":sse_gap,
                        "interpretation":"Descriptive ablation; excluded from throughput point-forecast accuracy."}
                elif meaning["point_forecast"]:
                    row["conditioned_sse_forecast_error"]=forecast_error(sse_gap)
                    row["encoder_ready_cross_endpoint_reference_deviation"]={**e_gap,
                        "interpretation":"Reference only: calibration target was client SSE, not aggregate native output_ready."}
                else:
                    row["abstention"]={"reason":"Frozen scalar counterfactual not point-identified; no fabricated point or error.","counted_as_point_failure":False}
                arm["methods"][phase][method]=row
        output.append(arm)

    point_summary=[];bound_summary=[];diagnostic_summary=[]
    for phase in ("A","B"):
        for method in original.METHODS:
            rows=[a["methods"][phase][method] for a in output]
            meaning=rows[0]["semantics"]
            errors=[r["conditioned_sse_forecast_error"] for r in rows if r.get("point_accuracy_eligible")]
            relative=[e["absolute_relative_error"] for e in errors if e["absolute_relative_error"] is not None]
            signed=[e["signed_relative_error"] for e in errors if e["signed_relative_error"] is not None]
            point_summary.append({"freeze":phase,"method":method,"semantic_kind":meaning["kind"],"planned_slots":12,
                "declared_point_forecast_slots":12 if meaning["point_forecast"] else 0,
                "numeric_frozen_values":sum(r["numeric_value_available"] for r in rows),
                "capture_qualified_numeric_point_forecasts":len(errors),"relative_error_defined_slots":len(relative),
                "point_mean_absolute_relative_error":mean_or_none(relative),"point_mean_signed_relative_error":mean_or_none(signed),
                "not_applicable_reason":None if meaning["point_forecast"] else "A bound, diagnostic or abstention is not an attainable-throughput point forecast; it is not scored as a point-accuracy failure."})
            if method in BOUND_METHODS or method==DIAGNOSTIC:
                metric="bound_tightness" if method in BOUND_METHODS else "diagnostic_reference_deviation"
                for endpoint in ("encoder_ready","sse"):
                    gaps=[r[metric][endpoint] for r in rows]
                    absolute=[g["absolute_gap_rps"] for g in gaps if g["absolute_gap_rps"] is not None]
                    relative=[g["absolute_relative_gap"] for g in gaps if g["absolute_relative_gap"] is not None]
                    signed=[g["signed_relative_gap"] for g in gaps if g["signed_relative_gap"] is not None]
                    summary={"freeze":phase,"method":method,"semantic_kind":meaning["kind"],"endpoint":endpoint,"planned_slots":12,
                        "numeric_frozen_values":sum(r["numeric_value_available"] for r in rows),
                        "capture_qualified_numeric_reference_slots":len(absolute),"relative_gap_defined_slots":len(relative),
                        "mean_absolute_gap_rps":mean_or_none(absolute),"mean_absolute_relative_gap":mean_or_none(relative),
                        "mean_signed_relative_gap":mean_or_none(signed),"is_point_forecast_mape":False}
                    (bound_summary if method in BOUND_METHODS else diagnostic_summary).append(summary)

    index={(a["placement"],a["pool_workers"],a["seed"]):a for a in plumbing["arms"]}
    contrasts=[]
    for old in plumbing["contrasts"]:
        if old["kind"]=="P_minus_X_isolated":
            row={k:v for k,v in old.items() if k!="predicted_e_only_ms"}
            row["conditional_isolated_elapsed_model_difference_ms"]=old["predicted_e_only_ms"]
            row["scope"]="Native-ready/API-return/SSE isolated elapsed are separate. This diagnostic elapsed-model comparison is not a capacity point-accuracy score."
            contrasts.append(row);continue
        seed=old["seed"]
        if old["kind"]=="pool4_minus_pool1":
            p=old["placement"];keys=[(p,4,seed),(p,1,seed)];signs=[1,-1]
        else:keys=[("P",4,seed),("P",1,seed),("X",4,seed),("X",1,seed)];signs=[1,-1,-1,1]
        values=[index[k].get("primary_sse_completion_rps") for k in keys]
        sse_response=None if any(v is None for v in values) else sum(sign*v for sign,v in zip(signs,values))
        row={k:v for k,v in old.items() if k not in ("predicted_rate_response_rps","response_signed_prediction_error_rps","observed_rate_response_rps")}
        row["observed_encoder_ready_response_rps"]=old["observed_rate_response_rps"]
        row["observed_sse_response_rps"]=sse_response;row["methods"]={}
        scorable=old.get("all_qualified") is True
        row["reference_qualification"]="qualified_reference" if scorable else "unqualified_raw_reference_only"
        for phase in ("A","B"):
            row["methods"][phase]={}
            for method,predicted in old["predicted_rate_response_rps"][phase].items():
                kind=semantics(phase,method,"see_frozen_rows")["kind"]
                entry={"semantic_kind":kind,"frozen_modeled_difference_rps":predicted}
                if method in BOUND_METHODS:
                    raw_gap=None if predicted is None or old["observed_rate_response_rps"] is None else predicted-old["observed_rate_response_rps"]
                    entry["bound_response_minus_observed_encoder_response_rps"]=raw_gap if scorable else None
                    entry["unqualified_raw_bound_response_difference_rps"]=None if scorable else raw_gap
                    entry["interpretation"]="Difference of necessary modeled bounds is not itself a bound on the difference of attainable capacities. Descriptive response only unless separate attainability assumptions are established."
                elif method==EMPIRICAL and phase=="B":
                    raw_gap=None if predicted is None or sse_response is None else predicted-sse_response
                    entry["conditioned_sse_forecast_response_error_rps"]=raw_gap if scorable else None
                    entry["unqualified_raw_sse_response_difference_rps"]=None if scorable else raw_gap
                else:entry["interpretation"]="Diagnostic response or unavailable prediction; not a throughput point-forecast failure."
                row["methods"][phase][method]=entry
        contrasts.append(row)
    return {"schema_version":2,"kind":"semantics_separated_fixed_prediction_comparison",
        "synthetic_fixture":arms.get("synthetic_fixture",False),
        "arms":output,"contrasts":contrasts,"point_accuracy_summary":point_summary,
        "bound_tightness_summary":bound_summary,"diagnostic_deviation_summary":diagnostic_summary,
        "same_basis_equivalence":plumbing["same_basis_equivalence"],
        "same_basis_max_absolute_difference_rps":plumbing["same_basis_max_absolute_difference_rps"],
        "planned_slots":12,"actual_slots":plumbing["actual_slots"],"replication_unit":plumbing["replication_unit"],
        "statistics":"Descriptive deployment/seed contrasts only; no p-values, validation fitting, new accuracy gates or cross-semantic winner ranking.",
        "bound_point_separation":"All component/trace rates and simple_X are modeled necessary constraints. Incomplete/unknown bounds never count as failed point forecasts. Attainment INCONCLUSIVE permits qualified descriptive gaps, not an attainable-capacity claim.",
        "legacy_analysis_source_sha256":ORIGINAL_SOURCE_SHA256,"analysis_v2_source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "frozen_prediction_values_modified":False,"scientific_campaign_verdict":"INCONCLUSIVE"}


def load_v2_arm_index(path,artifact_root=None,validation_root=None):
    """Actual reports require the repaired readiness and source-binding contract.

    Incomplete v2 captures remain visible/ineligible. V1 reports cannot silently
    acquire eligibility through their older, insufficient completeness predicate.
    """
    index,index_identity=original.load(path)
    arms,identities=original.load_arm_index(path,artifact_root,validation_root)
    if index_identity["sha256"]!=identities[0]["sha256"]:raise ValueError("audit index changed during loading")
    arms["synthetic_fixture"]=index.get("synthetic_fixture") is True
    if arms["synthetic_fixture"]:
        if any("file" in entry for entry in index["arms"]):raise ValueError("synthetic canonical index cannot relabel actual audit-report paths")
        return arms,identities
    root=Path(artifact_root) if artifact_root else Path(path).parent
    capabilities={};coverage={}
    for entry in index["arms"]:
        report,identity=original.load(root/entry["file"])
        if identity["sha256"]!=entry["sha256"]:raise ValueError("audit report changed during capability loading")
        capability=report.get("capabilities",{})
        if report.get("schema_version")!=2 or capability.get("service_readiness_conservation_checked") is not True or capability.get("current_capture_consistency_binding_checked") is not True:
            raise ValueError("actual comparison requires v2 readiness-conservation and current-capture consistency-binding audit; legacy report cannot certify completeness")
        capabilities[(report["placement"],report["pool_workers"],report["seed"])]=capability
        coverage[(report["placement"],report["pool_workers"],report["seed"])]=report.get("service_native_ready_coverage")
    for arm in arms["arms"]:
        capability=capabilities[(arm["placement"],arm["pool_workers"],arm["seed"])]
        arm["audit_capabilities"]=capability
        arm["audit_readiness_coverage"]=coverage[(arm["placement"],arm["pool_workers"],arm["seed"])]
        complete=(capability.get("service_readiness_conservation_complete") is True and
                  capability.get("current_capture_consistency_binding_complete") is True)
        if not complete:
            arm["eligible"]=False
            arm["qualification_reasons"]=[*arm.get("qualification_reasons",[]),"v2_readiness_or_current_capture_binding_incomplete"]
    return arms,identities


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-a",required=True);parser.add_argument("--freeze-b",required=True)
    parser.add_argument("--arms",required=True);parser.add_argument("--artifact-root");parser.add_argument("--validation-root")
    parser.add_argument("--output",required=True)
    args=parser.parse_args();check_original_source()
    fa,ia=original.load(args.freeze_a);fb,ib=original.load(args.freeze_b)
    arms,arm_inputs=load_v2_arm_index(args.arms,args.artifact_root,args.validation_root)
    result=compare_semantics(fa,fb,arms);result["input_files"]=[ia,ib,*arm_inputs]
    result["raw_source_identity_checks"]=arms.get("raw_source_identity_checks",[])
    result["raw_validation_root_supplied"]=arms.get("raw_validation_root_supplied",False)
    result["generated_utc"]=datetime.now(timezone.utc).isoformat()
    original.save(args.output,result)
    print(original.canonical({"file":Path(args.output).name,"sha256":hashlib.sha256(Path(args.output).read_bytes()).hexdigest(),"schema_version":2}).decode())


if __name__=="__main__":main()
