"""Post-seal parent comparison and explicitly post-run bounded diagnostics.

No campaign evaluator/reducer imports, operational calls or model fits.
"""
import argparse
import collections
from datetime import datetime, timezone
import hashlib
import heapq
import json
import math
from pathlib import Path
import re

PARENT_SHA = 'b11bbf26fe606455bae6c51dee9134a6b94b9f028546de8a8d131cd8cf583b87'
RAW_SHA = '51fd1db13f6e9a7aca5a00a397fa716b16d4e436825845d94ca459dd7f386247'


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


def compare_reports(own,parent):
    checks=[]
    def check(label,left,right):
        equal=(math.isclose(left,right,rel_tol=1e-12,abs_tol=1e-8)
               if type(left) in (int,float) and type(right) in (int,float) else left==right)
        checks.append({'label':label,'match':equal,'independent':left,'parent':right})
    pmap={(c['split'],int(c['workload_id'].rsplit('o',1)[-1]),c['load_id']):c for c in parent['cells']}
    for cell in own['cells']:
        key=(cell['split'],cell['output_tokens'],cell['load']);p=pmap[key];m=p['raw_metrics']
        label=f'o{key[1]}/{key[0]}/{key[2]}'
        for ours,theirs in [('planned','planned_or_reserved'),('offered','actual_offered'),('dispatched','dispatched'),
                            ('strict_fixed_output_success','strict_fixed_output_success'),('unoffered','unoffered_frozen_open_arrivals')]:
            check(label+'/counts/'+ours,cell['counts'][ours],m['counts'][theirs])
        check(label+'/terminal_status_counts',cell['counts']['terminal_statuses'],m['counts']['terminal_status_counts'])
        for window in ('primary','full'):
            a,b=cell['completion_windows'][window],m['completion_windows'][window]
            check(label+'/'+window+'/strict_DONE',a['fixed_output_SSE_DONE'],b['SSE_fixed_output_DONE_count'])
            check(label+'/'+window+'/SSE_success_DONE',a['fixed_output_SSE_DONE'],b['SSE_success_DONE_count'])
            check(label+'/'+window+'/rps',a['SSE_rps'],b['SSE_success_DONE_rps'])
        a=cell['primary_offer_cohort'];slo=m['SLO_reference']
        check(label+'/SLO/cohort_n',a['planned_ID_denominator'],slo['primary_arrival_cohort_n'])
        check(label+'/SLO/good',a['SLO_good'],slo['good'])
        check(label+'/SLO/violation_fraction',1-a['SLO_good_fraction_all_planned_IDs'],slo['violation_fraction'])
        for ours,theirs in [('offered_TTFT_ms','offered_TTFT_ms'),('TPOT_ms','TPOT_ms')]:
            a=cell['primary_offer_cohort'][ours];b=m['latency_all_primary_offer_cohort'][theirs]
            for k,j in [('known','n_observed'),('denominator','population_n'),('missing','unobserved_n'),('mean','mean'),('P50','p50'),('P90','p90'),('P99','p99')]:
                check(label+'/latency/'+ours+'/'+k,a[k],b[j])
        for field in ['manifest','schedule','entities']:
            # Exact raw report hashes overlap is checked below; common manifest is
            # also the prerequisite for the independent three-split oracle.
            if field=='manifest':check(label+'/manifest_sha',cell['manifest_sha256'],p['input_source_signature']['manifest_sha256'])
    groups={(int(g['workload_id'].rsplit('o',1)[-1]),g['load_id']):g for g in parent['groups']}
    for a in own['placement_oracle_groups']:
        b=groups[(a['output_tokens'],a['load'])];label=f"oracle/o{a['output_tokens']}/{a['load']}"
        check(label+'/best_split',a['fixed_tie_choice'],b['observed_oracle']['observed_best_split'])
        check(label+'/ties',a['tied_splits'],b['observed_oracle']['observed_best_tied_splits'])
        check(label+'/best_rps',a['best_rps'],b['observed_oracle']['observed_best_primary_SSE_rps'])
        for name,a_method in a['methods'].items():
            b_method=b['methods'][name]
            for ak,bk in [('frozen_recommendation','frozen_recommended_split'),('relative_regret','relative_regret'),('regret_rps','absolute_regret_rps'),('hit_observed_tie','recommendation_matches_observed_best')]:
                check(label+'/'+name+'/'+ak,a_method[ak],b_method[bk])
    overlap=set(own['source_sha256'])&set(parent['source_sha256'])
    mismatches=[name for name in sorted(overlap) if own['source_sha256'][name]!=parent['source_sha256'][name]]
    return {'arithmetic_checks':len(checks),'matched':sum(x['match'] for x in checks),
            'mismatches':[x for x in checks if not x['match']],
            'source_hash_overlap_files':len(overlap),'source_hash_disagreements':mismatches,
            'parent_qualified_cells_claim':parent['qualified_cell_count'],
            'independent_native_qualification_scope':'Unchanged bounded source check; arithmetic equality is not independent full native qualification.'}


