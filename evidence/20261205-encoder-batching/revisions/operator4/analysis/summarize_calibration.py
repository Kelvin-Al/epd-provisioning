"""Add source-derived calibration diagnostics to a fresh descriptive report.

This never refits/changes qualification and never executes a runtime auditor.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


def require(ok,label):
    if not ok:raise ValueError(label)


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def mix(histogram):
    require(isinstance(histogram,dict),'Recorded batch histogram missing')
    calls={};images={}
    for size,count in histogram.items():
        n=int(size);require(str(n)==str(size) and n>0 and type(count) is int and count>=0,'Invalid recorded histogram')
        calls[str(n)]=count;images[str(n)]=n*count
    total_calls=sum(calls.values());total_images=sum(images.values());multi=sum(v for k,v in images.items() if int(k)>1)
    return calls,images,total_calls,total_images,multi,(100*multi/total_images if total_images else None)


def display(value,digits=4):
    return '—' if value is None else f'{value:.{digits}f}' if type(value) is float else str(value)


def generate(results,report):
    results=Path(results).absolute();report=Path(report).absolute();sources={}
    require(report.is_dir() and (report/'artifact-manifest.json').is_file(),'Run the existing descriptive summarizer first')
    require(not report.is_relative_to(results) and not results.is_relative_to(report),'Report must be disjoint from original results')
    for target in ['CALIBRATION.md','calibration-comparison.csv','calibration-artifact-manifest.json']:
        require(not (report/target).exists(),'Calibration report outputs must be fresh')
    def load(label):
        path=results/label
        require(path.is_file() and not any(x.is_symlink() or getattr(x,'is_junction',lambda:False)() for x in (path,*path.parents)),'Regular closed report required')
        raw=path.read_bytes();sources[label]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)};return json.loads(raw)
    forecast=load('forecast.json');profiles={};rows=[]
    for B in ['B1','B4']:
        p=load(f'calibration/{B}/backlog-profile.json');s=load(f'calibration/{B}/serial-profile.json');profiles[B]=(p,s)
        full=mix(p['physical_batch_call_histogram']);primary=mix(p['primary_contained_physical_batch_call_histogram'])
        require(full[2]==p['counts']['successful_physical_calls'] and full[3]==p['counts']['encoded_images'],'Histogram/physical counters differ')
        require(p['completion_windows']['primary']['interval_s']==[10,50] and p['completion_windows']['primary']['seconds']==40,'Original calibration clock differs')
        prediction=forecast['predictions'][B];false_checks=[k for k,v in p['checks'].items() if v is False]
        row={'arm':B,'encoder_max_seqs_limit':p['encoder_max_seqs'],'backlog_qualification':p['qualification'],
             'false_frozen_checks':false_checks,'offered_prefix_requests':p['counts']['actual_offered'],
             'terminal_outcomes_through_drain':p['counts']['selected_terminal_statuses'],'physical_calls_through_drain':full[2],
             'physical_encoded_images_through_drain':full[3],'physical_call_histogram_through_drain':full[0],
             'physical_image_histogram_through_drain_derived':full[1],
             'primary_seconds':p['completion_windows']['primary']['seconds'],
             'primary_API_return_count':p['completion_windows']['primary']['encoder_API_return_count'],
             'primary_API_return_rps':p['completion_windows']['primary']['encoder_API_return_rps'],
             'primary_SSE_success_DONE_count':p['completion_windows']['primary']['SSE_success_DONE_count'],
             'primary_SSE_success_DONE_rps':p['completion_windows']['primary']['SSE_success_DONE_rps'],
             'full_API_return_rps':p['completion_windows']['full']['encoder_API_return_rps'],
             'full_SSE_success_DONE_rps':p['completion_windows']['full']['SSE_success_DONE_rps'],
             'primary_contained_physical_call_histogram':primary[0],'primary_contained_physical_image_histogram_derived':primary[1],
             'primary_contained_physical_calls':primary[2],'primary_contained_encoded_images':primary[3],
             'primary_contained_images_in_multirequest_calls':primary[4],'primary_contained_multirequest_image_fraction_pct':primary[5],
             'maximum_observed_physical_call_items':max(map(int,full[0]),default=None),
             'X_normalized_ms_per_image':max((x['normalized_demand_ms_per_image'] for x in p['resource_demands'] if x['lane']=='encoder_worker'),default=None),
             'maximum_audited_normalized_demand_ms_per_image':p['maximum_audited_normalized_demand_ms'],
             'dominant_audited_lane':p['dominant_audited_lane'],'CUDA_elapsed_ms_per_image_diagnostic':p['GPU_elapsed_ms_per_image'],
             'resource_lane_conditional_ceiling_rps_UNQUALIFIED':prediction['resource_lane_conditional_ceiling_rps'],
             'GPU_elapsed_inverse_rps_diagnostic':prediction['GPU_elapsed_inverse_diagnostic_rps'],
             'serial_qualification':s['qualification'],'serial_offered_requests':s['counts']['actual_offered'],
             'serial_API_elapsed_ms_per_image':s['serial_encoder_API_elapsed_ms_per_image'],
             'serial_API_inverse_rps_diagnostic':prediction['serial_API_inverse_diagnostic_rps'],
             'serial_CUDA_elapsed_ms_per_image_diagnostic':s['GPU_elapsed_ms_per_image'],
             'PD_condition_qualification':p['PD_nonbinding']['qualification'],
             'used_calibration_image_sha256':p['used_image_sha256'],
             'backlog_profile_sha256':sources[f'calibration/{B}/backlog-profile.json']['sha256'],
             'serial_profile_sha256':sources[f'calibration/{B}/serial-profile.json']['sha256']}
        for name,role in sorted(p['PD_nonbinding']['roles'].items()):
            for field in ['central_samples','brackets_primary','waiting_mean','waiting_max','running_max','maximum_observed_sample_gap_s']:
                row[name+'_'+field]=role[field]
        rows.append(row)
    bindings=forecast['source_profiles_sha256'];source_bindings_ok=(len(bindings)==4)
    for label,value in bindings.items():
        require(label.startswith('calibration_profiles/'),'Unexpected frozen profile source label')
        original='calibration/'+label.removeprefix('calibration_profiles/')
        source_bindings_ok=source_bindings_ok and original in sources and sources[original]['sha256']==value
    require(source_bindings_ok,'Recorded forecast/calibration source hash differs')
    for r in rows:
        require(r['backlog_qualification']=='INCONCLUSIVE' and r['false_frozen_checks']==['PD_nonbinding_operational_condition'],'This closed halted-calibration report requires the original sole failed PD condition')
        require(r['serial_qualification']=='PASS','Serial qualification differs')
    data=json.loads((report/'summary.json').read_bytes())
    require(len(data['comparison'])==4 and all(x['measurement_state']=='NOT_RUN' for x in data['comparison'])
            and len(data['pairs'])==2 and all(not x['observation_pair_eligible'] for x in data['pairs']),'Heldout NOT_RUN/unknown pairs changed')
    require(forecast['qualification']=='INCONCLUSIVE','Original forecast gate differs')
    with (report/'calibration-comparison.csv').open('x',encoding='utf-8',newline='') as stream:
        fields=list(dict.fromkeys(k for r in rows for k in r));writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
        writer.writerows({k:json.dumps(v,sort_keys=True,separators=(',',':')) if isinstance(v,(dict,list)) else '' if v is None else str(v) for k,v in r.items()} for r in rows)
    b1,b4=rows;api_change=100*(b4['primary_API_return_rps']/b1['primary_API_return_rps']-1) if b1['primary_API_return_rps'] else None
    sse_change=100*(b4['primary_SSE_success_DONE_rps']/b1['primary_SSE_success_DONE_rps']-1) if b1['primary_SSE_success_DONE_rps'] else None
    lines=['# Calibration diagnostics; heldout validation NOT_RUN','',
        'These values are copied or arithmetically derived from the original frozen analyzer JSON reports. No original profile, forecast, gate or runtime was modified. The four heldout cases remain NOT_RUN and both planned pair comparisons remain unknown.',
        '',f"The original forecast qualification is **{forecast['qualification']}**. Both backlog profiles retain their sole false check: `PD_nonbinding_operational_condition`. The other recorded structural checks pass, and both strict-serial profiles retain PASS. The four profile SHA bindings match the recorded forecast; the failed condition is not a file-integrity mismatch.",
        '', 'The controller stopped at the pre-heldout qualification gate. No calibration rate is an independently validated prediction, and no capacity or SLO gain PASS is issued.', '',
        '| Arm / max-seqs limit | Backlog qualification | Offered-prefix successes | Physical calls | Actual call-size histogram | Primary E API rps | Primary raw SSE DONE rps |',
        '| --- | --- | ---: | ---: | --- | ---: | ---: |']
    for r in rows:
        lines.append(f"| {r['arm']} / {r['encoder_max_seqs_limit']} | {r['backlog_qualification']} | {r['terminal_outcomes_through_drain'].get('success',0)} | {r['physical_calls_through_drain']} | {json.dumps(r['physical_call_histogram_through_drain'],sort_keys=True)} | {display(r['primary_API_return_rps'])} | {display(r['primary_SSE_success_DONE_rps'])} |")
    lines+=['', 'The histogram above covers the actual offered prefix through drain. Primary rates use [10,50) / 40 seconds within the 60-second calibration run. A full offered-prefix count divided by60 is not the completion-window rate. Protocol-success SSE completions are not SLO compliance.', '',
        f"For {b4['arm']}, the configured limit is {b4['encoder_max_seqs_limit']}, but the maximum observed physical call contains {b4['maximum_observed_physical_call_items']} images. Actual batch mix is not equal to the configured limit. The primary fully contained physical calls have histogram {json.dumps(b4['primary_contained_physical_call_histogram'],sort_keys=True)}: {b4['primary_contained_physical_calls']} calls, {b4['primary_contained_encoded_images']} encoded images, of which {b4['primary_contained_images_in_multirequest_calls']} ({display(b4['primary_contained_multirequest_image_fraction_pct'],6)}%) belong to multi-request calls. These host-forward cohorts are separate from API/SSE completion cohorts.", '',
        '| Arm | Normalized X ms/image | CUDA elapsed ms/image (diagnostic) | Maximum audited lane | Conditional lane ceiling rps (unqualified) | GPU inverse rps (diagnostic) | Serial API ms/image | Serial inverse rps (diagnostic) |',
        '| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |']
    for r in rows:
        lines.append(f"| {r['arm']} | {display(r['X_normalized_ms_per_image'])} | {display(r['CUDA_elapsed_ms_per_image_diagnostic'])} | {r['dominant_audited_lane']} | {display(r['resource_lane_conditional_ceiling_rps_UNQUALIFIED'])} | {display(r['GPU_elapsed_inverse_rps_diagnostic'])} | {display(r['serial_API_elapsed_ms_per_image'])} | {display(r['serial_API_inverse_rps_diagnostic'])} |")
    lines+=['', 'X is whole-batch worker slot occupancy normalized by actual encoded images; shared spans are not duplicated per member. CUDA elapsed is not absolute GPU busy time. Serial API means use the24 actually offered requests in each serial run;24/120 (the configured upper clock) is not presented as a serial throughput measurement.', '',
        'The same calibration captures supply these demand values and finite response references, so their apparent agreement is in-sample diagnostic evidence. Each B is calibrated separately: this is not B1→B4 zero-calibration extrapolation, not heldout prediction validation, and not proof that encoder_worker is the global bottleneck outside the audited lanes.', '',
        '| Arm | Sampled E waiting mean | PD1 waiting max | PD2 waiting max | PD3 waiting max | Original PD condition |',
        '| --- | ---: | ---: | ---: | ---: | --- |']
    for r in rows:
        lines.append(f"| {r['arm']} | {display(r['encoder-1_waiting_mean'])} | {display(r['pd-1_waiting_max'])} | {display(r['pd-2_waiting_max'])} | {display(r['pd-3_waiting_max'])} | {r['PD_condition_qualification']} |")
    lines+=['', 'The frozen condition required all three PD waiting maxima to be zero and sampled E waiting mean to be positive. Nonzero PD queues make that condition fail; this alone does not establish that PD is the sustained bottleneck. The condition is not relaxed after seeing the data.', '',
        f"The two nonrandomized calibration primary windows differ by {display(api_change,6)}% in finite encoder-API response and {display(sse_change,6)}% in raw SSE response. These are single calibration-window differences, not two heldout-pair results, a confidence interval, a causal speedup, sustained capacity gain or measured SLO improvement.", '',
        'Scope: single scale with actual4096-token checks, one JPEG per group/fresh seed, fixed E1m4/3PD, instrumented E on/PD off. No production/off-mode gain or image-distribution generalization. Root separately owns raw physical-call CSV verification, resource accounting and publication.', '',
        '**Scientific verdict: INCONCLUSIVE.**', '']
    with (report/'CALIBRATION.md').open('x',encoding='utf-8') as stream:stream.write('\n'.join(lines))
    manifest={'schema_version':1,'kind':'calibration_diagnostic_report_extension','scientific_campaign_verdict':'INCONCLUSIVE',
              'source_reports':sources,'forecast_calibration_source_bindings_match':source_bindings_ok,
              'base_descriptive_artifact_manifest_sha256':sha(report/'artifact-manifest.json'),
              'generator_source_sha256':sha(Path(__file__)),
              'files':{name:{'sha256':sha(report/name),'bytes':(report/name).stat().st_size} for name in ['CALIBRATION.md','calibration-comparison.csv']},
              'limits':['Original results and qualification unchanged; no independent native audit/heldout validation/new threshold.','Derived source JSON diagnostics only; no runner/GPU/network/Git operation.']}
    with (report/'calibration-artifact-manifest.json').open('x',encoding='utf-8') as stream:json.dump(manifest,stream,indent=2);stream.write('\n')
    return manifest


def main():
    p=argparse.ArgumentParser(__doc__);p.add_argument('--results',type=Path,required=True);p.add_argument('--report',type=Path,required=True);a=p.parse_args()
    manifest=generate(a.results,a.report)
    print(json.dumps({'calibration_rows':2,'scientific_campaign_verdict':'INCONCLUSIVE','calibration_manifest_sha256':sha(a.report/'calibration-artifact-manifest.json')}))


if __name__=='__main__':main()
