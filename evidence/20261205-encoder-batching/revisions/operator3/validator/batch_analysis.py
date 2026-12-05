"""Batch-aware offline accounting for the frozen one-image E1m4 experiment.

No runtime imports or GPU calls. Reports conditional audited-lane ceilings,
CUDA-elapsed and isolated-wall diagnostics, never a service gain PASS.
"""
import argparse
import base64
from collections import Counter, defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import re

VERSION='batch-analysis-1.0.0'
SCHEMA='epd-selection-batching-v1'


def require(ok,label):
    if not ok:raise ValueError(label)


def sha(data):return hashlib.sha256(data).hexdigest()


def canonical(value):
    if not isinstance(value,str):return None
    match=re.fullmatch(r'(?:chatcmpl-)?((?:sel4-|warm4-|probe4-)[A-Za-z0-9_.-]+-[0-9]{6})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?',value)
    return match[1] if match else None


def union_ns(intervals):
    end=None;total=0
    for a,b in sorted(intervals):
        require(type(a) is int and type(b) is int and b>=a,'Invalid resource interval')
        if end is None:total+=b-a;end=b
        elif b>end:total+=b-max(a,end);end=b
    return total


def overlap_peak(intervals):
    events=[]
    for a,b in intervals:
        if b>a:events.extend([(a,1),(b,-1)])
    active=peak=0
    for _,delta in sorted(events):active+=delta;peak=max(peak,active)
    return peak


class Files:
    def __init__(self,roots):self.hashes={};self.roots=roots
    def raw(self,path):
        path=Path(path).absolute();require(path.is_file() and not any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in (path,*path.parents)),'Unsafe/missing regular evidence')
        data=path.read_bytes();h=sha(data);key=None
        for root,prefix in sorted(self.roots,key=lambda x:len(str(x[0])),reverse=True):
            if path.is_relative_to(root):key=prefix+'/'+path.relative_to(root).as_posix();break
        require(key is not None,'Evidence outside declared source scopes')
        require(self.hashes.setdefault(key,h)==h,'Evidence changed during analysis');return data
    def load(self,path):return json.loads(self.raw(path))
    def lines(self,path):return [json.loads(x) for x in self.raw(path).splitlines() if x.strip()]


def relative(root,label):
    require(isinstance(label,str) and label and ':' not in label and '\\' not in label and not label.startswith('/') and all(x not in ('','.','..') for x in label.split('/')),'Unsafe prepared path')
    path=Path(root).joinpath(*label.split('/'));require(path.resolve().is_relative_to(Path(root).resolve()),'Prepared path escapes root');return path


def span(row):
    a,b=row.get('start_ns'),row.get('end_ns');require(type(a) is int and type(b) is int and a<=b,'Missing/invalid heavy span');return a,b


def metric_values(lines,family):
    values=[]
    for text in lines:
        if text.startswith(family+'{') or text.startswith(family+' '):
            value=float(text.split()[-1]);require(math.isfinite(value) and value>=0,'Invalid queue metric');values.append(value)
    require(values,'Required queue metric missing');return sum(values)


def pd_condition(metrics,start,end):
    roles={('encoder',1),('pd',1),('pd',2),('pd',3)};samples={r:[] for r in roles};failure=[]
    for row in metrics:
        if row.get('kind')=='collector_error' and start<=row.get('time_ns',-1)<end:failure.append('central_collector_error')
        role=(row.get('role'),row.get('instance'))
        if role not in roles:continue
        t=row.get('end_ns',row.get('time_ns'))
        if type(t) is not int:failure.append('queue_clock_missing');continue
        try:
            require(not row.get('error_category'),'queue_scrape_failed')
            waiting=metric_values(row.get('metrics',[]),'vllm:num_requests_waiting')
            running=metric_values(row.get('metrics',[]),'vllm:num_requests_running')
            samples[role].append((t,waiting,running))
        except (ValueError,TypeError):
            if start<=t<end:failure.append('central_metric_unparseable')
    summary={}
    for role,rows in samples.items():
        central=[x for x in rows if start<=x[0]<end]
        bracket=bool(rows and min(x[0] for x in rows)<=start and max(x[0] for x in rows)>=end)
        if len(central)<2 or not bracket:failure.append('missing_bracketed_role_metric_coverage')
        times=sorted(x[0] for x in central)
        summary[f'{role[0]}-{role[1]}']={'central_samples':len(central),'brackets_primary':bracket,
            'waiting_mean':sum(x[1] for x in central)/len(central) if central else None,
            'waiting_max':max((x[1] for x in central),default=None),'running_max':max((x[2] for x in central),default=None),
            'maximum_observed_sample_gap_s':max(((b-a)/1e9 for a,b in zip(times,times[1:])),default=None)}
    ok=not failure and summary['encoder-1']['waiting_mean']>0 and all(summary[f'pd-{i}']['waiting_max']==0 for i in (1,2,3))
    return {'qualification':'PASS' if ok else 'INCONCLUSIVE','rule':'Root-frozen sampled condition: parseable bracketed E+3PD primary coverage, E waiting mean>0 and each PD waiting max=0. Not an accuracy/gain threshold or proof of continuous stationarity.',
            'roles':summary,'missing_or_unknown':sorted(set(failure))}


