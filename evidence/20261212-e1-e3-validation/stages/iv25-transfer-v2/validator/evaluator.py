"""Closed-capture IV25 transfer prospective accounting. Inert on import; stdlib only."""
import argparse
import base64
import collections
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
from core import digest, encode, finite, integer, queue_metrics, replay

VERSION='iv25-transfer-service-evaluator-0.1.0'
LAYOUTS={'1e3pd':(1,3),'2e2pd':(2,2),'3e1pd':(3,1)}


def require(test,reason):
    if not test:raise ValueError(reason)


def document(raw):
    def pairs(items):
        result={}
        for key,value in items:
            require(key not in result,'duplicate_JSON_key');result[key]=value
        return result
    def real(value):
        v=float(value);require(math.isfinite(v),'nonfinite_JSON');return v
    return json.loads(raw,object_pairs_hook=pairs,parse_float=real,parse_constant=lambda _:require(False,'nonfinite_JSON'))


def checked(path):
    path=Path(os.path.abspath(path))
    for item in (path,*path.parents):
        try:info=item.lstat()
        except FileNotFoundError:continue
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info,'st_file_attributes',0)&1024,'alias_path_rejected')
    return path


def relative(root,name):
    require(isinstance(name,str) and name and '\\' not in name and ':' not in name,'unsafe_relative_path')
    p=Path(name);require(not p.is_absolute() and all(x not in ('.','..') for x in p.parts),'unsafe_relative_path')
    p=checked(root/p);require(p.resolve().is_relative_to(root.resolve()),'path_escaped_root');return p


class Reader:
    def __init__(self,root,code):
        self.root=checked(root);self.code=checked(code);self.sources={};self.paths={}
        require(self.root.is_dir() and self.code.is_dir(),'missing_input_root')
    def label(self,p):
        if p.is_relative_to(self.code):return 'code/'+p.relative_to(self.code).as_posix()
        if p.is_relative_to(self.root):return 'capture/'+p.relative_to(self.root).as_posix()
        raise ValueError('source_outside_checked_roots')
    def record(self,p,h):
        label=self.label(p);require(label not in self.sources or self.sources[label]==h,'source_changed_while_reading')
        self.sources[label]=h;self.paths[label]=p
    def raw(self,p,expected=None):
        p=checked(p);require(p.is_file(),'missing_regular_source');raw=p.read_bytes();h=digest(raw)
        require(expected is None or h==expected,'source_SHA_mismatch');self.record(p,h);return raw
    def doc(self,p,expected=None):return document(self.raw(p,expected))
    def rows(self,p):
        p=checked(p);require(p.is_file(),'missing_regular_source');h=hashlib.sha256()
        with p.open('rb') as stream:
            for line in stream:
                h.update(line)
                if line.strip():
                    row=document(line);require(isinstance(row,dict),'JSONL_row_not_object');yield row
        self.record(p,h.hexdigest())
    def recheck(self):
        for label,p in self.paths.items():
            h=hashlib.sha256()
            with checked(p).open('rb') as stream:
                for chunk in iter(lambda:stream.read(8*1024*1024),b''):h.update(chunk)
            require(h.hexdigest()==self.sources[label],'source_changed_after_analysis')


def validate_plan(p):
    require(isinstance(p,dict) and p.get('schema_version')==1,'unsupported_plan')
    require(p.get('orders')==['R1','R2'] and p.get('outputs')==[64],'unexpected_frozen_matrix')
    require(p.get('duration_s')==120 and p.get('primary_seconds')==[30,120] and p.get('combined_drain_s')==420,'unsupported_prospective_clock')
    require(isinstance(p.get('SLO'),dict) and all(finite(p['SLO'].get(k)) and p['SLO'][k]>0 for k in ('ttft_ms','tpot_ms')),'invalid_SLO')
    require(p.get('rate_factors')=={'low':.85,'high':1.15},'load_factors')
    require(p.get('pd_max_num_seqs',128)==128,'PD_engine_configuration_not_declared_128')
    cells=p.get('cells');require(isinstance(cells,list) and len(cells)==12,'incomplete_frozen_cell_matrix')
    keys=[];paths=[]
    for c in cells:
        require(isinstance(c,dict) and c.get('order') in p['orders'] and c.get('layout') in LAYOUTS and c.get('output_tokens') in p['outputs'] and c.get('mode') in ('low','high'),'invalid_cell')
        require(integer(c.get('expected_max_inflight')) and c['expected_max_inflight']>0,'invalid_client_limit')
        require(c.get('input_root_relative')=='runtime_inputs','unexpected_input_root')
        for k in ('deployment_relative','run_relative','manifest_relative'):relative(Path('.').absolute(),c[k])
        require(c['run_relative'].startswith(c['deployment_relative']+'/'),'run_not_in_deployment')
        require(c['load_id']==c['mode'],'service_load_mismatch')
        keys.append((c['order'],c['layout'],c['output_tokens'],c['mode']));paths.append(c['run_relative'])
    require(len(set(keys))==12 and len(set(paths))==12,'duplicate_cell_or_run_path')
    return p


