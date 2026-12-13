"""Independent stdlib journal replay; no campaign reducer/evaluator imports."""
import argparse
import collections
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def percentile(values, probability):
    values = sorted(values)
    if not values:
        return None
    at = (len(values) - 1) * probability
    lo = math.floor(at); hi = math.ceil(at)
    return values[lo] + (values[hi] - values[lo]) * (at - lo)


def distribution(values, denominator):
    values = [x for x in values if type(x) in (int, float) and math.isfinite(x)]
    return {'known': len(values), 'denominator': denominator, 'missing': denominator-len(values),
            'mean': sum(values)/len(values) if values else None,
            'P50': percentile(values, .5), 'P90': percentile(values, .9), 'P99': percentile(values, .99),
            'percentile_definition': 'Hyndman-Fan type7: h=(n-1)*p; linear interpolation'}


class Inputs:
    def __init__(self, root):
        self.root = Path(root).resolve(); self.sources = {}; self.issues = []
        self.inventory = None

    def read(self, relative):
        path = self.root / relative
        if not path.resolve().is_relative_to(self.root) or path.is_symlink() or not path.is_file():
            raise ValueError('Missing or unsafe expected source: ' + relative)
        raw = path.read_bytes(); self.sources[relative] = sha(raw)
        if self.inventory is not None and not relative.startswith('code/') and relative != 'capture-inventory.json':
            entry = self.inventory.get(relative)
            if entry is None or entry['sha256'] != sha(raw) or entry['bytes'] != len(raw):
                self.issues.append('capture_inventory_disagrees:' + relative)
        return raw

    def json(self, relative):
        return json.loads(self.read(relative))

    def jsonl(self, relative):
        return [json.loads(line) for line in self.read(relative).splitlines() if line]