def selected_members(row,offered):
    members=row.get('members',[]);mapped=[]
    for m in members:
        rid=canonical(m.get('request_id') or m.get('raw_request_id'))
        mapped.append((rid,m))
    selected=[x for x in mapped if x[0] in offered]
    if selected:require(len(selected)==len(mapped),'Physical call mixes phase cohorts')
    return selected


def account(offered,terminal,dispatch,light,native,run,maximum,metrics):
    """Pure accounting kernel for independent synthetic tests and actual adapter."""
    checks={};problems=[]
    def check(name,ok):
        checks[name]=bool(ok)
        if not ok:problems.append(name)
    start=run['start_mono_ns'];end=run['end_mono_ns'];primary_start=start+round(run['primary_start_s']*1e9);primary_end=start+round(run['primary_end_s']*1e9)
    serial=run['arrival_policy']=='serial';N=len(offered)
    check('nonempty_offered_prefix',N>0)
    check('serial24_or_closedloop64',N==24 if serial else run.get('max_inflight')==64)
    check('all_offered_dispatched_and_successful_fixed_output',set(dispatch)==set(offered) and all(rid in terminal and terminal[rid].get('status')=='success'
          and terminal[rid].get('output_tokens')==8 and type(terminal[rid].get('input_tokens')) is int and terminal[rid]['input_tokens']>=4096
          and terminal[rid].get('finish_reason') in ('stop','length') and terminal[rid].get('sse_done_marker') is True
          and terminal[rid].get('http_status')==200 and terminal[rid].get('usage_known') is True
          and type(terminal[rid].get('done_mono_ns')) is int and start<=terminal[rid]['done_mono_ns']<=run['drain_deadline_mono_ns'] for rid in offered))
    calls={};workers={};api={};saves=set();miss=set();hits=set();resource_spans=defaultdict(lambda:defaultdict(list));capacities={};kinds={}
    encoder_rows=[r for r in light if r.get('role')=='encoder' and r.get('instance')==1]
    check('new_batch_schema_on_all_encoder_events',all(r.get('schema')==SCHEMA and r.get('mode')=='on' for r in encoder_rows))
    check('no_guard_failure',not any(r.get('event')=='guard_failure' and start<=r.get('time_ns',-1)<=run['drain_deadline_mono_ns'] for r in light))
    def resource(r,kind):
        interval=span(r);rid=r.get('resource_id');capacity=r.get('capacity');tid=r.get('tid')
        require(isinstance(rid,str) and type(capacity) is int and capacity>0 and type(tid) is int,'Physical resource/capacity/thread identity missing')
        require(capacities.setdefault(rid,capacity)==capacity and kinds.setdefault(rid,kind)==kind,'Resource identity changes capacity/lane')
        resource_spans[rid][tid].append(interval)
    for r in encoder_rows:
        event=r.get('event');rid=canonical(r.get('request_id') or r.get('request'))
        if event=='physical_forward':
            members=selected_members(r,offered)
            if not members:continue  # Unidentified model startup/warmup is not science.
            fid=r.get('forward_id');require(isinstance(fid,str) and fid and fid==r.get('call_id') and fid not in calls,'Missing/duplicate physical forward ID')
            require(r.get('status')=='completed' and r.get('items')==len(members),'Physical forward failed/item count differs')
            require(len(members)<=maximum and len({x[0] for x in members})==len(members),'Sequence cap/one-image membership violated')
            for request,m in members:
                require(m.get('image_index')==0 and m.get('modality')=='image' and type(m.get('actual_visual_tokens')) is int and m['actual_visual_tokens']==4096 and isinstance(m.get('mm_hash'),str) and m['mm_hash'],'Actual image/token identity missing')
            span(r);calls[fid]=(r,members)
        elif event=='worker_span':
            ids=[canonical(x) for x in r.get('request_ids',[])];selected=[x for x in ids if x in offered]
            if not selected:continue
            require(len(selected)==len(ids) and r.get('status')=='completed' and r.get('failed_forward_calls')==0,'Worker batch failed/mixes phases')
            bid=r.get('batch_id');require(isinstance(bid,str) and bid not in workers,'Missing/duplicate worker batch ID');workers[bid]=r
            resource(r,'encoder_worker')
        elif event in ('native_media','native_processor') and rid in offered:
            require(r.get('status')=='completed','Native CPU task failed');resource(r,'media_pool' if event=='native_media' else 'processor')
        elif event=='api_span' and rid in offered:
            require(rid not in api and r.get('status')=='returned','Duplicate/failed encoder API completion');api[rid]=span(r)
        elif event=='cache_save':
            if selected_members(r,offered):saves.add(r.get('mm_hash'))
        elif event=='cache_decision' and rid in offered:
            if r.get('stage')=='ec_miss':miss.add(rid)
            elif r.get('stage') in ('ec_hit','resident'):hits.add(rid)
    image_keys=[];hashes=[];hist=Counter();central_hist=Counter();batch_calls=defaultdict(list)
    for fid,(r,members) in calls.items():
        bid=r.get('batch_id');require(bid in workers,'Physical call has no owning worker span');w=workers[bid]
        require(w['resource_id']==r['resource_id'] and w['start_ns']<=r['start_ns']<=r['end_ns']<=w['end_ns'],'Physical host bracket not nested in owning X')
        require({x[0] for x in members}<={canonical(x) for x in w['request_ids']},'Actual members absent from owning worker')
        batch_calls[bid].append(fid);hist[len(members)]+=1
        if primary_start<=r['start_ns'] and r['end_ns']<=primary_end:central_hist[len(members)]+=1
        image_keys.extend((rid,m['image_index']) for rid,m in members);hashes.extend(m['mm_hash'] for _,m in members)
    for bid,w in workers.items():
        members=sum(len(calls[fid][1]) for fid in batch_calls[bid])
        require(w['successful_forward_calls']==len(batch_calls[bid]) and w['successful_forward_items']==members,'Whole-batch counters do not equal physical calls/items')
    check('each_offered_image_encoded_exactly_once',Counter(image_keys)==Counter((rid,0) for rid in offered))
    check('request_scoped_hashes_and_cache_saves_complete',len(set(hashes))==N and set(hashes)<=saves)
    check('cold_E_cache_miss_complete_no_hits',miss==set(offered) and not hits)
    check('encoder_API_return_complete',set(api)==set(offered))
    if serial:
        order=list(offered)
        check('strict_serial_observed',overlap_peak(list(api.values()))<=1 and all(
              terminal[a]['done_mono_ns']<=dispatch[b]['actual_dispatch_mono_ns'] for a,b in zip(order,order[1:])
              if a in terminal and b in dispatch))
    check('physical_batch_demonstrated',serial or maximum==1 or any(size>=2 and count>0 for size,count in central_hist.items()))
    gpu={}
    for r in native:
        if r.get('stage')!='worker':continue
        for g in (r.get('gpu_forwards') or []):
            members=selected_members(g,offered)
            if not members:continue
            fid=g.get('forward_id');require(fid in calls and fid not in gpu,'Extra/duplicate CUDA forward binding')
            physical=calls[fid][0]
            simplify=lambda ms:[(rid,m['image_index'],m['mm_hash'],m['actual_visual_tokens']) for rid,m in ms]
            require(g.get('call_id')==fid and g.get('batch_id')==physical.get('batch_id') and g.get('items')==len(members) and simplify(members)==simplify(calls[fid][1]),'CUDA/physical membership differs')
            require(type(g.get('gpu_ms')) in (int,float) and math.isfinite(g['gpu_ms']) and g['gpu_ms']>=0,'CUDA elapsed missing/nonfinite');gpu[fid]=float(g['gpu_ms'])
    check('one_CUDA_elapsed_per_unique_physical_call',set(gpu)==set(calls) and bool(calls))
    demands=[];lane_coverage=Counter()
    for rid,slots in resource_spans.items():
        capacity=capacities[rid];kind=kinds[rid];intervals=[i for ss in slots.values() for i in ss]
        slot_work=sum(union_ns(ss) for ss in slots.values())
        require(overlap_peak(intervals)<=capacity,'Observed resource occupancy exceeds declared pool capacity')
        if kind in ('encoder_worker','processor'):require(capacity==1,'Exclusive logical lane capacity differs')
        if kind=='media_pool':require(capacity==4,'Fixed media pool4 differs')
        lane_coverage[kind]+=1
        demands.append({'resource_id':rid,'lane':kind,'capacity':capacity,'physical_threads_observed':len(slots),
                        'slot_occupancy_ms':slot_work/1e6,'demand_ms_per_encoded_image':slot_work/1e6/N if N else None,
                        'normalized_demand_ms_per_image':slot_work/1e6/capacity/N if N else None})
    check('required_lane_coverage',all(lane_coverage[x]>0 for x in ('media_pool','processor','encoder_worker')))
    for event in ('native_media','native_processor'):
        seen={canonical(r.get('request_id') or r.get('request')) for r in encoder_rows if r.get('event')==event}
        check(event+'_all_offered_covered',set(offered)<=seen)
    check('full_closedloop_window_observed',serial or end>=run['admission_cutoff_mono_ns'])
    condition={'qualification':'NOT_APPLICABLE_SERIAL','roles':{}} if serial else pd_condition(metrics,primary_start,primary_end)
    if not serial:check('PD_nonbinding_operational_condition',condition['qualification']=='PASS')
    closed={'actual_offered':N,'dispatched':len(dispatch),'selected_terminal_statuses':dict(Counter(terminal[r]['status'] for r in offered if r in terminal)),
            'successful_physical_calls':len(calls),'encoded_images':len(image_keys),'whole_worker_batches':len(workers)}
    windows={}
    for name,a,b in [('full',start,run['admission_cutoff_mono_ns']),('primary',primary_start,primary_end)]:
        duration=(b-a)/1e9
        api_count=sum(a<=span_[1]<b for span_ in api.values())
        done_count=sum(t.get('status')=='success' and a<=t.get('sse_done_mono_ns',t.get('done_mono_ns',-1))<b for rid,t in terminal.items() if rid in offered)
        windows[name]={'seconds':duration,'interval_s':[(a-start)/1e9,(b-start)/1e9],
                       'encoder_API_return_count':api_count,'encoder_API_return_rps':api_count/duration if duration>0 else None,
                       'SSE_success_DONE_count':done_count,'SSE_success_DONE_rps':done_count/duration if duration>0 else None}
    worst=max(demands,key=lambda x:x['normalized_demand_ms_per_image']) if demands else None
    gpu_demand=math.fsum(gpu.values())/N if N else None
    check('positive_CUDA_elapsed_work',gpu_demand is not None and gpu_demand>0)
    check('positive_audited_resource_work',worst is not None and worst['normalized_demand_ms_per_image']>0)
    serial_ms=math.fsum(b-a for a,b in api.values())/1e6/N if N else None
    return {'schema_version':1,'analysis_version':VERSION,'qualification':'PASS' if all(checks.values()) else 'INCONCLUSIVE',
        'scientific_campaign_verdict':'INCONCLUSIVE','encoder_max_seqs':maximum,'arrival_policy':run['arrival_policy'],
        'checks':checks,'failures_or_unknown':problems,'counts':closed,'completion_windows':windows,
        'physical_batch_call_histogram':dict(sorted(hist.items())),'primary_contained_physical_batch_call_histogram':dict(sorted(central_hist.items())),
        'physical_batch_image_histogram':{k:k*v for k,v in sorted(hist.items())},
        'resource_demands':demands,'maximum_audited_normalized_demand_ms':worst['normalized_demand_ms_per_image'] if worst else None,
        'dominant_audited_lane':worst['lane'] if worst else None,'GPU_elapsed_ms_per_image':gpu_demand,
        'serial_encoder_API_elapsed_ms_per_image':serial_ms if serial else None,'PD_nonbinding':condition,
        'scope':['Instrumented E on / PD off, single-scale one-image workload only; no production/off-mode or extrapolation gain.',
                 'Resource work is slot occupancy: union per physical resource+thread, sum threads, divide declared capacity and unique encoded images. X shared batch counted once; G never added to X.',
                 'GPU elapsed is unique CUDA-forward elapsed time, not absolute device busy union or GPU utilization.',
                 'Demand bounds cover audited media/processor/X lanes. Unmeasured proxy/control/shared-host demand can make their implied ceiling loose.',
                 'Closedloop C64 finite response and sampled PD nonbinding condition are not a proof of true maximum capacity.']}


