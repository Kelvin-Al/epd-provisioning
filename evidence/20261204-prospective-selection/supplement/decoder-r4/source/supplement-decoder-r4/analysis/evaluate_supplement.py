"""One isolated postplanned R4 replicate; unchanged legacy utility arithmetic.

No C1 discovery, source/result edit, fit, remote action or improvement PASS bar.
The author also wrote upstream client/audit/support; independent review needed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import types

VERSION='independent-decoder-R4-descriptive-1.0.1'
CORE_MANIFEST='0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c'
CORE_CONTROL='1a9966eaf720373d33df299df7ddb3bbc1844a52b4d11b23ac7d5e86c2dad836'
LEGACY='01e3e4d35c63a4d74bbdf3bcdec22dfa3fbe67bb114473e5edd7db9523bee971'
SUPPORT='9101c314d702c6a7822600d1d93e04c02977f124ba5e2c210abe961df612fbd8'
CANDIDATE='7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a'
ALL_METHODS='b41438775c4a7073dca8a76e69530764af78fe2e13d9667a9c178b4ad8df8991'
PLAN='e7b5451ce1724d9b1f45fa686ff21d40a2fd260087f119f7c5b5d604f99420e3'
PREPARED='8e46f4cce48763b224c749ab53c7ee37f5d066af90b1d2893dd64f6f9e2f9497'
FORECAST_PUBLIC_COMMIT='51054e809fd19a7d06c03f91a0a4049ff99f1563'
ORDER=[('e2m4','off'),('e1m1','off'),('e1m4','off'),('e2m1','off'),('e2m1','on')]


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def load(path):return json.loads(Path(path).read_bytes())
def program(path,expected,name):
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('analysis dependency source differs')
    module=types.ModuleType(name);module.__file__=str(path);exec(compile(raw,str(path),'exec'),module.__dict__);return module


def closed_prior_ledger(guard,ledger,expected_jobs):
    """Replay every frozen ledger check, allowing only its final admission denial."""
    try:return guard.prior_ledger(ledger,expected_jobs)
    except ValueError as error:
        if str(error)!='NOT_RUN: fewer than7.05 prior remaining GPUh':raise
        # The pinned guard validates all identities/arithmetic before this denial.
        return ledger['reserved_gpu_hours_total'],ledger['remaining_reserved_gpu_hours']


def not_run_proof(root,context):
    path=root/'execution/not-run.json'
    if (root/'results-decoder-r4').exists() or not path.is_file():return None
    record=load(path)
    if record.get('status')!='NOT_RUN' or record.get('plan_sha256')!=PLAN or record.get('logical_block')!=4 or record.get('sampling_started') is not False:return None
    ledger_path=root/'execution/prior-resource-ledger.json';ledger=load(ledger_path)
    bindings={'source_control_sha256':context['control_sha256'],'source_approval_sha256':context['approval_sha256'],'prior_ledger_sha256':sha(ledger_path)}
    if any(record.get(k)!=v for k,v in bindings.items()):raise ValueError('NOT_RUN proof source/ledger binding differs')
    used,remaining=closed_prior_ledger(context['guard'],ledger,context['plan']['allocation']['required_prior_job_ids'])
    return {'analysis_version':VERSION,'analysis_source_sha256':sha(__file__),'scientific_campaign_verdict':'INCONCLUSIVE','supplement_status':'NOT_RUN','logical_block':4,'native_block':1,'not_run_proof_sha256':sha(path),'source_sha256':context['source_sha256']|{'execution/prior-resource-ledger.json':sha(ledger_path),'execution/not-run.json':sha(path)},'prior_reserved_gpu_hours':used,'prior_remaining_reserved_gpu_hours':remaining,'reason':'Source-bound explicit operator non-admission proof and validated closed ledger; no sampling output tree exists.','no_observations_imputed':True,'original_C1_not_modified_or_requalified':True}


def selection_summary(base,values,recommendations):
    complete=set(values)==set(base.CONFIGS) and all(values[c].get('qualified') is True for c in base.CONFIGS)
    utilities={c:values.get(c,{}).get('utility_rps') if values.get(c,{}).get('qualified') else None for c in base.CONFIGS}
    oracle=max(utilities.values()) if complete else None
    ties=[c for c in base.CONFIGS if oracle-utilities[c]<=1e-12] if complete else []
    methods={}
    for method in base.METHODS:
        frozen=recommendations[method];choice=frozen['recommended_config'];coverage=frozen['status']!='ABSTAIN' and choice is not None
        observed=utilities.get(choice) if coverage else None
        row={'frozen_status':frozen['status'],'recommended_config':choice,'recommendation_coverage':coverage,'observed_selected_utility_rps':observed,'eligible_for_oracle_relative_metrics':complete and coverage}
        if complete and coverage:row.update(base.metric(observed,oracle,utilities['e1m1'],1e-12))
        else:row.update({k:None for k in ('oracle_utility_rps','baseline_utility_rps','top1_correct','absolute_oracle_regret_rps','relative_oracle_regret','baseline_ratio','baseline_absolute_difference_rps')})
        row['per_load']={}
        for level in ('low','high'):
            available={c:values.get(c,{}).get('per_load',{}).get(level) for c in base.CONFIGS}
            selected=available.get(choice) if coverage else None
            per={'observed_selected_utility_rps':selected,'eligible_for_oracle_relative_metrics':complete and coverage}
            if complete and coverage:per.update(base.metric(selected,max(available.values()),available['e1m1'],1e-12))
            else:per.update({k:None for k in ('selected_utility_rps','oracle_utility_rps','baseline_utility_rps','top1_correct','absolute_oracle_regret_rps','relative_oracle_regret','baseline_ratio','baseline_absolute_difference_rps')})
            row['per_load'][level]=per
        methods[method]=row
    return {'oracle_complete':complete,'configuration_utility_rps':utilities,'oracle_utility_rps':oracle,'oracle_ties_in_original_order':ties,'methods':methods,'replication':'One extra logical deployment block; no p-value, CI, old-block pooling or claim of original3/3 completeness.'}


def source_header(root,aux_sha,control_sha,approval_sha):
    code=root/'code';aux=code/'aux-code-manifest.json';control=code/'aux-frozen-identities.json'
    if sha(aux)!=aux_sha or sha(control)!=control_sha:raise ValueError('external R4 source identity differs')
    rows={r['path']:r for r in load(aux)['files']}
    label='supplement-decoder-r4/execution/admission.py'
    guard=program(code/label,rows[label]['sha256'],'R4_pinned_admission')
    c,plan,approval=guard.source_contract(root,code,control_sha)
    if approval.get('forecast_public_commit')!=FORECAST_PUBLIC_COMMIT:raise ValueError('Original forecast publication commit differs')
    if c['aux_manifest_sha256']!=aux_sha or c['approval_sha256']!=approval_sha or c['core_manifest_sha256']!=CORE_MANIFEST or c['core_control_sha256']!=CORE_CONTROL:raise ValueError('R4 auxiliary/core graph differs')
    if c['plan_sha256']!=PLAN or c['prepared_manifest_sha256']!=PREPARED:raise ValueError('locked once-generated R4 plan/input identity differs')
    if (root/'results').exists() or (root/'results-s2').exists():raise ValueError('original outcome namespace must not be imported into R4')
    if rows['supplement-decoder-r4/analysis/evaluate_supplement.py']['sha256']!=sha(__file__):raise ValueError('executing evaluator not bound to auxiliary source freeze')
    prepared=root/'prepared-decoder-r4';guard.inventory(prepared,prepared/'prepared-manifest.json',c['prepared_manifest_sha256'])
    if sha(prepared/'plan.json')!=c['plan_sha256'] or sha(prepared/'entities/decoder_jpeg_o64/heldout.jsonl')!=plan['source_original_heldout_entities_sha256']:raise ValueError('R4 original image/generation cohort differs')
    source={p.relative_to(root).as_posix():sha(p) for p in [aux,control,root/'r4-approval.json',code/'supplement-decoder-r4/plan.json',prepared/'prepared-manifest.json',root/'forecasts/candidate-freeze.json',root/'forecasts/all-methods-freeze.json']}
    return {'root':root,'code':code,'prepared':prepared,'control':c,'plan':plan,'approval':approval,'guard':guard,'source_sha256':source,'control_sha256':control_sha,'approval_sha256':approval_sha}


def header(root,aux_sha,control_sha,approval_sha,source=None):
    source=source if source is not None else source_header(root,aux_sha,control_sha,approval_sha)
    code,prepared,c,plan,approval,guard=(source[k] for k in ('code','prepared','control','plan','approval','guard'))
    ledger_path=root/'execution/prior-resource-ledger.json';ledger=load(ledger_path);guard.prior_ledger(ledger,plan['allocation']['required_prior_job_ids'])
    allocation_path=root/'execution/allocation.json';allocation=load(allocation_path)
    guard.verify_active_allocation(allocation,ledger,plan,approval,guard.epoch(allocation['recorded_at_utc']))
    if (allocation.get('gpu_count')!=4 or allocation.get('cpu_count')!=32 or allocation.get('source_qualification_passed') is not True
            or guard.epoch(allocation['start_utc'])>guard.epoch(guard.LATEST)
            or guard.epoch(allocation['end_utc'])>guard.epoch(guard.HARD_END)
            or guard.epoch(allocation['end_utc'])-guard.epoch(allocation['start_utc'])>6300
            or guard.epoch(approval['approved_utc'])>=guard.epoch(allocation['start_utc'])):raise ValueError('R4 actual allocation/calendar/approval differs')
    if guard.epoch(allocation['start_utc'])<max(guard.epoch(row['end_utc'],True) for row in ledger['jobs']):raise ValueError('R4 allocation overlaps prior current-grant allocations')
    runtime_path=root/'qualification/preflight/runtime.json';runtime=load(runtime_path);runtime_sha=sha(runtime_path)
    if (runtime.get('audit_verdict')!='PASS' or runtime.get('code_manifest_sha256')!=aux_sha or runtime.get('runtime_manifest_sha256')!=guard.RUNTIME
            or allocation.get('runtime_qualification_sha256')!=runtime_sha):raise ValueError('fresh auxiliary runtime epoch differs')
    policy=load(code/'plan/campaign-policy.json');resources=policy['resources'];cpu=runtime['cpu_policy']
    allocated,client,server=(set(cpu[k]) for k in ('allocated_logical_ids','client_logical_ids','server_logical_ids'))
    if len(allocated)!=32 or len(client)!=2 or len(server)!=30 or client&server or allocated!=client|server:raise ValueError('R4 logicalCPU partition differs')
    if runtime.get('sif_sha256')!=resources['container_sha256'] or runtime.get('model_revision')!=resources['model_revision']:raise ValueError('R4 actual model/container differs')
    programs={key:sha(code/'harness'/name) for key,name in [('client','client_v2.py'),('wire','wire_v2.py'),('hook','runtime_hook.py')]}
    for key,field in [('client','client'),('wire','wire'),('hook','lightweight_hook')]:
        if runtime['source_sha256'].get(field)!=programs[key]:raise ValueError('runtime scientific source differs')
    base=program(code/'validator/evaluate_selection.py',LEGACY,'R4_immutable_legacy')
    support_path=code/'supplement-decoder-r4/analysis/diagnostic_support.py';support=program(support_path,SUPPORT,'R4_pinned_descriptive_support')
    source_sha256=source['source_sha256']|{p.relative_to(root).as_posix():sha(p) for p in [allocation_path,ledger_path,runtime_path]}
    settings={'model':resources['model'],'revision':resources['model_revision'],'kv_bytes':resources['PD_KV_cache_bytes_each'],'chunk_tokens':resources['PD_chunk_tokens'],'max_model_len':resources['max_model_len'],'mm_processor_kwargs':{'min_pixels':resources['min_pixels'],'max_pixels':resources['max_pixels']}}
    return source|{'allocation':allocation,'runtime_sha':runtime_sha,'programs':programs,'settings':settings,'source_sha256':source_sha256,'legacy':base,'support':support}


def fresh_roles(dep,context,config,mode):
    base=context['legacy'];q=load(dep/'source-qualification.json');status=load(dep/'status.json');n_e,n_pd,_=base.CONFIGS[config]
    expected={('encoder',i) for i in range(1,n_e+1)}|{('pd',i) for i in range(1,n_pd+1)}
    if q.get('runtime_qualification_sha256')!=context['runtime_sha'] or q.get('mode')!=mode:raise ValueError('R4 per-deployment fresh runtime binding differs')
    roles={(r['role'],r['instance']):r for r in q['roles']}
    if set(roles)!=expected or len(q['roles'])!=4:raise ValueError('R4 actual role coverage differs')
    observed=set()
    for path in (dep/'traces').rglob('*.jsonl'):
        for event in context['support'].lines(path):
            if event.get('event')=='runtime_ready':
                key=(event.get('role'),event.get('instance'))
                if (key not in roles or event.get('config_sha256')!=roles[key]['config_sha256'] or event.get('deployment_id')!=status['deployment_id']
                        or event.get('mode')!=mode or event.get('timing_heavy') is not (mode=='on') or event.get('hook_source_sha256')!=context['programs']['hook']):raise ValueError('R4 actual runtime-ready source/mode differs')
                observed.add(key)
    if observed!=expected:raise ValueError('R4 runtime-ready records missing')


def off_window(context,config,level):
    root=context['root'];base=context['legacy'];support=context['support'];dep=root/'results-decoder-r4/off/b1/decoder_jpeg_o64'/config
    result={'status':'NOT_RUN' if not dep.exists() else 'INCONCLUSIVE','qualified':False,'config_id':config,'mode':'off','load_id':level,'logical_block':4,'native_block':1,'observed':None}
    try:
        if not dep.exists():return result
        raw=base.tree(dep);context['source_sha256'].update({dep.relative_to(root).as_posix()+'/'+k:v for k,v in raw.items()})
        run=load(dep/level/'run.json');events=support.lines(dep/level/'events.jsonl');entities={e['entity_id']:e for e in support.lines(context['prepared']/'entities/decoder_jpeg_o64/heldout.jsonl')}
        result['observed']=support.sse_summary(run,events,entities)
        path=dep/(level+'-audit.json');audit=load(path);result['upstream_verdict_retained']=audit.get('audit_verdict');result['input_manifest_sha256']=sha(context['prepared']/f'windows/decoder_jpeg_o64/b1/{level}/manifest.json')
        fresh_roles(dep,context,config,'off')
        entry={'workload_id':'decoder_jpeg_o64','block':1,'config_id':config,'load_id':level,'deployment_directory':dep.relative_to(root).as_posix(),'audit_file':path.relative_to(root).as_posix(),'audit_sha256':sha(path)}
        value=base.arm_value(root,entry,raw,context['prepared'],context['code'],sha(context['code']/'validator/selection_audit_v2.py'),'selection-audit-2.0.1',context['source_sha256'],load(context['code']/'plan/campaign-policy.json'))
        result.update(value,status='QUALIFIED')
    except (OSError,ValueError,KeyError,TypeError,IndexError) as error:result['reason']=str(error) if isinstance(error,ValueError) else 'missing_or_unparseable_R4_capture'
    return result


def attempt_order(root,state):
    attempts=state.get('attempts');off=[];diagnostic=[];cross=[];previous=None;off_intervals=[];off_pool_intervals=[]
    result=lambda:{'off_order_issues':sorted(set(off)),'diagnostic_order_issues':sorted(set(diagnostic)),'cross_contamination_issues':sorted(set(cross))}
    if not isinstance(attempts,list) or len(attempts)>5:
        off.append('invalid_five_attempt_prefix');diagnostic.append('invalid_five_attempt_prefix');return result()
    if len(attempts)<4:off.append('four_actual_off_attempts_missing')
    if len(attempts)<5:diagnostic.append('actual_diagnostic_attempt_missing')
    if state.get('execution')=='completed' and state.get('phase')!='finished':off.append('completed_stage_not_finished');diagnostic.append('completed_stage_not_finished')
    for i,row in enumerate(attempts):
        issues=off if i<4 else diagnostic
        config,mode=ORDER[i];label=f'results-decoder-r4/{mode}/b1/decoder_jpeg_o64/{config}'
        if not isinstance(row,dict):issues.append('invalid_actual_attempt_row');continue
        if any(row.get(k)!=v for k,v in {'deployment':label,'workload_id':'decoder_jpeg_o64','config_id':config,'mode':mode,'cap_seconds':900}.items()):issues.append('declared_order_namespace_mismatch')
        if row.get('status')!='completed':issues.append('actual_attempt_not_completed')
        start,end=row.get('started_mono_ns'),row.get('finished_mono_ns')
        valid=type(start) is int and type(end) is int and start<=end
        if not valid:issues.append('actual_attempt_time_order_invalid')
        else:
            if end-start>900_000_000_000:issues.append('actual_attempt_exceeds_inclusive_900s')
            if previous is not None and start<previous:issues.append('actual_attempt_time_order_invalid')
            if i<4:off_intervals.append((start,end))
            elif any(start<b and a<end for a,b in off_intervals):cross.append('diagnostic_overlaps_actual_off_attempt')
            previous=end
        status_path=root/label/'status.json'
        if status_path.exists():
            try:
                status=load(status_path);ps,pe=status['started_mono_ns'],status['finished_mono_ns']
                pool_valid=type(ps) is int and type(pe) is int and ps<=pe
                if not valid or not pool_valid or not start<=ps<=pe<=end:issues.append('actual_deployment_time_containment_invalid')
                if pool_valid:
                    if i<4:off_pool_intervals.append((ps,pe))
                    elif any(ps<b and a<pe for a,b in off_pool_intervals):cross.append('diagnostic_overlaps_actual_off_deployment')
            except (OSError,ValueError,KeyError,TypeError):issues.append('actual_deployment_status_unparseable')
        elif row.get('status')=='completed':issues.append('completed_deployment_status_missing')
    return result()


def evaluate(args):
    root=Path(args.root).resolve();source=source_header(root,args.aux_manifest_sha256,args.control_sha256,args.approval_sha256);not_run=not_run_proof(root,source)
    if not_run is not None:return not_run
    context=header(root,args.aux_manifest_sha256,args.control_sha256,args.approval_sha256,source);base=context['legacy'];support=context['support'];output=root/'results-decoder-r4'
    state=load(output/'status.json');context['source_sha256']['results-decoder-r4/status.json']=sha(output/'status.json')
    if state.get('execution') not in ('completed','failed') or state.get('logical_block')!=4 or state.get('native_block')!=1 or str(state.get('allocation_id'))!=str(context['allocation']['job_id']):raise ValueError('closed independent R4 status/namespace required')
    expected_sources={'aux_control':args.control_sha256,'aux_manifest':args.aux_manifest_sha256,'core_manifest':CORE_MANIFEST,'core_control':CORE_CONTROL,'policy':context['control']['policy_sha256'],'source_approval':args.approval_sha256,'candidate':CANDIDATE,'all_methods':ALL_METHODS,'runtime':context['runtime_sha'],'prior_ledger':sha(root/'execution/prior-resource-ledger.json'),'runner':sha(context['code']/'supplement-decoder-r4/harness/run.py'),'qualified_driver':sha(context['code']/'harness/driver.py')}
    if any(state.get('source_sha256',{}).get(k)!=v for k,v in expected_sources.items()):raise ValueError('R4 result source/admission graph differs')
    candidate=load(root/'forecasts/candidate-freeze.json');all_methods=load(root/'forecasts/all-methods-freeze.json');recommendations=base.frozen_recommendations(candidate,all_methods)['decoder_jpeg_o64']
    off={};windows={};order=attempt_order(root,state);off_issues=order['off_order_issues']+order['cross_contamination_issues'];diag_issues=order['diagnostic_order_issues']+order['cross_contamination_issues']
    for config in base.CONFIGS:
        windows[config]={level:off_window(context,config,level) for level in ('low','high')}
        complete=all(x['qualified'] for x in windows[config].values()) and not off_issues;off[config]={'qualified':complete,'utility_rps':sum(x['utility_rps'] for x in windows[config].values())/2 if complete else None,'per_load':{level:row.get('utility_rps') if row['qualified'] else None for level,row in windows[config].items()}}
    metrics=selection_summary(base,off,recommendations)
    diag_dep=output/'on/b1/decoder_jpeg_o64/e2m1';diag={level:support.qualified_window(root,diag_dep,context['prepared'],'decoder_jpeg_o64',1,'e2m1',level,'on',context) for level in ('low','high')}
    on_value=support.deployment_value(diag);off_value=off['e2m1'];pair=support.paired(on_value,off_value)
    actual_attempts=state.get('attempts',[])
    if (not isinstance(actual_attempts,list) or len(actual_attempts)!=5 or not isinstance(actual_attempts[-1],dict)
            or actual_attempts[-1].get('status')!='completed' or off_issues or diag_issues):pair.update(qualified=False,on_minus_off_utility_rps=None,on_over_off_utility_ratio=None)
    if pair['qualified']:
        for level in ('low','high'):
            if diag[level]['input_identity']['manifest']!=windows['e2m1'][level]['input_manifest_sha256']:pair.update(qualified=False,on_minus_off_utility_rps=None,on_over_off_utility_ratio=None)
        off_status=load(output/'off/b1/decoder_jpeg_o64/e2m1/status.json');on_status=load(diag_dep/'status.json')
        if off_status['finished_mono_ns']>on_status['started_mono_ns']:pair.update(qualified=False,on_minus_off_utility_rps=None,on_over_off_utility_ratio=None)
    return {'schema_version':1,'analysis_version':VERSION,'analysis_source_sha256':sha(__file__),'scientific_campaign_verdict':'INCONCLUSIVE','kind':'isolated_postplanned_decoder_supplement','namespace':'results-decoder-r4 + prepared-decoder-r4','logical_block':4,'native_block':1,
            'original_C1_not_modified_or_requalified':True,'controller_execution':state['execution'],'controller_phase':state.get('phase'),'actual_attempts_retained':state['attempts'],'not_started_retained':state.get('not_started',[]),'original_candidate_sha256':CANDIDATE,'original_all_methods_sha256':ALL_METHODS,'source_sha256':context['source_sha256'],'actual_attempt_order_issues':order,'off_windows':windows,'selection_descriptive':metrics,'on_e2m1_diagnostic':{'windows':diag,'deployment':on_value,'paired_with_R4_off_e2m1':pair},
            'limitations':['One postplanned extra deployment replicate on original32 heldout images, not originally prescribed3/3 completeness or independent images.','Old b1 INCONCLUSIVE and every original gate remain unchanged; no merge, p-value, CI, gain threshold or H repair.','Upstream client/audit and support share this evaluator author; root/protocol independently review source and actual reports.','Finite strict-SLO utility/oracle is conditional on all four supplemental off configurations having both qualified windows. Missing/failed/ABSTAIN preserved; no request pseudoreplication or quality/production claim.']}


def main(argv=None):
    parser=argparse.ArgumentParser(__doc__);parser.add_argument('--root',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    for name in ('aux-manifest-sha256','control-sha256','approval-sha256'):parser.add_argument('--'+name,required=True)
    args=parser.parse_args(argv)
    if args.output.resolve().is_relative_to(args.root.resolve()):raise ValueError('write new analysis outside immutable supplement capture')
    try:result=evaluate(args)
    except (OSError,ValueError,KeyError,TypeError) as error:result={'analysis_version':VERSION,'analysis_source_sha256':sha(__file__),'scientific_campaign_verdict':'INCONCLUSIVE','supplement_status':'INCONCLUSIVE','reason':str(error) if isinstance(error,ValueError) else 'missing_or_unparseable_global_R4_capture','no_observations_imputed':True}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8',newline='\n') as stream:json.dump(result,stream,indent=2,allow_nan=False);stream.write('\n')
    print(json.dumps({'output_sha256':sha(args.output),'scientific_campaign_verdict':'INCONCLUSIVE'}))


if __name__=='__main__':main()
