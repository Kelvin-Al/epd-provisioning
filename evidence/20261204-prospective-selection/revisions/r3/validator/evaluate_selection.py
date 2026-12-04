"""Offline, source-bound utility of frozen recommendations; no fitting or new audit.

Reads only explicitly supplied captured artifacts. No network/GPU operations.
"""
import argparse
import ast
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean

VERSION='selection-evaluation-1.0.1'
WORKLOADS=('frontend_png_o8','decoder_jpeg_o64')
CONFIGS={'e1m1':(1,3,1),'e1m4':(1,3,4),'e2m1':(2,2,1),'e2m4':(2,2,4)}
BLOCKS=(1,2,3)
LOADS=('low','high')
METHODS=('components_joint','classic_same_information_joint','X_only_joint','empirical_short_goodput')


def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def safe(root,label):
    if not isinstance(label,str) or '\\' in label or ':' in label or Path(label).is_absolute() or '..' in Path(label).parts:raise ValueError('unsafe artifact path')
    p=(Path(root)/label).resolve()
    if not p.is_relative_to(Path(root).resolve()):raise ValueError('artifact escapes root')
    return p
def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('x',encoding='utf-8',newline='\n') as f:json.dump(v,f,indent=2,allow_nan=False);f.write('\n')
def finite(v):return type(v) in (int,float) and math.isfinite(v)
def tree(p):
    p=Path(p)
    if not p.is_dir() or p.is_symlink():raise ValueError('missing or aliased deployment directory')
    files=list(p.rglob('*'))
    if any(x.is_symlink() for x in files):raise ValueError('captured deployment contains unbound symlink')
    return {x.relative_to(p).as_posix():sha(x) for x in sorted(files) if x.is_file()}


def make_index(root,results):
    root,results=Path(root).resolve(),Path(results).resolve()
    if not results.is_relative_to(root):raise ValueError('results outside supplied capture')
    deps=[];arms=[]
    for workload in WORKLOADS:
        for block in BLOCKS:
            for config in CONFIGS:
                dep=results/'validation'/f'b{block}'/workload/config;label=dep.relative_to(root).as_posix()
                if dep.exists():deps.append({'directory':label,'files':tree(dep)})
                for level in LOADS:
                    audit=dep/(level+'-audit.json')
                    arms.append({'workload_id':workload,'block':block,'config_id':config,'load_id':level,'deployment_directory':label,
                                 'audit_file':audit.relative_to(root).as_posix(),'audit_sha256':sha(audit) if audit.is_file() else None})
    return {'schema_version':1,'kind':'post_capture_selection_index','scope':'Explicit captured results only; missing/partial slots remain unqualified','deployments':deps,'arms':arms}


def verify_inventory(root,path,expected):
    if sha(path)!=expected:raise ValueError('frozen manifest identity differs')
    rows=load(path).get('files');seen=set()
    if not isinstance(rows,list) or not rows:raise ValueError('nonempty frozen inventory required')
    for row in rows:
        if row['path'] in seen:raise ValueError('duplicate frozen inventory leaf')
        seen.add(row['path']);target=safe(root,row['path'])
        if sha(target)!=row['sha256']:raise ValueError('frozen leaf identity differs')
    return seen


def literal_version(path):
    nodes=ast.parse(Path(path).read_text(encoding='utf-8')).body
    values=[ast.literal_eval(n.value) for n in nodes if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='VERSION' for t in n.targets)]
    if len(values)!=1:raise ValueError('ambiguous audit version')
    return values[0]


