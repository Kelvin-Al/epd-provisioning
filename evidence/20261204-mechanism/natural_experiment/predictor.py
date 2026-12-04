"""Single new-workload point only: shared profiles, declared bounds and SSE reference."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import fmean

import validator

VISUAL_TOKENS=2304
RESOURCES=("media_pool","processor_slot","worker_slot","gpu")


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def load(path):return json.loads(Path(path).read_bytes())
def lines(path):return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
def good(row):return row.get("status") in ("completed","returned","success")
def finite(value):return type(value) in (int,float) and math.isfinite(value) and value>=0


def one(rows,name):
    if len(rows)!=1:raise ValueError("missing_or_duplicate_"+name)
    return rows[0]


def canonical(value):
    if not isinstance(value,str):return None
    match=__import__('re').fullmatch(r'(mech3-[A-Za-z0-9_-]+-[0-9]+-[0-9]{6})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?',value.removeprefix('chatcmpl-'))
    return match[1] if match else None


def contains(parent,row):return parent['start_ns']<=row.get('start_ns',-1)<=row.get('end_ns',-1)<=parent['end_ns']


def union_ms(rows):
    groups=defaultdict(list)
    for row in rows:
        start,end=row.get('start_ns'),row.get('end_ns');pid,tid=row.get('pid'),row.get('tid',row.get('thread'))
        if any(type(value) is not int for value in (start,end,pid,tid)) or start<0 or end<start:raise ValueError('invalid_owned_interval')
        groups[(pid,tid)].append((start,end))
    total=0
    for intervals in groups.values():
        cursor=None
        for start,end in sorted(intervals):
            total+=max(0,end-max(start,cursor if cursor is not None else start));cursor=max(end,cursor if cursor is not None else end)
    return total/1e6


def check_profile(deployment,input_manifest,client_source):
    deployment,input_manifest,client_source=map(Path,(deployment,input_manifest,client_source))
    base={'schema_version':1,'kind':'natural_fixed_point_profile','case_id':deployment.name,'placement':'N',
          'actual_visual_tokens':2304,'auxiliary_work_calls':0,'old_V_curve_reused':False,'campaign_verdict':'INCONCLUSIVE'}
    try:
        config=load(deployment/'hook-config.json');config['_config_sha256']=sha(deployment/'hook-config.json')
        if config.get('case')!='N' or config.get('pool_workers') not in (1,4) or deployment.name!='N'+str(config['pool_workers']):raise ValueError('N_pool_config_mismatch')
        hookfiles=sorted((deployment/'traces').glob('*.jsonl'));nativefiles=sorted((deployment/'epd-profile').glob('*.jsonl'))
        cachefiles=[deployment/'ec-audit.jsonl']
        audits={}
        for phase in ('serial','backlog'):
            run_dir=deployment/f'profile-{phase}-2304'
            audits[phase]=validator.audit(run_dir,input_manifest,hookfiles,nativefiles,config,client_source,cachefiles)
        base['audit_reports']=audits;base['pool_workers']=config['pool_workers']
        statuses=[row['audit_verdict'] for row in audits.values()]
        base['audit_verdict']='FAIL' if 'FAIL' in statuses else 'INCONCLUSIVE' if 'INCONCLUSIVE' in statuses else 'PASS'
        if base['audit_verdict']!='PASS':base['profile_qualification']=base['audit_verdict'];return base
        hooks=[row for path in hookfiles for row in lines(path)];native=[row for path in nativefiles for row in lines(path)]
        by_request=defaultdict(lambda:defaultdict(list));native_by_request=defaultdict(lambda:defaultdict(list))
        for row in hooks:
            for name in row.get('request_ids',[row.get('request')]):
                key=canonical(name)
                if key:by_request[key][row.get('event')].append(row)
        for row in native:
            for name in row.get('request_ids',[row.get('request_id')]):
                key=canonical(name)
                if key:native_by_request[key][row.get('stage')].append(row)
        serial=deployment/'profile-serial-2304';backlog=deployment/'profile-backlog-2304'
        sr,br=load(serial/'run.json'),load(backlog/'run.json')
        samples=[]
        for dispatched in [row for row in lines(serial/'events.jsonl') if row.get('event')=='dispatch']:
            rid=dispatched['request_id'];events=by_request[rid];ne=native_by_request[rid]
            api=one(events['api_span'],'api');worker=one(events['worker_span'],'worker');media=one(events['native_media'],'native_media')
            if not all(good(row) for row in (api,worker,media)) or events['cpu_work']:raise ValueError('native_no_aux_span_contract')
            processor=one([row for row in native if row.get('stage')=='processor' and row.get('pid')==api.get('pid') and contains(api,row)],'processor')
            ready=one([row for row in native if row.get('stage')=='output_ready' and row.get('pid')==api.get('pid') and contains(api,row)],'native_output_ready')
            if ready['start_ns']<worker['end_ns']:raise ValueError('ready_precedes_worker_release')
            nw=one(ne['worker'],'CUDA_worker');gpu=nw.get('gpu_ms')
            if not finite(gpu) or gpu<=0:raise ValueError('CUDA_duration_missing')
            demand={'media_pool':union_ms([media]),'processor_slot':union_ms([processor]),'worker_slot':union_ms([worker]),'gpu':gpu}
            if gpu>demand['worker_slot']+1e-6:raise ValueError('CUDA_outside_worker_envelope')
            if any(not finite(value) or value<=0 for value in demand.values()):raise ValueError('resource_demand_not_identified')
            samples.append({'request_id':rid,'resource_ms':demand,'serial_native_ready_ms':(ready['start_ns']-api['start_ns'])/1e6,
                'api_elapsed_ms':(api['end_ns']-api['start_ns'])/1e6,'payload_sha256':dispatched.get('executed_payload_sha256')})
        if len(samples)!=24:raise ValueError('serial24_resource_samples_required')
        start=br['start_mono_ns'];end=start+20_000_000_000
        results=[row for row in lines(backlog/'events.jsonl') if row.get('event') in ('result','not_dispatched')]
        count=sum(row.get('status')=='success' and row.get('finish_reason') in ('stop','length') and row.get('sse_done_marker') is True
                  and type(row.get('done_mono_ns')) is int and start<=row['done_mono_ns']<end for row in results)
        sourcepaths=[deployment/'hook-config.json',deployment/'command-contract.jsonl',input_manifest,client_source,*hookfiles,*nativefiles,*cachefiles,
            serial/'run.json',serial/'events.jsonl',backlog/'run.json',backlog/'events.jsonl']
        identity=[]
        for path in sourcepaths:
            try:name=path.relative_to(deployment).as_posix()
            except ValueError:name='external_input_manifest' if path==input_manifest else 'external_frozen_client'
            identity.append({'path':name,'sha256':sha(path)})
        base.update(profile_qualification='PASS',samples=samples,resource_mean_ms={name:fmean(row['resource_ms'][name] for row in samples) for name in RESOURCES},
            serial_native_ready_mean_ms=fmean(row['serial_native_ready_ms'] for row in samples),
            backlog={'measurement_duration_s':20,'SSE_success_completion_count':count,'SSE_success_completion_rps':count/20,
                     'all_terminal_statuses':dict(Counter(row.get('status','UNKNOWN') for row in results)),
                     'boundary':'Independent client SSE completion clock [start,start+20s); a zero count remains zero, never a performance abort.'},
            resources={'media_pool':{'capacity':config['pool_workers']},'processor_slot':{'capacity':1},'worker_slot':{'capacity':1},'gpu':{'capacity':1}},
            source_files=identity,source_program_sha256=sha(__file__),validator_sha256=sha(validator.__file__),
            qualification_scope='Input/source/lifecycle/cold/actualV/forward/no-aux and serial processor coverage only; attainability, hidden CPU/H/PD/proxy and stationary capacity remain conditional.')
        return base
    except (OSError,ValueError,TypeError,KeyError,ZeroDivisionError) as error:
        base.update(audit_verdict='INCONCLUSIVE',profile_qualification='INCONCLUSIVE',error_type=type(error).__name__,reason=str(error) if isinstance(error,ValueError) else 'required_capture_missing_or_malformed')
        return base


def point_methods(profile):
    samples=profile['samples'];pool=profile['pool_workers'];capacities={'media_pool':pool,'processor_slot':1,'worker_slot':1,'gpu':1}
    if len(samples)!=24 or profile.get('actual_visual_tokens')!=2304 or profile.get('placement')!='N':raise ValueError('fixed_new_point_contract')
    means={name:fmean(row['resource_ms'][name] for row in samples) for name in RESOURCES}
    if any(not finite(value) or value<=0 for value in means.values()):raise ValueError('resource_mean_missing')
    normalized={name:means[name]/capacities[name] for name in RESOURCES};maximum=max(normalized.values());bound=1000/maximum
    shared={'kind':'modeled_necessary_rate_bound','is_point_forecast':False,'target':'useful E request rate; E+PD rate additionally limited by unmodeled downstream resources',
        'rate_bound_rps':bound,'resource_mean_ms':means,'declared_capacities':capacities,'normalized_demand_ms':normalized,
        'mean_binding_resources':[name for name,value in normalized.items() if value==maximum],
        'assumptions':['Strict-serial demand transfers to backlog under the same new configuration.','Pool1/4 is logical capacity, not exclusive CPU cores.','Unknown shared CPU/H/proxy/PD/memory may lower attainable rate.','GPU is nested in worker; no worker+GPU double addition.']}
    rng=random.Random(10120409);draws=[];bindings=Counter()
    for _ in range(400):
        selected=[samples[rng.randrange(len(samples))] for _ in samples]
        demand={name:fmean(row['resource_ms'][name] for row in selected)/capacities[name] for name in RESOURCES}
        value=max(demand.values());draws.append(1000/value)
        for name,v in demand.items():
            if v==value:bindings[name]+=1
    draws.sort()
    shared['conditional_request_bootstrap']={'draws':400,'seed':10120409,'rate_bound_descriptive_p025':draws[9],'rate_bound_descriptive_p975':draws[389],
        'mean_binding_draw_counts':dict(bindings),'scope':'Conditional within-profile request resampling; not deployment replication or n2 significance.'}
    classic=json.loads(json.dumps(shared));classic['equivalence']='Identical resource observations, capacities and max-demand algebra; equivalence expected, not a unique-formula claim.'
    return {'fixed_point_components':shared,'classic_same_information_trace':classic,
        'simple_X_partial':{'kind':'incomplete_resource_bound','is_point_forecast':False,'rate_bound_rps':1000/means['worker_slot'],
            'scope':'Same captures and metadata, but frontend constraints remain omitted; no point-MAPE for this partial bound.'},
        'direct_saturation_SSE':{'kind':'empirical_short_capture_forecast','is_point_forecast':True,'target':'SSE successful completion clock',
            'rate_forecast_rps':profile['backlog']['SSE_success_completion_rps'],'calibration_seconds':20,
            'scope':'Same short capture, no extra exposure; finite-window empirical reference, not steady-state proof.'},
        'isolated_inverse_diagnostic':{'kind':'isolated_elapsed_diagnostic','is_point_forecast':False,
            'inverse_elapsed_rps':1000/profile['serial_native_ready_mean_ms'],'scope':'Latency diagnostic only, not a capacity prediction.'}}


def freeze(root):
    root=Path(root);profiles=[];refs=[];bad=[]
    for cell in ('N1','N4'):
        path=root/'calibration'/cell/'qualification.json'
        try:value=load(path);identity=sha(path)
        except (OSError,ValueError,TypeError):value={'audit_verdict':'INCONCLUSIVE','profile_qualification':'INCONCLUSIVE'};identity=None
        refs.append({'path':path.relative_to(root).as_posix(),'sha256':identity,'case_id':cell,'profile_qualification':value.get('profile_qualification')})
        if value.get('audit_verdict')!='PASS' or value.get('profile_qualification')!='PASS':
            bad.append(cell);continue
        if value.get('case_id')!=cell or value.get('pool_workers')!=int(cell[1:]):raise ValueError('point_cell_identity_mismatch')
        profiles.append(value)
    if bad:
        return {'schema_version':1,'kind':'natural_fixed_point_prediction_freeze','audit_verdict':'INCONCLUSIVE','campaign_verdict':'INCONCLUSIVE','profile_refs':refs,'predictions':[],
                'unqualified_cells':bad,'reason':'Failed or missing point qualification is retained; no validation or fit from this capture.'}
    return {'schema_version':1,'kind':'natural_fixed_point_prediction_freeze','audit_verdict':'PASS','campaign_verdict':'INCONCLUSIVE',
        'actual_visual_tokens':2304,'placement':'N','auxiliary_work_calls':0,'old_V_curve_reused':False,'single_V_regression':False,
        'profile_refs':refs,'source_sha256':{'predictor':sha(__file__),'validator':sha(validator.__file__)},
        'predictions':[{'case_id':profile['case_id'],'pool_workers':profile['pool_workers'],'methods':point_methods(profile)} for profile in profiles],
        'cost_scope':'Two common point captures shared by all methods; no duplicated calibration charge, GPU-busy or estimator-specific saving claim.',
        'scientific_scope':'Post-planned natural fixed-point sensitivity; no main-curve transfer, guaranteed gain, production quality or unique formula novelty.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('check-profile')
    for name in ('deployment','input-manifest','client-source','output'):p.add_argument('--'+name,type=Path,required=True)
    p=sub.add_parser('freeze');p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():raise ValueError('Refuse existing natural prediction output')
    result=check_profile(args.deployment,args.input_manifest,args.client_source) if args.command=='check-profile' else freeze(args.root)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_bytes((json.dumps(result,indent=2,allow_nan=False)+'\n').encode())
    print(json.dumps({'audit_verdict':result.get('audit_verdict'),'campaign_verdict':'INCONCLUSIVE','source_sha256':result.get('source_sha256')}))


if __name__=='__main__':main()