def replay_request(expected, rows, run, output_tokens):
    grouped = collections.defaultdict(list)
    for row in rows:
        grouped[row['event']].append(row)
    issues = []
    def only(kind):
        values = grouped[kind]
        if len(values) > 1:
            issues.append('duplicate_' + kind)
        return values[0] if len(values) == 1 else None
    offer, dispatch, result = only('offered'), only('dispatch'), only('result')
    first, last, done = only('sse_first_content'), only('final_last_content'), only('sse_done')
    planned = run['start_mono_ns'] + expected['offset_ns']
    rid = expected['request_id']
    for event in (offer, dispatch, result):
        if event is None:
            continue
        if any(event.get(key) != expected[key] for key in ('request_id','entity_id','index','offset_ns','payload_sha256')):
            issues.append('frozen_schedule_identity_changed')
        if event.get('planned_dispatch_mono_ns') != planned:
            issues.append('planned_clock_changed')
    if offer is None:
        issues.append('not_every_planned_arrival_offered')
    if result is None:
        issues.append('missing_terminal')
    if dispatch:
        if dispatch.get('executed_payload_sha256') != expected['payload_sha256']:
            issues.append('executed_payload_hash_changed')
        if not (planned <= dispatch['actual_dispatch_mono_ns'] < run['admission_cutoff_mono_ns']):
            issues.append('dispatch_outside_declared_window')
    terminal_status = result.get('status') if result else 'MISSING'
    # Client transport completion is distinct from application/fixed-output success.
    http_200 = bool(result and result.get('http_status') == 200)
    transport_DONE = bool(dispatch and http_200 and done)
    finishes = grouped['sse_finish']; usages = grouped['sse_usage']
    finish = finishes[0].get('finish_reason') if finishes else None
    usage = usages[0] if usages else None
    if any(row.get('finish_reason') != finish for row in finishes):
        issues.append('inconsistent_finish_reason')
    if usage and any((row.get('input_tokens'), row.get('output_tokens')) != (usage.get('input_tokens'), usage.get('output_tokens')) for row in usages):
        issues.append('inconsistent_usage')
    usage_valid = bool(usage and type(usage.get('input_tokens')) is int and usage['input_tokens'] >= 0
                       and type(usage.get('output_tokens')) is int and usage['output_tokens'] > 0)
    app_success = bool(transport_DONE and finish in ('stop','length') and usage_valid and first
                       and result and terminal_status == 'success' and result.get('error') is None)
    generation_ok = bool(usage_valid and usage['output_tokens'] == output_tokens)
    first_ns = first.get('time_ns') if first else None
    last_ns = last.get('last_content_mono_ns') if last else None
    done_ns = done.get('time_ns') if done else None
    if done:
        if not last or last.get('time_ns') != done_ns or last.get('sealed_at_ns') != done_ns:
            issues.append('last_content_seal_missing_or_not_DONE_bound')
        if result and last and result.get('last_content_milestone') != {'record_seq': last['record_seq'], 'sha256': sha(encoded(last))}:
            issues.append('last_content_seal_fingerprint_changed')
        if result and (result.get('sse_done_mono_ns') != done_ns or result.get('sse_done_marker') is not True):
            issues.append('terminal_DONE_disagrees_with_journal')
        if app_success and result.get('done_mono_ns') != done_ns:
            issues.append('application_success_clock_not_DONE')
        if type(done_ns) is not int or done_ns > run['drain_deadline_mono_ns']:
            issues.append('DONE_after_combined_drain_deadline')
    timestamps_valid = bool(dispatch and type(first_ns) is int and type(last_ns) is int and type(done_ns) is int
        and dispatch['actual_dispatch_mono_ns'] <= first_ns <= last_ns <= done_ns)
    if app_success and not timestamps_valid:
        issues.append('application_success_timing_incomplete')
    ttft = (first_ns-planned)/1e6 if type(first_ns) is int else None
    ttft_dispatch = (first_ns-dispatch['actual_dispatch_mono_ns'])/1e6 if type(first_ns) is int and dispatch else None
    tpot = ((last_ns-first_ns)/1e6/(usage['output_tokens']-1)
            if usage_valid and usage['output_tokens'] >= 2 and type(first_ns) is int and type(last_ns) is int else None)
    if result:
        for key, computed in [('offered_ttft_ms',ttft),('ttft_ms',ttft_dispatch),('tpot_ms',tpot)]:
            old = result.get(key)
            if old is None and computed is None:
                continue
            if type(old) not in (int,float) or computed is None or not math.isclose(old,computed,rel_tol=1e-12,abs_tol=1e-8):
                issues.append('terminal_arithmetic_disagrees:' + key)
        if usage_valid and (result.get('input_tokens'), result.get('output_tokens')) != (usage['input_tokens'],usage['output_tokens']):
            issues.append('terminal_usage_disagrees_with_journal')
        if result.get('finish_reason') != finish:
            issues.append('terminal_finish_disagrees_with_journal')
    strict = app_success and generation_ok and timestamps_valid
    good = bool(strict and ttft is not None and ttft <= 2000 and tpot is not None and tpot <= 50)
    if result and bool(result.get('SLO_goodput_eligible')) != good:
        issues.append('terminal_SLO_flag_disagrees')
    return {'request_id':rid,'index':expected['index'],'planned_offset_s':expected['offset_ns']/1e9,
        'offered':offer is not None,'dispatched':dispatch is not None,'terminal_status':terminal_status,
        'error_category':result.get('error') if result else 'missing_terminal',
        'client_HTTP200_DONE':transport_DONE,'application_success':app_success,
        'fixed_output_success':strict,'generation_contract_met':generation_ok,'SLO_good':good,
        'offered_TTFT_ms':ttft,'dispatch_TTFT_ms':ttft_dispatch,'TPOT_ms':tpot,
        'DONE_offset_s':(done_ns-run['start_mono_ns'])/1e9 if type(done_ns) is int else None,
        'usage_output_tokens':usage.get('output_tokens') if usage else None,
        'dispatch_lag_ms':(dispatch['actual_dispatch_mono_ns']-planned)/1e6 if dispatch else None,
        'issues':sorted(set(issues))}


