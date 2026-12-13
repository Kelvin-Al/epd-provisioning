"""Post-seal E2 parent parity and nonpooled B1/B4 error accounting. Stdlib."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

RAW_SHA='18e629d9df56d7e6e2aab633f31b44644e928c664b2794d08fba0b6f2132f867'
PARENT_SHA='5cde61f07cec8163e4d9eb3e6f0aaae29846f1d89a78432b58897b2b23d13ef4'
FORECAST_SHA='6f9b46f314166bc4d44fa38ee179bc14900bf5b9473cce537602642e6ef1fd49'


def sha(raw):return hashlib.sha256(raw).hexdigest()


def average_error(pairs):
    """Equal weight per measured cell, no request pseudo-replication or imputation."""
    observed_pairs=[(prediction,observed) for prediction,observed in pairs if prediction is not None and observed is not None]
    positive=[(p,o) for p,o in observed_pairs if o>0]
    return {'finite_cell_pairs':len(observed_pairs),'positive_observed_denominator_cells':len(positive),
        'observed_zero_denominator_cells':sum(o==0 for p,o in observed_pairs),
        'MAE_rps':sum(abs(p-o) for p,o in observed_pairs)/len(observed_pairs) if observed_pairs else None,
        'MAPE_percent':sum(abs(p-o)/o*100 for p,o in positive)/len(positive) if positive else None}


def relative_change(old,new):
    return (new-old)/old*100 if old is not None and old>0 and new is not None else None


def reference(method,name,split):
    if name=='direct_calibration_response_polynomial':
        return method.get('same_layout',{}).get('response_prediction_rps') if split=='1:3' else None
    return next((s['conditional_response_reference_rps'] for s in method.get('conditional_hybrid',{}).get('scores',[]) if s['split']==split),None)


def error_matrix(cells,forecast):
    result={}
    for estimator, payload in [('primary',forecast),*list(forecast.get('named_estimators',{}).items())]:
        levels={}
        for B in ['ALL','B1','B4']:
            rows=[c for c in cells if B=='ALL' or c['B']==B]
            methods={}
            for name in rows[0]['methods'] if 'methods' in rows[0] else ['full_lane','same_information_classic','worker_only','GPU_inverse','serial_inverse','direct_calibration_response_polynomial']:
                pairs=[]
                for cell in rows:
                    frow=next(x for x in payload['forecasts'] if x['B']==cell['B'] and x['workload']['workload_id']==cell['workload'])
                    prediction=reference(frow['methods'][name],name,cell['split'])
                    pairs.append((prediction,cell['completion_windows']['primary']['SSE_rps']))
                methods[name]=average_error(pairs)
            levels[B]={'planned_cells':len(rows),'methods':methods}
        result[estimator]=levels
    return result


def compare(raw,parent,forecast):
    checks=[]
    def eq(label,left,right):
        same=(math.isclose(left,right,rel_tol=1e-12,abs_tol=1e-8)
              if type(left) in (int,float) and type(right) in (int,float) else left==right)
        checks.append({'label':label,'match':same,'independent':left,'parent':right})
    pmap={(c['B'],c['split'],c['workload_id']):c for c in parent['cells']}
    eligibilities=[]
    for cell in raw['cells']:
        key=(cell['B'],cell['split'],cell['workload']);p=pmap[key];m=p['raw_metrics'];label='/'.join(key)
        for own_name,parent_name in [('reserved_slots','planned_or_reserved'),('actual_offered','actual_offered'),('dispatched','dispatched'),
            ('strict_fixed_output_success','strict_fixed_output_success'),('reserved_unoffered_tail','reserved_unoffered_tail')]:
            eq(label+'/count/'+own_name,cell['counts'][own_name],m['counts'][parent_name])
        eq(label+'/actual_offer_terminal_statuses',cell['counts']['terminal_statuses_actual_offered'],m['counts']['terminal_status_counts'])
        eq(label+'/closedloop_is_not_unoffered_open_arrival',0,m['counts']['unoffered_frozen_open_arrivals'])
        for window in ['full','primary']:
            a,b=cell['completion_windows'][window],m['completion_windows'][window]
            eq(label+'/'+window+'/strict_DONE',a['strict_fixed_output_SSE_DONE'],b['SSE_fixed_output_DONE_count'])
            eq(label+'/'+window+'/success_DONE',a['strict_fixed_output_SSE_DONE'],b['SSE_success_DONE_count'])
            eq(label+'/'+window+'/rps',a['SSE_rps'],b['SSE_success_DONE_rps'])
        a=cell['primary_offer_cohort'];b=m['SLO_reference']
        eq(label+'/cohort/n',a['offered_ID_denominator'],b['primary_arrival_cohort_n'])
        eq(label+'/cohort/good',a['SLO_good'],b['good'])
        eq(label+'/cohort/violations',a['offered_ID_denominator']-a['SLO_good'],b['violation_or_unknown'])
        eq(label+'/cohort/violation_fraction',1-a['SLO_good_fraction_all_offered_IDs'],b['violation_fraction'])
        for field in ['offered_TTFT_ms','TPOT_ms']:
            a=cell['primary_offer_cohort'][field];b=m['latency_all_primary_offer_cohort'][field]
            for ak,bk in [('known','n_observed'),('denominator','population_n'),('missing','unobserved_n'),('mean','mean'),('P50','p50'),('P90','p90'),('P99','p99')]:
                eq(label+'/'+field+'/'+ak,a[ak],b[bk])
        for field in ['full_prefix_call_size','primary_contained_call_size','primary_contained_calls','primary_contained_images',
                      'primary_contained_images_in_multirequest','actual_max_batch_size','B4_multirequest_demonstrated_in_primary']:
            eq(label+'/physical_batch/'+field,cell['batch'][field],m['physical_forward_histograms'][field])
        for ak,bk in [('logical_image_keys','encoded_images'),('successful_forward_calls','successful_physical_calls'),('failed_forward_calls','failed_physical_calls')]:
            eq(label+'/physical_conservation/'+ak,cell['batch'][ak],m['counts'][bk])
        eq(label+'/manifest_sha',cell['manifest_sha256'],p['input_source_signature']['manifest_sha256'])
        bounded_source=next(x for x in raw['bounded_source_records'] if x['deployment']==cell['deployment'])
        bounded_consistency=cell['client_capture_consistent'] and not cell['batch']['source_capture_issues'] and not bounded_source['issues']
        eq(label+'/bounded_consistency_vs_parent_conditional_eligibility',bounded_consistency,p['qualified_for_comparison'])
        eligibilities.append({'B':key[0],'split':key[1],'workload':key[2],
            'parent_qualified_for_conditional_comparison':p['qualified_for_comparison'],
            'parent_observation_status':p['observation_status'],'parent_capture_complete':m['qualification']['capture_complete'],
            'independent_client_capture_consistent':cell['client_capture_consistent'],
            'independent_batch_source_issues':cell['batch']['source_capture_issues'],
            'observed_primary_multirequest':cell['batch']['B4_multirequest_demonstrated_in_primary']})
    gmap={(x['B'],x['workload_id']):x for x in parent['groups']}
    for group in raw['primary_forecast_oracles']:
        p=gmap[group['B'],group['workload']];label=group['B']+'/'+group['workload']
        eq(label+'/oracle/best',group['fixed_tie_choice'],p['observed_oracle']['observed_best_split'])
        eq(label+'/oracle/ties',group['tied_splits'],p['observed_oracle']['observed_best_tied_splits'])
        eq(label+'/oracle/rps',group['best_rps'],p['observed_oracle']['observed_best_primary_SSE_rps'])
        eq(label+'/oracle/complete',group['complete_three_split_client_replays'],p['complete_oracle_available'])
        for name,m in group['methods'].items():
            pm=p['methods'][name]
            for own_name,parent_name in [('frozen_recommendation','frozen_recommended_split'),('relative_regret','relative_regret'),
                ('regret_rps','absolute_regret_rps'),('hit_observed_best','recommendation_matches_observed_best')]:
                eq(label+'/oracle/'+name+'/'+own_name,m[own_name],pm[parent_name])
    errors=error_matrix(raw['cells'],forecast)
    for name,value in errors['primary']['ALL']['methods'].items():
        eq('ALL/'+name+'/MAPE',value['MAPE_percent'],parent['descriptive_error_means'][name]['response_prediction_gap']['MAPE_percent'])
        eq('ALL/'+name+'/MAE',value['MAE_rps'],parent['descriptive_error_means'][name]['response_prediction_gap']['MAE_rps'])
    overlap=set(raw['source_sha256'])&set(parent['source_sha256'])
    source_disagreements=[key for key in sorted(overlap) if raw['source_sha256'][key]!=parent['source_sha256'][key]]
    return checks,errors,eligibilities,len(overlap),source_disagreements


def analyze(own_report,parent_report,forecast_file,output):
    own_bytes=Path(own_report).read_bytes();parent_bytes=Path(parent_report).read_bytes();forecast_bytes=Path(forecast_file).read_bytes()
    if sha(own_bytes)!=RAW_SHA or sha(parent_bytes)!=PARENT_SHA or sha(forecast_bytes)!=FORECAST_SHA:
        raise ValueError('Expected sealed/parent/preheldout forecast SHA differs')
    raw,parent,forecast=map(json.loads,[own_bytes,parent_bytes,forecast_bytes])
    checks,errors,eligibility,overlap,source_issues=compare(raw,parent,forecast)
    original=forecast['named_estimators']['original_ols'];nnls=forecast['named_estimators']['nonnegative_coefficients_v1']
    model_rows=[]
    for row in original['forecasts']:
        new=next(x for x in nnls['forecasts'] if x['B']==row['B'] and x['workload']['workload_id']==row['workload']['workload_id'])
        a,b=row['methods']['full_lane'],new['methods']['full_lane']
        model_rows.append({'B':row['B'],'workload':row['workload']['workload_id'],
            'OLS_muE_reference_rps':a['encoder_reference_rps_per_E'],'NNLS_muE_reference_rps':b['encoder_reference_rps_per_E'],
            'absolute_muE_difference':abs(a['encoder_reference_rps_per_E']-b['encoder_reference_rps_per_E']),
            'OLS_frozen_action':a['conditional_hybrid']['recommended_split'],'NNLS_frozen_action':b['conditional_hybrid']['recommended_split']})
    Bchanges=[]
    for workload in ['mixed_resolution_o8','cold_mmmu_o64']:
        for split in ['1:3','2:2','3:1']:
            a=next(c for c in raw['cells'] if c['B']=='B1' and c['workload']==workload and c['split']==split)
            b=next(c for c in raw['cells'] if c['B']=='B4' and c['workload']==workload and c['split']==split)
            rate1=a['completion_windows']['primary']['SSE_rps'];rate4=b['completion_windows']['primary']['SSE_rps']
            Bchanges.append({'split':split,'workload':workload,'B1_SSE_rps':rate1,'B4_SSE_rps':rate4,
                'B4_vs_B1_relative_percent':relative_change(rate1,rate4),
                'B4_primary_multi_hist':b['batch']['primary_contained_call_size'],
                'scope':'Descriptive one deployment per B/layout/workload. No causal batch effect or universal gain is identified.'})
    residuals=[{'B':c['B'],'split':c['split'],'workload':c['workload'],
        'X_owned_ms_per_encoded_image':c['batch']['worker_X_ms_per_encoded_image'],
        'G_CUDA_elapsed_ms_per_encoded_image':c['batch']['CUDA_elapsed_ms_per_encoded_image'],
        'X_minus_G_nonCUDA_residual_ms_per_encoded_image':c['batch']['X_minus_G_nonCUDA_residual_ms_per_encoded_image']} for c in raw['cells']]
    result={'schema_version':1,'kind':'E2_repair_postseal_parent_and_B_specific_arithmetic_comparison',
        'generated_UTC':datetime.now(timezone.utc).isoformat(),'scientific_verdict':'INCONCLUSIVE',
        'sealed_raw_report_sha256':sha(own_bytes),'parent_evaluation_sha256':sha(parent_bytes),'preheldout_forecast_sha256':sha(forecast_bytes),
        'comparison':{'checks':len(checks),'matched':sum(x['match'] for x in checks),'mismatches':[x for x in checks if not x['match']],
            'overlap_source_hashes':overlap,'source_hash_disagreements':source_issues},
        'per_B_and_global_errors':errors,'cell_eligibility_and_primary_batching':eligibility,
        'named_preheldout_model_comparison':{'rows':model_rows,'max_absolute_full_muE_difference':max(x['absolute_muE_difference'] for x in model_rows),
            'all_four_frozen_choices_equal':all(x['OLS_frozen_action']==x['NNLS_frozen_action'] for x in model_rows),
            'NNLS_superiority_claimed':False},
        'B4_vs_B1_descriptive_changes':Bchanges,'nonCUDA_residual_descriptives':residuals,
        'critical_preserved_limits':['B4 full-lane six-cell MAPE remains above10%; global pooling never substitutes for the B4 subset.',
            'All12 conditional cells/groups retain original eligibility; observed B4 primary single-item calls are not silently promoted to batch4.',
            'Physical maxima2or3, never4; primary multirequest in only3/6 B4 cells.',
            'X-G is nonCUDA worker-owned residual, not CPU thread busy; G is event elapsed, not absolute GPU busy.',
            'One run per B/layout/workload with repeated inputs; B4/B1 changes are not causal effects or new blind generalization.',
            'Zero SLO goodputs and unused reserved tails remain in sealed raw data; no new SLO prediction or gain threshold.'],
        'program_sha256':sha(Path(__file__).read_bytes())}
    output=Path(output)
    with output.open('x',encoding='utf-8',newline='\n') as stream:json.dump(result,stream,indent=2,sort_keys=True,allow_nan=False);stream.write('\n')
    return {'comparison_sha256':sha(output.read_bytes()),'checks':len(checks),'mismatches':len(result['comparison']['mismatches'])}


if __name__=='__main__':
    parser=argparse.ArgumentParser(__doc__)
    for name in ['own-report','parent-report','forecast-file','output']:parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args();print(json.dumps(analyze(**vars(args))))
