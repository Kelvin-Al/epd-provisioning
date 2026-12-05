"""Read closed batch-analysis reports; do not import/refit frozen algorithms.

python -B analysis/summarize.py --results RESULTS_ROOT --output FRESH_REPORT_DIR
All four planned validation cases are retained. No real measurement is invented.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics

VERSION='batching-descriptive-summary-1.0.0'
ANALYZER_SHA='5d310c88fb40c29665fc2bf76ee1574f038e58d3e69e91db4c33cd89427b1aaa'
CASES=[('pair1-B1',1,'B1',1),('pair1-B4',1,'B4',4),('pair2-B4',2,'B4',4),('pair2-B1',2,'B1',1)]
PREDICTION_FIELDS=['resource_lane_conditional_ceiling_rps','GPU_elapsed_inverse_diagnostic_rps','serial_API_inverse_diagnostic_rps']


def require(ok,label):
    if not ok:raise ValueError(label)


def finite(value):
    return type(value) in (int,float) and math.isfinite(value) and value>=0


def ratio(value,base):
    return value/base if finite(value) and finite(base) and base>0 else None


class Reports:
    def __init__(self,root):self.root=root;self.sources={};self.missing=[];self.invalid={}
    def load(self,label):
        require(label and not label.startswith('/') and ':' not in label and '\\' not in label and '..' not in label.split('/'),'Unsafe report label')
        path=self.root.joinpath(*label.split('/'))
        if not path.exists():self.missing.append(label);return None
        require(path.is_file() and not any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in (path,*path.parents)),'Aliased/nonregular source report')
        raw=path.read_bytes();self.sources[label]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
        try:
            def pairs(rows):
                out={}
                for k,v in rows:
                    require(k not in out,'Duplicate JSON field');out[k]=v
                return out
            def constant(_):raise ValueError('Nonfinite JSON')
            def floating(raw):
                value=float(raw);require(math.isfinite(value),'Nonfinite JSON float');return value
            value=json.loads(raw,object_pairs_hook=pairs,parse_constant=constant,parse_float=floating)
            require(isinstance(value,dict),'Report object required');return value
        except (ValueError,UnicodeError):self.invalid[label]='malformed_or_duplicate_structured_report';return None


def histogram(raw):
    if raw is None:return None,None,False
    if not isinstance(raw,dict):return raw,None,False
    calls={};images={};ok=True
    for size,count in raw.items():
        try:n=int(size)
        except (TypeError,ValueError):return raw,None,False
        if str(n)!=str(size) or type(count) is not int or count<0 or n<1:return raw,None,False
        calls[str(n)]=count;images[str(n)]=n*count
        if n>4:ok=False
    return calls,images,ok


def qualified_profile(p,maximum):
    if not p:return False
    checks=p.get('checks')
    primary=p.get('completion_windows',{}).get('primary',{})
    return (p.get('qualification')=='PASS' and p.get('analysis_version')=='batch-analysis-1.0.0'
        and p.get('analysis_source_sha256')==ANALYZER_SHA and p.get('encoder_max_seqs')==maximum
        and isinstance(checks,dict) and bool(checks) and all(value is True for value in checks.values())
        and primary.get('interval_s')==[30,210] and primary.get('seconds')==180)


def stats(values):
    # Differences are signed; only rates/ratio denominators require >=0.
    values=[float(x) for x in values if type(x) in (int,float) and math.isfinite(x)]
    return {'n':len(values),'mean':statistics.fmean(values) if values else None,'min':min(values) if values else None,'max':max(values) if values else None}


def text(value,digits=4):
    if value is None:return '—'
    if isinstance(value,float):return f'{value:.{digits}f}'
    return str(value)


def summarize(root):
    r=Reports(root);forecast=r.load('forecast.json');cal={};forecast_issues=[]
    for B in ('B1','B4'):
        for phase in ('serial','backlog'):cal[B,phase]=r.load(f'calibration/{B}/{phase}-profile.json')
    forecast_ok=bool(forecast and forecast.get('qualification')=='PASS' and forecast.get('analysis_source_sha256')==ANALYZER_SHA)
    if not forecast_ok:forecast_issues.append('frozen_forecast_missing_or_unqualified')
    bindings=forecast.get('source_profiles_sha256',{}) if forecast else {}
    expected={f'calibration_profiles/{B}/{phase}-profile.json' for B in ('B1','B4') for phase in ('serial','backlog')}
    if set(bindings)!=expected:forecast_issues.append('calibration_source_binding_coverage_unknown');forecast_ok=False
    for label,pin in bindings.items():
        if label not in expected:continue
        source='calibration/'+label.removeprefix('calibration_profiles/')
        if source not in r.sources or r.sources[source]['sha256']!=pin:
            forecast_issues.append('calibration_profile_changed_or_missing');forecast_ok=False
    rows=[];profiles={}
    for ordinal,(case,pair,B,maximum) in enumerate(CASES,1):
        label=f'validation/{case}/service-profile.json';p=r.load(label);profiles[case]=p
        present=p is not None;dep=root/'validation'/case
        require(not any(x.is_symlink() or getattr(x,'is_junction',lambda:False)() for x in (dep,*dep.parents)),'Aliased deployment attempt path')
        attempted=dep.exists() and any(dep.iterdir())
        state='PRESENT' if present else ('INCONCLUSIVE' if attempted or label in r.invalid else 'NOT_RUN')
        primary=p.get('completion_windows',{}).get('primary',{}) if p else {}
        counts=p.get('counts',{}) if p else {}
        raw_hist=p.get('primary_contained_physical_batch_call_histogram') if p else None
        call_hist,image_hist,hist_ok=histogram(raw_hist)
        q=qualified_profile(p,maximum) and hist_ok
        if maximum==4:q=q and any(int(k)>=2 and n>0 for k,n in (call_hist or {}).items())
        pred=(forecast.get('predictions',{}).get(B,{}) if forecast else {})
        c=cal[B,'backlog'] or {}
        row={'case':case,'order':ordinal,'paired_block':pair,'arm':B,'encoder_max_seqs':maximum,
             'measurement_state':state,'reported_profile_qualification':p.get('qualification') if p else None,
             'profile_source_and_observation_qualified':bool(q),'frozen_forecast_bindings_qualified':forecast_ok,
             'prospective_comparison_eligible':bool(q and forecast_ok),
             'profile_source_sha256':r.sources.get(label,{}).get('sha256'),'forecast_sha256':r.sources.get('forecast.json',{}).get('sha256'),
             'primary_interval_s':primary.get('interval_s'),'primary_denominator_s':primary.get('seconds'),
             'reported_encoder_API_return_count':primary.get('encoder_API_return_count'),'reported_encoder_API_return_rps':primary.get('encoder_API_return_rps'),
             'reported_SSE_success_DONE_count':primary.get('SSE_success_DONE_count'),'reported_SSE_success_DONE_rps':primary.get('SSE_success_DONE_rps'),
             'qualified_encoder_API_return_rps':primary.get('encoder_API_return_rps') if q else None,
             'qualified_SSE_success_DONE_rps':primary.get('SSE_success_DONE_rps') if q else None,
             'primary_contained_physical_call_histogram':call_hist,'primary_contained_physical_image_histogram_derived':image_hist,
             'primary_multirequest_forward_demonstrated':p.get('checks',{}).get('physical_batch_demonstrated') if p else None,
             'all_phase_offered_images':counts.get('actual_offered'),'all_phase_encoded_images':counts.get('encoded_images'),
             'all_phase_successful_physical_calls':counts.get('successful_physical_calls'),'all_phase_terminal_outcomes':counts.get('selected_terminal_statuses'),
             'used_image_sha256':p.get('used_image_sha256') if p else None,
             'reported_failures_or_unknown':p.get('failures_or_unknown',p.get('failure')) if p else r.invalid.get(label),
             'PD_condition_qualification':p.get('PD_nonbinding',{}).get('qualification') if p else None,
             'heldout_dominant_audited_lane':p.get('dominant_audited_lane') if p else None,
             'heldout_GPU_elapsed_ms_per_image_diagnostic':p.get('GPU_elapsed_ms_per_image') if p else None,
             'calibration_dominant_audited_lane':c.get('dominant_audited_lane')}
        for field in PREDICTION_FIELDS:
            row['frozen_'+field]=pred.get(field)
            row['qualified_frozen_'+field]=pred.get(field) if forecast_ok else None
        row['qualified_API_to_audited_ceiling_tightness']=ratio(row['qualified_encoder_API_return_rps'],row['qualified_frozen_resource_lane_conditional_ceiling_rps'])
        rows.append(row)
    by_case={x['case']:x for x in rows};pairs=[]
    for pair in (1,2):
        left,right=by_case[f'pair{pair}-B1'],by_case[f'pair{pair}-B4'];p1,p4=profiles[left['case']],profiles[right['case']]
        issues=[]
        if not left['profile_source_and_observation_qualified'] or not right['profile_source_and_observation_qualified']:issues.append('one_or_both_profiles_unqualified_or_missing')
        if p1 and p4:
            for field in ('used_image_sha256','client_source_sha256','hook_source_sha256','runtime_qualification_sha256'):
                if not p1.get(field) or p1.get(field)!=p4.get(field):issues.append('pair_identity_mismatch_'+field)
        eligible=not issues;row={'paired_block':pair,'observation_pair_eligible':eligible,'prospective_pair_eligible':bool(eligible and forecast_ok),'issues':issues}
        for field in ('encoder_API_return_rps','SSE_success_DONE_rps'):
            b1=left['reported_'+field];b4=right['reported_'+field]
            row['B1_'+field]=b1;row['B4_'+field]=b4
            row['B4_minus_B1_'+field]=(b4-b1) if eligible and finite(b1) and finite(b4) else None
            row['B4_over_B1_'+field]=ratio(b4,b1) if eligible else None
        pairs.append(row)
    paired_stats={metric:stats([p[metric] for p in pairs if p['observation_pair_eligible']]) for metric in (
        'B4_minus_B1_encoder_API_return_rps','B4_over_B1_encoder_API_return_rps','B4_minus_B1_SSE_success_DONE_rps','B4_over_B1_SSE_success_DONE_rps')}
    return {'schema_version':1,'summary_version':VERSION,'scientific_campaign_verdict':'INCONCLUSIVE',
        'forecast_bindings_qualification':'PASS' if forecast_ok else 'INCONCLUSIVE','forecast_issues':sorted(set(forecast_issues)),
        'forecast_reported_missing_or_unknown':forecast.get('missing_or_unknown') if forecast else None,
        'calibration':{B+'_'+phase:{'reported_qualification':p.get('qualification') if p else None,
            'reported_failures_or_unknown':p.get('failures_or_unknown',p.get('failure')) if p else None,
            'counts':p.get('counts') if p else None,'physical_batch_call_histogram':p.get('physical_batch_call_histogram') if p else None,
            'used_image_sha256':p.get('used_image_sha256') if p else None,
            'source_sha256':r.sources.get(f'calibration/{B}/{phase}-profile.json',{}).get('sha256')} for (B,phase),p in cal.items()},
        'comparison':rows,'pairs':pairs,'descriptive_pair_statistics':paired_stats,
        'sources':r.sources,'missing_reports':r.missing,'invalid_reports':r.invalid,
        'limits':['No new qualification, win threshold, confidence interval, significance test, selected best pair or extrapolation claim.',
                  'B1 and B4 are separately calibrated at the same4096-token scale; this is not B1-to-B4 zero-calibration prediction.',
                  'One JPEG per group/fresh seed, instrumented E on/PD off, E1m4/3PD; not image-distribution generalization or production/off-mode speedup.',
                  'Primary physical-call histograms use fully contained host forward brackets; API/SSE rates use their own completion clocks [30,210)/180s. These are distinct cohorts.',
                  'Image histogram is size times observed physical-call counts, not independently observed per-request isolated latency.',
                  'Audited-lane rate is a conditional ceiling, GPU elapsed/serial inverses are diagnostics; none is an exact SLO-capacity forecast.',
                  'All attempted/incomplete and missing observations remain listed. Null/unknown values remain empty in CSV; true measured zeros are retained.',
                  'This descriptive postprocessor trusts the frozen analyzer reports and their source identity; it does not rerun native/client/cache audits.']}


def cell(value):
    if value is None:return ''
    if isinstance(value,(dict,list)):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)
    return str(value)


def write_csv(path,rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with path.open('x',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows({k:cell(v) for k,v in r.items()} for r in rows)


def markdown(report):
    out=['# Encoder batching descriptive comparison','',
         'Protocol: single scale (4096-token target, requiring actual-token validation), one JPEG per group, instrumented E on / PD off. B1 and B4 are **separately calibrated** when performed; no B1→B4 zero-calibration extrapolation is claimed.',
         '','Primary rates use [30,210) / 180 s. Frozen audited-lane ceilings are conditional necessary bounds; GPU-elapsed and isolated-serial inverses are diagnostics, not service/SLO point forecasts.',
         '',f"Frozen forecast bindings: {report['forecast_bindings_qualification']}.",'',
         '| Planned order / case | Profile qualification | E API return rps (reported) | SSE success DONE rps (reported) | Frozen audited-lane ceiling rps | Primary call histogram |',
         '| --- | --- | ---: | ---: | ---: | --- |']
    for r in report['comparison']:
        label=(r['reported_profile_qualification'] or r['measurement_state'])
        if r['measurement_state']=='PRESENT' and not r['profile_source_and_observation_qualified']:label+=' / unusable'
        out.append(f"| {r['order']} / {r['case']} | {label} | {text(r['reported_encoder_API_return_rps'])} | {text(r['reported_SSE_success_DONE_rps'])} | {text(r['frozen_resource_lane_conditional_ceiling_rps'])} | {cell(r['primary_contained_physical_call_histogram']) or '—'} |")
    out+=['','Numbers above remain reported diagnostics when qualification is INCONCLUSIVE or the row is unusable due to source/clock checks. Qualified columns, derived primary image histograms, all outcomes, source hashes and the GPU/serial frozen diagnostics are in `comparison.csv`. Missing data are not zero.','',
          '| Pair | Observation pairing | B4−B1 E API rps | B4/B1 E API | B4−B1 SSE rps | B4/B1 SSE |','| --- | --- | ---: | ---: | ---: | ---: |']
    for r in report['pairs']:
        out.append(f"| {r['paired_block']} | {'eligible' if r['observation_pair_eligible'] else 'INCONCLUSIVE'} | {text(r['B4_minus_B1_encoder_API_return_rps'])} | {text(r['B4_over_B1_encoder_API_return_rps'])} | {text(r['B4_minus_B1_SSE_success_DONE_rps'])} | {text(r['B4_over_B1_SSE_success_DONE_rps'])} |")
    out+=['','The two deployment pairs follow deterministic ABBA order, not randomized request replicates. Mean/min/max across eligible pairs are descriptive, not confidence intervals:','']
    for name,s in report['descriptive_pair_statistics'].items():out.append(f"- {name}: n={s['n']}, mean={text(s['mean'])}, range=[{text(s['min'])}, {text(s['max'])}].")
    out+=['','Physical batch histograms count fully contained forward brackets and are separate from API/SSE completion cohorts. A B4 flag alone does not prove actual batching. No new gain gate, CI, p-value or best-case selection is introduced.','',
          'Real-service gain, production/off-mode generality and quality conclusions: **INCONCLUSIVE**.','']
    return '\n'.join(out)


def execute(results,output):
    results=Path(results).absolute();output=Path(output).absolute()
    require(results.is_dir() and not any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in (results,*results.parents)),'Regular results root required')
    require(not any(p.is_symlink() or getattr(p,'is_junction',lambda:False)() for p in (output,*output.parents)),'Nonaliased output required')
    require(not output.exists() and not output.is_relative_to(results) and not results.is_relative_to(output),'Fresh output disjoint from original results required')
    report=summarize(results);output.mkdir(parents=True,exist_ok=False)
    write_csv(output/'comparison.csv',report['comparison']);write_csv(output/'pairs.csv',report['pairs'])
    with (output/'summary.json').open('x',encoding='utf-8') as stream:json.dump(report,stream,indent=2,allow_nan=False);stream.write('\n')
    with (output/'SUMMARY.md').open('x',encoding='utf-8') as stream:stream.write(markdown(report))
    files={p.name:{'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size} for p in sorted(output.iterdir()) if p.is_file()}
    manifest={'schema_version':1,'summarizer_version':VERSION,'summarizer_source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'scientific_campaign_verdict':'INCONCLUSIVE','source_reports':report['sources'],'missing_reports':report['missing_reports'],
              'invalid_reports':report['invalid_reports'],'files':files,'scope':'Derived descriptive reports only; original results unchanged.'}
    with (output/'artifact-manifest.json').open('x',encoding='utf-8') as stream:json.dump(manifest,stream,indent=2);stream.write('\n')
    return report


def main():
    parser=argparse.ArgumentParser(__doc__);parser.add_argument('--results',required=True,type=Path);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();r=execute(args.results,args.output)
    print(json.dumps({'comparison_rows':len(r['comparison']),'paired_rows':len(r['pairs']),'scientific_campaign_verdict':'INCONCLUSIVE'}))


if __name__=='__main__':main()
