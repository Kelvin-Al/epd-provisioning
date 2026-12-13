"""Source-independent E3-v2 journal/queue/selection arithmetic. Stdlib only."""
import collections
import hashlib
import json
import math
import re


def encode(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(raw):return hashlib.sha256(raw).hexdigest()
def integer(value):return type(value) is int
def finite(value):return type(value) in (int,float) and math.isfinite(value)


def quantile(values,p):
    values=sorted(values)
    if not values:return None
    at=(len(values)-1)*p;low=math.floor(at);high=math.ceil(at)
    return values[low]+(values[high]-values[low])*(at-low)


def describe(values,population_n):
    known=[v for v in values if finite(v)]
    return {'population_n':population_n,'n_observed':len(known),'unobserved_n':population_n-len(known),
        'mean':sum(known)/len(known) if known else None,'min':min(known) if known else None,'max':max(known) if known else None,
        'p50':quantile(known,.5),'p90':quantile(known,.9),'p99':quantile(known,.99),'percentile':'type7'}


def inflight(intervals,lo,hi,limit):
    """Client HTTP dispatch-to-terminal occupancy, not server running count."""
    events=collections.defaultdict(int)
    for start,end in intervals:
        if not(integer(start) and integer(end) and start<=end):raise ValueError('Invalid inflight interval')
        a,b=max(start,lo),min(end,hi)
        if a<b:events[a]+=1;events[b]-=1
    n=peak=0;area=at_limit=0;previous=lo
    for when,delta in sorted(events.items()):
        area+=n*(when-previous)
        if n>=limit:at_limit+=when-previous
        n+=delta;peak=max(peak,n);previous=when
    area+=n*(hi-previous)
    if n>=limit:at_limit+=hi-previous
    duration=hi-lo
    return {'maximum':peak,'time_weighted_mean':area/duration if duration else None,
        'time_fraction_at_or_above_manifest_limit':at_limit/duration if duration else None,
        'limit':limit,'scope':'Observed HTTP dispatch until terminal/stream end. Not PD running or server admission.'}


def replay(run,events,schedule,cell,plan):
    mode=cell['mode'];duration=plan['duration_s'];p0,p1=plan['primary_seconds'];drain=plan['combined_drain_s']
    start=run.get('start_mono_ns');cutoff=run.get('admission_cutoff_mono_ns');drain_end=run.get('drain_deadline_mono_ns')
    if not all(integer(t) for t in (start,cutoff,drain_end)):raise ValueError('Missing typed run clocks')
    if len({r.get('request_id') for r in schedule})!=len(schedule):raise ValueError('Duplicate frozen schedule ID')
    issues=[];groups=collections.defaultdict(list)
    for row in events:groups[row.get('request_id')].append(row)
    expected_ids={row['request_id'] for row in schedule}
    if set(groups)-expected_ids:issues.append('unknown_journal_request_ID')
    if [e.get('record_seq') for e in events]!=list(range(len(events))):issues.append('noncontiguous_journal_sequence')
    if (cutoff-start!=duration*10**9 or drain_end-cutoff!=drain*10**9 or run.get('duration_s')!=duration
        or run.get('primary_start_s')!=p0 or run.get('primary_end_s')!=p1):issues.append('run_clock_disagrees_with_plan')
    policy='closed_loop' if mode=='capacity' else 'absolute_open_loop'
    if run.get('arrival_policy')!=policy:issues.append('arrival_policy_disagrees_with_mode')
    maximum=cell['expected_max_inflight']
    if run.get('max_inflight')!=maximum:issues.append('actual_client_limit_disagrees_with_plan')
    if run.get('phase')!=cell.get('expected_phase',mode):issues.append('run_phase_disagrees')
    if run.get('status')!='completed' or run.get('worker_exception_types'):issues.append('client_not_closed_completed')
    if run.get('end_mono_ns',0)<cutoff:issues.append('fixed_window_ended_early')
    requests=[];observed_intervals=[];unknown_inflight=0
    for spec in schedule:
        rid=spec['request_id'];rows=groups[rid];by_event=collections.defaultdict(list);errors=[]
        for row in rows:by_event[row.get('event')].append(row)
        def single(kind):
            values=by_event[kind]
            if len(values)>1:errors.append('duplicate_'+kind)
            return values[0] if len(values)==1 else None
        offered,dispatch,result=single('offered'),single('dispatch'),single('result')
        first,last,done=single('sse_first_content'),single('final_last_content'),single('sse_done')
        planned=start+spec['offset_ns'] if mode=='slo' else (offered.get('planned_dispatch_mono_ns') if offered else None)
        if mode=='slo' and not offered:errors.append('frozen_open_arrival_not_offered')
        if mode=='capacity' and not offered and result and result.get('status')!='not_dispatched_deadline':errors.append('reserved_tail_non_tail_terminal')
        if not result:errors.append('missing_terminal')
        if offered and not integer(planned):errors.append('offered_clock_unknown')
        for event in (offered,dispatch,result):
            if event:
                for key in ('request_id','entity_id','index','offset_ns','payload_sha256'):
                    if event.get(key)!=spec.get(key):errors.append('frozen_identity_disagrees:'+key)
                if integer(planned) and event.get('planned_dispatch_mono_ns')!=planned:errors.append('planned_clock_disagrees')
                if event.get('expected_output_tokens') is not None and event['expected_output_tokens']!=cell['output_tokens']:errors.append('generation_output_contract_disagrees')
        if dispatch:
            actual=dispatch.get('actual_dispatch_mono_ns')
            if not offered:errors.append('dispatch_without_offer')
            if not(integer(actual) and integer(planned) and planned<=actual<cutoff):errors.append('dispatch_clock_outside_admission')
            if dispatch.get('executed_payload_sha256')!=spec['payload_sha256']:errors.append('executed_wire_SHA_disagrees')
        else:actual=None
        finishes=by_event['sse_finish'];usages=by_event['sse_usage']
        finish=finishes[0].get('finish_reason') if finishes else None;usage=usages[0] if usages else None
        if any(x.get('finish_reason')!=finish for x in finishes):errors.append('inconsistent_finish')
        if usage and any((x.get('input_tokens'),x.get('output_tokens'))!=(usage.get('input_tokens'),usage.get('output_tokens')) for x in usages):errors.append('inconsistent_usage')
        valid_usage=bool(usage and integer(usage.get('input_tokens')) and usage['input_tokens']>=0
            and integer(usage.get('output_tokens')) and usage['output_tokens']>0)
        first_ns=first.get('time_ns') if first else None;last_ns=last.get('last_content_mono_ns') if last else None;done_ns=done.get('time_ns') if done else None
        HTTP_DONE=bool(dispatch and result and result.get('http_status')==200 and done)
        app=bool(HTTP_DONE and finish in ('stop','length') and valid_usage and first and result.get('status')=='success' and result.get('error') is None)
        timing=all(integer(t) for t in (actual,first_ns,last_ns,done_ns)) and actual<=first_ns<=last_ns<=done_ns<=drain_end
        if done:
            if not last or last.get('time_ns')!=done_ns or last.get('sealed_at_ns')!=done_ns:errors.append('last_content_seal_missing_or_not_DONE_bound')
            if last and result and result.get('last_content_milestone')!={'record_seq':last['record_seq'],'sha256':digest(encode(last))}:errors.append('last_content_fingerprint_changed')
            if result and (result.get('sse_done_marker') is not True or result.get('sse_done_mono_ns')!=done_ns):errors.append('terminal_DONE_disagrees')
            if app and result.get('done_mono_ns')!=done_ns:errors.append('completion_clock_not_DONE')
        if app and not timing:errors.append('successful_timing_incomplete')
        exact_output=bool(valid_usage and usage['output_tokens']==cell['output_tokens'])
        strict=app and timing and exact_output
        ttft=(first_ns-planned)/1e6 if integer(first_ns) and integer(planned) else None
        dispatch_ttft=(first_ns-actual)/1e6 if integer(first_ns) and integer(actual) else None
        tpot=(last_ns-first_ns)/1e6/(usage['output_tokens']-1) if valid_usage and usage['output_tokens']>=2 and integer(first_ns) and integer(last_ns) else None
        good=bool(strict and ttft is not None and ttft<=plan['SLO']['ttft_ms'] and tpot is not None and tpot<=plan['SLO']['tpot_ms'])
        if plan['SLO'].get('e2e_ms') is not None:good=bool(good and (done_ns-planned)/1e6<=plan['SLO']['e2e_ms'])
        if result:
            if result.get('finish_reason')!=finish and (finishes or result.get('finish_reason') is not None):errors.append('terminal_finish_disagrees')
            if usage and (result.get('input_tokens'),result.get('output_tokens'))!=(usage.get('input_tokens'),usage.get('output_tokens')):errors.append('terminal_usage_disagrees')
            for key,value in [('offered_ttft_ms',ttft),('ttft_ms',dispatch_ttft),('tpot_ms',tpot)]:
                recorded=result.get(key)
                if recorded is None and value is None:continue
                if not finite(recorded) or value is None or not math.isclose(recorded,value,rel_tol=1e-12,abs_tol=1e-8):errors.append('terminal_arithmetic_disagrees:'+key)
            if bool(result.get('SLO_goodput_eligible'))!=good:errors.append('terminal_SLO_disagrees')
        if dispatch and integer(actual):
            terminal_end=result.get('stream_end_mono_ns',result.get('done_mono_ns')) if result else None
            if integer(terminal_end) and actual<=terminal_end:observed_intervals.append((actual,terminal_end))
            else:unknown_inflight+=1
        requests.append({'request_id':rid,'index':spec['index'],'offered':bool(offered),'dispatched':bool(dispatch),
            'terminal_status':result.get('status') if result else 'MISSING','HTTP200_DONE':HTTP_DONE,'application_success':app,
            'strict_fixed_output_success':strict,'generation_contract_met':exact_output,'good_response':good,
            'primary_offer_cohort':integer(planned) and start+p0*10**9<=planned<start+p1*10**9 and (mode=='slo' or bool(offered)),
            'offered_TTFT_ms':ttft,'dispatch_TTFT_ms':dispatch_ttft,'TPOT_ms':tpot,
            'DONE_offset_s':(done_ns-start)/1e9 if integer(done_ns) else None,
            'planned_offset_s':(planned-start)/1e9 if integer(planned) else None,
            'dispatch_lag_ms':(actual-planned)/1e6 if integer(actual) and integer(planned) else None,
            'generation_usage_unknown':bool(HTTP_DONE and not valid_usage),'generation_deviation':bool(HTTP_DONE and valid_usage and not exact_output),
            'inflight_at_offer':offered.get('inflight_at_offer') if offered else None,'issues':sorted(set(errors))})
    offered=[x for x in requests if x['offered']];cohort=[x for x in requests if x['primary_offer_cohort']]
    if mode=='capacity' and [x['index'] for x in offered]!=list(range(len(offered))):issues.append('closed_loop_offers_not_reserved_prefix')
    if mode=='capacity' and len(offered)==len(schedule):issues.append('reserved_capacity_schedule_exhausted')
    for key,actual_count in [('planned_count',len(schedule)),('offered_count',len(offered)),('dispatch_count',sum(x['dispatched'] for x in requests)),('terminal_count',sum(x['terminal_status']!='MISSING' for x in requests))]:
        if run.get(key)!=actual_count:issues.append('run_count_disagrees:'+key)
    request_issues=collections.Counter(x for row in requests for x in row['issues'])
    if inflight(observed_intervals,start,cutoff,maximum)['maximum']>maximum:issues.append('observed_client_inflight_exceeds_manifest_limit')
    if any(x['generation_usage_unknown'] or x['generation_deviation'] for x in requests):issues.append('strict_generation_contract_not_complete')
    windows={}
    for label,a,b in [('full',0,duration),('primary',p0,p1),('drain',duration,duration+drain),('primary_30_60',30,60),('primary_60_90',60,90),('primary_90_120',90,120)]:
        successful=[x for x in requests if x['strict_fixed_output_success'] and a<=x['DONE_offset_s']<b]
        windows[label]={'interval_seconds':[a,b],'seconds':b-a,'strict_SSE_DONE_count':len(successful),'strict_SSE_DONE_rps':len(successful)/(b-a),
            'SLO_good_DONE_count':sum(x['good_response'] for x in successful),'SLO_good_DONE_rps':sum(x['good_response'] for x in successful)/(b-a)}
    n=len(cohort);good=sum(x['good_response'] for x in cohort)
    result={'counts':{'schedule_slots':len(schedule),'actual_offered':len(offered),'dispatched':sum(x['dispatched'] for x in requests),
            'HTTP200_DONE':sum(x['HTTP200_DONE'] for x in requests),'application_success':sum(x['application_success'] for x in requests),
            'strict_fixed_output_success':sum(x['strict_fixed_output_success'] for x in requests),'unoffered_slots':len(schedule)-len(offered),
            'reserved_unoffered_tail':len(schedule)-len(offered) if mode=='capacity' else None,
            'unoffered_frozen_arrivals':len(schedule)-len(offered) if mode=='slo' else None,
            'terminal_statuses_all_slots':dict(collections.Counter(x['terminal_status'] for x in requests)),
            'terminal_statuses_actual_offered':dict(collections.Counter(x['terminal_status'] for x in offered)),
            'usage_unknown_HTTP_DONE':sum(x['generation_usage_unknown'] for x in requests),'generation_deviation_HTTP_DONE':sum(x['generation_deviation'] for x in requests)},
        'completion_windows':windows,'primary_offer_cohort':{'denominator':n,'good_responses':good,
            'good_response_fraction':good/n if n else None,'violation_or_unknown':n-good,
            'definition':'all scheduled primary arrivals' if mode=='slo' else 'actual closed-loop primary offers',
            'offered_TTFT_ms':describe([x['offered_TTFT_ms'] for x in cohort],n),'TPOT_ms':describe([x['TPOT_ms'] for x in cohort],n)},
        'actual_client_inflight':{'full':inflight(observed_intervals,start,cutoff,maximum),'primary':inflight(observed_intervals,start+p0*10**9,start+p1*10**9,maximum),
            'unclosed_dispatch_intervals':unknown_inflight,'lower_bound_only':unknown_inflight>0,
            'observed_inflight_at_offer':describe([x['inflight_at_offer'] for x in offered],len(offered))},
        'capture_issues':issues,'request_issue_counts':dict(request_issues),'client_capture_complete':not issues and not request_issues}
    return result,requests


def queue_metrics(rows,lo,hi,pd_max_num_seqs):
    by_role=collections.defaultdict(list)
    for row in rows:
        if row.get('role') not in ('encoder','pd') or not isinstance(row.get('metrics'),list):continue
        values={}
        for key,name in [('running','vllm:num_requests_running'),('waiting','vllm:num_requests_waiting'),('preemptions','vllm:num_preemptions_total'),('KV_usage','vllm:kv_cache_usage_perc')]:
            entries=[float(x.rsplit(' ',1)[1]) for x in row['metrics'] if re.match('^'+re.escape(name)+r'(?:\{| )',x)]
            values[key]=sum(entries) if entries else None
        a=row.get('start_ns',row.get('monotonic_ns'));b=row.get('end_ns',row.get('scrape_end_mono_ns'))
        if integer(a) and integer(b) and a<=b:by_role[(row['role'],row['instance'])].append({'start':a,'end':b,**values})
    result={}
    for (role,instance),values in sorted(by_role.items()):
        primary=[x for x in values if lo<=x['start'] and x['end']<=hi]
        t=sorted(x['start'] for x in primary)
        item={'contained_GET_samples':len(primary),'before_bracket':any(x['end']<=lo for x in values),'after_bracket':any(x['start']>=hi for x in values),
            'max_sample_start_gap_s':max(((b-a)/1e9 for a,b in zip(t,t[1:])),default=None),
            'running':describe([x['running'] for x in primary],len(primary)),'waiting':describe([x['waiting'] for x in primary],len(primary)),
            'running_at_declared_PD_max_samples':sum(x['running'] is not None and x['running']>=pd_max_num_seqs for x in primary) if role=='pd' else None}
        pre=[x['preemptions'] for x in primary if x['preemptions'] is not None]
        item['preemption_counter_delta']=pre[-1]-pre[0] if len(pre)>=2 and all(b>=a for a,b in zip(pre,pre[1:])) else None
        item['preemption_counter_reset_observed']=any(b<a for a,b in zip(pre,pre[1:]))
        result[f'{role}-{instance}']=item
    return result