def frozen_recommendations(candidate,all_methods):
    if candidate.get('kind')!='common_only_candidate_freeze' or candidate.get('validation_outcome_access') is not False or candidate.get('empirical_candidate_probe_access') is not False:raise ValueError('candidate freeze contract differs')
    if all_methods.get('kind')!='all_methods_pre_validation_freeze' or all_methods.get('validation_outcome_access') is not False:raise ValueError('empirical freeze contract differs')
    output={}
    c={x['workload_id']:x for x in candidate['workloads']};e={x['workload_id']:x for x in all_methods['workloads']}
    if len(candidate['workloads'])!=2 or len(all_methods['workloads'])!=2 or set(c)!=set(WORKLOADS) or set(e)!=set(WORKLOADS):raise ValueError('frozen workload coverage missing or duplicated')
    for w in WORKLOADS:
        output[w]={}
        for method in METHODS:
            value=e[w] if method=='empirical_short_goodput' else c[w]['methods'][method]
            status=value.get('status');config=value.get('recommended_config')
            allowed='frozen_calibration_recommendation' if method=='empirical_short_goodput' else 'conditional_recommendation'
            if status not in ('ABSTAIN',allowed):raise ValueError('unknown frozen recommendation status')
            if method=='empirical_short_goodput' and value.get('method_id')!=method:raise ValueError('empirical method identity differs')
            if status=='ABSTAIN':
                if config is not None:raise ValueError('abstention cannot name a fallback recommendation')
            elif config not in CONFIGS:raise ValueError('frozen recommendation missing or unknown')
            output[w][method]={'status':status,'recommended_config':config,'reasons':value.get('reasons',[])}
    return output


def freeze_bindings(args,root,code):
    folder=Path(args.candidate).parent/'freezes';state=load(Path(args.candidate).parent/'status.json');out={}
    for name,path,expected in [('candidate',Path(args.candidate),args.candidate_sha256),('all-methods',Path(args.all_methods),args.all_methods_sha256)]:
        ready=folder/(name+'-ready.json');reviewed=folder/(name+'-reviewed.json');ready_sha=sha(ready);token_sha=sha(reviewed)
        if ready_sha!=getattr(args,name.replace('-','_')+'_ready_sha256') or token_sha!=getattr(args,name.replace('-','_')+'_reviewed_sha256'):raise ValueError('published freeze review identity differs')
        r,t=load(ready),load(reviewed)
        if r.get('stage')!=name or safe(root,r['artifact'])!=path.resolve() or r.get('artifact_sha256')!=expected or r.get('policy_sha256')!=args.policy_sha256 or r.get('driver_sha256')!=sha(code/'harness/driver.py') or r.get('validation_started') is not False:raise ValueError('freeze ready artifact/source/policy differs')
        if t.get('audit_verdict')!='PASS' or t.get('ready_sha256')!=ready_sha or t.get('artifact_sha256')!=expected:raise ValueError('freeze approval does not bind artifact')
        records=[x for x in state.get('approved_freezes',[]) if x.get('stage')==name]
        if len(records)!=1 or any(records[0].get(k)!=v for k,v in {'ready_sha256':ready_sha,'token_sha256':token_sha,'artifact_sha256':expected}.items()):raise ValueError('controller approved-freeze record differs')
        out[name]={'ready_sha256':ready_sha,'reviewed_sha256':token_sha,'artifact_sha256':expected}
    out['controller_status_sha256']=sha(Path(args.candidate).parent/'status.json')
    return out