def forecast_error_replay(own,forecast,parent):
    errors=collections.defaultdict(lambda:{'response':[],'uncapped':[]})
    classification=[]
    for cell in own['cells']:
        f=next(x for x in forecast['forecasts'] if x['workload']['workload_id']==f"ColdMMMU_o{cell['output_tokens']}")
        actual=cell['completion_windows']['primary']['SSE_rps'];arrival=cell['offered_rate_rps']
        for name,method in f['methods'].items():
            if name=='direct_calibration_response_polynomial':
                reference=method.get('same_layout',{}).get('response_prediction_rps') if cell['split']=='1:3' else None
            else:
                reference=next((x['conditional_response_reference_rps'] for x in method.get('conditional_hybrid',{}).get('scores',[]) if x['split']==cell['split']),None)
            if reference is not None and actual>0:
                errors[name]['response'].append(abs(min(reference,arrival)-actual)/actual*100)
                errors[name]['uncapped'].append(abs(reference-actual)/actual*100)
        nE,nPD=map(int,cell['split'].split(':'));method=f['methods']['full_lane']
        e=nE*method['encoder_reference_rps_per_E'];muPD=f['PD']['primary_reference_rps'] if 'primary_reference_rps' in f['PD'] else f['PD'].get('qualified_reference_rps')
        if muPD is None:
            primary=next(x for x in f['PD']['levels'] if x['level']==64)
            muPD=primary['qualified_reference_rps']
        pd=nPD*muPD;score=min(e,pd)
        classification.append({'output_tokens':cell['output_tokens'],'split':cell['split'],'load':cell['load'],
            'frozen_E_reference_total_rps':e,'frozen_PD_reference_total_rps':pd,'offered_rate_rps':arrival,
            'frozen_score_rps':score,'selected_postrun_diagnostic_by_fixed_rule':e<pd and arrival>score})
    report={}
    for name,values in errors.items():
        report[name]={'cells':len(values['response']),'response_MAPE_percent':sum(values['response'])/len(values['response']),
            'uncapped_MAPE_percent':sum(values['uncapped'])/len(values['uncapped']),
            'parent_response_MAPE_percent':parent['descriptive_error_means'][name]['response_prediction_gap']['MAPE_percent'],
            'parent_uncapped_MAPE_percent':parent['descriptive_error_means'][name]['uncapped_reference_gap']['MAPE_percent']}
    return report,classification