def wire_body(e,image):
    g=e['generation'];mime=e['image_mime_type']
    require(mime in ('image/jpeg','image/png') and g.get('stream') is True and 'messages' not in g,'invalid_wire_contract')
    require(digest(image)==e['image_sha256'],'image_identity_mismatch')
    require(image.startswith(b'\xff\xd8\xff') if mime=='image/jpeg' else image.startswith(b'\x89PNG\r\n\x1a\n'),'image_signature_mismatch')
    return encode({**g,'messages':[{'role':'user','content':[{'type':'text','text':e['prompt']},{'type':'image_url','image_url':{'url':'data:'+mime+';base64,'+base64.b64encode(image).decode('ascii')}}]}]})


def prepare(reader,c,p):
    root=relative(reader.root,c['input_root_relative']);mp=relative(root,c['manifest_relative']);m=reader.doc(mp)
    eraw=reader.raw(relative(root,m['entities_file']),m['entities_sha256']);sraw=reader.raw(relative(root,m['schedule_file']),m['schedule_sha256'])
    entities={}
    for line in eraw.splitlines():
        e=document(line);require(e['entity_id'] not in entities,'duplicate_entity');entities[e['entity_id']]=e
    schedule=[document(line) for line in sraw.splitlines() if line.strip()];ids=set();last=-1;payloads={};identity=[]
    require(schedule and m['duration_s']==p['duration_s'] and [m['primary_start_s'],m['primary_end_s']]==p['primary_seconds'] and m['slo']==p['SLO'],'manifest_clock_or_SLO_mismatch')
    require(m['arrival_policy']=='absolute_open_loop' and m['max_inflight']==c['expected_max_inflight'],'manifest_policy_mismatch')
    require(m['phase']==c.get('expected_phase',c['mode']) and m['load_id']==c['mode'] and m['block']==c['order'],'manifest_phase_or_round_mismatch')
    if c['mode'] in ('low','high'):require(len(schedule)==c['expected_max_inflight'],'SLO_limit_not_entire_frozen_schedule')
    for i,s in enumerate(schedule):
        require(s['index']==i and isinstance(s['request_id'],str) and s['request_id'].startswith('sel4-') and s['request_id'] not in ids,'invalid_schedule_ID_or_index');ids.add(s['request_id'])
        require(integer(s['offset_ns']) and last<=s['offset_ns'] and s['offset_ns']>=0,'invalid_schedule_clock');last=s['offset_ns']
        if c['mode'] in ('low','high'):require(s['offset_ns']<p['duration_s']*10**9,'open_arrival_outside_window')
        e=entities[s['entity_id']];require(e['workload_id']==m['workload_id'] and e['generation'].get('max_tokens')==c['output_tokens'] and e['generation'].get('ignore_eos') is True,'generation_entity_mismatch')
        if e['entity_id'] not in payloads:payloads[e['entity_id']]=digest(wire_body(e,reader.raw(relative(root,e['image_relative_path']),e['image_sha256'])))
        require(s['payload_sha256']==payloads[e['entity_id']],'frozen_body_SHA_mismatch')
        identity.append((s['request_id'],s['entity_id'],s['index'],s['offset_ns'],s['payload_sha256']))
    return m,schedule,{'manifest':digest(reader.raw(mp)),'entities':digest(eraw),'schedule':digest(sraw),'identity_sequence':digest(encode(identity))}


def forecast_rows(f,p):
    result={}
    for row in f.get('forecasts',[]):
        require(isinstance(row,dict),'invalid_forecast_row');w=row.get('workload',{});out=w.get('output_tokens')
        if out is None:
            match=re.search(r'o(64|192)$',w.get('workload_id',''));out=int(match.group(1)) if match else None
        if out not in p['outputs']:continue
        require(out not in result,'duplicate_forecast_output');result[out]=row
    require(set(result)==set(p['outputs']),'missing_forecast_output');return result


