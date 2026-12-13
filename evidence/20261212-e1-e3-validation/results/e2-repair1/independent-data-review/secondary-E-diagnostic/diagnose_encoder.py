"""Retrospective E-reference diagnostic. Selection uses frozen references only.

No fit, gate, primary-result rewrite, operational call or campaign reducer import.
"""
import argparse
import collections
from datetime import datetime,timezone
import heapq
import hashlib
import json
from pathlib import Path
import re

SEALED_SHA='18e629d9df56d7e6e2aab633f31b44644e928c664b2794d08fba0b6f2132f867'
FORECAST_SHA='6f9b46f314166bc4d44fa38ee179bc14900bf5b9473cce537602642e6ef1fd49'
def sha(raw):return hashlib.sha256(raw).hexdigest()

def feasible_match(intervals, points):
    """Earliest-deadline interval/point perfect matching, same PID only.

    Existence is aggregate consistency; it does not establish true request IDs
    or uniqueness of the assignment of native points.
    """
    if len(intervals) != len(points):
        return {'feasible':False,'matched':0,'reason':'count_mismatch'}
    intervals=sorted(intervals)
    heap=[];cursor=0;matched=0
    for point in sorted(points):
        while cursor<len(intervals) and intervals[cursor][0]<=point:
            heapq.heappush(heap,intervals[cursor][1]);cursor+=1
        if not heap or heap[0]<point:
            return {'feasible':False,'matched':matched,'reason':'no_feasible_point_interval_assignment'}
        heapq.heappop(heap);matched+=1
    return {'feasible':cursor==len(intervals) and not heap,'matched':matched,
            'reason':None if cursor==len(intervals) and not heap else 'unmatched_interval'}

class Data:
    def __init__(self, capture):self.capture=Path(capture);self.sources={}
    def raw(self,label):
        path=self.capture/label
        if not path.resolve().is_relative_to(self.capture.resolve()) or path.is_symlink():raise ValueError('Unsafe relative source')
        raw=path.read_bytes();self.sources[label]=sha(raw);return raw
    def json(self,label):return json.loads(self.raw(label))
    def lines(self,label):return [json.loads(x) for x in self.raw(label).splitlines() if x]


def classify(cells,forecast):
    output=[]
    for cell in cells:
        row=next(x for x in forecast['forecasts'] if x['B']==cell['B'] and x['workload']['workload_id']==cell['workload'])
        nE,nPD=map(int,cell['split'].split(':'))
        E=nE*row['methods']['full_lane']['encoder_reference_rps_per_E']
        PD=nPD*row['PD']['rps']
        output.append({'B':cell['B'],'split':cell['split'],'workload':cell['workload'],'deployment':cell['deployment'],'wave':cell['wave'],
            'frozen_E_total_reference_rps':E,'frozen_PD_total_reference_rps':PD,
            'selected_by_frozen_reference_only':E<PD})
    return output


def deployment_native(data,base):
    light=[];points=collections.defaultdict(list)
    for path in sorted((data.capture/base/'traces').glob('encoder-*/*.jsonl')):
        light.extend(data.lines(path.relative_to(data.capture).as_posix()))
    for path in sorted((data.capture/base/'epd-profile').glob('encoder-*/*.jsonl')):
        for row in data.lines(path.relative_to(data.capture).as_posix()):
            if row.get('stage')=='output_ready':points[row['pid']].append(row['start_ns'])
    per_request=collections.defaultdict(lambda:collections.defaultdict(list));worker_by_request=collections.defaultdict(list)
    for row in light:
        if row.get('request_id'):
            per_request[row['request_id']][row['event']].append(row)
        if row.get('event')=='worker_span':
            for request in row.get('request_ids',[]):worker_by_request[request].append(row)
    intervals=collections.defaultdict(list);issues=collections.Counter();complete_ids=set()
    for request,events in per_request.items():
        if not events.get('api_started') and not events.get('api_finished'):continue
        if len(events['api_started'])!=1 or len(events['api_finished'])!=1 or len(worker_by_request[request])!=1:
            issues['API_worker_chain_count_mismatch']+=1;continue
        start,end,worker=events['api_started'][0],events['api_finished'][0],worker_by_request[request][0]
        if (start['pid']!=end['pid'] or end.get('status')!='returned' or worker.get('status')!='completed'
            or not start['time_ns']<=worker['end_ns']<=end['time_ns']):
            issues['invalid_API_worker_chain']+=1;continue
        intervals[end['pid']].append((worker['end_ns'],end['time_ns']));complete_ids.add(request)
    matching={str(pid):feasible_match(intervals.get(pid,[]),points.get(pid,[])) for pid in set(intervals)|set(points)}
    if not complete_ids or not points:issues['missing_API_or_native_ready_capture']+=1
    metrics=collections.defaultdict(list)
    metric_rows=data.lines(base+'/metrics.jsonl') if (data.capture/base/'metrics.jsonl').is_file() else []
    for row in metric_rows:
        if 'role' not in row or not isinstance(row.get('metrics'),list):continue
        values={}
        for name in ['waiting','running']:
            selected=[float(line.rsplit(' ',1)[1]) for line in row['metrics']
                if re.match(r'^vllm:num_requests_'+name+r'(?:\{| )',line)]
            values[name]=sum(selected) if selected else None
        if any(value is None for value in values.values()):continue
        metrics[f"{row['role']}-{row['instance']}"].append({'start_ns':row['start_ns'],'end_ns':row['end_ns'],**values})
    return {'complete_API_ids':complete_ids,'points':points,'metrics':metrics,
        'aggregate_deployment_conservation':{'completed_API_worker_chains':len(complete_ids),'raw_native_ready_points':sum(map(len,points.values())),
            'matching_by_API_pid':matching,'complete_consistency':not issues and all(x['feasible'] for x in matching.values()),
            'issues':dict(issues),'per_request_binding_claimed':False,'unique_matching_claimed':False,
            'scope':'Aggregate feasible matching of same-API-PID [shared worker end, API end] intervals to native points; assumes single-node monotonic clock. Shared B4 worker spans can support multiple image/API chains. Not actual per-request/unique attribution.'}}


