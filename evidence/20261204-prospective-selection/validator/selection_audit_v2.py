"""Independent offline SSE-milestone, wire, open-arrival and lightweight audit.

This new contract deliberately has no encoder-ready/span requirement.
"""
import argparse
import base64
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import statistics

VERSION='selection-audit-2.0.1'
def enc(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p):return json.loads(Path(p).read_bytes())
def finite(v):return type(v) in (int,float) and math.isfinite(v)


def safe(root,name):
    if not isinstance(name,str) or ':' in name or '\\' in name or Path(name).is_absolute() or '..' in Path(name).parts:raise ValueError('unsafe prepared path')
    p=(root/name).resolve()
    if not p.is_relative_to(root.resolve()):raise ValueError('prepared path escaped root')
    return p


def quantiles(values):
    if not values:return {'n':0,'min':None,'median':None,'p95':None,'p99':None,'max':None}
    data=sorted(values)
    return {'n':len(data),'min':data[0],'median':statistics.median(data),'p95':data[math.ceil(.95*len(data))-1],
            'p99':data[math.ceil(.99*len(data))-1],'max':data[-1]}


def readrows(path):return [json.loads(line) for line in Path(path).read_bytes().splitlines() if line.strip()]


def audit(run_dir,inputs,manifest_path,client_source,light_paths=(),cache_paths=(),qualification_path=None,artifact_root=None):
    run_dir,inputs,manifest_path,client_source=map(Path,(run_dir,inputs,manifest_path,client_source));issues=[];unknown=[];checks=[]
    def check(name,okay,detail=None):
        checks.append({'id':name,'verdict':'PASS' if okay else 'FAIL','detail':detail})
        if not okay:issues.append(name)
    manifest=load(manifest_path);run=load(run_dir/'run.json');rows=readrows(run_dir/'events.jsonl')
    entities_path=safe(inputs,manifest['entities_file']);schedule_path=safe(inputs,manifest['schedule_file'])
    entities={e['entity_id']:e for e in readrows(entities_path)};schedule=readrows(schedule_path);expected={e['request_id']:e for e in schedule}
    sources={'run.json':sha(run_dir/'run.json'),'events.jsonl':sha(run_dir/'events.jsonl'),'manifest':sha(manifest_path),'entities':sha(entities_path),'schedule':sha(schedule_path),'client_source':sha(client_source),'audit_source':sha(__file__)}
    paths={'run.json':run_dir/'run.json','events.jsonl':run_dir/'events.jsonl','manifest':manifest_path,'entities':entities_path,'schedule':schedule_path,'client_source':client_source,'audit_source':Path(__file__)}
    wire=client_source.with_name('wire_v2.py');sources['wire_source']=sha(wire)
    paths['wire_source']=wire
    expected_identity={'manifest':sources['manifest'],'entities':sources['entities'],'schedule':sources['schedule'],'client':sources['client_source'],'wire':sources['wire_source']}
    check('source_bindings',run.get('source_sha256')==expected_identity and sha(entities_path)==manifest['entities_sha256'] and sha(schedule_path)==manifest['schedule_sha256'] and run.get('events_sha256')==sources['events.jsonl'])
    check('unique_schedule_and_journal',len(expected)==len(schedule) and [r.get('record_seq') for r in rows]==list(range(len(rows))) and len({e['entity_id'] for e in entities.values()})==len(entities))
    for key in ('workload_id','block','load_id','phase','arrival_policy','duration_s','primary_start_s','primary_end_s','max_inflight','slo'):
        check('manifest_'+key,run.get(key)==manifest.get(key))
    policy=run['arrival_policy'];is_open=policy=='absolute_open_loop';start=run['start_mono_ns'];cutoff=run['admission_cutoff_mono_ns'];drain=run['drain_deadline_mono_ns']
    check('duration_clock',cutoff-start==round(run['duration_s']*1e9) and start<cutoff<=drain and run['end_mono_ns']>=start)
    if run.get('status')!='completed':unknown.append('client execution is not complete')
    affinity=run.get('cpu_affinity',{});assigned=affinity.get('requested_logical_ids')
    if not isinstance(assigned,list) or len(set(assigned))!=2 or assigned!=affinity.get('effective_logical_ids') or assigned!=affinity.get('inherited_logical_ids'):unknown.append('two-logical-CPU client affinity observation incomplete')
    if is_open:
        phase_contract={'service':(300,60,240),'calibration_open':(30,0,30)}
        expected_phase=phase_contract.get(run['phase'])
        check('explicit_open_phase_contract',expected_phase is not None and (run['duration_s'],run['primary_start_s'],run['primary_end_s'])==expected_phase and run['max_inflight']==256)
        valid_block=run['block'] in (1,2,3) if run['phase']=='service' else run['block']==0
        prefix=f"sel4-{run['phase']}-{run['workload_id']}-b{run['block']}-{run['load_id']}-"
        check('open_phase_ID_namespace',valid_block and run['load_id'] in ('low','high') and all(q['request_id']==prefix+f"{q['index']:06d}" for q in schedule))
    elif policy not in ('serial','closed_loop'):check('known_arrival_policy',False)
    byid=defaultdict(lambda:defaultdict(list));foreign=[]
    for row in rows:
        rid=row.get('request_id')
        if rid not in expected:foreign.append(rid)
        else:byid[rid][row['event']].append(row)
    check('no_foreign_requests',not foreign)
    check('no_duplicate_terminal',all(len(byid[rid]['result'])<=1 for rid in expected))
    if any(not byid[rid]['result'] for rid in expected):unknown.append('planned terminal capture incomplete')
    observed=[];lags=[];outcomes=Counter();wire_cache={};mismatch=[];all_offered=True
    for rid,item in expected.items():
        records=byid[rid];offer=records['offered'];dispatch=records['dispatch'];results=records['result'];entity=entities[item['entity_id']]
        if len(results)!=1:continue
        result=results[0];status=result['status'];outcomes[status]+=1
        maximum=entity['generation']['max_tokens'];generation_sha=hashlib.sha256(enc(entity['generation'])).hexdigest()
        for event in offer+dispatch+results:
            if any(event.get(k)!=item.get(k) for k in ('index','entity_id','request_id','payload_sha256')) or event.get('workload_id')!=manifest['workload_id'] or event.get('block')!=manifest['block'] or event.get('load_id')!=manifest['load_id']:mismatch.append([rid,'frozen offered identity differs'])
            if event.get('generation_sha256')!=generation_sha or event.get('expected_output_tokens')!=maximum:mismatch.append([rid,'frozen generation identity differs'])
            if event.get('image_sha256')!=entity['image_sha256'] or event.get('image_mime_type')!=entity['image_mime_type']:mismatch.append([rid,'declared image identity differs'])
        valid_offer=len(offer)==1;valid_dispatch=len(dispatch)==1
        if len(offer)>1 or len(dispatch)>1:mismatch.append([rid,'duplicate offer/dispatch'])
        if not valid_offer:all_offered=False
        if status=='not_dispatched_deadline' and not valid_offer:
            observed.append({'request_id':rid,'offered':False,'dispatched':False,'status':status,'goodput':False,'done_ns':result.get('done_mono_ns'),'planned_ns':start+item.get('offset_ns',0)});continue
        if not valid_offer:mismatch.append([rid,'terminal without offer'])
        planned=start+item.get('offset_ns',0) if is_open else offer[0]['planned_dispatch_mono_ns'] if valid_offer else None
        if result.get('planned_dispatch_mono_ns')!=planned:mismatch.append([rid,'planned clock differs'])
        if valid_offer:
            if offer[0]['planned_dispatch_mono_ns']!=planned or offer[0]['observed_offer_mono_ns']<planned:mismatch.append([rid,'offer clock differs'])
            if status=='rejected_overflow' and offer[0].get('inflight_at_offer',-1)<run['max_inflight']:mismatch.append([rid,'overflow below cap'])
        if not valid_dispatch:
            if status not in ('rejected_overflow','not_dispatched_deadline') or result.get('actual_dispatch_mono_ns') is not None:mismatch.append([rid,'missing dispatch'])
            if result.get('SLO_goodput_eligible') is not False:mismatch.append([rid,'undispatched request counted as goodput'])
            observed.append({'request_id':rid,'offered':valid_offer,'dispatched':False,'status':status,'goodput':False,'done_ns':result.get('done_mono_ns'),'planned_ns':planned});continue
        d=dispatch[0];actual=d['actual_dispatch_mono_ns']
        if not planned<=actual<cutoff or result.get('actual_dispatch_mono_ns')!=actual:mismatch.append([rid,'dispatch clock differs'])
        lags.append((actual-planned)/1e6)
        key=item['entity_id']
        if key not in wire_cache:
            jpeg=safe(inputs,entity['image_relative_path']).read_bytes()
            if hashlib.sha256(jpeg).hexdigest()!=entity['image_sha256']:mismatch.append([rid,'image differs'])
            mime=entity['image_mime_type']
            if mime not in ('image/png','image/jpeg') or (mime=='image/png' and not jpeg.startswith(b'\x89PNG\r\n\x1a\n')) or (mime=='image/jpeg' and not jpeg.startswith(b'\xff\xd8\xff')):mismatch.append([rid,'declared image MIME/signature differs'])
            # Independent literal builder, with no import of the executing client/wire.
            body={**entity['generation'],'messages':[{'role':'user','content':[{'type':'text','text':entity['prompt']},{'type':'image_url','image_url':{'url':'data:'+entity['image_mime_type']+';base64,'+base64.b64encode(jpeg).decode('ascii')}}]}]}
            wire_cache[key]=hashlib.sha256(enc(body)).hexdigest()
        digest=wire_cache[key]
        if item['payload_sha256']!=digest or d.get('executed_payload_sha256')!=digest or result.get('payload_sha256')!=digest or (valid_offer and offer[0].get('payload_sha256')!=digest):mismatch.append([rid,'wire differs'])
        firsts=records['sse_first_content'];lasts=records['final_last_content'];dones=records['sse_done'];usages=records['sse_usage'];finishes=records['sse_finish']
        success=status=='success';good=False;first=last=done=None;tp=None
        if success:
            if not firsts or not lasts or not dones or not usages or not finishes:unknown.append('successful stream milestone capture incomplete')
            elif len(firsts)!=1 or len(lasts)!=1 or len(dones)!=1:mismatch.append([rid,'duplicate SSE milestones'])
            else:
                first=firsts[0]['time_ns'];last=lasts[0]['last_content_mono_ns'];done=dones[0]['time_ns'];usage=usages[-1];finish=finishes[-1]['finish_reason'];tokens=usage['output_tokens']
                if not (last is not None and actual<=first<=last<=done<=result.get('stream_end_mono_ns',done) and usage['input_tokens']>=0 and type(tokens) is int and tokens>0 and finish in ('stop','length')):mismatch.append([rid,'invalid SSE ordering/usage'])
                if result.get('last_content_milestone')!={'record_seq':lasts[0]['record_seq'],'sha256':hashlib.sha256(enc(lasts[0])).hexdigest()} or lasts[0]['sealed_at_ns']!=done or lasts[0]['record_seq']>=dones[0]['record_seq']:mismatch.append([rid,'last-content seal differs'])
                if not (firsts[0]['record_seq']<lasts[0]['record_seq']<result['record_seq'] and all(u['record_seq']<dones[0]['record_seq'] for u in usages) and all(f['record_seq']<dones[0]['record_seq'] for f in finishes)):mismatch.append([rid,'SSE journal chronology'])
                if any(result.get(k)!=v for k,v in {'first_token_mono_ns':first,'last_token_mono_ns':last,'done_mono_ns':done,'sse_done_mono_ns':done,'input_tokens':usage['input_tokens'],'output_tokens':tokens,'finish_reason':finish,'sse_done_marker':True,'text_sha256':lasts[0]['text_sha256'],'content_chunk_count':lasts[0]['content_chunk_count']}.items()):mismatch.append([rid,'terminal differs from SSE milestones'])
                if any(u['input_tokens']!=usage['input_tokens'] or u['output_tokens']!=tokens for u in usages) or any(f['finish_reason']!=finish for f in finishes):mismatch.append([rid,'inconsistent SSE metadata'])
                ttft=(first-actual)/1e6;offer_ttft=(first-planned)/1e6;tp=(last-first)/1e6/(tokens-1) if tokens>=2 else None
                clocks={'ttft_ms':ttft,'offered_ttft_ms':offer_ttft,'tpot_ms':tp,'e2e_ms':(done-actual)/1e6,'offered_e2e_ms':(done-planned)/1e6}
                if any((result.get(k) is not None if v is None else not finite(result.get(k)) or not math.isclose(result[k],v,rel_tol=1e-12,abs_tol=1e-9)) for k,v in clocks.items()):mismatch.append([rid,'terminal timing summary differs'])
                slo=manifest['slo'];good=tokens==maximum and tokens>=2 and offer_ttft<=slo['ttft_ms'] and tp is not None and tp<=slo['tpot_ms']
                if slo.get('e2e_ms') is not None:good=good and (done-planned)/1e6<=slo['e2e_ms']
                if result.get('SLO_goodput_eligible') is not good:mismatch.append([rid,'terminal goodput differs'])
        elif result.get('SLO_goodput_eligible') is not False:mismatch.append([rid,'failure counted as goodput'])
        transport_ok=bool(dones) and bool(finishes) and finishes[-1].get('finish_reason') in ('stop','length') and result.get('http_status')==200
        usage_known=bool(usages) and type(usages[-1].get('input_tokens')) is int and type(usages[-1].get('output_tokens')) is int
        deviation=transport_ok and usage_known and usages[-1]['output_tokens']!=maximum
        if transport_ok and (not usage_known or deviation):unknown.append('successful transport has unknown or nonconforming generation usage; cross-configuration ranking ineligible')
        metadata_verifiable=not success or (bool(dones) and bool(finishes))
        if metadata_verifiable and (result.get('transport_success') is not transport_ok or result.get('usage_known') is not usage_known or result.get('generation_contract_deviation') is not deviation or result.get('generation_usage_unknown') is not (transport_ok and not usage_known)):mismatch.append([rid,'generation deviation summary differs'])
        observed.append({'request_id':rid,'offered':valid_offer,'dispatched':True,'status':status,'goodput':bool(good),'done_ns':done if success else result.get('done_mono_ns'),'planned_ns':planned,'actual_ns':actual,'tpot_ms':tp,
                         'transport_success':transport_ok,'transport_done_ns':dones[0]['time_ns'] if len(dones)==1 else None,'generation_contract_deviation':deviation,'generation_usage_unknown':transport_ok and not usage_known})
    check('wire_lifecycle_milestone_replay',not mismatch,{'mismatch_count':len(mismatch),'examples':mismatch[:12]})
    if is_open and not all_offered:unknown.append('not every frozen open-loop arrival was offered; unoffered scheduled slots retained')
    if run.get('phase')=='profile_serial' and (len(schedule)!=24 or outcomes.get('success')!=24):unknown.append('strict serial24 profile incomplete')
    check('journal_summary_counts',run.get('planned_count')==len(schedule) and run.get('terminal_count')==len(observed) and run.get('offered_count')==sum(x['offered'] for x in observed) and run.get('dispatch_count')==sum(x['dispatched'] for x in observed))
    windows={}
    for label,left,right in [('full',0,run['duration_s']),('primary',run['primary_start_s'],run['primary_end_s'])]:
        lo,hi=start+round(left*1e9),start+round(right*1e9);seconds=right-left
        completed=[x for x in observed if x['status']=='success' and x['done_ns'] is not None and lo<=x['done_ns']<hi]
        transports=[x for x in observed if x.get('transport_success') and x.get('transport_done_ns') is not None and lo<=x['transport_done_ns']<hi]
        good=[x for x in completed if x['goodput']];cohort=[x for x in observed if x['planned_ns'] is not None and lo<=x['planned_ns']<hi]
        windows[label]={'interval_s':[left,right],'seconds':seconds,'SSE_transport_success_count':len(transports),'SSE_transport_success_rps':len(transports)/seconds,'SSE_success_count':len(completed),'SSE_goodput_count':len(good),'SSE_success_rps':len(completed)/seconds,'SSE_goodput_rps':len(good)/seconds,'offered_cohort':{'planned_slots':len(cohort),'actual_offered':sum(x['offered'] for x in cohort),'dispatched':sum(x['dispatched'] for x in cohort),'statuses':dict(Counter(x['status'] for x in cohort))}}
    light=[];cache=[]
    for i,p in enumerate(light_paths):sources[f'light-{i}']=sha(p);paths[f'light-{i}']=Path(p);light.extend(readrows(p))
    for i,p in enumerate(cache_paths):sources[f'cache-{i}']=sha(p);paths[f'cache-{i}']=Path(p);cache.extend(readrows(p))
    contract={};qualification={}
    if qualification_path:
        qualification=load(qualification_path);sources['source_qualification']=sha(qualification_path);contract=qualification.get('capture_contract',{})
        paths['source_qualification']=Path(qualification_path)
        check('source_qualification',qualification.get('audit_verdict')=='PASS' and qualification.get('source_sha256',{}).get('client')==sources['client_source'] and contract.get('schema')=='epd-selection-v1')
        if not all(contract.get(k) is True for k in ('actual_tokens','physical_forward','cache_decisions','one_image_per_request','canonical_request_ids')):unknown.append('lightweight source contract incomplete')
    else:unknown.append('source qualification missing')
    if not light:unknown.append('lightweight actual-token/forward capture missing')
    own=defaultdict(list);role_contract={(e['role'],e['instance']):e for e in qualification.get('roles',[])}
    for e in light:
        if e.get('schema')!='epd-selection-v1':unknown.append('unsupported lightweight schema');continue
        if e.get('event')=='guard_failure':issues.append('runtime guard failure retained')
        role=role_contract.get((e.get('role'),e.get('instance')))
        if qualification and (role is None or e.get('config_sha256')!=role.get('config_sha256') or e.get('mode')!=role.get('mode')):issues.append('lightweight role config/mode binding')
        request_ids=e.get('request_ids',[e.get('request_id')])
        for rid in request_ids:
            if rid in expected:own[rid].append(e)
    for e in cache:
        rid=e.get('request_id')
        if rid in expected:own[rid].append(e)
    light_mismatch=[];light_missing=[];actual_v={};entity_actual_v={};success_ids={x['request_id'] for x in observed if x['status']=='success'};observed_by_id={x['request_id']:x for x in observed}
    for rid in expected:
        observed_events=own[rid];tok=[e for e in observed_events if e.get('event')=='actual_tokens' and e.get('role')=='encoder']
        fw=[e for e in observed_events if e.get('event')=='physical_forward' and e.get('role')=='encoder']
        decisions=[e for e in observed_events if (e.get('stage') or e.get('event')) in ('ec_miss','ec_hit','resident') and e.get('role')=='encoder']
        if rid in success_ids or any(e.get('status')=='completed' for e in fw):
            if len(tok)!=1 or len(fw)!=1 or not decisions:light_missing.append(rid);continue
            value=tok[0].get('visual_tokens');actual_v[rid]=value
            entity_id=expected[rid]['entity_id'];entity_cap=entities[entity_id].get('runtime_max_pixels')
            if type(entity_cap) is not int or entity_cap<=0:unknown.append('entity runtime visual-token cap missing')
            elif type(value) is not int or not 0<value<=min(1600,entity_cap//784):light_mismatch.append([rid,'actual visual tokens outside frozen runtime cap'])
            if entity_id in entity_actual_v and entity_actual_v[entity_id]!=value:light_mismatch.append([rid,'same entity actual visual tokens inconsistent'])
            entity_actual_v[entity_id]=value
            if type(value) is not int or value<=0 or fw[0].get('items')!=1 or fw[0].get('status')!='completed':light_mismatch.append([rid,'token/forward item contract'])
            if any((e.get('stage') or e.get('event')) in ('ec_hit','resident') for e in decisions) or len([e for e in decisions if (e.get('stage') or e.get('event'))=='ec_miss'])!=1:light_mismatch.append([rid,'cold cache contract'])
        result=observed_by_id.get(rid)
        if result and not result['dispatched'] and (tok or fw or decisions):light_mismatch.append([rid,'undispatched request executed'])
    if light_missing:unknown.append('successful request token/forward/cache observations incomplete')
    check('lightweight_per_request_consistency',not light_mismatch,{'mismatches':len(light_mismatch),'missing_success_ids':len(light_missing),'examples':light_mismatch[:12]})
    if qualification:
        expected_roles={(e['role'],e['instance']) for e in qualification.get('roles',[])}
        seen={(e.get('role'),e.get('instance')) for e in light if e.get('event')=='runtime_ready'}
        if not expected_roles or not expected_roles<=seen:unknown.append('not all declared role instances have runtime-ready observations')
        hook=qualification.get('source_sha256',{}).get('lightweight_hook')
        ready=[e for e in light if e.get('event')=='runtime_ready']
        if not isinstance(hook,str) or len(hook)!=64 or not ready:unknown.append('runtime hook source identity missing')
        elif any(e.get('hook_source_sha256',e.get('source_sha256'))!=hook for e in ready):issues.append('runtime hook source identity mismatch')
        cpus=qualification.get('cpu_policy',{});assigned=run.get('cpu_affinity',{}).get('effective_logical_ids')
        if cpus.get('client_logical_ids')!=assigned:unknown.append('source qualification/client CPU partition binding missing')
    issues=sorted(set(issues));verdict='FAIL' if issues else 'INCONCLUSIVE' if unknown else 'PASS'
    source_inventory=sources;external={}
    if artifact_root is not None:
        root=Path(artifact_root).resolve();source_inventory={}
        for label,path in paths.items():
            resolved=path.resolve()
            if resolved.is_relative_to(root):source_inventory[resolved.relative_to(root).as_posix()]=sources[label]
            else:external[label]=sources[label]
    tests={row['id']:row['verdict']=='PASS' for row in checks}
    light_complete=bool(light) and not light_missing and not light_mismatch
    qualification_checks={'actual_tokens':light_complete and contract.get('actual_tokens') is True,'physical_forward':light_complete and contract.get('physical_forward') is True,
        'cold_cache':light_complete and contract.get('cache_decisions') is True,'input_identity':tests.get('source_bindings') is True and tests.get('wire_lifecycle_milestone_replay') is True,
        'source_runtime_identity':tests.get('source_qualification') is True and not any('runtime' in x or 'CPU partition' in x for x in unknown) and not any('runtime hook' in x or 'role config' in x for x in issues),'complete_capture':verdict=='PASS'}
    for window in windows.values():
        window['qualified_SSE_goodput_rps']=window['SSE_goodput_rps'] if verdict=='PASS' else None
        window['qualified_SSE_success_rps']=window['SSE_success_rps'] if verdict=='PASS' else None
    return {'schema_version':1,'audit_version':VERSION,'audit_verdict':verdict,'scientific_campaign_verdict':'INCONCLUSIVE','checks':checks,'failures':issues,'missing_or_unknown':sorted(set(unknown)),
            'capture_complete':verdict=='PASS',
            'qualified':verdict=='PASS','qualification_checks':qualification_checks,
            'identity':{k:run.get(k) for k in ('deployment_id','workload_id','block','load_id','phase','arrival_policy')},'source_sha256':source_inventory,'logical_source_sha256':sources,'external_source_sha256':external,'external_labels':list(external),
            'outcomes':dict(outcomes),'windows':windows,'dispatch_lag_ms':quantiles(lags),'drain':{'success_after_admission_cutoff':sum(x['status']=='success' and x['done_ns'] is not None and x['done_ns']>=cutoff for x in observed),'unoffered_reserved_profile_tail':sum(not x['offered'] for x in observed) if not is_open else None},
            'actual_visual_tokens':{'successful_encoder_observations':len(actual_v),'values':dict(Counter(actual_v.values())),'by_entity':entity_actual_v,'cap':1600,'geometry_substituted':False},'per_request':observed,
            'limits':['Independent offline recomputation of one source-qualified client observation stream; not a second network observer.','Client-observed TPOT uses reported output token count, not content chunk count; coalesced content can yield zero.','No native encoder-ready timestamps, span coverage or uninstrumented-system claim.','Profile reserved unoffered tail is not an offered failure. Missing or partial capture remains explicit.','Consistency PASS is not a scientific performance or quality PASS.']}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('run-dir','inputs','manifest','client-source','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--lightweight-trace',type=Path,action='append',default=[]);p.add_argument('--cache-trace',type=Path,action='append',default=[]);p.add_argument('--source-qualification',type=Path)
    p.add_argument('--artifact-root',type=Path,help='Bind raw source paths relative to this deployment; inputs/code outside it are separately labelled external')
    a=p.parse_args()
    if a.output.exists():raise ValueError('refuse existing audit output')
    try:report=audit(a.run_dir,a.inputs,a.manifest,a.client_source,a.lightweight_trace,a.cache_trace,a.source_qualification,a.artifact_root)
    except (OSError,ValueError,KeyError,TypeError) as exc:report={'schema_version':1,'audit_version':VERSION,'audit_verdict':'INCONCLUSIVE','scientific_campaign_verdict':'INCONCLUSIVE','qualified':False,'capture_complete':False,'qualification_checks':{name:False for name in ('actual_tokens','physical_forward','cold_cache','input_identity','source_runtime_identity','complete_capture')},'reason':'missing_or_unparseable_capture','exception_type':type(exc).__name__,'audit_source_sha256':sha(__file__)}
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_bytes(enc(report)+b'\n');print(json.dumps({'audit_verdict':report['audit_verdict']}))


if __name__=='__main__':main()