def base_rates(f,p):
    raw=f.get('outputs',{});result={}
    if isinstance(raw,dict):raw=[{'output_tokens':int(k),**v} for k,v in raw.items()]
    require(isinstance(raw,list),'forecast_outputs_missing')
    for row in raw:
        out=row.get('output_tokens');require(out in p['outputs'] and out not in result and finite(row.get('base_rate')) and row['base_rate']>0,'invalid_base_rate');result[out]=row['base_rate']
    require(set(result)==set(p['outputs']),'missing_frozen_base_rate');return result


def group_rows(rows,forecasts,metric='response'):
    grouped=collections.defaultdict(list)
    for r in rows:grouped[(r['order'],r['output_tokens'],r['mode'])].append(r)
    output=[]
    for (order,tokens,mode),items in sorted(grouped.items()):
        complete=len(items)==3 and len({r['layout'] for r in items})==3 and all(r['qualified_for_comparison'] for r in items)
        values={r['layout']:(r.get('accounting',{}).get('completion_windows',{}).get('primary',{}).get('strict_SSE_DONE_rps') if metric=='response' else r.get('accounting',{}).get('primary_offer_cohort',{}).get('good_response_fraction')) for r in items}
        complete=complete and all(finite(v) and v>=0 for v in values.values())
        best=max(values.values()) if complete else None;ties=[k for k in LAYOUTS if best is not None and math.isclose(values[k],best,rel_tol=1e-12,abs_tol=1e-12)]
        methods={}
        for name,method in forecasts[tokens].get('methods',{}).items():
            frozen=method.get('conditional_hybrid',method if name=='direct_calibration_response_polynomial' else {})
            chosen=frozen.get('recommended_split');choice={'1:3':'1e3pd','2:2':'2e2pd','3:1':'3e1pd'}.get(chosen) if frozen.get('status')=='conditional_hybrid_prediction' else None
            observed=values.get(choice) if complete else None
            methods[name]={'frozen_status':frozen.get('status'),'frozen_recommended_split':chosen,'actual_layout':choice,'observed_target':observed,
                'oracle_regret_absolute':best-observed if observed is not None else None,'oracle_regret_relative':(best-observed)/best if observed is not None and best>0 else None,'oracle_tie_hit':choice in ties if observed is not None else None,
                'scope':'Frozen conditional capacity recommendation evaluated descriptively for this target; no SLO prediction.'}
        output.append({'order':order,'output_tokens':tokens,'mode':mode,'comparison_status':'DESCRIPTIVE_COMPLETE' if complete else 'INCONCLUSIVE',
            'target':'primary strict SSE DONE rps' if metric=='response' else 'good responses / ALL frozen scheduled primary offers',
            'observed_by_layout':values,'complete_three_layout_oracle':complete,'oracle_value':best,'oracle_tied_layouts':ties,'methods':methods})
    return output


def prediction_comparison(rows,forecasts):
    """Finite point gaps, no accuracy gate and no imputation of missing cells."""
    sums=collections.defaultdict(list)
    for row in rows:
        observed=row.get('accounting',{}).get('completion_windows',{}).get('primary',{}).get('strict_SSE_DONE_rps')
        split={v:k for k,v in {'1:3':'1e3pd','2:2':'2e2pd','3:1':'3e1pd'}.items()}[row['layout']]
        row['frozen_capacity_references']={}
        for name,method in forecasts[row['output_tokens']].get('methods',{}).items():
            hybrid=method.get('conditional_hybrid',{});hits=[x for x in hybrid.get('scores',[]) if x.get('split')==split]
            predicted=hits[0].get('conditional_response_reference_rps') if len(hits)==1 else None
            if finite(predicted) and finite(row.get('arrival_rps')):predicted=min(predicted,row['arrival_rps'])
            valid=finite(predicted) and predicted>0 and finite(observed) and observed>=0 and row['mode'] in ('low','high')
            gap=(predicted-observed) if valid else None;relative=gap/observed if gap is not None and observed>0 else None
            eligible=bool(row['qualified_for_comparison'] and relative is not None)
            row['frozen_capacity_references'][name]={'frozen_record':hits[0] if len(hits)==1 else None,
                'arrival_capped_response_gap_rps':gap,'raw_relative_gap':relative,
                'qualified_relative_gap':relative if eligible else None,'scope':'Fixed arrival-capped reference response, no SLO prediction or numeric PASS gate.'}
            if eligible:sums[name].append(relative)
    return {name:{'qualified_positive_observed_cells':len(values),'mean_signed_percentage_error':100*sum(values)/len(values),'mean_absolute_percentage_error':100*sum(abs(v) for v in values)/len(values)} for name,values in sums.items()}