def queue_summary(rows,lo,hi):
    selected=[row for row in rows if lo<=row['start_ns'] and row['end_ns']<=hi]
    times=sorted(row['start_ns'] for row in selected)
    return {'fully_contained_GET_samples':len(selected),'before_primary_bracket':any(row['end_ns']<=lo for row in rows),
        'after_primary_bracket':any(row['start_ns']>=hi for row in rows),
        'waiting_mean':sum(row['waiting'] for row in selected)/len(selected) if selected else None,
        'waiting_max':max((row['waiting'] for row in selected),default=None),
        'waiting_positive_samples':sum(row['waiting']>0 for row in selected),
        'running_max':max((row['running'] for row in selected),default=None),
        'maximum_contained_sample_start_gap_seconds':max(((b-a)/1e9 for a,b in zip(times,times[1:])),default=None)}


def analyze(capture,sealed_report,output):
    sealed_raw=Path(sealed_report).read_bytes()
    if sha(sealed_raw)!=SEALED_SHA:raise ValueError('Original sealed raw report changed')
    sealed=json.loads(sealed_raw);data=Data(Path(capture).resolve());forecast=data.json('forecast.json')
    if data.sources['forecast.json']!=FORECAST_SHA:raise ValueError('Pre-heldout forecast changed')
    classification=classify(sealed['cells'],forecast)
    selected=[row for row in classification if row['selected_by_frozen_reference_only']]
    contexts={};diagnostics=[]
    for row in selected:
        base=row['deployment']
        if base not in contexts:contexts[base]=deployment_native(data,base)
        context=contexts[base];run_path=base+'/'+row['wave']+'/service'
        run=data.json(run_path+'/run.json');events=data.lines(run_path+'/events.jsonl')
        offered={event['request_id'] for event in events if event.get('event')=='offered'}
        lo=run['start_mono_ns']+15*10**9;hi=run['start_mono_ns']+75*10**9
        primary_count=sum(lo<=point<hi for points in context['points'].values() for point in points)
        fullcapture_count=sum(run['start_mono_ns']<=point<=run['end_mono_ns'] for points in context['points'].values() for point in points)
        raw_rps=primary_count/60
        actual=raw_rps if context['aggregate_deployment_conservation']['complete_consistency'] else None
        queues={key:queue_summary(values,lo,hi) for key,values in context['metrics'].items()}
        f=next(x for x in forecast['forecasts'] if x['B']==row['B'] and x['workload']['workload_id']==row['workload'])
        nE=int(row['split'].split(':')[0]);comparisons={}
        for name in ['full_lane','same_information_classic','worker_only','GPU_inverse','serial_inverse']:
            reference=nE*f['methods'][name]['encoder_reference_rps_per_E']
            comparisons[name]={'frozen_total_E_reference_rps':reference,'aggregate_native_primary_E_ready_rps':actual,
                'signed_relative_gap_percent':(reference-actual)/actual*100 if actual is not None and actual>0 else None,
                'absolute_relative_gap_percent':abs(reference-actual)/actual*100 if actual is not None and actual>0 else None}
        rawcell=next(c for c in sealed['cells'] if c['B']==row['B'] and c['split']==row['split'] and c['workload']==row['workload'])
        Erows=[value for key,value in queues.items() if key.startswith('encoder-')]
        PDrows=[value for key,value in queues.items() if key.startswith('pd-')]
        diagnostics.append({**row,'kind':'POST_RUN_SECONDARY_NOT_PRIMARY_GATE',
            'deployment_native_conservation':context['aggregate_deployment_conservation'],
            'service_API_chains_in_complete_deployment':len(offered&context['complete_API_ids']),
            'actual_offered_service_IDs':len(offered),'service_fullcapture_native_ready_points':fullcapture_count,
            'primary_native_ready_points':primary_count,'primary_seconds':60,'raw_primary_point_rps':raw_rps,'primary_native_ready_rps':actual,
            'primary_SSE_DONE_rps_distinct_boundary':rawcell['completion_windows']['primary']['SSE_rps'],
            'native_reference_comparisons':comparisons,'sampled_queues':queues,
            'sampled_E_waiting_positive':all(x['fully_contained_GET_samples']>0 and x['waiting_positive_samples']>0 for x in Erows) if Erows else None,
            'sampled_PD_waiting_zero':all(x['fully_contained_GET_samples']>0 and x['waiting_max']==0 for x in PDrows) if PDrows else None,
            'actual_primary_forward_histogram':rawcell['batch']['primary_contained_call_size'],
            'actual_complete_prefix_forward_histogram':rawcell['batch']['full_prefix_call_size'],
            'actual_max_forward_size':rawcell['batch']['actual_max_batch_size'],
            'X_minus_G_nonCUDA_residual_ms_per_image':rawcell['batch']['X_minus_G_nonCUDA_residual_ms_per_encoded_image'],
            'full_native_cache_source_revalidation':'NOT_PERFORMED; bounded interval conservation and sampled queues only.'})
    method_means={}
    for name in ['full_lane','same_information_classic','worker_only','GPU_inverse','serial_inverse']:
        values=[row['native_reference_comparisons'][name]['absolute_relative_gap_percent'] for row in diagnostics]
        known=[value for value in values if value is not None]
        method_means[name]={'selected_cells':len(diagnostics),'known_positive_denominator_cells':len(known),
            'unknown_or_zero_denominator_cells':len(values)-len(known),'MAPE_percent':sum(known)/len(known) if known else None}
    result={'schema_version':1,'kind':'retrospective_all_frozen_E_reference_limited_E2_cells',
        'generated_UTC':datetime.now(timezone.utc).isoformat(),'scientific_verdict':'INCONCLUSIVE',
        'sealed_raw_report_sha256':SEALED_SHA,'forecast_sha256':FORECAST_SHA,
        'selection_rule':'strict nE*muE_full < nPD*muPD, from frozen references only; no offered rate or observed outcome filter',
        'all_12_classifications':classification,'selected_cell_count':len(selected),'diagnostics':diagnostics,
        'selected_four_diagnostic_E_reference_MAPE_percent':method_means,
        'preserved_primary_results':{'all_12_full_response_MAPE_percent':9.788163023977422,
            'B1_six_cell_full_response_MAPE_percent':8.417791990875756,'B4_six_cell_full_response_MAPE_percent':11.158534057079088,
            'full_raw_response_best_hits':4,'oracle_groups':4,'NNLS_superiority_claimed':False,
            'scope':'Copied source-pinned prior main results, not replaced/requalified by secondary native diagnostics.'},
        'limits':['Post-run diagnostic of every frozen-reference-selected cell, including unfavorable B1 points; not a newly preregistered measurement or gate.',
            'Native point/interval conservation is aggregate existence only, not per-request binding or unique assignment.',
            'Sampled queue zeros are not continuous absence, stationary peak, compute/bandwidth causality or observer-off proof.',
            'Full/classic/worker references coincide here; improved comparison with GPU/serial does not establish full-component superiority over worker-only.',
            'X-G is nonCUDA enclosing-worker residual, not CPU thread busy; event elapsed is not device busy time.',
            'No source/gate/forecast/main report changes, no hardware/transport/Git or new performance threshold.'],
        'raw_source_sha256':dict(sorted(data.sources.items())),'program_sha256':sha(Path(__file__).read_bytes())}
    with Path(output).open('x',encoding='utf-8',newline='\n') as stream:json.dump(result,stream,sort_keys=True,indent=2,allow_nan=False);stream.write('\n')
    return {'report_sha256':sha(Path(output).read_bytes()),'selected_cells':len(diagnostics)}


if __name__=='__main__':
    parser=argparse.ArgumentParser(__doc__)
    for name in ['capture','sealed-report','output']:parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args();print(json.dumps(analyze(**vars(args))))
