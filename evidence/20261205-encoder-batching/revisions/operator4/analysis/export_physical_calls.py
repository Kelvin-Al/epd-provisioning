"""Public selected-field export of every actual offered-cohort encoder event.

No model, GPU, network or threshold selection. X worker spans are exported
separately from their physical forward calls, so shared work is counted once.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def main():
    p=argparse.ArgumentParser(__doc__)
    p.add_argument('--capture',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args();capture=args.capture.resolve();output=args.output.resolve()
    if output.exists() or output.is_relative_to(capture) or capture.is_relative_to(output):
        raise ValueError('Fresh disjoint export required')
    sources={};calls=[];workers=[];resources=[];lifecycles=[]
    def read(path):
        if not path.is_file() or path.is_symlink():raise ValueError('Original regular source missing')
        raw=path.read_bytes();sources[path.relative_to(capture).as_posix()]=hashlib.sha256(raw).hexdigest();return raw
    def load(path):return json.loads(read(path))
    def lines(path):return [json.loads(x) for x in read(path).splitlines() if x.strip()]
    for B in ('B1','B4'):
        dep=capture/'calibration'/B
        light=[];native=[]
        for path in sorted((dep/'traces').rglob('*.jsonl')):light+=lines(path)
        for path in sorted((dep/'epd-profile').rglob('*.jsonl')):native+=lines(path)
        for phase in ('serial','backlog'):
            run=load(dep/phase/'run.json');events=lines(dep/phase/'events.jsonl')
            offered={r['request_id'] for r in events if r.get('event')=='offered'}
            terminals={r['request_id']:r for r in events if r.get('event')=='result' and r['request_id'] in offered}
            start=run['start_mono_ns'];lo=start+round(run['primary_start_s']*1e9);hi=start+round(run['primary_end_s']*1e9)
            gpu={}
            for r in native:
                if r.get('stage')!='worker':continue
                for g in r.get('gpu_forwards') or []:
                    ids=[m.get('request_id') for m in g.get('members',[])]
                    if not any(x in offered for x in ids):continue
                    if not all(x in offered for x in ids) or g['forward_id'] in gpu:raise ValueError('Mixed/duplicate CUDA membership')
                    gpu[g['forward_id']]=g
            seen=set();phase_calls=0
            for r in light:
                if r.get('role')!='encoder' or r.get('instance')!=1:continue
                event=r.get('event')
                if event=='physical_forward':
                    members=r.get('members',[]);ids=[m.get('request_id') for m in members]
                    if not any(x in offered for x in ids):continue
                    if not all(x in offered for x in ids) or r['forward_id'] in seen:raise ValueError('Mixed/duplicate physical membership')
                    seen.add(r['forward_id']);phase_calls+=1;g=gpu.get(r['forward_id'])
                    if g is None or g.get('members')!=members:raise ValueError('Physical/CUDA source join differs')
                    calls.append({'B':B,'phase':phase,'forward_id':r['forward_id'],'batch_id':r['batch_id'],
                        'items':r['items'],'request_ids_json':json.dumps(ids,separators=(',',':')),
                        'mm_hashes_json':json.dumps([m['mm_hash'] for m in members],separators=(',',':')),
                        'visual_tokens_json':json.dumps([m['actual_visual_tokens'] for m in members],separators=(',',':')),
                        'start_offset_ms':(r['start_ns']-start)/1e6,'end_offset_ms':(r['end_ns']-start)/1e6,
                        'host_forward_bracket_ms':(r['end_ns']-r['start_ns'])/1e6,
                        'GPU_elapsed_ms':g['gpu_ms'],'fully_contained_in_primary':lo<=r['start_ns'] and r['end_ns']<=hi,
                        'status':r['status']})
                if event=='worker_span':
                    ids=r.get('request_ids',[])
                    if not any(x in offered for x in ids):continue
                    if not all(x in offered for x in ids):raise ValueError('Mixed worker phase')
                    workers.append({'B':B,'phase':phase,'batch_id':r['batch_id'],'resource_id':r['resource_id'],
                        'tid':r['tid'],'capacity':r['capacity'],'request_ids_json':json.dumps(ids,separators=(',',':')),
                        'encoded_items':r['successful_forward_items'],'physical_calls':r['successful_forward_calls'],
                        'start_offset_ms':(r['start_ns']-start)/1e6,'end_offset_ms':(r['end_ns']-start)/1e6,
                        'X_shared_batch_ms':(r['end_ns']-r['start_ns'])/1e6,'status':r['status']})
                if event in ('native_media','native_processor') and r.get('request_id') in offered:
                    resources.append({'B':B,'phase':phase,'event':event,'resource_id':r['resource_id'],'tid':r['tid'],
                        'capacity':r['capacity'],'request_id':r['request_id'],
                        'start_offset_ms':(r['start_ns']-start)/1e6,'end_offset_ms':(r['end_ns']-start)/1e6,
                        'active_slot_ms':(r['end_ns']-r['start_ns'])/1e6,'status':r['status']})
            if set(gpu)!=seen:raise ValueError('Unexported CUDA call')
            for rid in sorted(offered):
                r=terminals.get(rid,{})
                lifecycles.append({'B':B,'phase':phase,'request_id':rid,'status':r.get('status','MISSING'),
                    'http_status':r.get('http_status'),'output_tokens':r.get('output_tokens'),
                    'actual_dispatch_offset_ms':(r['actual_dispatch_mono_ns']-start)/1e6 if r.get('actual_dispatch_mono_ns') is not None else None,
                    'DONE_offset_ms':(r['sse_done_mono_ns']-start)/1e6 if r.get('sse_done_mono_ns') is not None else None,
                    'error':r.get('error')})
    output.mkdir(parents=True)
    files=[]
    for name,rows in [('physical_calls.csv',calls),('worker_batches.csv',workers),('CPU_active_slots.csv',resources),('offered_requests.csv',lifecycles)]:
        with (output/name).open('x',encoding='utf-8',newline='') as out:
            writer=csv.DictWriter(out,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
        raw=(output/name).read_bytes();files.append({'path':name,'rows':len(rows),'sha256':hashlib.sha256(raw).hexdigest()})
    manifest={'schema_version':1,'kind':'public_selected_field_export_of_original_calibration_events',
        'source_sha256':sources,'exporter_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'files':files,
        'limits':['Every actual offered-cohort physical call/request is exported; reserved unoffered slots stay in original client journals.',
            'Worker X is one row per batch. GPU is one row per physical forward. G is nested in X and must not be stacked with it.',
            'CPU slot intervals must be unioned per resource/thread then summed and normalized by capacity and encoded images.',
            'Physical-call primary containment is a different cohort definition from API/SSE completion counts.',
            'Private path-bearing runtime configs/logs remain in the independently replayed original archive; these tables are a labelled selected-field projection.',
            'PD gate remains unmet; no held-out or general service/SLO PASS follows from this export.'],
        'scientific_campaign_verdict':'INCONCLUSIVE'}
    (output/'manifest.json').write_bytes((json.dumps(manifest,indent=2)+'\n').encode())
    print(json.dumps({'physical_calls':len(calls),'worker_batches':len(workers),'CPU_slots':len(resources),'offered_requests':len(lifecycles)}))


if __name__=='__main__':main()