def empty_drain(reader,path,run,status_end):
    d=reader.doc(path);require(d.get('complete') is True,'backend_drain_incomplete');obs=d.get('observations')
    require(isinstance(obs,list) and len(obs)>=2,'missing_two_empty_observations')
    times=[r.get('time_ns') for r in obs];require(all(integer(t) for t in times) and times==sorted(times),'invalid_drain_clock')
    require(all(r.get('queues_zero') is True and r.get('light',{}).get('complete') is True and r.get('proxy',{}).get('complete') is True and r.get('observed_before_deadline') is True for r in obs[-2:]),'drain_not_empty')
    require(run['end_mono_ns']<=times[-2]<=times[-1]<=run['drain_deadline_mono_ns'] and times[-1]<=status_end,'drain_outside_combined_deadline_or_stale')
    return {'complete':True,'last_two_observation_ns':times[-2:]}


def native_capture(reader,deployment,q,requests,hook_sha,ready_mono_ns):
    dispatch={x['request_id'] for x in requests if x['dispatched']};success={x['request_id'] for x in requests if x['strict_fixed_output_success']}
    tokens=collections.defaultdict(list);forwards=collections.defaultdict(list);cache=collections.defaultdict(list);ready=collections.defaultdict(list);hist=collections.Counter();issues=[];calls=set();PD_vision=0;PD_startup_dummy=0
    trace_root=relative(reader.root,deployment+'/traces');require(trace_root.is_dir(),'missing_light_trace_tree')
    paths=sorted(trace_root.rglob('*.jsonl'));require(paths,'empty_light_trace_tree')
    roles={(x['role'],x['instance']):x for x in q['roles']}
    for path in paths:
        for e in reader.rows(path):
            key=(e.get('role'),e.get('instance'));role=roles.get(key)
            if role is None:issues.append('unknown_trace_role');continue
            if e.get('config_sha256')!=role['config_sha256'] or e.get('mode')!=role['mode']:issues.append('trace_role_config_mismatch')
            kind=e.get('event');rid=e.get('request_id')
            if kind=='runtime_ready':
                ready[key].append(e)
                if e.get('hook_source_sha256')!=hook_sha or e.get('native_profile_enabled') is not role['native_profile_enabled']:issues.append('runtime_ready_identity_mismatch')
            if key[0]=='encoder' and rid in dispatch:
                if kind=='actual_tokens':tokens[rid].append(e.get('visual_tokens'))
                if kind=='cache_decision':cache[rid].append((e.get('time_ns'),e.get('stage'),e.get('image')))
            if kind=='physical_forward':
                if key[0]=='pd':
                    if integer(e.get('time_ns')) and integer(ready_mono_ns) and e['time_ns']<ready_mono_ns and not e.get('members') and not e.get('request_ids'):
                        PD_startup_dummy+=1
                    else:PD_vision+=1
                    continue
                members=e.get('members',[]);active=[m for m in members if m.get('request_id') in dispatch]
                if not active:continue
                call=(key,e.get('pid'),e.get('forward_id'));require(e.get('forward_id') is not None,'forward_identity_missing')
                if call in calls:issues.append('duplicate_forward_ID')
                calls.add(call);hist[len(members)]+=1
                if e.get('status')!='completed' or len(members)!=e.get('items'):issues.append('physical_forward_not_complete')
                for member in active:forwards[member['request_id']].append(member)
    for rid in success:
        if len(tokens[rid])!=1 or not integer(tokens[rid][0]) or tokens[rid][0]<=0:issues.append('successful_image_actual_tokens_missing_duplicate_invalid')
        if len(forwards[rid])!=1 or forwards[rid][0].get('image_index')!=0:issues.append('successful_image_forward_coverage_not_exactly_one')
        if len(tokens[rid])==1 and len(forwards[rid])==1 and forwards[rid][0].get('actual_visual_tokens')!=tokens[rid][0]:issues.append('token_forward_membership_mismatch')
        decisions=sorted(cache[rid],key=lambda x:x[0] if integer(x[0]) else -1)
        if not decisions or decisions[0][1:]!=('ec_miss',0) or any(x[1] in ('ec_hit','resident') for x in decisions):issues.append('successful_request_cold_cache_not_proven')
    if PD_vision:issues.append('PD_physical_vision_forward_observed')
    if any(not ready[key] for key in roles):issues.append('role_runtime_ready_missing')
    return {'successful_images':len(success),'successful_images_with_one_actualV':sum(len(tokens[r])==1 for r in success),
        'successful_images_with_one_forward_member':sum(len(forwards[r])==1 for r in success),'physical_batch_histogram_all_science':dict(hist),
        'PD_physical_vision_calls_serving_or_real_members_or_unknown_time':PD_vision,'PD_startup_dummy_forwards_before_ready':PD_startup_dummy,'light_capture_complete':not issues,'issues':dict(collections.Counter(issues)),
        'scope':'Actual logical-image membership, not tiles, scheduler cap, native-ready or GPU busy. Failed dispatched chains are retained, not imputed as completed encodes.'}