def population(rows):
    n = len(rows)
    good = sum(row['SLO_good'] for row in rows)
    return {'planned_ID_denominator':n,'offered':sum(r['offered'] for r in rows),'dispatched':sum(r['dispatched'] for r in rows),
        'fixed_output_success':sum(r['fixed_output_success'] for r in rows),'SLO_good':good,
        'SLO_good_fraction_all_planned_IDs':good/n if n else None,
        'offered_TTFT_ms':distribution([r['offered_TTFT_ms'] for r in rows],n),
        'TPOT_ms':distribution([r['TPOT_ms'] for r in rows],n)}


def replay_cell(inputs, split_dir, output, load):
    relative = f'E3/heldout/B1/{split_dir}/o{output}-{load}/service'
    run = inputs.json(relative + '/run.json')
    events = inputs.jsonl(relative + '/events.jsonl')
    mf_relative = f'runtime_inputs/heldout/o{output}/{load}/manifest.json'
    manifest = inputs.json(mf_relative)
    schedule_relative = 'runtime_inputs/' + manifest['schedule_file']
    schedule = inputs.jsonl(schedule_relative)
    issues = []
    if (run.get('phase') != load or run.get('duration_s') != 120 or run.get('primary_start_s') != 20
        or run.get('primary_end_s') != 100 or run.get('drain_s') != 30
        or run.get('arrival_policy') != 'absolute_open_loop' or run.get('max_inflight') != 128
        or run['admission_cutoff_mono_ns']-run['start_mono_ns'] != 120*10**9
        or run['drain_deadline_mono_ns']-run['start_mono_ns'] != 150*10**9):
        issues.append('frozen_client_clock_or_phase_changed')
    for key, path in [('manifest',mf_relative),('schedule',schedule_relative),('entities','runtime_inputs/'+manifest['entities_file']),('client','code/patch/harness/client_v2.py'),('wire','code/patch/harness/wire_v2.py')]:
        digest = sha(inputs.read(path))
        if run.get('source_sha256',{}).get(key) != digest:
            issues.append('run_source_binding_changed:' + key)
    if run.get('events_sha256') != inputs.sources[relative + '/events.jsonl'] or manifest.get('schedule_sha256') != inputs.sources[schedule_relative]:
        issues.append('events_or_schedule_digest_changed')
    if manifest.get('output_tokens') != output or manifest.get('phase') != load or manifest.get('duration_s') != 120:
        issues.append('manifest_phase_or_output_changed')
    if [e.get('record_seq') for e in events] != list(range(len(events))):
        issues.append('journal_sequence_not_contiguous')
    by_request = collections.defaultdict(list)
    for event in events:
        by_request[event.get('request_id')].append(event)
    expected_ids = [row['request_id'] for row in schedule]
    if len(set(expected_ids)) != len(expected_ids) or set(by_request)-set(expected_ids):
        issues.append('duplicate_or_unplanned_request_IDs')
    if [row['index'] for row in schedule] != list(range(len(schedule))) or any(type(row.get('offset_ns')) is not int or not 0 <= row['offset_ns'] < 120*10**9 for row in schedule):
        issues.append('illegal_frozen_schedule')
    rows = [replay_request(row,by_request.get(row['request_id'],[]),run,output) for row in schedule]
    issue_counts = collections.Counter(x for row in rows for x in row['issues'])
    status_counts = collections.Counter(row['terminal_status'] for row in rows)
    error_counts = collections.Counter(row['error_category'] for row in rows if row['error_category'] is not None)
    primary_cohort = [row for row in rows if 20 <= row['planned_offset_s'] < 100]
    strict_cohort = [row for row in primary_cohort if row['fixed_output_success']]
    windows = {}
    for label, start, end in [('full',0,120),('primary',20,100),('drain',120,150)]:
        completed = [row for row in rows if row['fixed_output_success'] and start <= row['DONE_offset_s'] < end]
        windows[label] = {'interval_seconds':[start,end], 'seconds':end-start,
            'fixed_output_SSE_DONE':len(completed),'SSE_rps':len(completed)/(end-start),
            'SLO_good_DONE':sum(row['SLO_good'] for row in completed),
            'SLO_goodput_rps':sum(row['SLO_good'] for row in completed)/(end-start)}
    drain = inputs.json(f'E3/heldout/B1/{split_dir}/drains/o{output}-{load}-service.json')
    observations = drain.get('observations',[])
    drain_times = [row.get('time_ns') for row in observations]
    drain_complete = drain.get('complete') is True and len(observations) >= 2 and all(
        row.get('queues_zero') is True and row.get('light',{}).get('complete') is True and row.get('proxy',{}).get('complete') is True
        for row in observations[-2:])
    if not drain_complete or not all(type(t) is int and run['admission_cutoff_mono_ns'] <= t <= run['drain_deadline_mono_ns'] for t in drain_times):
        issues.append('backend_combined_drain_incomplete_or_outside_deadline')
    if (run.get('planned_count'), run.get('offered_count'), run.get('dispatch_count'), run.get('terminal_count')) != (
        len(rows),sum(row['offered'] for row in rows),sum(row['dispatched'] for row in rows),sum(row['terminal_status']!='MISSING' for row in rows)):
        issues.append('run_count_summary_disagrees_with_raw_journal')
    result = {'split':{'1e3pd':'1:3','2e2pd':'2:2','3e1pd':'3:1'}[split_dir], 'output_tokens':output,'load':load,
        'run_relative':relative,'manifest_sha256':inputs.sources[mf_relative],'schedule_sha256':inputs.sources[schedule_relative],
        'offered_rate_rps':manifest['offered_rate_rps'], 'event_records':len(events),
        'counts':{'planned':len(rows),'offered':sum(r['offered'] for r in rows),'dispatched':sum(r['dispatched'] for r in rows),
            'client_HTTP200_DONE':sum(r['client_HTTP200_DONE'] for r in rows),'application_success':sum(r['application_success'] for r in rows),
            'strict_fixed_output_success':sum(r['fixed_output_success'] for r in rows),'terminal_statuses':dict(status_counts),
            'error_categories':dict(error_counts),'unoffered':sum(not r['offered'] for r in rows)},
        'completion_windows':windows,'full_all_planned_population':population(rows),
        'primary_offer_cohort':population(primary_cohort),'primary_offer_cohort_strict_success_population':population(strict_cohort),
        'dispatch_lag_ms':distribution([r['dispatch_lag_ms'] for r in rows],len(rows)),
        'backend_drain':{'complete_claim':drain.get('complete'),'observations':len(observations),'last_time_offset_s':(drain_times[-1]-run['start_mono_ns'])/1e9 if drain_times else None},
        'client_replay_issues':issues,'request_issue_counts':dict(issue_counts),
        'client_capture_consistent':not issues and not issue_counts,
        'source_native_runtime_scientific_verdict':'INCONCLUSIVE: separate native/source qualification is not replaced by this client arithmetic audit.'}
    return result, rows


