"""Calibration-only aggregate arithmetic audit. No network, GPU or I/O on import."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--capture', type=Path, required=True)
    parser.add_argument('--code-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = args.capture.resolve()
    if args.output.exists():
        raise ValueError('output_exists')
    if root in args.output.resolve().parents:
        raise ValueError('output_inside_read_only_capture')
    checks = []
    inventory = {}

    def read(name):
        path = root / name
        data = path.read_bytes()
        inventory[name] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        return json.loads(data)

    def check(label, actual, expected):
        if isinstance(actual, float) or isinstance(expected, float):
            ok = isinstance(actual, (int, float)) and isinstance(expected, (int, float)) and math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-10)
        else:
            ok = actual == expected
        checks.append({'check': label, 'consistent': bool(ok)})

    receipt = read('capture-receipt.json')
    for item in receipt['files']:
        read(item['path'])
        check('receipt:' + item['path'], inventory[item['path']], {'bytes': item['bytes'], 'sha256': item['sha256']})
    check('exact_capture_file_set', sorted(inventory), sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()))
    forecast = read('forecast.json')
    marker = read('forecast-frozen.json')
    index = read('calibration-index.json')
    identity = read('source-identity.json')
    runtime = read('qualification/runtime.json')
    check('marker_forecast_sha', marker['forecast_sha256'], inventory['forecast.json']['sha256'])
    check('marker_source_commit', marker['source_freeze_commit'], identity['public_commit'])
    check('marker_heldout_started', marker['heldout_deployments_started'], 0)
    check('forecast_index_sha', forecast['calibration_index_sha256'], inventory['calibration-index.json']['sha256'])
    source_files = {}
    for label in ['e2/reduce_profile.py', 'predictor/freeze_forecast.py', 'e3/single_pd_profile.py']:
        source_files[label] = sha(args.code_root / label)
    check('predictor_source_sha', forecast['predictor_source_sha256'], source_files['predictor/freeze_forecast.py'])

    profiles, profile_objects = [], {}
    for entry in index['profiles']:
        for phase in ['serial', 'backlog']:
            name = entry[phase + '_file']
            report = read(name)
            B, V = entry['B'], entry['anchor_V']
            profile_objects[B, V, phase] = report
            check('index_sha:' + name, inventory[name]['sha256'], entry[phase + '_sha256'])
            check('reducer_source:' + name, report['analysis_source_sha256'], source_files['e2/reduce_profile.py'])
            check('runtime_qualification:' + name, report['runtime_identity']['runtime_qualification_sha256'], inventory['qualification/runtime.json']['sha256'])
            counts, hist = report['counts'], report['physical_forward_histograms']
            n = counts['encoded_images']
            full = {int(k): v for k, v in hist['full_prefix_call_size'].items()}
            central = {int(k): v for k, v in hist['primary_contained_call_size'].items()}
            check('full_calls:' + name, sum(full.values()), counts['successful_physical_calls'])
            check('full_encoded_members:' + name, sum(k*v for k, v in full.items()), n)
            check('primary_calls:' + name, sum(central.values()), hist['primary_contained_calls'])
            check('primary_members:' + name, sum(k*v for k, v in central.items()), hist['primary_contained_images'])
            check('primary_multi_members:' + name, sum(k*v for k, v in central.items() if k > 1), hist['primary_contained_images_in_multirequest'])
            check('actual_native_V_members:' + name, sum(report['actual_native_V_histogram'].values()), n)
            check('actual_native_V_anchor:' + name, list(report['actual_native_V_histogram']), [str(V)])
            check('GPU_unique_forward_count:' + name, report['CUDA']['unique_forward_count'], sum(full.values()))
            check('GPU_once_per_image:' + name, report['CUDA']['sum_ms_once']/n, report['CUDA_elapsed_ms_per_image'])
            resources = []
            for resource in report['resources']:
                normalized = resource['union_work_ns_sum_over_threads']/1e6/resource['encoded_images']/resource['capacity']
                check('resource_normalization:' + name + ':' + resource['lane'], normalized, resource['normalized_demand_ms_per_image'])
                check('single_E_lane:' + name + ':' + resource['lane'], normalized, report['normalized_lane_ms'][resource['lane']])
                resources.append({key: resource[key] for key in ['lane', 'capacity', 'physical_threads_observed', 'union_work_ns_sum_over_threads', 'encoded_images', 'normalized_demand_ms_per_image']})
            for window in ['full', 'primary']:
                completion = report['completion_windows'][window]
                if phase == 'backlog':
                    check('SSE_count_denominator:' + name + ':' + window, completion['SSE_fixed_output_DONE_count']/completion['seconds'], completion['SSE_success_DONE_rps'])
            w = report['window']
            profiles.append({
                'file': name, 'B': B, 'anchor_V': V, 'phase': phase,
                'qualification_retained': report['qualification'],
                'configured_admission_seconds': (w['admission_cutoff_mono_ns']-w['start_mono_ns'])/1e9,
                'actual_client_capture_seconds': (w['end_mono_ns']-w['start_mono_ns'])/1e9,
                'counts': counts, 'batch_histograms': hist,
                'resources': resources, 'normalized_lane_ms': report['normalized_lane_ms'],
                'CUDA_once_per_image_ms': report['CUDA_elapsed_ms_per_image'],
                'native_ready_aggregate': report['native_E_ready'],
                'queue_coverage_retained': report['encoder_only_interpretation'],
                'referenced_raw_source_file_count_unavailable_here': len(report['source_sha256'])})

    fit_replay = []
    for B, models in forecast['fit_models'].items():
        for lane, fitted in models.items():
            anchors = fitted['training_V']
            values = []
            for V in anchors:
                backlog = profile_objects[B, V, 'backlog']
                if lane in ['media_pool', 'processor', 'worker_X']:
                    value = backlog['normalized_lane_ms'][lane]
                elif lane == 'GPU':
                    value = backlog['CUDA_elapsed_ms_per_image']
                elif lane == 'serial_API':
                    value = profile_objects[B, V, 'serial']['serial_api_mean_ms']
                elif lane == 'direct_response':
                    window = backlog['completion_windows']['primary']
                    value = 1000*window['seconds']/window['SSE_fixed_output_DONE_count']
                else:
                    raise ValueError('unknown_lane')
                values.append(value)
            check('training_values_length:' + B + ':' + lane, len(values), len(fitted['training_demand_ms']))
            for V, value, stored in zip(anchors, values, fitted['training_demand_ms']):
                check('training_value:' + B + ':' + lane + ':' + str(V), value, stored)
            x = np.asarray(anchors, dtype=float)/4096
            matrix = np.stack([x**i for i in range(fitted['degree']+1)], axis=1)
            coefficients = list(map(float, np.linalg.lstsq(matrix, np.asarray(values), rcond=None)[0]))
            coefficients += [0.]*(3-len(coefficients))
            for j, value in enumerate(coefficients):
                check('OLS:' + B + ':' + lane + ':' + str(j), value, fitted['scaled_coefficients_abc'][j])
            fit_replay.append({'B': B, 'lane': lane, 'training_demand_ms': values, 'independent_scaled_coefficients': coefficients, 'maximum_absolute_coefficient_difference': max(abs(a-b) for a,b in zip(coefficients, fitted['scaled_coefficients_abc']))})

    forecast_replay = []
    for row in forecast['forecasts']:
        B, workload = row['B'], row['workload']
        tokens = workload['expected_V']
        models = forecast['fit_models'][B]
        means, nonpositive = {}, {}
        for lane, fit in models.items():
            a,b,c = fit['raw_coefficients_abc']
            values = [a+b*v+c*v*v for v in tokens]
            nonpositive[lane] = sorted(set(v for v,p in zip(tokens,values) if p <= 0))
            means[lane] = math.fsum(values)/len(values) if all(v>0 for v in values) else None
        method_rows = {}
        for method, lanes in {'full_lane':['media_pool','processor','worker_X'], 'same_information_classic':['media_pool','processor','worker_X'], 'worker_only':['worker_X'], 'GPU_inverse':['GPU'], 'serial_inverse':['serial_API']}.items():
            actual = row['methods'][method]
            lane_means = {lane: means.get(lane) for lane in lanes}
            for lane, mean in lane_means.items():
                check('target_expectation:' + B + ':' + workload['workload_id'] + ':' + method + ':' + lane, mean, actual['expected_lane_ms'][lane])
            reference = 1000/max(lane_means.values()) if all(v is not None for v in lane_means.values()) else None
            check('reference:' + B + ':' + workload['workload_id'] + ':' + method, reference, actual['encoder_reference_rps_per_E'])
            scores = []
            if reference is not None and row['PD'].get('rps') is not None:
                pd = row['PD']['rps']
                scores = [min(n*reference,(4-n)*pd) for n in [1,2,3]]
                best = max(scores)
                chosen = next(f'{n}:{4-n}' for n,s in zip([1,2,3],scores) if best-s <= 1e-12)
            else:
                chosen = None
            check('recommendation:' + B + ':' + workload['workload_id'] + ':' + method, chosen, actual['conditional_hybrid']['recommended_split'])
            for expected, stored in zip(scores, actual['conditional_hybrid']['scores']):
                check('hybrid_score:' + B + ':' + workload['workload_id'] + ':' + method + ':' + stored['split'], expected, stored['conditional_response_reference_rps'])
            method_rows[method] = {'status_retained': actual['encoder_status'], 'reference_rps': reference, 'recommended_split': chosen, 'scores': scores}
        direct = row['methods']['direct_calibration_response_polynomial']
        direct_mean = means.get('direct_response')
        check('direct_same_layout:' + B + ':' + workload['workload_id'], None if direct_mean is None else 1000/direct_mean, direct['same_layout']['response_prediction_rps'])
        check('classic_same_information_object:' + B + ':' + workload['workload_id'], row['methods']['full_lane'], row['methods']['same_information_classic'])
        forecast_replay.append({'B': B, 'workload_id': workload['workload_id'], 'expected_V_count':len(tokens), 'expected_V_range':[min(tokens),max(tokens)], 'expected_V_is_native_measurement':False,
            'expected_lane_means':means, 'nonpositive_prediction_target_V':nonpositive,
            'method_results':method_rows, 'direct_same_layout_rps':direct['same_layout']['response_prediction_rps'], 'classic_object_exact_equal':True})

    pd_rows=[]
    for path in sorted(root.glob('E2/calibration/B1/pd_isolation/*/*/pd-reference.json')):
        name=path.relative_to(root).as_posix(); pd=read(name)
        levels=[]
        for level in pd['levels']:
            check('PD_primary_rate:' + name + ':' + str(level['level']), level['primary_completion_count']/20, level['qualified_reference_rps'])
            check('PD_full_completion_partition:' + name + ':' + str(level['level']), level['warmup_completion_count']+level['primary_completion_count']+level['drain_completion_count'],level['strict_success_full_capture'])
            levels.append({k:level[k] for k in ['level','offered','dispatched','terminals','strict_success_full_capture','warmup_completion_count','primary_completion_count','drain_completion_count','qualified_reference_rps','qualification','checks','duration_seconds','primary_interval_seconds','primary_duration_seconds','preemptions','PD_backlog_observed']})
        pd_rows.append({'file':name,'workload_id':pd['workload_id'],'primary_level':pd['primary_level'],'primary_reference_rps':pd['primary_reference_rps'],'C32_replaces_primary':pd['C32_replaces_primary'],'levels':levels})

    missing_serial=profile_objects['B4',7744,'serial']
    check('B4_no_partial_fit_retained', forecast['fit_models']['B4'], {})
    media=forecast['fit_models']['B1']['media_pool']['raw_coefficients_abc']
    result={
        'schema_version':1,'kind':'E2_closed_calibration_aggregate_independent_recheck',
        'source_CPU_arithmetic_verdict':'PASS' if all(c['consistent'] for c in checks) else 'FAIL',
        'runtime_and_scientific_verdict':'INCONCLUSIVE',
        'author_relationship':'Auditor authored related pool, client and single-PD helper slices. This recheck does not import the reducer or forecaster and is not independent external scientific certification.',
        'scope':'Only the 27-file closed pre-heldout calibration/forecast capture and its receipt; no heldout outcomes, source edits, refits for replacement, clipping, threshold changes, network or GPU execution.',
        'limits':['Original raw events, metric timestamps, memberships and spans are referenced by hashes but absent from this capture. Arithmetic checks consume source-pinned reduced aggregates; native source qualification cannot be independently replayed here.',
                  'The exact early/late side of the missing metric bracket cannot be recovered from aggregate summaries. Other serial queue summaries span their configured 120-second safety windows and may include adjacent phases; they do not establish purely serial queue conditions.',
                  'The source-bound runtime certificate is retained; this report does not rehash model weights or prove hardware service capacity, stationarity, SLO safety, or a batch-size speedup.',
                  'GPU elapsed is a once-per-physical-forward diagnostic nested within worker ownership; it is not absolute device-busy time and is not added to worker_X.'],
        'freeze_marker':marker,'source_identity':identity,'runtime_certificate_audit_verdict_retained':runtime['audit_verdict'],
        'forecast_status_retained':forecast['status'],'abstentions_retained':forecast['abstentions'],
        'key_diagnoses':{
            'B4_V7744_serial':{'missing_retained':missing_serial['qualification']['missing'],'counts':missing_serial['counts'],
                'roles':missing_serial['encoder_only_interpretation']['roles'], 'configured_primary_seconds':120,
                'actual_capture_seconds':(missing_serial['window']['end_mono_ns']-missing_serial['window']['start_mono_ns'])/1e9,
                'consequence':'One unqualified serial anchor rejects the complete B4 five-anchor matrix; five qualified batch-containing backlog anchors do not override this frozen rule.'},
            'B1_mixed_media_affine':{'raw_coefficients_abc':media,'zero_crossing_V':-media[0]/media[1],
                'target_point_predictions_ms':{str(v):media[0]+media[1]*v for v in [196,2304,6084]},
                'consequence':'The V196 point is nonpositive. The frozen expectation requires every target point to be positive, so full_lane and same_information_classic abstain even though the arithmetic mean of media predictions is positive. No clip/refit or partial-lane substitution was applied.'}},
        'checks_count':len(checks),'failed_checks':[c for c in checks if not c['consistent']],
        'profiles':profiles,'fit_replay':fit_replay,'forecast_replay':forecast_replay,'single_PD_references':pd_rows,
        'capture_source_sha256':inventory,'arithmetic_code_sha256':source_files,'review_helper_sha256':sha(Path(__file__))}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('x',encoding='utf-8',newline='\n') as stream:
        json.dump(result,stream,indent=2,ensure_ascii=False,allow_nan=False);stream.write('\n')
    print(json.dumps({'checks':len(checks),'failed_checks':result['failed_checks'],'verdict':result['source_CPU_arithmetic_verdict'],'output_sha256':sha(args.output)}))


if __name__=='__main__':
    main()