def evaluate_cell(reader,c,p,rates):
    row={**c,'observation_status':'NOT_RUN','qualified_for_comparison':False,'issues':[]}
    dep=relative(reader.root,c['deployment_relative']);service=relative(reader.root,c['run_relative'])
    if not dep.exists():row['issues']=['deployment_missing'];return row
    row['observation_status']='INCONCLUSIVE'
    try:
        m,schedule,identity=prepare(reader,c,p);row['input_identity']=identity
        run=reader.doc(service/'run.json');events=list(reader.rows(service/'events.jsonl'))
        require(run.get('events_sha256')==reader.sources[reader.label(service/'events.jsonl')],'journal_SHA_mismatch')
        for key in ('workload_id','block','load_id'):require(run.get(key)==m.get(key),'run_manifest_identity_mismatch')
        client=reader.raw(relative(reader.code,'runtime/harness/client_v2.py'));wire=reader.raw(relative(reader.code,'runtime/harness/wire_v2.py'));hook=reader.raw(relative(reader.code,'runtime/harness/runtime_hook.py'))
        require(run.get('source_sha256')=={'manifest':identity['manifest'],'entities':identity['entities'],'schedule':identity['schedule'],'client':digest(client),'wire':digest(wire)},'executed_client_or_inputs_source_mismatch')
        accounting,requests=replay(run,events,schedule,{**c,'mode':'slo','expected_phase':c['mode']},p);row['accounting']=accounting;row['arrival_rps']=m['offered_rate_rps']
        if not (finite(rates.get(c['output_tokens'])) and finite(m.get('offered_rate_rps')) and math.isclose(m['offered_rate_rps'],({'low':.85,'high':1.15}[c['mode']])*rates[c['output_tokens']],rel_tol=1e-12,abs_tol=1e-12)):row['issues'].append('arrival_rate_wrong')
        if not accounting['client_capture_complete']:row['issues'].append('client_capture_incomplete')
        cfg=reader.doc(dep/'deployment-config.json');q=reader.doc(dep/'source-qualification.json');status=reader.doc(dep/'status.json')
        cfg_sha=digest(reader.raw(dep/'deployment-config.json'));ne,npd=LAYOUTS[c['layout']]
        require(cfg.get('encoders')==ne and cfg.get('pd')==npd and cfg.get('pd_max_num_seqs')==128,'actual_layout_or_PD_max_mismatch')
        require(cfg.get('role_modes')=={'encoder':'on','pd':'off'} and cfg.get('native_profile_roles')=={'encoder':'on','pd':'off'},'observer_contract_mismatch')
        require(q.get('audit_verdict')=='PASS' and q.get('config_sha256')==cfg_sha and q.get('source_sha256',{}).get('client')==digest(client) and q['source_sha256'].get('lightweight_hook')==digest(hook),'source_qualification_mismatch')
        roles=q.get('roles',[]);require(len(roles)==4 and len({(x.get('role'),x.get('instance')) for x in roles})==4,'incomplete_role_identity')
        require(sum(x.get('role')=='encoder' for x in roles)==ne and sum(x.get('role')=='pd' for x in roles)==npd,'role_count_mismatch')
        for role in roles:
            require(role.get('resolved_max_num_seqs')==(1 if role['role']=='encoder' else 128) and role.get('mode')==('on' if role['role']=='encoder' else 'off') and role.get('native_profile_enabled') is (role['role']=='encoder'),'role_configuration_mismatch')
        require(cfg.get('roles')==[{k:v for k,v in x.items() if k not in ('observed_pids','observed_api_pids','observed_worker_pids')} for x in roles],'actual_role_config_source_mismatch')
        runtime=relative(reader.root,p.get('runtime_qualification_relative','qualification/runtime.json'));require(document(reader.raw(runtime,q.get('runtime_qualification_sha256'))).get('audit_verdict')=='PASS','runtime_source_qualification_not_PASS')
        require(status.get('execution')=='completed' and all(status.get(k) is True for k in ('children_reaped','allocated_gpus_idle','ec_directory_removed','metrics_collector_stopped')) and status.get('cleanup_deadline_reached') is False,'deployment_not_closed_cleanly')
        require(status.get('deployment_config_sha256')==cfg_sha,'status_config_identity_mismatch')
        a,b=status.get('started_mono_ns'),status.get('finished_mono_ns');require(integer(a) and integer(b) and a<=run['start_mono_ns']<=run['end_mono_ns']<=b,'run_outside_actual_deployment')
        row['deployment_clock']={'started_mono_ns':a,'finished_mono_ns':b};row['run_clock']={k:run[k] for k in ('start_mono_ns','admission_cutoff_mono_ns','drain_deadline_mono_ns','end_mono_ns')}
        label=c.get('drain_label',f"o{c['output_tokens']}-{c['mode']}-service");row['drain']=empty_drain(reader,relative(dep,'drains/'+label+'.json'),run,b)
        row['native_capture']=native_capture(reader,c['deployment_relative'],q,requests,digest(hook),status.get('ready_mono_ns'))
        from iv_proof import prove
        rt=reader.doc(runtime)
        bank=reader.doc(reader.code/'inputs/cpu-traffic-features.json')['entities']
        expected_v={x['request_id']:bank[x['entity_id']]['visual_tokens'] for x in schedule}
        offered={x['request_id'] for x in requests if x['offered']}
        complete={x['request_id'] for x in requests if x['strict_fixed_output_success']}
        events_needed={'physical_forward','internvl_vision_started','internvl_tensor_observed','internvl_unattributed_vision',
                       'internvl_cache_shape','encoder_metadata','actual_tokens','pd_prompt_metadata','internvl_PD_received_metadata','cache_allocation'}
        light=(v for path in sorted((dep/'traces').rglob('*.jsonl')) for v in reader.rows(path) if v.get('event') in events_needed)
        row['iv25_native_proof']=prove(light,offered,complete,expected_v,status['ready_mono_ns'],rt['expected_native_model_source_sha256'])
        if not row['native_capture']['light_capture_complete']:row['issues'].append('native_capture_incomplete')
        lo=run['start_mono_ns']+p['primary_seconds'][0]*10**9;hi=run['start_mono_ns']+p['primary_seconds'][1]*10**9
        row['queue_diagnostics']=queue_metrics(list(reader.rows(dep/'metrics.jsonl')),lo,hi,128)
        expected={f"{x['role']}-{x['instance']}" for x in roles}
        row['queue_capture_complete']=set(row['queue_diagnostics'])==expected and all(x['contained_GET_samples']>0 and x['before_bracket'] and x['after_bracket'] and x['running']['n_observed']==x['contained_GET_samples'] and x['waiting']['n_observed']==x['contained_GET_samples'] for x in row['queue_diagnostics'].values())
        if not row['queue_capture_complete']:row['issues'].append('queue_capture_incomplete')
        row['capacity_attainment_verdict']='INCONCLUSIVE'
        row['capacity_attainment_scope']='Continuous inflight/running/waiting evidence; no new numeric gate. PD active maximum 128. The inflight safety limit equals the full Poisson schedule.'
        row['qualified_for_comparison']=not row['issues'];row['observation_status']='DESCRIPTIVE_COMPLETE' if not row['issues'] else 'INCONCLUSIVE'
    except (ValueError,KeyError,TypeError,IndexError,OSError,OverflowError) as e:
        row['issues'].append(str(e) if isinstance(e,ValueError) and len(str(e))<120 else type(e).__name__)
    return row