def analyze(args):
    dep=Path(args.deployment).absolute();run_dir=Path(args.run_dir).absolute();inputs=Path(args.inputs).absolute();files=Files([(dep,'deployment'),(inputs,'prepared')])
    require(run_dir.is_relative_to(dep),'Run outside deployment');run=files.load(run_dir/'run.json');mf=files.load(args.manifest)
    require(all(run[k]==mf[k] for k in ('arrival_policy','duration_s','primary_start_s','primary_end_s','max_inflight')),'Actual client window differs from frozen manifest')
    if run_dir.name=='serial':require(run['arrival_policy']=='serial' and run['duration_s']==120,'Serial24 upper-clock contract differs')
    elif run_dir.name=='backlog':require(run['arrival_policy']=='closed_loop' and (run['duration_s'],run['primary_start_s'],run['primary_end_s'])==(60,10,50),'Calibration backlog clock differs')
    elif run_dir.name=='service':require(run['arrival_policy']=='closed_loop' and (run['duration_s'],run['primary_start_s'],run['primary_end_s'])==(240,30,210),'Heldout clock differs')
    else:raise ValueError('Only serial/backlog/service analysis phases supported')
    status=files.load(dep/'status.json');q=files.load(dep/'source-qualification.json');cfg=files.load(dep/'deployment-config.json')
    require(status['execution']=='completed' and all(status.get(k) is True for k in ('children_reaped','allocated_gpus_idle','ec_directory_removed','metrics_collector_stopped')),'Deployment not fully closed/cleaned')
    maximum=status['encoder_max_seqs'];require(type(maximum) is int and maximum in (1,4) and status['encoders']==1 and status['pd']==3 and status['media_pool_per_encoder']==4
            and status['role_modes']=={'encoder':'on','pd':'off'},'Frozen instrumented layout differs')
    require(q['audit_verdict']=='PASS' and q['capture_contract']['schema']==SCHEMA and q['config_sha256']==sha(files.raw(dep/'deployment-config.json')),'Source qualification/config identity missing')
    require(cfg['settings']['mm_processor_kwargs']=={'min_pixels':3211264,'max_pixels':3211264} and cfg['settings']['kv_bytes']==8589934592
            and cfg['settings']['chunk_tokens']==512 and cfg['settings']['max_model_len']==8192,'Frozen pixel/KV/context/chunk differs')
    entities_raw=files.raw(relative(inputs,mf['entities_file']));schedule_raw=files.raw(relative(inputs,mf['schedule_file']))
    require(sha(entities_raw)==mf['entities_sha256'] and sha(schedule_raw)==mf['schedule_sha256'],'Prepared entities/schedule SHA differs')
    require(run['source_sha256']['manifest']==sha(files.raw(args.manifest)) and run['source_sha256']['entities']==mf['entities_sha256'] and run['source_sha256']['schedule']==mf['schedule_sha256'],'Actual client input source differs')
    entity_rows=[json.loads(x) for x in entities_raw.splitlines() if x.strip()];entities={r['entity_id']:r for r in entity_rows}
    require(len(entities)==len(entity_rows),'Duplicate frozen entity ID')
    schedule=[json.loads(x) for x in schedule_raw.splitlines() if x.strip()];planned={r['request_id']:r for r in schedule}
    require(len(planned)==len(schedule),'Duplicate frozen request ID');wire={};image_hashes=[]
    for entity in entities.values():
        image=files.raw(relative(inputs,entity['image_relative_path']));require(sha(image)==entity['image_sha256'],'Frozen image SHA differs');image_hashes.append(sha(image))
        body={**entity['generation'],'messages':[{'role':'user','content':[{'type':'text','text':entity['prompt']},{'type':'image_url','image_url':{'url':'data:'+entity['image_mime_type']+';base64,'+base64.b64encode(image).decode('ascii')}}]}]}
        require(entity['generation']['max_tokens']==8 and entity['generation'].get('ignore_eos') is True,'Fixed output generation differs')
        wire[entity['entity_id']]=sha(json.dumps(body,sort_keys=True,separators=(',',':'),allow_nan=False).encode())
    events=files.lines(run_dir/'events.jsonl');require(sha(files.raw(run_dir/'events.jsonl'))==run['events_sha256'],'Client events SHA differs')
    offered={};terminal={};dispatch={}
    for r in events:
        kind=r.get('event');rid=r.get('request_id')
        if kind not in ('offered','dispatch','result'):continue
        require(rid in planned,'Unknown actual lifecycle ID');target={'offered':offered,'dispatch':dispatch,'result':terminal}[kind]
        require(rid not in target,'Duplicate lifecycle event');target[rid]=r
        require(r['entity_id']==planned[rid]['entity_id'] and r['payload_sha256']==planned[rid]['payload_sha256']==wire[r['entity_id']],'Executed request wire identity differs')
        if kind=='dispatch':require(r['executed_payload_sha256']==wire[r['entity_id']],'Actually dispatched body differs')
    require(list(offered)==[r['request_id'] for r in schedule[:len(offered)]] and len(offered)==run['offered_count'] and len(dispatch)==run['dispatch_count']
            and len(terminal)==run['terminal_count'] and set(terminal)==set(planned),'Closedloop offered-prefix/tail accounting differs')
    require(all(terminal[rid]['status']=='not_dispatched_deadline' for rid in set(planned)-set(offered)),'Unoffered reserved tail incorrectly classified')
    light=[];native=[]
    for path in sorted((dep/'traces').rglob('*.jsonl')):light+=files.lines(path)
    for path in sorted((dep/'epd-profile').rglob('*.jsonl')):native+=files.lines(path)
    require(light and native,'Complete light/native capture missing')
    require(len(q['roles'])==4 and {(r['role'],r['instance']) for r in q['roles']}=={('encoder',1),('pd',1),('pd',2),('pd',3)},'Qualified four-role source map incomplete')
    for role in q['roles']:
        role_cfg=files.load(dep/role['config_file'])
        require(sha(files.raw(dep/role['config_file']))==role['config_sha256'] and role_cfg['encoder_max_seqs']==maximum
                and role_cfg['pool_workers']==(4 if role['role']=='encoder' else 1)
                and role_cfg['mode']==('on' if role['role']=='encoder' else 'off') and role_cfg.get('auxiliary_work_calls')==0,'Qualified role config bytes/mode/pool differ')
    encoder=next(x for x in q['roles'] if x['role']=='encoder' and x['instance']==1)
    for r in light:
        if r.get('role')=='encoder':require(r['config_sha256']==encoder['config_sha256'] and r['deployment_id']==status['deployment_id'],'Actual light source identity differs')
    role_cfg=files.load(dep/encoder['config_file']);require(role_cfg['encoder_max_seqs']==maximum and role_cfg['pool_workers']==4,'Actual encoder role configuration differs')
    metrics=files.lines(dep/'metrics.jsonl');report=account(offered,terminal,dispatch,light,native,run,maximum,metrics)
    used_images=sorted({entities[r['entity_id']]['image_sha256'] for r in offered.values()})
    scheduled_images=sorted({entities[r['entity_id']]['image_sha256'] for r in schedule})
    report.update(deployment_id=status['deployment_id'],run_name=run_dir.name,manifest_sha256=sha(files.raw(args.manifest)),
                  used_image_sha256=used_images,schedule_image_sha256=scheduled_images,all_input_image_sha256=sorted(set(image_hashes)),source_sha256=files.hashes,
                  analysis_source_sha256=sha(Path(__file__).read_bytes()),
                  operational_cleanup_verified=True,client_source_sha256=run['source_sha256']['client'],
                  hook_source_sha256=q['source_sha256']['lightweight_hook'],runtime_qualification_sha256=q['runtime_qualification_sha256'])
    return report


