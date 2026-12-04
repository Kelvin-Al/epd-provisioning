"""Read explicitly unsealed, completed arms only; no fitting or sibling discovery.

Exploratory work-time transfer interpretation. Requests are not deployment replicates.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import fmean,median


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def load(path):return json.loads(path.read_text())
def lines(path):return [json.loads(s) for s in path.read_text().splitlines() if s.strip()]


def summary(values):
    if not values:return {"n":0,"mean":None,"median":None,"minimum":None,"maximum":None}
    return {"n":len(values),"mean":fmean(values),"median":median(values),"minimum":min(values),"maximum":max(values)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("raw-root","audit-root","freeze-dir","unit-cost","output-dir"):parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--arms",nargs="+",required=True);args=parser.parse_args()
    unit=load(args.unit_cost)
    if unit.get("phase")!="unit_work" or len(unit["samples"])!=20:raise ValueError("frozen20-sample standalone unit observations required")
    u_wall=summary([s["wall_ms"] for s in unit["samples"]]);u_cpu=summary([s["cpu_ms"] for s in unit["samples"]])
    reference_wall=3*u_wall["mean"];reference_cpu=3*u_cpu["mean"]
    freezes={p:load(args.freeze_dir/f"freeze-{p}.json") for p in ("A","B")}
    frozen_index={p:{(r["placement"],r["pool_workers"]):r for r in f["predictions"]} for p,f in freezes.items()}
    rows=[];checks=[];sources=[]
    def check(label,actual,expected):checks.append({"check":label,"matched":actual==expected,"actual":actual,"expected":expected})
    for arm in args.arms:
        if not re.fullmatch(r"912040[12]-[NPX][14]",arm):raise ValueError("invalid explicitly authorized arm locator")
        deployment=args.raw_root/"validation"/arm;adir=args.audit_root/arm
        status=load(deployment/"status.json")
        if status.get("execution")!="completed":raise ValueError("active/incomplete arm excluded before any scientific file read")
        report=load(adir/"attainment.json");config=load(deployment/"hook-config.json")
        cell=arm.split("-")[1];seed=int(arm.split("-")[0]);placement=cell[0];pool=int(cell[1])
        check(arm+"/case",[report["placement"],report["pool_workers"],report["seed"]],[placement,pool,seed])
        check(arm+"/R",config["repeats"],3)
        check(arm+"/fixture",config["fixture_sha256"],unit["identities"]["fixture_sha256"])
        check(arm+"/RGB",config["fixture_rgb_sha256"],unit["identities"]["fixture_rgb_sha256"])
        for field in ("service_readiness_conservation_checked","service_readiness_conservation_complete","current_capture_consistency_binding_checked","current_capture_consistency_binding_complete"):
            check(arm+"/"+field,report["capabilities"][field],True)
        for label,expected in report["source_sha256"].items():
            path=adir/"service.composed.json" if label=="consistency-audit.json" else deployment/label
            check(arm+"/source/"+label,sha(path),expected)
        sources.append({"arm":arm,"attainment_sha256":sha(adir/"attainment.json")})
        hooks=[e for path in sorted((deployment/"traces").glob("*.jsonl")) for e in lines(path)]
        phase_work={}
        for phase in ("service","isolated"):
            run=load(deployment/phase/"run.json");events=lines(deployment/phase/"events.jsonl")
            sent={e["request_id"] for e in events if e.get("event")=="dispatch"}
            terms=[e for e in events if e.get("event") in ("result","not_dispatched")]
            pattern=re.compile(r"(?:chatcmpl-)?("+re.escape(run["request_id_prefix"])+r"[0-9]{6})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?")
            work=[];invalid=[];by_id=Counter()
            for e in hooks:
                if e.get("event")!="cpu_work":continue
                match=pattern.fullmatch(e.get("request", ""))
                if not match:continue
                rid=match[1];by_id[rid]+=1
                valid=(rid in sent and e.get("status")=="completed" and e.get("repeats")==3 and e.get("completed_repeats")==3
                    and e.get("rgb_digest")==unit["identities"]["fixture_rgb_sha256"] and e.get("fixture_sha256")==unit["identities"]["fixture_sha256"]
                    and e.get("placement")==('front_pool' if placement=='P' else 'worker')
                    and all(type(e.get(k)) is int for k in ("start_ns","end_ns","thread_cpu_ns")) and e['end_ns']>=e['start_ns'] and e['thread_cpu_ns']>=0)
                if not valid:invalid.append(rid);continue
                work.append(e)
            check(arm+"/"+phase+"/invalid_aux",len(invalid),0)
            check(arm+"/"+phase+"/aux_count",len(work),0 if placement=="N" else len(sent))
            check(arm+"/"+phase+"/no_duplicate_aux",sum(v>1 for v in by_id.values()),0)
            start=run['start_mono_ns'];lo=start+60_000_000_000;hi=start+240_000_000_000
            def reduce_work(items):
                wall=summary([(e['end_ns']-e['start_ns'])/1e6 for e in items]);cpu=summary([e['thread_cpu_ns']/1e6 for e in items])
                return {'n_R3_operations':len(items),'wall_ms_per_R3':wall,'thread_CPU_ms_per_R3':cpu,
                    'wall_mean_vs_3x_standalone_unit_ratio':None if not items else wall['mean']/reference_wall,
                    'thread_CPU_mean_vs_3x_standalone_unit_ratio':None if not items else cpu['mean']/reference_cpu,
                    'interpretation':'Auxiliary R3 operation measurements only; no queue wait or native-media/processor demand included. Request samples are not deployment replicates.'}
            phase_work[phase]={'terminal_status_counts':dict(Counter(e.get('status','unknown') for e in terms)),
                'invalid_work_events':len(invalid),'full_sent_cohort':reduce_work(work)}
            if phase=='service':phase_work[phase]['primary_operation_start_cohort']={**reduce_work([e for e in work if lo<=e['start_ns']<hi]),
                'cohort_definition':'Completed R3 auxiliary operation whose start falls in service[60,240); full operation wall/CPU duration retained even if end crosses240. This is not completion throughput.'}
        primary=report['observed']['primary'];iso=report['isolated']
        row={'arm':arm,'seed':seed,'placement':placement,'pool_workers':pool,'R':3,'fixture_sha256':config['fixture_sha256'],
             'primary_E_ready_rps':primary['e_ready_completion_rps'],'primary_SSE_rps':primary['sse_success_completion_rps'],
             'isolated_E_ready_ms':iso['native_output_ready_mean_ms'],'isolated_API_return_ms':iso['api_elapsed_mean_ms'],'isolated_SSE_ms':iso['sse_e2e_mean_ms'],
             'attainment_verdict':report['qualification']['attainment_verdict'],'auxiliary_work':phase_work,'frozen_modeled_resource_bounds':{}}
        for p in ('A','B'):
            prediction=frozen_index[p][(placement,pool)];method=prediction['methods']['components'];bound=method['rate_bound_rps'];observed=primary['e_ready_completion_rps']
            row['frozen_modeled_resource_bounds'][p]={'value_rps':bound,'frozen_status':method['status'],
                'bound_minus_observed_E_rps':bound-observed,'relative_gap':(bound-observed)/observed,'nominal_binding_resources':method['nominal_bottleneck_set'],
                'kind':'Modeled necessary load bound conditional on demand transfer/coverage; descriptive gap, not attainable-point forecast accuracy.'}
        rows.append(row)
    index={(r['seed'],r['placement'],r['pool_workers']):r for r in rows};contrasts=[]
    for seed in sorted({r['seed'] for r in rows}):
        for placement in ('N','P','X'):
            low=index.get((seed,placement,1));high=index.get((seed,placement,4))
            if not low or not high:continue
            observed=high['primary_E_ready_rps']-low['primary_E_ready_rps']
            contrasts.append({'seed':seed,'kind':'pool4_minus_pool1','placement':placement,'observed_E_rps_difference':observed,
                'observed_relative_pool_response':high['primary_E_ready_rps']/low['primary_E_ready_rps']-1,
                'modeled_bound_response_rps':{p:high['frozen_modeled_resource_bounds'][p]['value_rps']-low['frozen_modeled_resource_bounds'][p]['value_rps'] for p in ('A','B')},
                'scope':'One complete seed block, descriptive only. Difference of upper constraints is not itself a bound on attainable-capacity difference.'})
        for pool in (1,4):
            pp=index.get((seed,'P',pool));xx=index.get((seed,'X',pool))
            if pp and xx:contrasts.append({'seed':seed,'kind':'P_minus_X','pool_workers':pool,
                'isolated_E_ready_ms_difference':pp['isolated_E_ready_ms']-xx['isolated_E_ready_ms'],
                'isolated_SSE_ms_difference':pp['isolated_SSE_ms']-xx['isolated_SSE_ms'],
                'observed_E_rps_difference':pp['primary_E_ready_rps']-xx['primary_E_ready_rps'],
                'scope':'No prespecified elapsed-equivalence margin; do not claim statistically equivalent isolated latency.'})
    result={'schema_version':1,'scope':'Independent exploratory interpretation of explicitly unsealed completed arms only. No active/sibling discovery; no refit or p-values.',
        'source_program_sha256':sha(Path(__file__)),'standalone_unit':{'file_sha256':sha(args.unit_cost),'n':20,'warmup_samples_excluded':len(unit.get('warmup_samples',[])),
             'wall_ms_per_repeat':u_wall,'thread_CPU_ms_per_repeat':u_cpu,'predicted_R3_wall_ms':reference_wall,'predicted_R3_thread_CPU_ms':reference_cpu,'identities':unit['identities']},
        'frozen_prediction_file_sha256':{p:sha(args.freeze_dir/f'freeze-{p}.json') for p in ('A','B')},'checks':checks,
        'check_count':len(checks),'mismatch_count':sum(not c['matched'] for c in checks),'sources':sources,'arms':rows,'contrasts':contrasts,
        'interpretation_limits':['All resource rates in A/B are modeled necessary constraints; gaps and bound responses are not attainable-point errors or a calibration championship.',
          'A uses baseline+standalone work-time transfer; B has fresh condition-matched profiles. B accuracy cannot retrospectively validate A zero-shot transfer.',
          'Observed in-path work-time transfer discrepancy is measured. CPU frequency or another cause is not identified; no trace-driven refitting is performed.',
          'Two complete six-cell seed blocks are evaluated separately; request samples do not create additional deployment replicates.',
          'Probe placement is controlled redundant real work; this does not establish a natural production speedup, semantic quality, complete black-box discovery or superiority over equivalent operational tracing.',
          'Natural input/protocol/admission were locked before these unsealed outcomes. No choice or trigger is changed using them.'],
        'scientific_campaign_verdict':'INCONCLUSIVE','remote_operations':0,'gpu_operations':0}
    args.output_dir.mkdir(parents=True,exist_ok=True)
    out=args.output_dir/'independent-interpretation.json'
    with out.open('x',encoding='utf-8') as stream:stream.write(json.dumps(result,indent=2)+'\n')
    unitline=f"Standalone20-sample mean Ã—R3: wall {reference_wall:.3f}ms; thread CPU {reference_cpu:.3f}ms. Warmups excluded."
    text=['# Exploratory work-time transfer in twelve completed arms','',
          'This is a descriptive interpretation of two complete six-cell seed blocks. No p-value, validation refit, quality claim or universal inference is made.','',unitline,'',
          '| Arm | E-ready primary rps | Isolated E-ready ms | Isolated SSE ms | A modeled bound rps | B modeled bound rps |',
          '| --- | ---: | ---: | ---: | ---: | ---: |']
    for r in rows:text.append(f"| {r['arm']} | {r['primary_E_ready_rps']:.6f} | {r['isolated_E_ready_ms']:.3f} | {r['isolated_SSE_ms']:.3f} | {r['frozen_modeled_resource_bounds']['A']['value_rps']:.6f} | {r['frozen_modeled_resource_bounds']['B']['value_rps']:.6f} |")
    text+=['','Every A/B resource value above is a modeled necessary load constraint under the declared demand-transfer assumptions. It is not an unconditional attainable-throughput point forecast. Bound tightness and model discrepancy must remain distinct from point accuracy.','',
           'A must not be judged only through B\'s better-informed condition-matched profiles. The table and pool contrasts retain A\'s baseline-only transfer discrepancies. In particular, an observed rate above a modeled constraint signals a mismatch in the estimate/assumptions; it does not violate a physical capacity law.','',
           '| Arm | Primary R3 work operations | Mean wall ms/R3 | Mean thread CPU ms/R3 | Wall / (3Ã—unit mean) | CPU / (3Ã—unit mean) |',
           '| --- | ---: | ---: | ---: | ---: | ---: |']
    for r in rows:
        if r['placement']=='N':continue
        work=r['auxiliary_work']['service']['primary_operation_start_cohort']
        text.append(f"| {r['arm']} | {work['n_R3_operations']} | {work['wall_ms_per_R3']['mean']:.3f} | {work['thread_CPU_ms_per_R3']['mean']:.3f} | {work['wall_mean_vs_3x_standalone_unit_ratio']:.4f} | {work['thread_CPU_mean_vs_3x_standalone_unit_ratio']:.4f} |")
    text+=['','These are auxiliary operations starting in[60,240), not a completion-throughput denominator or independent deployment repetitions. Queue wait is outside the CPU-work span. Isolated and full-service distributions/status counts remain in JSON. N has no auxiliary work, which does not mean no native CPU work.','',
           'The actual in-path R3 wall/thread-CPU durations test the standalone-unit scaling assumption. Any discrepancy is reported without attributing it to CPU frequency, caches or another unobserved cause. It need not uniquely explain every capacity-gap component; native-demand fitting, load transfer and hidden resources remain separate assumptions.','',
           'Within the complete blocks, isolated P/X elapsed values are compared separately from concurrent throughput. No predeclared equivalence margin exists, so this is a descriptive proximity observation. Increasing media-pool width changes P much more than X and leaves N nearly unchanged in this block; the two block-specific contrasts remain separate. The exact differences and both A/B modeled-bound responses are retained below.','']
    for item in contrasts:
        if item['kind']=='pool4_minus_pool1':
            text.append(f"- Seed{item['seed']} {item['placement']}: observed pool response {item['observed_E_rps_difference']:+.6f}rps ({100*item['observed_relative_pool_response']:+.3f}%); A modeled-bound difference {item['modeled_bound_response_rps']['A']:+.6f}, B {item['modeled_bound_response_rps']['B']:+.6f}rps.")
    text+=['','A difference of two necessary constraints is not itself a bound on a difference of attainable capacities. B\'s fresh-case measurements do not validate A\'s baseline-only intervention transfer, and equivalent same-information trace algebra remains an equally informed explanation.','',
           'Both complete blocks remain the deployment-level evidence units; thousands of requests do not create thousands of independent repetitions. All admitted/terminal statuses, source hashes and readiness capabilities are retained; failed/missing observations are not silently dropped. The campaign and attainability conclusions remain INCONCLUSIVE.','',
           'No natural-study input, parameter or admission condition was changed from these outcomes. Its separate source/pixel dimension and unresolved H/proxy/PD/memory limits remain as preregistered.','']
    with (args.output_dir/'independent-interpretation.md').open('x',encoding='utf-8') as stream:stream.write('\n'.join(text))
    print(json.dumps({'arms':len(rows),'checks':result['check_count'],'mismatches':result['mismatch_count'],'unit_wall_R3_ms':reference_wall,'unit_CPU_R3_ms':reference_cpu,
        'work':[{"arm":r['arm'],**{k:v for k,v in r['auxiliary_work']['service']['primary_operation_start_cohort'].items() if k in ('n_R3_operations','wall_ms_per_R3','thread_CPU_ms_per_R3','wall_mean_vs_3x_standalone_unit_ratio','thread_CPU_mean_vs_3x_standalone_unit_ratio')}} for r in rows if r['placement']!='N'],
        'contrasts':contrasts,'output_sha256':sha(out)}))


if __name__=='__main__':main()