def inventory_rows(value):
    require(isinstance(value,dict) and isinstance(value.get('files'),list) and value['files'],'missing_source_inventory')
    result={}
    for row in value['files']:
        name=row['path'];relative(Path('.').absolute(),name)
        require(name not in result and integer(row.get('bytes')) and row['bytes']>=0 and re.fullmatch('[0-9a-f]{64}',row.get('sha256','')) is not None,'malformed_source_inventory')
        result[name]=row
    return result


def bind_inventory(reader,root,rows):
    for name,item in rows.items():
        p=relative(root,name);h=hashlib.sha256();size=0
        with p.open('rb') as stream:
            for block in iter(lambda:stream.read(8*1024*1024),b''):h.update(block);size+=len(block)
        require(h.hexdigest()==item['sha256'] and size==item['bytes'],'closed_inventory_leaf_mismatch')
        reader.record(p,h.hexdigest())


def check_seal(seal,allocation,forecast_marker,inputs_marker,expected_commit,expected_hashes):
    require(seal.get('schema_version')==1 and seal.get('kind')=='cluster_local_before_heldout' and seal.get('source_freeze_commit')==expected_commit and seal.get('job_id')==allocation.get('job_id') and integer(seal.get('job_id')),'preheldout_seal_source_or_job_mismatch')
    require(all(seal.get(key)==value for key,value in expected_hashes.items()),'preheldout_seal_hash_graph_mismatch')
    require(seal.get('heldout_deployments_started')==0 and seal.get('public_acknowledgement') is False,'preheldout_seal_not_local_zero_heldout')
    times=[forecast_marker.get('frozen_mono_ns'),inputs_marker.get('frozen_mono_ns'),seal.get('sealed_mono_ns')]
    require(all(integer(t) and t>0 for t in times) and times[0]<times[1]<times[2],'preheldout_seal_clock_order_invalid')
    t=datetime.fromisoformat(seal.get('sealed_utc','').replace('Z','+00:00'));require(t.tzinfo is not None,'sealed_UTC_naive')
    return times[2]