def freeze(args):
    common=Path(os.path.commonpath([Path(p).absolute().parent for p in (args.b1_profile,args.b4_profile,args.b1_serial,args.b4_serial)]))
    f=Files([(common,'calibration_profiles')]);profiles={'B1':f.load(args.b1_profile),'B4':f.load(args.b4_profile)}
    serial={'B1':f.load(args.b1_serial),'B4':f.load(args.b4_serial)};predictions={};unknown=[]
    values=[profiles['B1'],profiles['B4'],serial['B1'],serial['B4']]
    require(all(p.get('analysis_source_sha256')==sha(Path(__file__).read_bytes()) for p in values),'Calibration analyzer source identity differs')
    require(all(all(p[k]==values[0][k] for k in ('used_image_sha256','client_source_sha256','hook_source_sha256','runtime_qualification_sha256')) for p in values),'Calibration B1/B4 source/images/runtime differ beyond batch flag')
    for name in ('B1','B4'):
        p=profiles[name];s=serial[name]
        require(p['analysis_version']==s['analysis_version']==VERSION and p['encoder_max_seqs']==s['encoder_max_seqs']==(1 if name=='B1' else 4),'Profile identity differs')
        if p['qualification']!='PASS' or s['qualification']!='PASS':unknown.append(name+'_profile_unqualified')
        d=p['maximum_audited_normalized_demand_ms'];g=p['GPU_elapsed_ms_per_image'];elapsed=s['serial_encoder_API_elapsed_ms_per_image']
        predictions[name]={'resource_lane_conditional_ceiling_rps':1000/d if d and d>0 else None,
                           'GPU_elapsed_inverse_diagnostic_rps':1000/g if g and g>0 else None,
                           'serial_API_inverse_diagnostic_rps':1000/elapsed if elapsed and elapsed>0 else None,
                           'dominant_audited_lane':p['dominant_audited_lane'],
                           'observed_calibration_API_return_rps_separate_reference':p['completion_windows']['primary']['encoder_API_return_rps'],
                           'calibration_batch_call_histogram':p['physical_batch_call_histogram']}
    return {'schema_version':1,'kind':'pre_heldout_batching_forecasts','analysis_version':VERSION,'qualification':'INCONCLUSIVE' if unknown else 'PASS',
            'analysis_source_sha256':sha(Path(__file__).read_bytes()),
            'scientific_campaign_verdict':'INCONCLUSIVE','predictions':predictions,'missing_or_unknown':unknown,'source_profiles_sha256':f.hashes,
            'forecast_rule':'Demand estimated from native slot occupancy / actual uniquely encoded images; completion throughput is a separately labeled reference, never the demand estimator.',
            'limits':['One-scale separately calibrated B1/B4, not zero-shot prediction of batching efficiency or token-size extrapolation.',
                      'Resource lane ceiling is a conditional necessary bound over audited lanes, not an exact SLO-capacity point prediction.',
                      'CUDA elapsed/serial API inverse rates are diagnostics; actual heldout completion rates are measured separately after this freeze.']}


