"""Closed-capture descriptive diagnostics/S2; never changes primary rankings.

Import is inert. No network, GPU, fitting, H adjustment or performance PASS bar.
The upstream client/auditor author also wrote this adapter; an independent
reviewer must separately check the source and actual capture.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean
import types

VERSION='selection-diagnostics-S2-descriptive-1.0.1'
CODE_MANIFEST_SHA='0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c'
LEGACY_SHA='01e3e4d35c63a4d74bbdf3bcdec22dfa3fbe67bb114473e5edd7db9523bee971'
AUDIT_SHA='cc8b24dce2ba469189165ddbf96f7394cb04756beac4144d9b228a43ab28e5cc'
CANDIDATE_SHA='7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a'
S2_INPUT_SHA='2316b054e0e47de5e8d8fe9ef36ec54a4f9de9474145f82b177651eaa991e505'
S2_PLAN_SHA='fd9a9741cd0cd3b236e76ad6ff7f35776ca67b9bd532eecba0a9bfd50348aba5'
DIAGNOSTIC_CONFIGS={'frontend_png_o8':'e2m4','decoder_jpeg_o64':'e2m1'}


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def load(path):return json.loads(Path(path).read_bytes())
def lines(path):return [json.loads(x) for x in Path(path).read_bytes().splitlines() if x.strip()]
def safe(root,label):
    if not isinstance(label,str) or '\\' in label or ':' in label or Path(label).is_absolute() or '..' in Path(label).parts:raise ValueError('unsafe source path')
    result=(root/label).resolve()
    if not result.is_relative_to(root.resolve()):raise ValueError('source escapes capture')
    return result
def tree(directory):
    files=list(directory.rglob('*'))
    if directory.is_symlink() or any(p.is_symlink() for p in files):raise ValueError('symlink in closed capture')
    return {p.relative_to(directory).as_posix():sha(p) for p in sorted(files) if p.is_file()}


def descriptive(values):
    values=[x for x in values if x is not None]
    if not values:return {'n':0,'mean':None,'min':None,'max':None}
    if any(type(x) not in (int,float) or not math.isfinite(x) for x in values):raise ValueError('nonfinite observation')
    return {'n':len(values),'mean':fmean(values),'min':min(values),'max':max(values)}


def latency_stats(values):
    result=descriptive(values)
    ordered=sorted(x for x in values if x is not None)
    for p in (50,95):result['p'+str(p)]=ordered[math.ceil(p/100*len(ordered))-1] if ordered else None
    result['quantile_method']='nearest_rank; successful DONE completion cohort only'
    return result


def sse_summary(run,events,entities):
    grouped=defaultdict(lambda:defaultdict(list))
    for e in events:grouped[e['request_id']][e['event']].append(e)
    windows={name:{'interval_s':interval,'seconds':interval[1]-interval[0],'SSE_success_count':0,'SSE_goodput_count':0,'offered_TTFT_ms':[],'TPOT_ms':[]} for name,interval in [('primary',[60,240]),('full',[0,300])]}
    statuses=Counter();all_success=0;done_after=0;generation_unknown=0
    for rid,es in grouped.items():
        if len(es['result'])!=1:raise ValueError('missing or duplicate terminal')
        terminal=es['result'][0];statuses[terminal['status']]+=1
        if terminal['status']!='success':continue
        if not all(es[x] for x in ('sse_first_content','final_last_content','sse_done','sse_usage','sse_finish')):raise ValueError('successful SSE milestones incomplete')
        if len(es['sse_first_content'])!=1 or len(es['final_last_content'])!=1 or len(es['sse_done'])!=1:raise ValueError('successful SSE milestones duplicated')
        first=es['sse_first_content'][0]['time_ns'];seal=es['final_last_content'][0];last=seal['last_content_mono_ns'];done=es['sse_done'][0]['time_ns'];usage=es['sse_usage'][-1];tokens=usage.get('output_tokens');planned=terminal['planned_dispatch_mono_ns']
        expected=entities[terminal['entity_id']]['generation']['max_tokens']
        if type(tokens) is not int or tokens<2 or tokens!=expected or type(usage.get('input_tokens')) is not int or usage['input_tokens']<0:
            generation_unknown+=1;continue
        actual=terminal.get('actual_dispatch_mono_ns')
        if any(type(x) is not int for x in (planned,actual,first,last,done)) or not planned<=actual<=first<=last<=done or es['sse_finish'][-1]['finish_reason'] not in ('stop','length') or terminal['done_mono_ns']!=done:raise ValueError('SSE timing/finish boundary differs')
        encoded=json.dumps(seal,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        if terminal.get('last_content_milestone')!={'record_seq':seal['record_seq'],'sha256':hashlib.sha256(encoded).hexdigest()} or seal['sealed_at_ns']!=done:raise ValueError('last-content seal differs')
        offer_ttft=(first-planned)/1e6;tpot=(last-first)/1e6/(tokens-1);good=offer_ttft<=2000 and tpot<=50
        all_success+=1;done_after+=done>=run['admission_cutoff_mono_ns']
        for window in windows.values():
            a,b=window['interval_s']
            if run['start_mono_ns']+a*10**9<=done<run['start_mono_ns']+b*10**9:
                window['SSE_success_count']+=1;window['SSE_goodput_count']+=int(good);window['offered_TTFT_ms'].append(offer_ttft);window['TPOT_ms'].append(tpot)
    for window in windows.values():
        for name in ('offered_TTFT_ms','TPOT_ms'):window[name]=latency_stats(window[name])
        window['SSE_goodput_rps']=window['SSE_goodput_count']/window['seconds']
    return {'windows':windows,'outcomes':dict(statuses),'planned':run['planned_count'],'offered':run['offered_count'],'dispatched':run['dispatch_count'],'terminals':run['terminal_count'],'valid_fixed_generation_success':all_success,'successful_DONE_after_admission_cutoff':done_after,'successful_generation_unknown_or_deviation':generation_unknown,'latency_scope':'Conditional on successful fixed-output DONE within each completion window; failures/drops/unfinished retained in outcomes, never imputed latency zero.'}


def role_mode_checks(dep,status,q,mode,workload,config,runtime_sha,sources):
    modes={'encoder':mode,'pd':mode};expected={('encoder',1),('encoder',2),('pd',1),('pd',2)}
    media=4 if config=='e2m4' else 1
    if any(status.get(k)!=v for k,v in {'workload_id':workload,'config_id':config,'encoders':2,'pd':2,'media_pool_per_encoder':media,'mode':mode,'role_modes':modes,'calibration_only':False}.items()):raise ValueError('actual diagnostic/paired role mode or configuration differs')
    if q.get('audit_verdict')!='PASS' or q.get('runtime_qualification_sha256')!=runtime_sha or q.get('mode')!=mode or q.get('config_id')!=config:raise ValueError('actual source/runtime qualification differs')
    if q.get('source_sha256',{}).get('client')!=sources['client'] or q.get('source_sha256',{}).get('lightweight_hook')!=sources['hook']:raise ValueError('qualified client/hook source differs')
    roles=q.get('roles',[])
    if len(roles)!=4 or {(x.get('role'),x.get('instance')) for x in roles}!=expected:raise ValueError('four-role source qualification incomplete')
    role_sha={}
    for role in roles:
        path=safe(dep,role['config_file']);cfg=load(path)
        if (sha(path)!=role['config_sha256'] or role.get('mode')!=mode or any(cfg.get(k)!=v for k,v in {'mode':mode,'config_id':config,'workload_id':workload,'deployment_id':status['deployment_id'],'role':role['role'],'instance':role['instance'],'pool_workers':media if role['role']=='encoder' else 1,'calibration_only':False}.items())):raise ValueError('actual per-role configuration differs')
        role_sha[(role['role'],role['instance'])]=role['config_sha256']
    ready_roles=set()
    for path in (dep/'traces').rglob('*.jsonl'):
        for event in lines(path):
            if event.get('event')=='runtime_ready':
                key=(event.get('role'),event.get('instance'))
                if key not in expected or event.get('config_sha256')!=role_sha[key] or event.get('deployment_id')!=status['deployment_id'] or event.get('mode')!=mode or event.get('timing_heavy') is not (mode=='on') or event.get('auxiliary_work_calls')!=0 or event.get('hook_source_sha256')!=sources['hook']:raise ValueError('actual runtime ready mode/source differs')
                ready_roles.add(key)
    if ready_roles!=expected:raise ValueError('actual runtime ready role coverage incomplete')
    return expected


def qualified_window(root,dep,prepared,workload,block,config,level,mode,context):
    result={'status':'NOT_RUN' if not dep.exists() else 'INCONCLUSIVE','qualified':False,'namespace':prepared.name,'workload_id':workload,'block':block,'config_id':config,'load_id':level,'mode':mode,'deployment':dep.relative_to(root).as_posix(),'observed':None}
    try:
        if not dep.exists():return result
        raw=tree(dep);context['source_sha256'].update({dep.relative_to(root).as_posix()+'/'+k:v for k,v in raw.items()})
        run=load(dep/level/'run.json');events=lines(dep/level/'events.jsonl')
        result['raw_event_counts']=dict(Counter(x['event'] for x in events))
        manifest_path=prepared/'windows'/workload/f'b{block}'/level/'manifest.json';mf=load(manifest_path);entities_path=safe(prepared,mf['entities_file']);entities={x['entity_id']:x for x in lines(entities_path)}
        result['observed']=sse_summary(run,events,entities)
        result['input_identity']={'manifest':sha(manifest_path),'schedule':sha(safe(prepared,mf['schedule_file'])),'entities':sha(entities_path),'slo':mf['slo'],'rate_rps':mf['rate_rps']}
        status=load(dep/'status.json');q=load(dep/'source-qualification.json');audit=load(dep/(level+'-audit.json'))
        result['upstream_audit']={'audit_verdict':audit.get('audit_verdict'),'qualified':audit.get('qualified'),'capture_complete':audit.get('capture_complete'),'sha256':sha(dep/(level+'-audit.json'))}
        if status.get('deployment_id')!=dep.relative_to(root).as_posix():raise ValueError('actual deployment identity differs')
        result['deployment_timing']={k:status[k] for k in ('started_mono_ns','finished_mono_ns')}
        if any(run.get(k)!=v for k,v in {'status':'completed','workload_id':workload,'block':block,'load_id':level,'phase':'service','arrival_policy':'absolute_open_loop','duration_s':300,'primary_start_s':60,'primary_end_s':240,'max_inflight':256,'deployment_id':dep.relative_to(root).as_posix()}.items()):raise ValueError('window execution contract differs')
        if mf['phase']!='service' or mf['duration_s']!=300 or mf['primary_start_s']!=60 or mf['primary_end_s']!=240 or mf['slo']!={'ttft_ms':2000,'tpot_ms':50,'e2e_ms':None,'ttft_clock':'planned_offer'}:raise ValueError('frozen service/SLO manifest differs')
        if run['events_sha256']!=raw[level+'/events.jsonl']:raise ValueError('client journal digest differs')
        expected_sources={'manifest':sha(manifest_path),'schedule':result['input_identity']['schedule'],'entities':sha(entities_path),'client':context['programs']['client'],'wire':context['programs']['wire']}
        if run['source_sha256']!=expected_sources:raise ValueError('executing client input/source binding differs')
        if audit.get('audit_version')!='selection-audit-2.0.1' or audit.get('logical_source_sha256',{}).get('audit_source')!=AUDIT_SHA or audit.get('audit_verdict')!='PASS' or any(audit.get(k) is not True for k in ('qualified','capture_complete')):raise ValueError('frozen upstream audit unqualified or wrong source')
        if any(audit.get('qualification_checks',{}).get(k) is not True for k in ('actual_tokens','physical_forward','cold_cache','input_identity','source_runtime_identity','complete_capture')):raise ValueError('upstream qualification incomplete')
        if any(audit.get('identity',{}).get(k)!=run.get(k) for k in ('workload_id','block','load_id','phase','deployment_id','arrival_policy')):raise ValueError('audit belongs to different run')
        for label,digest in audit['source_sha256'].items():
            if raw.get(label)!=digest:raise ValueError('audited raw source differs')
        for label in (level+'/run.json',level+'/events.jsonl','source-qualification.json'):
            if audit['source_sha256'].get(label)!=raw.get(label):raise ValueError('current run/qualification not audited')
        for key,expected in {'manifest':sha(manifest_path),'entities':sha(entities_path),'client_source':context['programs']['client'],'wire_source':context['programs']['wire']}.items():
            if audit['external_source_sha256'].get(key)!=expected:raise ValueError('audit external source differs')
        if status.get('execution')!='completed' or any(status.get(k) is not True for k in ('children_reaped','allocated_gpus_idle','ec_directory_removed','metrics_collector_stopped')) or status.get('cleanup_deadline_reached') is not False:raise ValueError('closed deployment cleanup incomplete')
        expected_roles=role_mode_checks(dep,status,q,mode,workload,config,context['runtime_sha'],context['programs'])
        meta=load(dep/'deployment-config.json')
        if status.get('deployment_config_sha256')!=sha(dep/'deployment-config.json') or q.get('config_sha256')!=sha(dep/'deployment-config.json') or meta.get('mode')!=mode or meta.get('role_modes')!={'encoder':mode,'pd':mode}:raise ValueError('deployment mode/source identity differs')
        if meta.get('settings')!=context['settings']:raise ValueError('actual model/KV/chunk/context/MM settings differ')
        if status['finished_mono_ns']-status['started_mono_ns']>900*10**9:raise ValueError('deployment900s cap exceeded')
        base=context['legacy'];warm=base.empty_drain(dep/'drains/warm.json',expected_roles);low=base.empty_drain(dep/'drains/low.json',expected_roles);high=base.empty_drain(dep/'drains/high.json',expected_roles);lr=load(dep/'low/run.json');hr=load(dep/'high/run.json')
        if not status['started_mono_ns']<=warm<=lr['start_mono_ns'] or not base.window_end(dep/'low',lr)<=low<=hr['start_mono_ns'] or not base.window_end(dep/'high',hr)<=high<=status['finished_mono_ns'] or low>lr['drain_deadline_mono_ns'] or high>hr['drain_deadline_mono_ns']:raise ValueError('backend drain order/deadline differs')
        if result['observed']['successful_generation_unknown_or_deviation']:raise ValueError('successful generation mismatch/unknown')
        for name in ('primary','full'):
            observed=result['observed']['windows'][name];upstream=audit['windows'][name]
            if any(observed[k]!=upstream[k] for k in ('seconds','interval_s','SSE_success_count','SSE_goodput_count')) or not math.isclose(upstream['qualified_SSE_goodput_rps'],observed['SSE_goodput_rps'],rel_tol=1e-12,abs_tol=1e-12):raise ValueError('raw compact SSE count differs from audit')
        result.update(status='QUALIFIED',qualified=True,audit_sha256=sha(dep/(level+'-audit.json')))
    except (OSError,KeyError,ValueError,TypeError,IndexError) as error:
        result['status']='INCONCLUSIVE';result['reason']=str(error) if isinstance(error,ValueError) else 'missing_or_unparseable_capture'
    return result


def deployment_value(windows):
    if not all(x['qualified'] for x in windows.values()):return {'qualified':False,'utility_rps':None}
    return {'qualified':True,'utility_rps':fmean(x['observed']['windows']['primary']['SSE_goodput_rps'] for x in windows.values()),
            'offered_TTFT_mean_ms_equal_loads':fmean(x['observed']['windows']['primary']['offered_TTFT_ms']['mean'] for x in windows.values()) if all(x['observed']['windows']['primary']['offered_TTFT_ms']['mean'] is not None for x in windows.values()) else None,
            'TPOT_mean_ms_equal_loads':fmean(x['observed']['windows']['primary']['TPOT_ms']['mean'] for x in windows.values()) if all(x['observed']['windows']['primary']['TPOT_ms']['mean'] is not None for x in windows.values()) else None}


def paired(on,off):
    eligible=on['qualified'] and off['qualified']
    return {'qualified':eligible,'on_minus_off_utility_rps':on['utility_rps']-off['utility_rps'] if eligible else None,
            'on_over_off_utility_ratio':on['utility_rps']/off['utility_rps'] if eligible and off['utility_rps']>0 else None}


def primary_complete(status):
    """Same prerequisite semantics as frozen secondary-s2/run.primary_completed."""
    if status.get('execution')!='completed' or status.get('phase')!='finished':return False
    if not isinstance(status.get('attempts'),list) or any(not isinstance(row,dict) for row in status['attempts']):return False
    expected={(w,b,c) for w in DIAGNOSTIC_CONFIGS for b in (1,2,3) for c in ('e1m1','e1m4','e2m1','e2m4')}
    main,diagnostic=[],[]
    for row in status.get('attempts',[]):
        parts=Path(row.get('deployment','')).parts
        category='validation' if 'validation' in parts else 'diagnostics' if 'diagnostics' in parts else None
        if category:
            at=parts.index(category)
            if len(parts)!=at+4 or parts[at+1] not in ('b1','b2','b3') or row.get('status')!='completed':return False
            key=(row.get('workload_id'),int(parts[at+1][1:]),row.get('config_id'))
            if parts[at+2:]!=(key[0],key[2]) or row.get('mode')!=('off' if category=='validation' else 'on'):return False
            (main if category=='validation' else diagnostic).append(key)
    return len(main)==24 and set(main)==expected and len(diagnostic)==6 and {(w,b) for w,b,_ in diagnostic}=={(w,b) for w in DIAGNOSTIC_CONFIGS for b in (1,2,3)} and len(set(diagnostic))==6


def s2_prerequisites(root,state,context):
    issues=[];primary_path=root/'results/status.json';primary=None
    try:
        primary=load(primary_path);context['source_sha256']['results/status.json']=sha(primary_path)
        if not primary_complete(primary):issues.append('current_primary_24_main_6_diagnostics_not_complete')
        if state.get('primary_status_sha256')!=sha(primary_path):issues.append('S2_current_primary_status_SHA_mismatch')
    except (OSError,ValueError,TypeError):issues.append('current_primary_status_missing_or_unparseable')
    expected=[(1,'e2m1'),(1,'e2m4'),(2,'e2m4'),(2,'e2m1')]
    attempts=state.get('attempts');previous=None
    if not isinstance(attempts,list) or len(attempts)!=4:
        issues.append('S2_requires_exact_four_actual_attempts');return issues
    for row,(block,config) in zip(attempts,expected):
        if not isinstance(row,dict):issues.append('S2_actual_slots_or_declared_reverse_order_mismatch');continue
        label=f'results-s2/validation/b{block}/frontend_png_o8/{config}'
        if any(row.get(k)!=v for k,v in {'deployment':label,'workload_id':'frontend_png_o8','config_id':config,'mode':'off','status':'completed','cap_seconds':900}.items()):issues.append('S2_actual_slots_or_declared_reverse_order_mismatch')
        start,end=row.get('started_mono_ns'),row.get('finished_mono_ns')
        if type(start) is not int or type(end) is not int or start>end or (previous is not None and start<previous):issues.append('S2_actual_attempt_time_order_invalid')
        else:
            previous=end
            if block==1 and config=='e2m1' and (not primary or type(primary.get('finished_mono_ns')) is not int or start<primary['finished_mono_ns']):issues.append('S2_did_not_follow_primary_completion')
            try:
                status_path=root/label/'status.json';dep=load(status_path);context['source_sha256'][label+'/status.json']=sha(status_path)
                if not start<=dep['started_mono_ns']<=dep['finished_mono_ns']<=end:issues.append('S2_attempt_deployment_time_containment_invalid')
            except (OSError,ValueError,KeyError,TypeError):issues.append('S2_actual_deployment_time_proof_missing')
    return sorted(set(issues))


def context(root):
    code=root/'code';manifest=code/'freeze-manifest.json'
    if sha(manifest)!=CODE_MANIFEST_SHA:raise ValueError('only exact frozenR3 code manifest supported')
    rows=load(manifest)['files']
    for row in rows:
        path=safe(code,row['path'])
        if sha(path)!=row['sha256'] or path.stat().st_size!=row['bytes']:raise ValueError('frozenR3 source changed')
    runtime_path=root/'qualification/preflight/runtime.json';runtime=load(runtime_path)
    if runtime.get('audit_verdict')!='PASS' or runtime.get('code_manifest_sha256')!=CODE_MANIFEST_SHA:raise ValueError('freshR3 runtime qualification differs')
    if sha(code/'validator/selection_audit_v2.py')!=AUDIT_SHA or sha(code/'validator/evaluate_selection.py')!=LEGACY_SHA:raise ValueError('approved audit/legacy source differs')
    legacy=types.ModuleType('immutable_legacy_descriptive_support');legacy.__file__=str(code/'validator/evaluate_selection.py');exec(compile((code/'validator/evaluate_selection.py').read_bytes(),legacy.__file__,'exec'),legacy.__dict__)
    sources={}
    for path in [manifest,runtime_path,code/'validator/selection_audit_v2.py',code/'validator/evaluate_selection.py']:
        sources[path.relative_to(root).as_posix()]=sha(path)
    resources=load(code/'plan/campaign-policy.json')['resources']
    if runtime.get('model_revision')!=resources['model_revision'] or runtime.get('sif_sha256')!=resources['container_sha256']:raise ValueError('actual model/container runtime identity differs')
    settings={'model':resources['model'],'revision':resources['model_revision'],'kv_bytes':resources['PD_KV_cache_bytes_each'],'chunk_tokens':resources['PD_chunk_tokens'],'max_model_len':resources['max_model_len'],'mm_processor_kwargs':{'min_pixels':resources['min_pixels'],'max_pixels':resources['max_pixels']}}
    return {'legacy':legacy,'runtime_sha':sha(runtime_path),'source_sha256':sources,'settings':settings,'programs':{'client':sha(code/'harness/client_v2.py'),'wire':sha(code/'harness/wire_v2.py'),'hook':sha(code/'harness/runtime_hook.py')}}


def check_prepared(prepared,expected):
    if sha(prepared/'prepared-manifest.json')!=expected:raise ValueError('prepared inventory differs')
    for row in load(prepared/'prepared-manifest.json')['files']:
        if sha(safe(prepared,row['path']))!=row['sha256']:raise ValueError('prepared source leaf differs')


def analyze(root):
    root=Path(root).resolve();ctx=context(root);prepared=root/'prepared-v2';candidate_path=root/'results/candidate-freeze.json'
    if sha(candidate_path)!=CANDIDATE_SHA:raise ValueError('original frozen diagnostic choice differs')
    candidate=load(candidate_path);check_prepared(prepared,candidate['complete_prepared_manifest_sha256'])
    ctx['source_sha256']['results/candidate-freeze.json']=sha(candidate_path)
    ctx['source_sha256']['prepared-v2/prepared-manifest.json']=sha(prepared/'prepared-manifest.json')
    if {w['workload_id']:w['diagnostic_config'] for w in candidate['workloads']}!=DIAGNOSTIC_CONFIGS:raise ValueError('original diagnostic configuration differs')
    state=load(root/'results/status.json')
    ctx['source_sha256']['results/status.json']=sha(root/'results/status.json')
    if state.get('execution') not in ('completed','failed') or any(x.get('status') in ('running','pending') for x in state.get('attempts',[])):raise ValueError('final closed primary capture required')
    diagnostics=[]
    for workload,config in DIAGNOSTIC_CONFIGS.items():
        for block in (1,2,3):
            cells={}
            for mode,category in [('off','validation'),('on','diagnostics')]:
                dep=root/'results'/category/f'b{block}'/workload/config
                ws={level:qualified_window(root,dep,prepared,workload,block,config,level,mode,ctx) for level in ('low','high')}
                cells[mode]={'windows':ws,**deployment_value(ws)}
            same=all(cells['off']['windows'][level].get('input_identity')==cells['on']['windows'][level].get('input_identity') for level in ('low','high'))
            p=paired(cells['on'],cells['off'])
            order=None
            if p['qualified']:
                on_clock=cells['on']['windows']['low']['deployment_timing'];off_clock=cells['off']['windows']['low']['deployment_timing']
                order=on_clock['finished_mono_ns']<=off_clock['started_mono_ns'] if block==2 else off_clock['finished_mono_ns']<=on_clock['started_mono_ns']
            if not same or order is not True:p.update(qualified=False,on_minus_off_utility_rps=None,on_over_off_utility_ratio=None)
            diagnostics.append({'workload_id':workload,'block':block,'config_id':config,'same_arrivals_images_generation_slo':same,'declared_timing_on_position':'before_prediction_selected_main' if block==2 else 'after_prediction_selected_main','actual_order_matches_policy':order,'off':cells['off'],'on':cells['on'],'paired':p})
    diag_summary=[]
    for w in DIAGNOSTIC_CONFIGS:
        rows=[x for x in diagnostics if x['workload_id']==w]
        modes={mode:{metric:descriptive([x[mode][metric] if x['paired']['qualified'] else None for x in rows]) for metric in ('utility_rps','offered_TTFT_mean_ms_equal_loads','TPOT_mean_ms_equal_loads')} for mode in ('off','on')}
        diag_summary.append({'workload_id':w,'paired_block_count':sum(x['paired']['qualified'] for x in rows),'on_minus_off_utility_rps':descriptive([x['paired']['on_minus_off_utility_rps'] for x in rows]),'on_over_off_utility_ratio':descriptive([x['paired']['on_over_off_utility_ratio'] for x in rows]),'mode_summaries_on_same_qualified_pairs':modes,'replication_unit':'three paired deployment blocks, not requests; means/ranges descriptive, no CI/p-value'})
    secondary=s2(root,ctx)
    return {'schema_version':1,'analysis_version':VERSION,'source_sha256':ctx['source_sha256'],'analysis_source_sha256':sha(__file__),'scientific_campaign_verdict':'INCONCLUSIVE','diagnostic_source_arithmetic_qualification':'PASS' if all(x['paired']['qualified'] for x in diagnostics) else 'INCONCLUSIVE','diagnostic_pairs':diagnostics,'diagnostic_summary':diag_summary,'secondary_S2':secondary,'scope':['Arithmetic/source qualification only; no numeric gain PASS threshold and no primary ranking change.','Diagnostics time bothEandPD on; common calibration timed Eon/PDoff and must not be called the same treatment.','The adapter author also wrote the upstream client/auditor; root/protocol independent review is required.','TTFT/TPOT summarize successful fixed-generation completion cohorts; drop/failure/drain counts remain visible.','No H adjustment, request-level pseudoreplication, quality, production or stationary-capacity claim.']}


def s2(root,ctx):
    output=root/'results-s2';prepared=root/'secondary-prepared';admission=root/'execution/secondary-S2-admission.json'
    admission_doc=load(admission) if admission.is_file() else None
    if admission.is_file():ctx['source_sha256'][admission.relative_to(root).as_posix()]=sha(admission)
    if not output.exists():
        return {'status':'NOT_RUN' if admission_doc and admission_doc.get('status') in ('NOT_RUN','NOT_CONFIGURED') else 'INCONCLUSIVE','admission':admission_doc,'reason':'No isolated S2 result directory; no outcomes imputed.'}
    result={'status':'INCONCLUSIVE','namespace':'results-s2 + secondary-prepared only','admission':admission_doc,'deployments':[],'paired_blocks':[],'not_original_primary_evidence':True}
    try:
        check_prepared(prepared,S2_INPUT_SHA)
        if sha(prepared/'s2-plan.json')!=S2_PLAN_SHA:raise ValueError('frozen S2 plan differs')
        ctx['source_sha256']['secondary-prepared/prepared-manifest.json']=sha(prepared/'prepared-manifest.json');ctx['source_sha256']['secondary-prepared/s2-plan.json']=sha(prepared/'s2-plan.json')
        state=load(output/'status.json');ctx['source_sha256']['results-s2/status.json']=sha(output/'status.json')
        issues=s2_prerequisites(root,state,ctx);result['protocol_prerequisite_issues']=issues
        closed=not issues and state.get('execution')=='completed' and state.get('phase')=='finished' and bool(admission_doc) and admission_doc.get('status')=='completed'
        result['controller_execution']=state.get('execution');result['closed_complete']=closed
        plan=load(prepared/'s2-plan.json');result['rates_rps_exact']={x['load_id']:x['rate_rps'] for x in plan['windows']};result['rates_rps_display']={k:round(v,2) for k,v in result['rates_rps_exact'].items()}
        heldout='entities/frontend_png_o8/heldout.jsonl'
        if sha(prepared/heldout)!=plan['heldout_entities_sha256'] or sha(prepared/heldout)!=sha(root/'prepared-v2'/heldout):raise ValueError('S2 original image/generation cohort identity differs')
        for block in (1,2):
            values={}
            for config in ('e2m1','e2m4'):
                dep=output/'validation'/f'b{block}'/'frontend_png_o8'/config
                ws={level:qualified_window(root,dep,prepared,'frontend_png_o8',block,config,level,'off',ctx) for level in ('low','high')}
                values[config]={'windows':ws,**deployment_value(ws)};result['deployments'].append({'block':block,'config_id':config,**values[config]})
            same=all(values['e2m1']['windows'][level].get('input_identity')==values['e2m4']['windows'][level].get('input_identity') for level in ('low','high'))
            qualified=closed and all(x['qualified'] for x in values.values()) and same
            result['paired_blocks'].append({'block':block,'qualified':qualified,'same_schedule_sources':same,'e2m4_minus_e2m1_utility_rps':values['e2m4']['utility_rps']-values['e2m1']['utility_rps'] if qualified else None})
        result['status']='DESCRIPTIVE_COMPLETE' if closed and all(x['qualified'] for x in result['paired_blocks']) else 'INCONCLUSIVE'
        result['paired_difference_rps']=descriptive([x['e2m4_minus_e2m1_utility_rps'] for x in result['paired_blocks']])
        result['configuration_utility_rps']={config:descriptive([x['utility_rps'] for x in result['deployments'] if x['config_id']==config and result['paired_blocks'][x['block']-1]['qualified']]) for config in ('e2m1','e2m4')}
        result['scope']='Two reversed paired deployment blocks on the same32 frontend heldout sources at separately frozen stress arrivals; no four-configuration oracle, primary pooling, image independence, CI/p-value or quality claim.'
    except (OSError,ValueError,KeyError,TypeError) as error:result['reason']=str(error) if isinstance(error,ValueError) else 'missing_or_unparseable_S2_capture'
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(__doc__);parser.add_argument('--capture-root',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args(argv)
    if args.output.resolve().is_relative_to(args.capture_root.resolve()):raise ValueError('analysis output must be outside immutable closed capture')
    try:report=analyze(args.capture_root)
    except (OSError,ValueError,KeyError,TypeError) as error:
        report={'schema_version':1,'analysis_version':VERSION,'analysis_source_sha256':sha(__file__),'scientific_campaign_verdict':'INCONCLUSIVE','diagnostic_source_arithmetic_qualification':'INCONCLUSIVE','reason':str(error) if isinstance(error,ValueError) else 'missing_or_unparseable_global_capture','no_observations_imputed':True}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8',newline='\n') as f:json.dump(report,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps({'output_sha256':sha(args.output),'scientific_campaign_verdict':'INCONCLUSIVE'}))


if __name__=='__main__':main()