def source_context(reader,forecast_path,expected_commit,expected_freeze):
    capture=reader.doc(reader.root/'capture-inventory.json')
    bind_inventory(reader,reader.root,inventory_rows(capture))
    identity=reader.doc(reader.root/'source-identity.json');receipt=reader.doc(reader.root/'submission-receipt.json')
    require(identity.get('public_commit')==receipt.get('public_source_commit')==capture.get('source_commit')==expected_commit,'closed_source_commit_mismatch')
    freeze=reader.doc(reader.code/'freeze.json',expected_freeze);require(identity.get('freeze_sha256')==expected_freeze,'closed_source_freeze_mismatch')
    bind_inventory(reader,reader.code,inventory_rows(freeze))
    f=reader.doc(forecast_path);require(isinstance(f,dict),'forecast_not_object')
    fsha=digest(reader.raw(forecast_path));marker=reader.doc(reader.root/'forecast-frozen.json')
    require(marker.get('forecast_sha256')==fsha and marker.get('source_freeze_commit')==expected_commit and marker.get('heldout_deployments_started')==0,'forecast_marker_not_preheldout_source_bound')
    forecast_marker=marker
    require(isinstance(f.get('source_sha256'),dict) and f['source_sha256'],'forecast_source_inventory_missing')
    for name,h in f['source_sha256'].items():reader.raw(relative(reader.root,name),h)
    inputs=reader.root/'runtime_inputs';inv=reader.doc(inputs/'runtime-inputs-manifest.json');bind_inventory(reader,inputs,inventory_rows(inv))
    plan=reader.doc(inputs/'evaluation-plan.json');require(plan.get('forecast_sha256')==fsha,'evaluation_plan_forecast_mismatch')
    marker=reader.doc(reader.root/'runtime-inputs-frozen.json')
    require(marker.get('runtime_input_inventory_sha256')==digest(reader.raw(inputs/'runtime-inputs-manifest.json')) and marker.get('forecast_sha256')==inv.get('forecast_sha256')==fsha and marker.get('source_freeze_commit')==expected_commit and marker.get('heldout_deployments_started')==0,'runtime_input_marker_not_preheldout_bound')
    seal=reader.doc(reader.root/'preheldout-seal.json');allocation=reader.doc(reader.root/'allocation.json')
    hashes={'forecast_sha256':fsha,'runtime_input_inventory_sha256':digest(reader.raw(inputs/'runtime-inputs-manifest.json')),'forecast_marker_sha256':digest(reader.raw(reader.root/'forecast-frozen.json')),'inputs_marker_sha256':digest(reader.raw(reader.root/'runtime-inputs-frozen.json')),
            'source_freeze_sha256':expected_freeze,'plan_sha256':digest(reader.raw(reader.code/'plan/protocol.json'))}
    sealed=check_seal(seal,allocation,forecast_marker,marker,expected_commit,hashes)
    return f,{'public_source_commit':expected_commit,'code_freeze_sha256':expected_freeze,'forecast_sha256':fsha,'runtime_input_inventory_sha256':hashes['runtime_input_inventory_sha256'],'sealed_mono_ns':sealed,'public_acknowledgement':False}