def main():
    parser=argparse.ArgumentParser(__doc__);sub=parser.add_subparsers(dest='command',required=True)
    a=sub.add_parser('analyze')
    for name in ('deployment','run-dir','manifest','inputs','output'):a.add_argument('--'+name,required=True,type=Path)
    b=sub.add_parser('freeze')
    for name in ('b1-profile','b4-profile','b1-serial','b4-serial','output'):b.add_argument('--'+name,required=True,type=Path)
    args=parser.parse_args();require(not args.output.exists(),'Output must be fresh')
    try:report=analyze(args) if args.command=='analyze' else freeze(args)
    except Exception as error:report={'schema_version':1,'analysis_version':VERSION,'qualification':'INCONCLUSIVE','scientific_campaign_verdict':'INCONCLUSIVE','failure_category':type(error).__name__,'failure':str(error) if isinstance(error,(ValueError,TypeError,KeyError)) else 'Evidence I/O or malformed capture; original details retained by operator.'}
    with args.output.open('x',encoding='utf-8') as stream:json.dump(report,stream,indent=2);stream.write('\n')
    print(json.dumps({'qualification':report['qualification'],'scientific_campaign_verdict':'INCONCLUSIVE','output_sha256':sha(args.output.read_bytes())}))


if __name__=='__main__':main()