def analyze(capture, output):
    capture = Path(capture).resolve(); output = Path(output).resolve()
    if output.is_relative_to(capture) or capture.is_relative_to(output) or output.exists():
        raise ValueError('Fresh output outside raw capture required')
    inputs = Inputs(capture)
    inventory = inputs.json('capture-inventory.json')
    inputs.inventory = {row['path']:row for row in inventory['files']}
    source = inputs.json('source-identity.json'); receipt = inputs.json('submission-receipt.json')
    freeze = inputs.json('code/freeze.json')
    if inputs.sources['code/freeze.json'] != source['freeze_sha256'] or source['public_commit'] != receipt['public_source_commit'] or inventory['source_commit'] != source['public_commit']:
        raise ValueError('Closed/source/freeze receipt disagreement')
    for entry in freeze['files']:
        raw = inputs.read('code/' + entry['path'])
        if sha(raw) != entry['sha256'] or len(raw) != entry['bytes']:
            raise ValueError('Reconstructed frozen CODE differs')
    plan = inputs.json('code/plan/protocol.json')
    inputs.json('code/e3/protocol.json')
    forecast = inputs.json('forecast.json'); marker = inputs.json('forecast-frozen.json'); ack = inputs.json('forecast-publication-ack.json')
    runtime_marker = inputs.json('runtime-inputs-frozen.json'); runtime_ack = inputs.json('runtime-inputs-publication-ack.json')
    runtime_inventory = inputs.json('runtime_inputs/runtime-inputs-manifest.json')
    if marker['forecast_sha256'] != inputs.sources['forecast.json'] or marker['source_freeze_commit']!=source['public_commit'] or any(ack.get(k)!=v for k,v in marker.items()) or marker['heldout_deployments_started']!=0:
        raise ValueError('Frozen forecast/ACK disagreement')
    if runtime_marker['forecast_sha256'] != inputs.sources['forecast.json'] or runtime_marker['runtime_input_inventory_sha256']!=inputs.sources['runtime_inputs/runtime-inputs-manifest.json'] or any(runtime_ack.get(k)!=v for k,v in runtime_marker.items()):
        raise ValueError('Dynamic input/ACK disagreement')
    # Complete generated inputs are captured; hash them without printing prompts/images.
    for row in runtime_inventory['files']:
        raw = inputs.read('runtime_inputs/' + row['path'])
        if sha(raw)!=row['sha256'] or len(raw)!=row['bytes']:
            raise ValueError('Frozen dynamic input leaf differs')
    runtime = inputs.json('qualification/runtime.json')
    source_records = []
    for split_dir, nE in [('1e3pd',1),('2e2pd',2),('3e1pd',3)]:
        base = 'E3/heldout/B1/' + split_dir
        status = inputs.json(base+'/status.json'); q = inputs.json(base+'/source-qualification.json'); cfg = inputs.json(base+'/deployment-config.json')
        issues = []
        if q.get('config_sha256') != inputs.sources[base+'/deployment-config.json'] or q.get('runtime_qualification_sha256') != inputs.sources['qualification/runtime.json']:
            issues.append('source_certificate_file_binding_disagreement')
        if status.get('encoders')!=nE or status.get('pd')!=4-nE or status.get('role_modes')!={'encoder':'on','pd':'off'} or status.get('native_profile_roles')!={'encoder':'on','pd':'off'}:
            issues.append('role_or_native_mode_disagreement')
        if cfg.get('settings') != plan['settings']:
            issues.append('deployment_settings_disagree_with_frozen_plan')
        for role in status.get('roles',[]):
            if role.get('mode') != ('on' if role['role']=='encoder' else 'off') or role.get('native_profile_enabled') is not (role['role']=='encoder'):
                issues.append('role_runtime_native_flag_disagreement')
            if sha(inputs.read(base+'/'+role['config_file'])) != role['config_sha256']:
                issues.append('actual_role_config_hash_disagreement')
        if status.get('execution')!='completed' or any(status.get(k) is not True for k in ['children_reaped','allocated_gpus_idle','ec_directory_removed','metrics_collector_stopped']) or status.get('cleanup_deadline_reached') is not False:
            issues.append('deployment_cleanup_not_complete')
        source_records.append({'split':f'{nE}:{4-nE}','certificate_audit_verdict_claim':q.get('audit_verdict'),
            'deployment_execution':status.get('execution'),'roles':len(status.get('roles',[])),
            'bounded_source_and_cleanup_issues':issues,'full_native_trace_replay':'NOT_PERFORMED'})
    cells, request_rows = [], []
    expected_paths = set()
    for deployment in plan['heldout_deployments']:
        split_dir = deployment['id'].split('/')[-1]
        for wave in deployment['waves']:
            cell, rows = replay_cell(inputs, split_dir, wave['output_tokens'], wave['load'])
            expected_paths.add(cell['run_relative'])
            cells.append(cell)
            request_rows.extend({'split':cell['split'],'output_tokens':cell['output_tokens'],'load':cell['load'],**row} for row in rows)
    if len(cells)!=12 or len(expected_paths)!=12:
        raise ValueError('Frozen plan is not twelve unique E3 service cells')
    groups = []
    tie_order = ['1:3','2:2','3:1']
    for output_tokens in (64,192):
        for load in ('low','high'):
            rows = [c for c in cells if c['output_tokens']==output_tokens and c['load']==load]
            complete = len(rows)==3 and {r['split'] for r in rows}==set(tie_order) and all(r['client_capture_consistent'] for r in rows) and len({r['manifest_sha256'] for r in rows})==1
            rates = {r['split']:r['completion_windows']['primary']['SSE_rps'] for r in rows}
            best = max(rates.values()) if complete else None
            ties = [s for s in tie_order if best is not None and abs(rates[s]-best)<=1e-12]
            frow = next(r for r in forecast['forecasts'] if r['workload']['workload_id']==f'ColdMMMU_o{output_tokens}')
            methods = {}
            for name, method in frow['methods'].items():
                recommended = method.get('conditional_hybrid',{}).get('recommended_split')
                achieved = rates.get(recommended) if complete and recommended in rates else None
                methods[name]={'frozen_recommendation':recommended,'observed_SSE_rps':achieved,
                    'regret_rps':best-achieved if best is not None and achieved is not None else None,
                    'relative_regret':(best-achieved)/best if best is not None and best>0 and achieved is not None else None,
                    'hit_observed_tie':recommended in ties if complete and recommended is not None else None}
            groups.append({'output_tokens':output_tokens,'load':load,'all_three_client_replays_consistent':complete,
                'observed_rates_rps':rates,'best_rps':best,'tied_splits':ties,'fixed_tie_choice':ties[0] if ties else None,
                'methods':methods,'scope':'Conditional descriptive client oracle only; native/source qualification is separate, not a stationary/SLO capacity oracle.'})
    output.mkdir(parents=True, exist_ok=False)
    csv_path = output/'requests.csv'
    fields = list(request_rows[0])
    with csv_path.open('x',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
        for row in request_rows:
            writer.writerow({**row,'issues':'|'.join(row['issues'])})
    source_files = dict(sorted(inputs.sources.items()))
    report = {'schema_version':1,'kind':'E3_closed_raw_independent_client_arithmetic_review',
        'sealed_utc':datetime.now(timezone.utc).isoformat(),'parent_analysis_outputs_read_before_seal':False,
        'scientific_verdict':'INCONCLUSIVE','source_commit':source['public_commit'],'source_freeze_sha256':source['freeze_sha256'],
        'source_CODE_leaves_verified':len(freeze['files']),'source_sha256':source_files,'capture_inventory_issues':inputs.issues,
        'independent_program_sha256':sha(Path(__file__).read_bytes()),'request_csv_sha256':sha(csv_path.read_bytes()),
        'cells':cells,'placement_oracle_groups':groups,'bounded_source_qualification':source_records,
        'scope':['Independent raw client journal arithmetic; no legacy evaluator/reducer imports, fits, gates or coefficients changed.',
            'Compact milestones are observations of the original client, not a second network observer.',
            'Application strict success requires DONE/HTTP200/finish/valid usage and exact64or192 output; chunk counts are not tokens.',
            'All planned IDs remain cohort denominators. Available-only type7 latency distributions disclose missing counts.',
            'Job/deployment completion and source certificates do not establish service/stationary/quality PASS.',
            'Author previously authored the shared client and audit; this is separate arithmetic replay, not external-author certification.']}
    with (output/'raw-review.json').open('x',encoding='utf-8',newline='\n') as stream:
        json.dump(report,stream,indent=2,sort_keys=True,allow_nan=False);stream.write('\n')
    seal={'report_sha256':sha((output/'raw-review.json').read_bytes()),'requests_csv_sha256':report['request_csv_sha256'],
        'program_sha256':report['independent_program_sha256'],'parent_analysis_outputs_read_before_seal':False}
    with (output/'SEALED.json').open('x',encoding='utf-8') as stream:
        json.dump(seal,stream,indent=2,sort_keys=True);stream.write('\n')
    return seal


if __name__ == '__main__':
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--capture',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(analyze(args.capture,args.output)))
