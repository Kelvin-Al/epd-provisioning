"""Read-only E1 recount from compact journals; imports no campaign analyzer."""
from collections import Counter,defaultdict
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
CAPTURE=HERE.parent/'closed-raw'
CODE=ROOT/'publication-staging/evidence/20261212-e1-e3-validation/stages/e1-calendar3'


def require(ok,reason):
    if not ok:raise ValueError(reason)
def digest(raw):return hashlib.sha256(raw).hexdigest()
def encoding(row):return json.dumps(row,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()
def integer(v):return type(v) is int
def read(path):return json.loads(path.read_bytes())
def file_hash(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(8*1024**2),b''):h.update(block)
    return h.hexdigest()
def percentile(values,numerator,denominator=10):
    if not values:return None
    ordered=sorted(values);quotient,remainder=divmod((len(ordered)-1)*numerator,denominator)
    return ordered[quotient] if remainder==0 else ordered[quotient]+(ordered[quotient+1]-ordered[quotient])*remainder/denominator
def close(a,b):
    if a is None or b is None:return a is b
    return type(a) in (int,float) and type(b) in (int,float) and math.isclose(a,b,rel_tol=2e-12,abs_tol=1e-8)


def recount(ordinal,workload,entities):
    folder=CAPTURE/f'E1/arm{ordinal}/{workload}/service'
    run=read(folder/'run.json');start=run['start_mono_ns'];lo=start+30*10**9;hi=start+210*10**9;cutoff=start+240*10**9
    require((run['duration_s'],run['primary_start_s'],run['primary_end_s'])==(240,30,210),'unregistered clock')
    require(run['admission_cutoff_mono_ns']==cutoff and run['end_mono_ns']>=cutoff,'incomplete fixed clock')
    by_id=defaultdict(dict);hist=Counter();sequence=0;h=hashlib.sha256();duplicates=[]
    before=(folder/'events.jsonl').stat()
    with (folder/'events.jsonl').open('rb') as f:
        for line in f:
            h.update(line);event=json.loads(line);require(event['record_seq']==sequence,'journal sequence gap');sequence+=1
            kind=event['event'];hist[kind]+=1;key=event['request_id']
            if kind in by_id[key]:duplicates.append(kind)
            by_id[key][kind]=event
    after=(folder/'events.jsonl').stat()
    require((before.st_size,before.st_mtime_ns)==(after.st_size,after.st_mtime_ns),'journal changed')
    require(h.hexdigest()==run['events_sha256'] and not duplicates,'journal digest/uniqueness')
    status=Counter();cohort_status=Counter();tail=0;offers=dispatches=0;cohort=0;valid_count=0
    done_counts=Counter();unknown_all=unknown_primary=deviation_all=deviation_primary=0;ttft=[];issues=[]
    for key,events in by_id.items():
        offer=events.get('offered');dispatch=events.get('dispatch');terminal=events.get('result')
        require(terminal is not None,'missing terminal')
        if offer is None:
            require(dispatch is None and terminal['status']=='not_dispatched_deadline','unoffered terminal is not reserve tail')
            tail+=1;continue
        offers+=1;dispatches+=dispatch is not None;status[terminal['status']]+=1
        in_primary=lo<=offer['planned_dispatch_mono_ns']<hi;cohort+=in_primary
        if in_primary:cohort_status[terminal['status']]+=1
        expected=entities[offer['entity_id']]['generation']['max_tokens']
        require(offer['expected_output_tokens']==terminal['expected_output_tokens']==expected,'frozen generation expectation')
        if dispatch is not None:require(dispatch['expected_output_tokens']==expected,'dispatch generation expectation')
        known=integer(terminal.get('input_tokens')) and integer(terminal.get('output_tokens'))
        deviation=integer(terminal.get('output_tokens')) and terminal['output_tokens']!=expected
        unknown_all+=not known;unknown_primary+=in_primary and not known
        deviation_all+=deviation;deviation_primary+=in_primary and deviation
        first=events.get('sse_first_content');usage=events.get('sse_usage');finish=events.get('sse_finish')
        done=events.get('sse_done');seal=events.get('final_last_content')
        success=(terminal.get('status')=='success' and terminal.get('http_status')==200
            and terminal.get('sse_done_marker') is True and terminal.get('finish_reason') in ('stop','length')
            and known and terminal['input_tokens']>=0 and terminal['output_tokens']==expected and expected>0
            and dispatch is not None and first is not None and usage is not None and finish is not None and done is not None and seal is not None)
        if success:
            ref=terminal.get('last_content_milestone',{})
            chain=(integer(first.get('time_ns')) and integer(done.get('time_ns'))
                and first['time_ns']==terminal.get('first_token_mono_ns')
                and done['time_ns']==terminal.get('sse_done_mono_ns')==terminal.get('done_mono_ns')
                and usage.get('input_tokens')==terminal['input_tokens'] and usage.get('output_tokens')==terminal['output_tokens']
                and finish.get('finish_reason')==terminal['finish_reason']
                and ref.get('record_seq')==seal['record_seq'] and ref.get('sha256')==digest(encoding(seal))
                and seal.get('last_content_mono_ns')==terminal.get('last_token_mono_ns')
                and seal.get('text_sha256')==terminal.get('text_sha256')
                and dispatch['actual_dispatch_mono_ns']<=first['time_ns']<=seal['last_content_mono_ns']<=done['time_ns']<=run['end_mono_ns'])
            if not chain:issues.append('compact_milestone_chain_mismatch')
            success=chain
        if success:
            valid_count+=1;clock=done['time_ns']
            if lo<=clock<hi:done_counts['primary']+=1
            if start<=clock<cutoff:done_counts['full']+=1
            if cutoff<=clock<=run['end_mono_ns']:done_counts['drain']+=1
            if in_primary and first['time_ns']>=offer['planned_dispatch_mono_ns']:
                ttft.append((first['time_ns']-offer['planned_dispatch_mono_ns'])/10**6)
        elif terminal.get('status')=='success':issues.append('reported_success_not_strictly_reconstructable')
    require((offers,dispatches,len(by_id))==(run['offered_count'],run['dispatch_count'],run['terminal_count']),'run/journal count disagreement')
    return {'ordinal':ordinal,'pair':1 if ordinal<3 else 2,'native_mode':'on' if ordinal in (1,4) else 'off','workload_id':workload,
        'primary_success_DONE_count':done_counts['primary'],'primary_success_DONE_rps':done_counts['primary']/180,
        'all_offered_strict_success':valid_count,'full240_strict_DONE_count':done_counts['full'],'drain_strict_DONE_count':done_counts['drain'],
        'counts':{'offered':offers,'dispatched':dispatches,'terminals_including_reserve_tail':len(by_id),'reserved_unoffered_tail':tail,
            'all_offered_status':dict(status),'primary_offered_cohort':cohort,'primary_cohort_status':dict(cohort_status),
            'all_offered_unknown_usage':unknown_all,'primary_cohort_unknown_usage':unknown_primary,
            'all_offered_output_deviation':deviation_all,'primary_cohort_output_deviation':deviation_primary},
        'offered_TTFT':{'observed_n':len(ttft),'primary_offered_cohort_n':cohort,'unobserved_or_ineligible_n':cohort-len(ttft),
            'p50_ms':percentile(ttft,5),'p90_ms':percentile(ttft,9)},'journal_event_counts':dict(hist),'milestone_issues':sorted(set(issues)),
        'source_sha256':{'capture/'+(folder/'run.json').relative_to(CAPTURE).as_posix():file_hash(folder/'run.json'),
                         'capture/'+(folder/'events.jsonl').relative_to(CAPTURE).as_posix():h.hexdigest()}}


def main():
    output=HERE/'independent-data-review.json';require(not output.exists(),'fresh independent report required')
    index=read(HERE/'index.json');identity=read(HERE/'identity.json');original_pairs=read(HERE/'pairs/summary.json')
    entities={row['entity_id']:row for row in map(json.loads,(CODE/'e1/prepared/entities.jsonl').read_bytes().splitlines())}
    source={};identity_bytes=0
    for label,wanted in identity['source_sha256'].items():
        scope,relative=label.split('/',1);base={'code':CODE,'capture':CAPTURE}[scope]
        path=base/relative;require(path.is_file() and path.resolve().is_relative_to(base.resolve()),'unsafe source identity label')
        observed=file_hash(path);require(observed==wanted,'closed identity source bytes differ');source[label]=observed;identity_bytes+=path.stat().st_size
    require(identity['source_identity_verdict']=='PASS' and all(identity['global_checks'].values()),'upstream source identity incomplete')
    require(file_hash(HERE/'identity.json')==index['identity_report_sha256'],'index identity report binding')
    cases=[];mismatches=[]
    for ordinal in range(1,5):
        for workload in ('N4','cold_mmmu'):
            row=recount(ordinal,workload,entities);entry=next(e for e in index['arms'] if (e['ordinal'],e['workload_id'])==(ordinal,workload))
            path=Path(entry['report']);path=path if path.is_absolute() else HERE/path
            require(path.resolve().is_relative_to(HERE.resolve()),'arithmetic report outside analysis')
            require(file_hash(path)==entry['report_sha256'],'arithmetic index digest mismatch')
            old=read(path);differences=[]
            for key,value in [('primary_success_DONE_count',row['primary_success_DONE_count']),('primary_success_DONE_rps',row['primary_success_DONE_rps']),('all_offered_protocol_valid_success',row['all_offered_strict_success'])]:
                if not close(old['SSE'].get(key),value):differences.append('SSE.'+key)
            for key in ('offered','dispatched','all_offered_status','reserved_unoffered_tail','primary_offered_cohort','primary_cohort_status','primary_cohort_unknown_usage','primary_cohort_output_deviation'):
                if old['counts'].get(key)!=row['counts'][key]:differences.append('counts.'+key)
            for key,value in row['offered_TTFT'].items():
                if not close(old['TTFT']['offer_to_first'].get(key),value):differences.append('TTFT.'+key)
            row['frozen_report_comparison']={'arithmetic_integrity':old['arithmetic_integrity'],'differences':differences,'report_sha256':file_hash(path)}
            source['analysis/'+path.relative_to(HERE).as_posix()]=file_hash(path)
            source.update(row.pop('source_sha256'));mismatches.extend(differences);mismatches.extend(row['milestone_issues']);cases.append(row)
            print(json.dumps({'ordinal':ordinal,'workload':workload,'count':row['primary_success_DONE_count'],'rps':row['primary_success_DONE_rps'],'differences':differences}),flush=True)
    pairs=[]
    for workload in ('N4','cold_mmmu'):
        for pair,on_arm,off_arm in [(1,1,2),(2,4,3)]:
            on=next(row for row in cases if (row['ordinal'],row['workload_id'])==(on_arm,workload));off=next(row for row in cases if (row['ordinal'],row['workload_id'])==(off_arm,workload))
            n,d=on['primary_success_DONE_count'],off['primary_success_DONE_count'];ratio=float(Fraction(n,d)) if d else None
            metrics={'SSE_rps':{'on_minus_off':(n-d)/180,'on_over_off':ratio,'ratio_denominator_zero':d==0}}
            for name,key in [('offer_TTFT_p50_ms','p50_ms'),('offer_TTFT_p90_ms','p90_ms')]:
                a,b=on['offered_TTFT'][key],off['offered_TTFT'][key]
                metrics[name]={'on_minus_off':a-b if a is not None and b is not None else None,'on_over_off':a/b if a is not None and b not in (None,0) else None,'ratio_denominator_zero':b==0}
            original=next(row for row in original_pairs['pairs'] if (row['pair'],row['workload_id'])==(pair,workload))
            differences=[]
            for metric,values in metrics.items():
                for key,value in values.items():
                    if not close(original['contrasts'][metric].get(key),value):differences.append(metric+'.'+key)
            # Boolean denominator indicators are compared exactly, not numerically.
            differences=[item for item in differences if not item.endswith('ratio_denominator_zero')]
            for metric in metrics:
                if original['contrasts'][metric]['ratio_denominator_zero'] is not metrics[metric]['ratio_denominator_zero']:differences.append(metric+'.ratio_denominator_zero')
            pairs.append({'pair':pair,'workload_id':workload,'on_arm':on_arm,'off_arm':off_arm,'SSE_ratio_exact_counts':[n,d],
                'metrics':metrics,'frozen_pair_status':original['status'],'comparison_differences':differences})
            mismatches.extend(differences)
    for name in ('index.json','identity.json','analysis-provenance.json','pairs/summary.json'):source['analysis/'+name]=file_hash(HERE/name)
    source['independent_recount.py']=file_hash(Path(__file__))
    for label,wanted in source.items():
        if label.startswith('capture/'):path=CAPTURE/label.removeprefix('capture/')
        elif label.startswith('code/'):path=CODE/label.removeprefix('code/')
        elif label.startswith('analysis/'):path=HERE/label.removeprefix('analysis/')
        else:path=Path(__file__)
        require(file_hash(path)==wanted,'source changed before report')
    result={'schema_version':1,'kind':'E1_independent_closed_data_arithmetic_review','arithmetic_consistency_verdict':'PASS' if not mismatches else 'INCONCLUSIVE',
        'scientific_verdict':'INCONCLUSIVE','reviewer_authorship':'Independent implementation does not import frozen analyze_run.py or analyze.py. Reviewer authored related client/pool/hooks and identity review; this is not external independent observer or scientific certification.',
        'method':{'primary_completion_interval_seconds':[30,210],'completion_denominator_seconds':180,
            'strict_success':'Offer+dispatch, HTTP200, success status, DONE marker, stop/length, typed nonnegative input usage, output exactly frozen entity max_tokens, independent first/usage/finish/DONE/final-last-content milestones and reference hash agree.',
            'TTFT':'First content minus planned offer timestamp, primary offer cohort, conditional on reconstructed strict success. Failures/unknowns remain separate denominators. Type7 linear interpolation implemented with integer quantile index/remainder.',
            'pairs':'ABBA pair1 onarm1/offarm2; pair2 onarm4/offarm3. SSE ratio computed directly from integer completion counts via Fraction; denominator zero never imputed.',
            'float_comparison_tolerance':'2e-12 relative or1e-8 absolute milliseconds, only numerical serialization/roundoff comparison; no performance acceptance threshold.'},
        'cases':cases,'pairs':pairs,'comparison_mismatches':mismatches,'source_identity':{'upstream_identity_report_verdict':identity['source_identity_verdict'],
            'all_upstream_global_checks_true':all(identity['global_checks'].values()),'external_commit':identity['expected_source_commit'],'external_freeze_sha256':identity['expected_freeze_sha256'],
            'identity_source_files_rehashed':len(identity['source_sha256']),'identity_source_bytes_rehashed':identity_bytes,'entire_identity_source_inventory_rehashed':True,
            'scope':'Captured source/runtime/CPU/native-mode record hash chain verified, not hardware attestation or an independent network observer.'},
        'aggregate_raw_counts':{'all_offered_status':dict(sum((Counter(row['counts']['all_offered_status']) for row in cases),Counter())),
            'offered':sum(row['counts']['offered'] for row in cases),'dispatched':sum(row['counts']['dispatched'] for row in cases),
            'reserved_unoffered_tail':sum(row['counts']['reserved_unoffered_tail'] for row in cases),
            'all_offered_unknown_usage':sum(row['counts']['all_offered_unknown_usage'] for row in cases),
            'all_offered_output_deviation':sum(row['counts']['all_offered_output_deviation'] for row in cases)},
        'source_sha256':source,'limits':['Only2pairs per workload, no confidence interval, significance, equivalence margin or request-level replication inference.',
            'Native-profiler increment only. Common selection/light, metrics, client and proxy observers remained active; not total-observer-off overhead.',
            'Finite closed-loop C32, total240s and primary180s under this model/input/KV/source; not quality, SLO safety, production stationary capacity or long-term stability.',
            'No source, original capture, frozen gate, existing report, input, model coefficient or prediction modified. E1 results were not used to fit or tune E2/E3.',
            'Raw application failures, unknown usage and unused reserved tails are kept explicitly. This report compares arithmetic; it does not create a new performance PASS.']}
    with output.open('x',encoding='utf8') as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
    print(json.dumps({'review_sha256':file_hash(output),'verdict':result['arithmetic_consistency_verdict'],'mismatches':mismatches,
                      'aggregate':result['aggregate_raw_counts'],'SSE_pair_ratios':[{'workload':p['workload_id'],'pair':p['pair'],'on_over_off':p['metrics']['SSE_rps']['on_over_off']} for p in pairs]}),flush=True)


if __name__=='__main__':main()
