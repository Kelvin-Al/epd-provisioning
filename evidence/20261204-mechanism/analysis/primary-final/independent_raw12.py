"""Independent read-only count/endpoint replay for all explicitly unsealed main12.

No source import, curve fit, remote call or natural-science data is used.
"""
import argparse
from collections import Counter,defaultdict
import hashlib
import heapq
import json
import math
from pathlib import Path
import re
from statistics import fmean


def load(path):return json.loads(path.read_text())
def lines(path):return [json.loads(s) for s in path.read_text().splitlines() if s.strip()]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def one(values,label):
    if len(values)!=1:raise ValueError(label+': expected1, found'+str(len(values)))
    return values[0]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['raw-root','audit-root','output']:p.add_argument('--'+name,type=Path,required=True)
    args=p.parse_args();checks=[];arms=[]
    def ck(label,a,b,numeric=False):
        match=math.isclose(a,b,rel_tol=1e-10,abs_tol=1e-8) if numeric else a==b
        checks.append({'check':label,'matched':match,**({} if match else {'actual':a,'expected':b})})
    for seed in (9120401,9120402):
        for cell in ('N1','N4','P1','P4','X1','X4'):
            name=f'{seed}-{cell}';d=args.raw_root/'validation'/name;a=args.audit_root/name
            status=load(d/'status.json')
            if status.get('execution')!='completed':raise ValueError('Cannot read active/incomplete arm scientific data')
            report=load(a/'attainment.json');config=load(d/'hook-config.json')
            ck(name+'/capture_complete',report['qualification']['capture_complete'],True)
            ck(name+'/consistency',report['qualification']['consistency_audit_verdict'],'PASS')
            for key in ['service_readiness_conservation_checked','service_readiness_conservation_complete','current_capture_consistency_binding_checked','current_capture_consistency_binding_complete']:
                ck(name+'/'+key,report['capabilities'][key],True)
            for label,expected in report['source_sha256'].items():
                source=a/'service.composed.json' if label=='consistency-audit.json' else d/label
                ck(name+'/source/'+label,sha(source),expected)
            ck(name+'/cleanup',[status['children_reaped'],status['allocated_gpus_idle']],[True,True])
            ck(name+'/R',config['repeats'],3)
            hooks=[r for path in sorted((d/'traces').glob('*.jsonl')) for r in lines(path)]
            native=[r for path in sorted((d/'epd-profile').glob('*.jsonl')) for r in lines(path)]
            phase_data={}
            for phase in ('service','isolated'):
                run=load(d/phase/'run.json');events=lines(d/phase/'events.jsonl')
                dispatch={r['request_id']:r for r in events if r.get('event')=='dispatch'}
                terminal_rows=[r for r in events if r.get('event') in ('result','not_dispatched')]
                terminal={r['request_id']:r for r in terminal_rows}
                sent={key:r for key,r in terminal.items() if r.get('status')!='not_dispatched'}
                counts=dict(Counter(r.get('status','UNKNOWN') for r in terminal_rows))
                ck(name+'/'+phase+'/unique_terminal',len(terminal),len(terminal_rows))
                ck(name+'/'+phase+'/dispatch_conservation',set(dispatch),set(sent))
                ck(name+'/'+phase+'/recorded_terminals',run['terminal_count'],len(terminal))
                ck(name+'/'+phase+'/completed_client',run['status'],'completed')
                successes={key:r for key,r in terminal.items() if r.get('status')=='success'}
                ck(name+'/'+phase+'/usage8',sum(r.get('usage_known') is True and type(r.get('output_tokens')) is int and r['output_tokens']==8 for r in successes.values()),len(successes))
                ck(name+'/'+phase+'/success_protocol',sum(r.get('http_status')==200 and r.get('finish_reason') in ('stop','length') and r.get('sse_done_marker') is True for r in successes.values()),len(successes))
                ck(name+'/'+phase+'/wire_SHA',sum(r['executed_payload_sha256']==r['payload_sha256']==terminal[key]['payload_sha256'] for key,r in dispatch.items()),len(dispatch))
                ck(name+'/'+phase+'/client_source',run['source_sha256'],'2ab947aef3df1815f0415536a8333309091b7198c430a3b35a32229dfd8df8cc')
                pattern=re.compile(r'(?:chatcmpl-)?('+re.escape(run['request_id_prefix'])+r'[0-9]{6})(?::0:[0-9a-f]{6})?(?:-[0-9a-f]{8})?')
                mapped=defaultdict(list)
                for event in hooks:
                    for value in event.get('request_ids') or [event.get('request')]:
                        match=pattern.fullmatch(value) if isinstance(value,str) else None
                        if match:mapped[match[1]].append(event)
                api_rows=[];intervals=[];isolated=[]
                for rid in dispatch:
                    events=mapped[rid];apis=[e for e in events if e['event']=='api_span'];workers=[e for e in events if e['event']=='worker_span']
                    if not apis or not workers:
                        ck(name+'/'+phase+'/missing_E_for_success/'+rid,terminal[rid]['status']!='success',True);continue
                    api=one(apis,'API');worker=one(workers,'worker');physical=[e for e in events if e['event']=='physical_forward' and e.get('status')=='completed']
                    completed=(api.get('status')=='returned' and worker.get('status')=='completed' and worker.get('successful_forward_calls')==1 and worker.get('successful_forward_items')==1 and worker.get('failed_forward_calls')==0 and sum(e.get('items',0) for e in physical)==1)
                    if not completed:
                        ck(name+'/'+phase+'/incomplete_E_for_success/'+rid,terminal[rid]['status']!='success',True);continue
                    api_rows.append(api);intervals.append((worker['end_ns'],api['end_ns'],rid,api['pid']))
                    if phase=='isolated':
                        ready=one([e for e in native if e.get('stage')=='output_ready' and e['pid']==api['pid'] and api['start_ns']<=e['start_ns']<=api['end_ns']],'isolated ready')
                        if ready['start_ns']<worker['end_ns']:raise ValueError('isolated ready precedes worker')
                        if rid in successes:
                            isolated.append({'native_ms':(ready['start_ns']-api['start_ns'])/1e6,'API_ms':(api['end_ns']-api['start_ns'])/1e6,'SSE_ms':(terminal[rid]['done_mono_ns']-terminal[rid]['actual_dispatch_mono_ns'])/1e6})
                base=load(a/(phase+'.base.json'));composed=load(a/(phase+'.composed.json'))
                ck(name+'/'+phase+'/retained_base',composed['base_audit_verdict_retained'],base['audit_verdict'])
                ck(name+'/'+phase+'/base_report_SHA',composed['base_report_sha256'],sha(a/(phase+'.base.json')))
                ck(name+'/'+phase+'/composed',composed['composed_consistency_verdict'],'PASS')
                result={'terminal_status_counts':counts,'actually_dispatched':len(dispatch),'completed_E_chains':len(intervals)}
                if phase=='service':
                    pids={r['pid'] for r in api_rows};ck(name+'/single_API_process',len(pids),1)
                    ready=[e for e in native if e.get('stage')=='output_ready' and e['pid'] in pids and run['start_mono_ns']<=e['start_ns']<run['end_mono_ns']]
                    available=[];ordered=sorted(intervals);index=0;matched=0;bad=0
                    for point in sorted(e['start_ns'] for e in ready):
                        while index<len(ordered) and ordered[index][0]<=point:
                            begin,end,rid,pid=ordered[index];heapq.heappush(available,(end,rid,pid));index+=1
                        while available and available[0][0]<point:heapq.heappop(available);bad+=1
                        if not available:bad+=1;continue
                        heapq.heappop(available);matched+=1
                    bad+=len(available)+len(ordered)-index
                    ck(name+'/native_ready_coverage',matched,len(intervals));ck(name+'/native_ready_unmatched',bad,0)
                    result['native_ready_coverage']={'completed_E':len(intervals),'native_points':len(ready),'feasible_matches':matched,'unmatched':bad,'per_request_identity_claim':False}
                    result['windows']={}
                    for label,lo,hi in [('full',0,300),('primary',60,240)]:
                        start=run['start_mono_ns']+lo*1_000_000_000;end=run['start_mono_ns']+hi*1_000_000_000
                        ec=sum(start<=e['start_ns']<end for e in ready);sc=sum(start<=e['done_mono_ns']<end for e in successes.values())
                        result['windows'][label]={'E_count':ec,'SSE_count':sc,'seconds':hi-lo,'E_rps':ec/(hi-lo),'SSE_rps':sc/(hi-lo)}
                        ck(name+'/'+label+'/E_count',ec,report['observed'][label]['e_ready_completion_count']);ck(name+'/'+label+'/SSE_count',sc,report['observed'][label]['sse_success_completion_count'])
                else:
                    result['isolated_mean_ms']={key:fmean(s[key] for s in isolated) for key in isolated[0]};result['isolated_n']=len(isolated)
                    for key,field in [('native_ms','native_output_ready_mean_ms'),('API_ms','api_elapsed_mean_ms'),('SSE_ms','sse_e2e_mean_ms')]:ck(name+'/isolated/'+key,result['isolated_mean_ms'][key],report['isolated'][field],True)
                phase_data[phase]=result
            arms.append({'arm':name,'seed':seed,'cell':cell,'placement':config['case'],'pool_workers':config['pool_workers'],'fixture_sha256':config['fixture_sha256'],'fixture_rgb_sha256':config['fixture_rgb_sha256'],'phases':phase_data})
    totals=Counter()
    for a in arms:totals.update(a['phases']['service']['terminal_status_counts'])
    result={'schema_version':1,'kind':'independent_main12_raw_endpoint_review','checks':checks,'check_count':len(checks),'mismatch_count':sum(not c['matched'] for c in checks),'arms':arms,'service_terminal_status_totals':dict(totals),'scientific_campaign_verdict':'INCONCLUSIVE','source_sha256':sha(Path(__file__)),'scope':'Counts, source and temporal feasibility only. Does not establish attainable capacity, quality or independent request replication.'}
    with args.output.open('x',encoding='utf-8') as f:f.write(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'checks':len(checks),'mismatches':result['mismatch_count'],'service_terminal_totals':dict(totals),'SHA256':sha(args.output)}))


if __name__=='__main__':main()