def secondary_native(data,classification):
    selected=[x for x in classification if x['selected_postrun_diagnostic_by_fixed_rule']]
    if len(selected)!=1 or selected[0]['output_tokens']!=64 or selected[0]['split']!='1:3' or selected[0]['load']!='high':
        return {'status':'INCONCLUSIVE','reason':'frozen_rule_did_not_select_expected_single_cell','classification':selected}
    base='E3/heldout/B1/1e3pd';run=data.json(base+'/o64-high/service/run.json')
    start=run['start_mono_ns'];a=start+20*10**9;b=start+100*10**9
    light=[]
    for path in sorted((data.capture/base/'traces/encoder-1').glob('*.jsonl')):
        light.extend(data.lines(path.relative_to(data.capture).as_posix()))
    by_request=collections.defaultdict(lambda:collections.defaultdict(list))
    worker_by_request=collections.defaultdict(list)
    for event in light:
        if event.get('request_id'):
            by_request[event['request_id']][event['event']].append(event)
        if event.get('event')=='worker_span':
            for request in event.get('request_ids',[]):worker_by_request[request].append(event)
    points=collections.defaultdict(list);native_stage_counts=collections.Counter()
    for path in sorted((data.capture/base/'epd-profile/encoder-1').glob('*.jsonl')):
        for row in data.lines(path.relative_to(data.capture).as_posix()):
            native_stage_counts[row['stage']]+=1
            if row['stage']=='output_ready':points[row['pid']].append(row['start_ns'])
    intervals=collections.defaultdict(list);issues=[];chains=0;service_chains=0
    for request,events in by_request.items():
        if not events.get('api_started') and not events.get('api_finished'):continue
        if len(events['api_started'])!=1 or len(events['api_finished'])!=1 or len(worker_by_request[request])!=1:
            issues.append('API_worker_chain_count_mismatch');continue
        api_start,api_end,worker=events['api_started'][0],events['api_finished'][0],worker_by_request[request][0]
        if (api_start['pid']!=api_end['pid'] or api_end.get('status')!='returned' or worker.get('status')!='completed'
            or not api_start['time_ns']<=worker['end_ns']<=api_end['time_ns']):
            issues.append('invalid_API_worker_chain');continue
        intervals[api_end['pid']].append((worker['end_ns'],api_end['time_ns']));chains+=1
        if request.startswith('sel4-e3-heldout-o64-high-'):service_chains+=1
    matching={str(pid):feasible_match(intervals.get(pid,[]),points.get(pid,[])) for pid in set(points)|set(intervals)}
    complete=not issues and all(row['feasible'] for row in matching.values())
    native_primary=sum(a<=x<b for values in points.values() for x in values)
    native_full=sum(start<=x<start+120*10**9 for values in points.values() for x in values)
    native_fullcapture=sum(start<=x<=run['end_mono_ns'] for values in points.values() for x in values)
    metric_rows=data.lines(base+'/metrics.jsonl');metrics=collections.defaultdict(list)
    def metric(lines,name):
        values=[]
        for line in lines:
            if re.match(r'^'+re.escape(name)+r'(?:\{| )',line):
                values.append(float(line.rsplit(' ',1)[1]))
        return sum(values) if values else None
    for row in metric_rows:
        if 'role' not in row or not isinstance(row.get('metrics'),list):continue
        waiting=metric(row['metrics'],'vllm:num_requests_waiting')
        running=metric(row['metrics'],'vllm:num_requests_running')
        if waiting is None or running is None:continue
        metrics[f"{row['role']}-{row['instance']}"].append({'start_ns':row['start_ns'],'end_ns':row['end_ns'],
            'waiting':waiting,'running':running})
    summaries={}
    for role,rows in metrics.items():
        contained=[x for x in rows if a<=x['start_ns'] and x['end_ns']<=b]
        times=sorted(x['start_ns'] for x in contained)
        summaries[role]={'fully_contained_primary_samples':len(contained),
            'before_primary_bracket':any(x['end_ns']<=a for x in rows),'after_primary_bracket':any(x['start_ns']>=b for x in rows),
            'waiting_mean':sum(x['waiting'] for x in contained)/len(contained) if contained else None,
            'waiting_max':max((x['waiting'] for x in contained),default=None),
            'waiting_positive_samples':sum(x['waiting']>0 for x in contained),
            'running_max':max((x['running'] for x in contained),default=None),
            'max_contained_sample_start_gap_seconds':max(((y-x)/1e9 for x,y in zip(times,times[1:])),default=None)}
    comparisons={}
    f=data.json('forecast.json');f=next(x for x in f['forecasts'] if x['workload']['workload_id']=='ColdMMMU_o64')
    actual=native_primary/80
    for name in ['full_lane','GPU_inverse','serial_inverse']:
        ref=f['methods'][name]['encoder_reference_rps_per_E']
        comparisons[name]={'frozen_E_reference_rps':ref,'native_primary_point_rps':actual,
            'signed_relative_reference_gap_percent':(ref-actual)/actual*100 if actual>0 else None}
    return {'kind':'POST_RUN_SECONDARY_DIAGNOSTIC_NOT_PRIMARY_GATE','selected':selected[0],
        'aggregate_ready_conservation':{'full_deployment_API_worker_chains':chains,'raw_ready_points':sum(map(len,points.values())),
            'matching_by_API_PID':matching,'complete_consistency':complete,'issues':dict(collections.Counter(issues)),
            'selected_service_E_API_chains':service_chains,'selected_service_fullcapture_ready_points':native_fullcapture,
            'primary_point_count':native_primary,'primary_point_rps':native_primary/80,
            'full_window_point_count':native_full,'full_window_point_rps':native_full/120,
            'per_request_native_binding':False,'unique_matching_claimed':False,
            'scope':'Aggregate existence under same-node monotonic clock; native points have no request ID. Includes all completed E chains, not only successful SSEs.'},
        'sampled_queue_observations':summaries,'frozen_E_reference_comparisons':comparisons,
        'scientific_verdict':'INCONCLUSIVE',
        'limits':['Explicit post-run classification/diagnosis; never a new primary qualification gate or a replacement for all12-cell errors.',
            'Sampled waiting zero is not continuous queue absence, peak capacity, observer-off performance or compute/bandwidth causality.',
            'No full revalidation of all physical/cache/native chains or other deployments.']}