def evaluate(args):
    reader=Reader(Path(args.capture_root),Path(args.code_root));output=checked(args.output)
    require(not os.path.lexists(output),'output_exists')
    for src in (reader.root,reader.code):require(not output.resolve().is_relative_to(src.resolve()) and not src.resolve().is_relative_to(output.resolve()),'output_overlaps_inputs')
    p=validate_plan(reader.doc(relative(reader.root,args.plan_relative)));global_issues=[];forecast_path=relative(reader.root,args.forecast_relative)
    try:f,context=source_context(reader,forecast_path,args.source_commit,args.freeze_sha256)
    except (ValueError,KeyError,OSError,TypeError) as e:
        global_issues.append(str(e) if isinstance(e,ValueError) and len(str(e))<120 else type(e).__name__);context={}
        try:f=reader.doc(forecast_path)
        except (ValueError,OSError,TypeError):f={}
    try:forecasts=forecast_rows(f,p);rates=base_rates(f,p)
    except (ValueError,KeyError,TypeError,AttributeError) as err:
        global_issues.append(str(err) if isinstance(err,ValueError) and len(str(err))<120 else type(err).__name__)
        forecasts={out:{'methods':{}} for out in p['outputs']};rates={}
    rows=[evaluate_cell(reader,c,p,rates) for c in p['cells']]
    starts=[r.get('deployment_clock',{}).get('started_mono_ns') for r in rows]
    try:
        starts.append(reader.doc(reader.root/'IV25/heldout/synthetic/status.json')['started_mono_ns'])
    except (OSError,KeyError,ValueError):
        global_issues.append('synthetic_validation_clock_missing')
    if not starts or any(not integer(t) for t in starts) or not integer(context.get('sealed_mono_ns')) or context['sealed_mono_ns']>=min(starts):
        global_issues.append('preheldout_seal_not_strictly_before_all_deployments')
    grouped=collections.defaultdict(list)
    for row in rows:grouped[(row['order'],row['output_tokens'],row['mode'])].append(row)
    for items in grouped.values():
        signatures={r.get('input_identity',{}).get('identity_sequence') for r in items}
        if len(signatures)!=1 or None in signatures:
            for row in items:row['issues'].append('cross_layout_frozen_request_sequence_mismatch');row['qualified_for_comparison']=False
    if global_issues:
        for row in rows:row['issues']+=global_issues;row['qualified_for_comparison']=False
    for row in rows:
        if not row['qualified_for_comparison'] and row['observation_status']!='NOT_RUN':row['observation_status']='INCONCLUSIVE'
    groups={'primary_SSE':group_rows(rows,forecasts),'primary_SLO':group_rows(rows,forecasts,'slo')};errors=prediction_comparison(rows,forecasts);reader.recheck()
    result={'schema_version':1,'evaluator_version':VERSION,'capture_qualification':'DESCRIPTIVE_COMPLETE' if all(r['qualified_for_comparison'] for r in rows) else 'INCONCLUSIVE',
        'science_verdict':'INCONCLUSIVE','planned_cells':12,'qualified_cells':sum(r['qualified_for_comparison'] for r in rows),'global_issues':global_issues,'source_context':context,'arrival_capped_response_errors':errors,
        'scope':['Prospective descriptive service accounting; no performance PASS threshold or causal/statistical inference.','Observed primary SSE DONE rate is compared with min(frozen load, joint score). SLO target is good / ALL scheduled primary offers; completion goodput separate.','Finite 120s open arrival windows, full schedule inflight limit. No peak-capacity or SLO prediction.','Author also authored prior client/auditor components. This is not a second network observer or independent review of this author.'],
        'source_sha256':reader.sources,'analysis_sources':{x.name:digest(x.read_bytes()) for x in (Path(__file__),Path(__file__).with_name('core.py'))}}
    output.mkdir(parents=True,exist_ok=False)
    for name,value in [('summary.json',result),('cells.json',rows),('groups.json',groups),('source-sha256.json',reader.sources)]:checked(output/name).write_bytes(encode(value)+b'\n')
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('capture-root','code-root','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--plan-relative',default='runtime_inputs/evaluation-plan.json');p.add_argument('--forecast-relative',default='forecast.json')
    p.add_argument('--source-commit',required=True);p.add_argument('--freeze-sha256',required=True);args=p.parse_args(argv)
    require(re.fullmatch('[0-9a-f]{40}',args.source_commit) is not None and re.fullmatch('[0-9a-f]{64}',args.freeze_sha256) is not None,'invalid_external_source_pins')
    result=evaluate(args);print(json.dumps({k:result[k] for k in ('capture_qualification','planned_cells','qualified_cells','science_verdict')}))


if __name__=='__main__':main()