def milestone_counts(phase,entities,slo):
    """Independent compact SSE replay only; upstream native audit is not redone."""
    grouped={}
    for line in (phase/'events.jsonl').read_bytes().splitlines():
        if not line.strip():continue
        row=json.loads(line);grouped.setdefault(row['request_id'],{}).setdefault(row['event'],[]).append(row)
    counts={'primary':0,'full':0};run=load(phase/'run.json');start=run['start_mono_ns']
    for events in grouped.values():
        results=events.get('result',[])
        if len(results)!=1:raise ValueError('SSE terminal capture incomplete or duplicated')
        terminal=results[0]
        if terminal.get('status')!='success':continue
        first=events.get('sse_first_content',[]);last=events.get('final_last_content',[]);done=events.get('sse_done',[]);usage=events.get('sse_usage',[]);finish=events.get('sse_finish',[])
        if len(first)!=1 or len(last)!=1 or len(done)!=1 or not usage or not finish:raise ValueError('qualified SSE milestones missing')
        f,g,d=first[0]['time_ns'],last[0]['last_content_mono_ns'],done[0]['time_ns'];u=usage[-1];tokens=u['output_tokens'];planned=terminal['planned_dispatch_mono_ns'];actual=terminal['actual_dispatch_mono_ns']
        if any(type(x) is not int for x in (f,g,d,tokens,planned,actual,u['input_tokens'])) or not planned<=actual<=f<=g<=d or u['input_tokens']<0:raise ValueError('qualified SSE clocks or usage invalid')
        last_sha=hashlib.sha256(json.dumps(last[0],sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        if terminal.get('last_content_milestone')!={'record_seq':last[0]['record_seq'],'sha256':last_sha} or last[0]['sealed_at_ns']!=d or not first[0]['record_seq']<last[0]['record_seq']<done[0]['record_seq']<terminal['record_seq']:raise ValueError('qualified SSE last-content seal differs')
        expected=entities[terminal['entity_id']]['generation']['max_tokens']
        if tokens!=expected or tokens<2:raise ValueError('qualified successful generation contract differs')
        if finish[-1].get('finish_reason') not in ('stop','length') or terminal.get('done_mono_ns')!=d:raise ValueError('qualified SSE finish/DONE differs')
        good=(f-planned)/1e6<=slo['ttft_ms'] and (g-f)/1e6/(tokens-1)<=slo['tpot_ms']
        if slo.get('e2e_ms') is not None:good=good and (d-planned)/1e6<=slo['e2e_ms']
        if good:
            if start<=d<start+300_000_000_000:counts['full']+=1
            if start+60_000_000_000<=d<start+240_000_000_000:counts['primary']+=1
    return counts


def empty_drain(path,expected_roles):
    doc=load(path)
    if doc.get('complete') is not True or len(doc.get('observations',[]))<2:raise ValueError('backend drain incomplete')
    for observation in doc['observations'][-2:]:
        if observation.get('queues_zero') is not True or observation.get('light',{}).get('complete') is not True or observation.get('proxy',{}).get('complete') is not True:raise ValueError('backend work not empty')
        rows=observation.get('metrics',[])
        if len(rows)!=4 or {(r.get('role'),r.get('instance')) for r in rows}!=expected_roles:raise ValueError('drain role coverage differs')
        for row in rows:
            if row.get('error_category'):raise ValueError('drain metric unknown')
            for prefix in ('vllm:num_requests_running','vllm:num_requests_waiting'):
                values=[float(line.split()[-1]) for line in row['metrics'] if line.startswith(prefix+'{') or line.startswith(prefix+' ')]
                if not values or any(not math.isfinite(v) or v!=0 for v in values):raise ValueError('drain queue metric missing or nonzero')
    return doc['observations'][-1]['time_ns']


def window_end(phase,run):
    """A subsequent empty snapshot cannot predate admission or client completion."""
    cutoff=run['admission_cutoff_mono_ns'];ended=run['end_mono_ns']
    if type(cutoff) is not int or type(ended) is not int or cutoff!=run['start_mono_ns']+300_000_000_000 or ended<cutoff:raise ValueError('window completion clocks differ')
    terminals=[]
    for line in (phase/'events.jsonl').read_bytes().splitlines():
        if not line.strip():continue
        row=json.loads(line)
        if row.get('event')=='result' and row.get('done_mono_ns') is not None:
            if type(row['done_mono_ns']) is not int:raise ValueError('terminal completion clock invalid')
            terminals.append(row['done_mono_ns'])
    return max(cutoff,ended,*terminals)


def arm_value(root,entry,dep_files,prepared,code_root,audit_sha,audit_version,source_ids,policy):
    w,b,c,l=(entry[k] for k in ('workload_id','block','config_id','load_id'));dep=safe(root,entry['deployment_directory']);audit_path=safe(root,entry['audit_file'])
    if not audit_path.is_relative_to(dep):raise ValueError('audit outside its deployment')
    if not entry.get('audit_sha256') or sha(audit_path)!=entry['audit_sha256']:raise ValueError('audit identity missing or changed')
    audit=load(audit_path);source_ids[entry['audit_file']]=sha(audit_path)
    if audit.get('audit_version')!=audit_version or audit.get('logical_source_sha256',{}).get('audit_source')!=audit_sha:raise ValueError('wrong independent auditor source/version')
    if not all(audit.get(k) is True for k in ('qualified','capture_complete')) or audit.get('audit_verdict')!='PASS':raise ValueError('independent window audit unqualified')
    if any(audit.get('qualification_checks',{}).get(k) is not True for k in ('actual_tokens','physical_forward','cold_cache','input_identity','source_runtime_identity','complete_capture')):raise ValueError('independent qualification incomplete')
    identity=audit.get('identity',{})
    if any(identity.get(k)!=v for k,v in {'workload_id':w,'block':b,'load_id':l,'phase':'service','arrival_policy':'absolute_open_loop'}.items()):raise ValueError('window workload/block/load/phase differs')
    for label,digest in audit.get('source_sha256',{}).items():
        if dep_files.get(label)!=digest or sha(safe(dep,label))!=digest:raise ValueError('bound raw window source differs')
    for label,source in [('client_source',code_root/'harness/client_v2.py'),('wire_source',code_root/'harness/wire_v2.py')]:
        if audit.get('external_source_sha256',{}).get(label)!=sha(source):raise ValueError('frozen executing source differs')
    phase=dep/l;run=load(phase/'run.json');status=load(dep/'status.json');qualification=load(dep/'source-qualification.json')
    for label in (l+'/run.json',l+'/events.jsonl','source-qualification.json'):
        if audit.get('source_sha256',{}).get(label)!=dep_files.get(label):raise ValueError('current run/events/source qualification not audited')
    for key,value in {'workload_id':w,'block':b,'load_id':l,'phase':'service','duration_s':300,'primary_start_s':60,'primary_end_s':240,'arrival_policy':'absolute_open_loop','max_inflight':256,'status':'completed'}.items():
        if run.get(key)!=value:raise ValueError('executed service contract differs')
    if status.get('execution')!='completed' or any(status.get(k) is not True for k in ('children_reaped','allocated_gpus_idle','ec_directory_removed','metrics_collector_stopped')) or status.get('cleanup_deadline_reached') is not False:raise ValueError('deployment cleanup unqualified')
    n_e,n_pd,m=CONFIGS[c];expected_roles={('encoder',i) for i in range(1,n_e+1)}|{('pd',i) for i in range(1,n_pd+1)}
    if any(status.get(k)!=v for k,v in {'config_id':c,'workload_id':w,'encoders':n_e,'pd':n_pd,'media_pool_per_encoder':m,'mode':'off','calibration_only':False}.items()):raise ValueError('actual headline configuration or mode differs')
    if qualification.get('audit_verdict')!='PASS' or qualification.get('config_id')!=c or qualification.get('mode')!='off':raise ValueError('actual source-qualified config/mode differs')
    roles=qualification.get('roles',[])
    if len(roles)!=4 or {(r.get('role'),r.get('instance')) for r in roles}!=expected_roles or any(r.get('mode')!='off' for r in roles):raise ValueError('headline requires exact four off-mode roles')
    for role in roles:
        path=safe(dep,role['config_file'])
        if dep_files.get(role['config_file'])!=role['config_sha256'] or sha(path)!=role['config_sha256']:raise ValueError('role configuration source changed')
        cfg=load(path)
        if any(cfg.get(k)!=v for k,v in {'config_id':c,'workload_id':w,'role':role['role'],'instance':role['instance'],'mode':'off','pool_workers':m if role['role']=='encoder' else 1,'calibration_only':False}.items()):raise ValueError('actual role configuration differs')
    if qualification.get('source_sha256',{}).get('client')!=sha(code_root/'harness/client_v2.py') or qualification.get('source_sha256',{}).get('lightweight_hook')!=sha(code_root/'harness/runtime_hook.py'):raise ValueError('source qualification program differs')
    metadata=safe(dep,'deployment-config.json');meta=load(metadata);meta_sha=sha(metadata)
    if status.get('deployment_config_sha256')!=meta_sha or qualification.get('config_sha256')!=meta_sha:raise ValueError('deployment configuration hash differs')
    resources=policy['resources'];settings=meta.get('settings',{})
    expected_settings={'model':resources['model'],'revision':resources['model_revision'],'kv_bytes':resources['PD_KV_cache_bytes_each'],'chunk_tokens':resources['PD_chunk_tokens'],'max_model_len':resources['max_model_len'],'mm_processor_kwargs':{'min_pixels':resources['min_pixels'],'max_pixels':resources['max_pixels']}}
    if any(settings.get(k)!=v for k,v in expected_settings.items()) or meta.get('mode')!='off' or meta.get('role_modes')!={'encoder':'off','pd':'off'}:raise ValueError('executed deployment policy differs')
    if status['finished_mono_ns']-status['started_mono_ns']>policy['service']['deployment_inclusive_max_seconds']*1e9:raise ValueError('whole deployment cap exceeded')
    warm=empty_drain(dep/'drains/warm.json',expected_roles);low=empty_drain(dep/'drains/low.json',expected_roles);high=empty_drain(dep/'drains/high.json',expected_roles)
    low_run=load(dep/'low/run.json');high_run=load(dep/'high/run.json')
    low_end=window_end(dep/'low',low_run);high_end=window_end(dep/'high',high_run)
    if not (status['started_mono_ns']<=warm<=low_run['start_mono_ns'] and low_end<=low<=high_run['start_mono_ns'] and high_end<=high<=status['finished_mono_ns']):raise ValueError('window/drain/cleanup order differs')
    if low>low_run['drain_deadline_mono_ns'] or high>high_run['drain_deadline_mono_ns']:raise ValueError('backend drain exceeded declared deadline')
    manifest=prepared/'windows'/w/f'b{b}'/l/'manifest.json';expected_manifest_sha=sha(manifest)
    if audit.get('external_source_sha256',{}).get('manifest')!=expected_manifest_sha or run.get('source_sha256',{}).get('manifest')!=expected_manifest_sha:raise ValueError('frozen heldout arrival manifest differs')
    mf=load(manifest);entity_path=safe(prepared,mf['entities_file'])
    if audit.get('external_source_sha256',{}).get('entities')!=sha(entity_path) or mf['entities_sha256']!=sha(entity_path):raise ValueError('heldout entity identity differs')
    entities={x['entity_id']:x for x in (json.loads(line) for line in entity_path.read_bytes().splitlines() if line.strip())}
    if any(x.get('split')!='heldout' or x.get('workload_id')!=w for x in entities.values()):raise ValueError('calibration/unknown entities used for heldout')
    replay=milestone_counts(phase,entities,mf['slo'])
    for key,interval,seconds in [('primary',[60,240],180),('full',[0,300],300)]:
        window=audit['windows'][key];count=window['SSE_goodput_count']
        if window.get('interval_s')!=interval or window.get('seconds')!=seconds or type(count) is not int or count<0:raise ValueError('qualified completion window differs')
        if replay[key]!=count:raise ValueError('qualified goodput count differs from raw SSE milestones')
        rate=count/seconds
        if not finite(window.get('qualified_SSE_goodput_rps')) or not math.isclose(window['qualified_SSE_goodput_rps'],rate,rel_tol=1e-12,abs_tol=1e-12):raise ValueError('window count/rate arithmetic differs')
    return {'qualified':True,'utility_rps':audit['windows']['primary']['SSE_goodput_count']/180,'full_goodput_rps':audit['windows']['full']['SSE_goodput_count']/300,
            'outcomes':audit.get('outcomes',{}),'dispatch_lag_ms':audit.get('dispatch_lag_ms',{}),'audit_sha256':sha(audit_path),'raw_sources_bound':len(audit.get('source_sha256',{}))}


def metric(selected,oracle,baseline,tolerance):
    return {'selected_utility_rps':selected,'oracle_utility_rps':oracle,'baseline_utility_rps':baseline,'top1_correct':oracle-selected<=tolerance,
            'absolute_oracle_regret_rps':max(0,oracle-selected),'relative_oracle_regret':max(0,oracle-selected)/oracle if oracle>0 else None,
            'baseline_ratio':selected/baseline if baseline>0 else None,'baseline_absolute_difference_rps':selected-baseline}


def evaluate(args):
    root,prepared,code=map(lambda p:Path(p).resolve(),(args.campaign_root,args.prepared,args.code_root))
    inventory=verify_inventory(code,args.code_manifest,args.code_manifest_sha256)
    required={'validator/selection_audit_v2.py','harness/client_v2.py','harness/wire_v2.py','harness/runtime_hook.py','harness/driver.py','predictor/predict.py','predictor/rules-v1.json'}
    if not required<=inventory:raise ValueError('frozen code manifest omits required sources')
    auditor=code/'validator/selection_audit_v2.py';audit_sha=sha(auditor);audit_version=literal_version(auditor)
    if audit_version!='selection-audit-2.0.1':raise ValueError('unexpected current audit contract version')
    if sha(args.policy)!=args.policy_sha256 or sha(args.candidate)!=args.candidate_sha256 or sha(args.all_methods)!=args.all_methods_sha256:raise ValueError('frozen policy/prediction identity differs')
    policy=load(args.policy);candidate=load(args.candidate);all_methods=load(args.all_methods)
    if candidate.get('source_program_sha256')!=sha(code/'predictor/predict.py') or candidate.get('rule_sha256')!=sha(code/'predictor/rules-v1.json'):raise ValueError('candidate frozen predictor/rules source differs')
    if all_methods.get('candidate_freeze_sha256')!=args.candidate_sha256:raise ValueError('all-method freeze not bound to candidate')
    if candidate.get('complete_prepared_manifest_sha256')!=sha(prepared/'prepared-manifest.json'):raise ValueError('frozen schedules differ from candidate')
    verify_inventory(prepared,prepared/'prepared-manifest.json',candidate['complete_prepared_manifest_sha256'])
    if candidate.get('static_input_manifest_sha256')!=sha(prepared/'input-manifest.json'):raise ValueError('static inputs differ')
    rules=policy['selection_evaluation'];tolerance=rules['heldout_tie_absolute_tolerance_rps']
    if tolerance!=1e-12 or rules['configuration_tie_order']!=list(CONFIGS) or rules['baseline_configuration']!='e1m1':raise ValueError('evaluation policy contract differs')
    approvals=freeze_bindings(args,root,code)
    recommendations=frozen_recommendations(candidate,all_methods);index=load(args.index)
    if index.get('kind')!='post_capture_selection_index':raise ValueError('explicit captured audit index required')
    deps={};dep_failures={};sources={}
    for entry in index.get('deployments',[]):
        label=entry['directory']
        if label in deps:raise ValueError('duplicate deployment inventory')
        deps[label]=entry['files']
        try:
            if tree(safe(root,label))!=entry['files']:raise ValueError('complete raw deployment leaf set differs')
        except (OSError,ValueError) as e:dep_failures[label]=str(e)
    planned={(w,b,c,l) for w in WORKLOADS for b in BLOCKS for c in CONFIGS for l in LOADS};bykey={}
    for entry in index['arms']:
        key=tuple(entry[k] for k in ('workload_id','block','config_id','load_id'))
        if key not in planned or key in bykey:raise ValueError('unknown or duplicate indexed arm')
        bykey[key]=entry
    arms=[]
    for key in sorted(planned):
        w,b,c,l=key;entry=bykey.get(key);row={'workload_id':w,'block':b,'config_id':c,'load_id':l,'qualified':False,'status':'NOT_RUN','utility_rps':None}
        if entry and entry.get('audit_sha256'):
            row['status']='INCONCLUSIVE'
            try:
                current_audit=safe(root,entry['audit_file'])
                if sha(current_audit)==entry['audit_sha256']:
                    reported=load(current_audit);row['reported_windows']=reported.get('windows',{});row['reported_outcomes']=reported.get('outcomes',{})
                label=entry['deployment_directory']
                if label not in deps or label in dep_failures:raise ValueError(dep_failures.get(label,'deployment leaf inventory missing'))
                row.update(arm_value(root,entry,deps[label],prepared,code,audit_sha,audit_version,sources,policy));row['status']='qualified_capture'
            except (OSError,ValueError,KeyError,TypeError) as e:row['reason']=str(e) if isinstance(e,ValueError) else 'missing_or_unparseable_capture'
        elif entry:
            if entry['deployment_directory'] in deps:row['status']='INCONCLUSIVE';row['reason']='attempted or partial deployment has no window audit; no imputation'
            else:row['reason']='deployment and audit missing; no imputation'
        arms.append(row)
    lookup={(x['workload_id'],x['block'],x['config_id'],x['load_id']):x for x in arms};blocks=[]
    for w in WORKLOADS:
        for b in BLOCKS:
            values={c:fmean(lookup[w,b,c,l]['utility_rps'] for l in LOADS) for c in CONFIGS if all(lookup[w,b,c,l]['qualified'] for l in LOADS)}
            complete=len(values)==4;oracle=max(values.values()) if complete else None;baseline=values.get('e1m1');methods={}
            for method in METHODS:
                rec=recommendations[w][method];chosen=rec['recommended_config'];row={**rec,'recommendation_coverage':chosen is not None,'oracle_complete':complete,'eligible_for_oracle_relative_metrics':False,
                    'selected_utility_rps':None,'oracle_utility_rps':oracle,'top1_correct':None,'absolute_oracle_regret_rps':None,'relative_oracle_regret':None,'baseline_ratio':None,'baseline_absolute_difference_rps':None}
                if chosen in values:
                    row['observed_selected_utility_rps']=values[chosen]
                    row['selected_utility_rps']=values[chosen]
                    if baseline is not None:row.update(baseline_absolute_difference_rps=values[chosen]-baseline,baseline_ratio=values[chosen]/baseline if baseline>0 else None)
                    if complete:row.update(metric(values[chosen],oracle,baseline,tolerance));row['eligible_for_oracle_relative_metrics']=True
                else:row['observed_selected_utility_rps']=None
                loads={}
                for l in LOADS:
                    group={c:lookup[w,b,c,l]['utility_rps'] for c in CONFIGS if lookup[w,b,c,l]['qualified']}
                    if complete and len(group)==4 and chosen in group:loads[l]=metric(group[chosen],max(group.values()),group['e1m1'],tolerance)
                    else:loads[l]={'oracle_complete':False,'load_capture_complete':len(group)==4,'configuration_observed_utility_rps':group,'selected_utility_rps':group.get(chosen),'relative_oracle_regret':None,'absolute_oracle_regret_rps':None,'top1_correct':None,'baseline_ratio':None}
                row['per_load']=loads;methods[method]=row
            blocks.append({'workload_id':w,'block':b,'oracle_complete':complete,'configuration_utility_rps':values,'oracle_utility_rps':oracle,'baseline_utility_rps':baseline,'methods':methods})
    summaries=[]
    for w in WORKLOADS:
        group=[x for x in blocks if x['workload_id']==w]
        for method in METHODS:
            valid=[x['methods'][method] for x in group if x['methods'][method]['eligible_for_oracle_relative_metrics']]
            summary={'workload_id':w,'method':method,'frozen_recommendation':recommendations[w][method],'planned_validation_blocks':3,'complete_oracle_blocks':sum(x['oracle_complete'] for x in group),'oracle_metric_blocks':len(valid),'recommendation_coverage':recommendations[w][method]['recommended_config'] is not None,'all3_oracle_blocks_complete':all(x['oracle_complete'] for x in group),'all3_selected_comparison_blocks_available':len(valid)==3}
            for name in ('selected_utility_rps','baseline_absolute_difference_rps','baseline_ratio','relative_oracle_regret'):
                numbers=[x[name] for x in valid if x[name] is not None];summary[name]={'n':len(numbers),'mean':fmean(numbers) if numbers else None,'min':min(numbers) if numbers else None,'max':max(numbers) if numbers else None}
            summary['top1_correct']={'n':len(valid),'count':sum(x['top1_correct'] for x in valid),'fraction':sum(x['top1_correct'] for x in valid)/len(valid) if valid else None};summaries.append(summary)
    return {'schema_version':1,'evaluation_version':VERSION,'scientific_campaign_verdict':'INCONCLUSIVE','complete_qualified_main_comparison':sum(a['qualified'] for a in arms)==48,'planned_deployments':24,'planned_windows':48,'qualified_windows':sum(a['qualified'] for a in arms),
            'inputs_sha256':{'index':sha(args.index),'policy':sha(args.policy),'candidate':sha(args.candidate),'all_methods':sha(args.all_methods),'code_manifest':sha(args.code_manifest),'current_audit_source':audit_sha,'evaluation_source':sha(__file__)},'current_audit_version':audit_version,
            'full_raw_deployment_leaf_sha256':deps,'bound_audit_report_sha256':sources,'freeze_approval_bindings':approvals,'frozen_recommendations':recommendations,'arms':arms,'blocks':blocks,'summaries':summaries,
            'coverage':{'planned_workload_recommendations_per_method':2,'methods':{m:{'recommended_workloads':sum(recommendations[w][m]['recommended_config'] is not None for w in WORKLOADS),'abstained_workloads':sum(recommendations[w][m]['recommended_config'] is None for w in WORKLOADS)} for m in METHODS}},
            'limits':['No performance PASS threshold, refit, data replacement or zero imputation.','Relative oracle regret undefined for zero oracle; baseline ratio undefined for zero baseline.','Missing any of four configurations makes that block oracle-relative comparison INCONCLUSIVE.','Abstention is not replaced with a diagnostic fallback. Three paired blocks are validation replication, not independent learned recommendations.','Min/max is descriptive range, not a confidence interval. H diagnostics cannot repair primary scores.','Consumes source-qualified offline window reports; does not create a second network observer or redo native inference.']}


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    ix=sub.add_parser('make-index');ix.add_argument('--campaign-root',type=Path,required=True);ix.add_argument('--results-root',type=Path,required=True);ix.add_argument('--output',type=Path,required=True)
    ev=sub.add_parser('evaluate')
    for name in ('campaign-root','index','prepared','candidate','all-methods','policy','code-root','code-manifest','output'):ev.add_argument('--'+name,type=Path,required=True)
    for name in ('candidate-sha256','all-methods-sha256','policy-sha256','code-manifest-sha256'):ev.add_argument('--'+name,required=True)
    for name in ('candidate-ready-sha256','candidate-reviewed-sha256','all-methods-ready-sha256','all-methods-reviewed-sha256'):ev.add_argument('--'+name,required=True)
    args=parser.parse_args()
    result=make_index(args.campaign_root,args.results_root) if args.command=='make-index' else evaluate(args)
    labels=[x['directory'] for x in result.get('deployments',[])] if args.command=='make-index' else list(result['full_raw_deployment_leaf_sha256'])
    if any(Path(args.output).resolve().is_relative_to(safe(args.campaign_root,label)) for label in labels):raise ValueError('output must not modify a captured deployment')
    write(args.output,result);print(json.dumps({'output_sha256':sha(args.output),'qualified_windows':result.get('qualified_windows')}))


if __name__=='__main__':main()