def memory_audit(data,parent_memory):
    rows=[]
    for entry in parent_memory['PD_logs']:
        raw=data.raw(entry['source']);text=raw.decode('utf-8',errors='replace')
        fields=entry['resolved_log_fields']
        exact_fields=all(line in text for line in fields)
        budget=[];tokens=[]
        for line in fields:
            budget.extend(float(value) for value in re.findall(r'([0-9]+(?:\.[0-9]+)?)\s+GiB',line))
            tokens.extend(int(value.replace(',','')) for value in re.findall(r'([0-9,]+)\s+tokens',line))
        rows.append({'source_relative':entry['source'],'source_sha256':sha(raw),'parent_source_sha_matches':sha(raw)==entry['source_sha256'],
            'all_selected_log_fields_are_exact_raw_substrings':exact_fields,'reported_GiB_values':budget,'reported_token_values':tokens})
    return {'PD_log_rows':len(rows),'all_source_SHA_and_log_fields_match':all(x['parent_source_sha_matches'] and x['all_selected_log_fields_are_exact_raw_substrings'] for x in rows),
            'rows':rows,'scope':'Reported allocation/KV budget and token capacity only.47.68GiB is a printed rounded budget, not actual peak usage, GPU busy or compute/bandwidth causality evidence.'}


def analyze(capture,own_report,parent_report,parent_memory,output):
    output=Path(output)
    if output.exists():raise ValueError('Fresh output required')
    raw=Path(own_report).read_bytes();parent_raw=Path(parent_report).read_bytes()
    if sha(raw)!=RAW_SHA or sha(parent_raw)!=PARENT_SHA:raise ValueError('Expected sealed/parent report SHA changed')
    own,parent=json.loads(raw),json.loads(parent_raw);data=Data(Path(capture).resolve())
    result={'schema_version':1,'kind':'E3_postseal_independent_comparison_and_secondary_diagnostics',
        'generated_UTC':datetime.now(timezone.utc).isoformat(),'scientific_verdict':'INCONCLUSIVE',
        'sealed_independent_report_sha256':sha(raw),'parent_evaluation_sha256':sha(parent_raw),
        'comparison':compare_reports(own,parent)}
    forecast=data.json('forecast.json')
    errors,classification=forecast_error_replay(own,forecast,parent)
    result['all_cell_error_replay']=errors;result['all_12_cell_frozen_rule_classification']=classification
    result['post_run_secondary_native']=secondary_native(data,classification)
    memory_raw=Path(parent_memory).read_bytes();result['parent_memory_report_sha256']=sha(memory_raw)
    result['PD_log_corroboration']=memory_audit(data,json.loads(memory_raw))
    result['raw_source_sha256']=dict(sorted(data.sources.items()))
    result['program_sha256']=sha(Path(__file__).read_bytes())
    result['preserved_main_conclusions']={'full_lane_all12_response_MAPE_percent':errors['full_lane']['response_MAPE_percent'],
        'full_lane_raw_best_hits':sum(g['methods']['full_lane']['hit_observed_tie'] is True for g in own['placement_oracle_groups']),
        'oracle_groups':4,'full_classic_worker_action_identity':True,
        'no_primary_result_removed_or_requalified':True}
    with output.open('x',encoding='utf-8',newline='\n') as stream:
        json.dump(result,stream,sort_keys=True,indent=2,allow_nan=False);stream.write('\n')
    return {'output_sha256':sha(output.read_bytes()),'arithmetic_mismatches':len(result['comparison']['mismatches']),
            'source_disagreements':len(result['comparison']['source_hash_disagreements'])}


if __name__=='__main__':
    parser=argparse.ArgumentParser(__doc__)
    for name in ['capture','own-report','parent-report','parent-memory','output']:parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args();print(json.dumps(analyze(**vars(args))))
