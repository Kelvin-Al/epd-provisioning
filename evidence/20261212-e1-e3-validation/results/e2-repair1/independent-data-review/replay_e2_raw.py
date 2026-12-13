"""E2 repair independent raw replay preparation; stdlib only.

No campaign client/reducer imports. Running the real-data entrypoint requires a
parent-verified sealed archive; do not invoke it against a live task.
"""
import argparse
import collections
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from batch_membership import analyze_batches

EXPECTED_FREEZE='7ebf666f6d16c72e13f20422adf079666fa1452f66adb828d9c560b272cc82c4'
EXPECTED_SOURCE='094eaffb5cfd08de981cea8f5a189b5367a63d0a'
EXPECTED_FORECAST='6f9b46f314166bc4d44fa38ee179bc14900bf5b9473cce537602642e6ef1fd49'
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
    # Closed-loop offered clock is recorded before the C64 slot wait.
    # Unoffered reserved slots have no actual arrival and no SLO denominator.
    planned = offer.get('planned_dispatch_mono_ns') if offer else run['start_mono_ns'] + expected['offset_ns']
    if type(planned) is not int:
        issues.append('offer_planned_clock_missing_or_bad_type')
    rid = expected['request_id']
    for event in (offer, dispatch, result):
        if event is None:
            continue
        if any(event.get(key) != expected[key] for key in ('request_id','entity_id','index','offset_ns','payload_sha256')):
            issues.append('frozen_schedule_identity_changed')
        if offer and event.get('planned_dispatch_mono_ns') != planned:
            issues.append('planned_clock_changed')
    if offer is None and result and result.get('status') != 'not_dispatched_deadline':
        issues.append('unoffered_reserved_slot_has_non_tail_terminal')
    if dispatch is not None and offer is None:
        issues.append('dispatch_without_actual_offer')
    if result is None:
        issues.append('missing_terminal')
    if dispatch:
        if dispatch.get('executed_payload_sha256') != expected['payload_sha256']:
            issues.append('executed_payload_hash_changed')
        if not (type(planned) is int and type(dispatch.get('actual_dispatch_mono_ns')) is int
                and planned <= dispatch['actual_dispatch_mono_ns'] < run['admission_cutoff_mono_ns']):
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
    timestamps_valid = bool(dispatch and type(dispatch.get('actual_dispatch_mono_ns')) is int
        and type(first_ns) is int and type(last_ns) is int and type(done_ns) is int
        and dispatch['actual_dispatch_mono_ns'] <= first_ns <= last_ns <= done_ns)
    if app_success and not timestamps_valid:
        issues.append('application_success_timing_incomplete')
    ttft = (first_ns-planned)/1e6 if type(first_ns) is int and type(planned) is int else None
    ttft_dispatch = (first_ns-dispatch['actual_dispatch_mono_ns'])/1e6 if type(first_ns) is int and dispatch and type(dispatch.get('actual_dispatch_mono_ns')) is int else None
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
    return {'request_id':rid,'index':expected['index'],'planned_offset_s':(planned-run['start_mono_ns'])/1e9 if offer and type(planned) is int else None,
        'offered':offer is not None,'dispatched':dispatch is not None,'terminal_status':terminal_status,
        'error_category':result.get('error') if result else 'missing_terminal',
        'client_HTTP200_DONE':transport_DONE,'application_success':app_success,
        'fixed_output_success':strict,'generation_contract_met':generation_ok,'SLO_good':good,
        'offered_TTFT_ms':ttft,'dispatch_TTFT_ms':ttft_dispatch,'TPOT_ms':tpot,
        'DONE_offset_s':(done_ns-run['start_mono_ns'])/1e9 if type(done_ns) is int else None,
        'usage_output_tokens':usage.get('output_tokens') if usage else None,
        'dispatch_lag_ms':(dispatch['actual_dispatch_mono_ns']-planned)/1e6 if dispatch and type(planned) is int and type(dispatch.get('actual_dispatch_mono_ns')) is int else None,
        'issues':sorted(set(issues))}

def population(rows):
    n = len(rows)
    good = sum(row['SLO_good'] for row in rows)
    return {'offered_ID_denominator':n,'offered':sum(r['offered'] for r in rows),'dispatched':sum(r['dispatched'] for r in rows),
        'fixed_output_success':sum(r['fixed_output_success'] for r in rows),'SLO_good':good,
        'SLO_good_fraction_all_offered_IDs':good/n if n else None,
        'offered_TTFT_ms':distribution([r['offered_TTFT_ms'] for r in rows],n),
        'TPOT_ms':distribution([r['TPOT_ms'] for r in rows],n)}


def replay_journal(schedule, events, run, output_tokens):
    by_request=collections.defaultdict(list);issues=[]
    ids=[row['request_id'] for row in schedule]
    for event in events:by_request[event.get('request_id')].append(event)
    if len(ids)!=len(set(ids)) or set(by_request)-set(ids):issues.append('duplicate_or_unknown_reserved_ID')
    if [e.get('record_seq') for e in events]!=list(range(len(events))):issues.append('noncontiguous_journal_sequence')
    rows=[replay_request(row,by_request.get(row['request_id'],[]),run,output_tokens) for row in schedule]
    offered=[row for row in rows if row['offered']]
    if [row['index'] for row in offered]!=list(range(len(offered))):issues.append('actual_offers_not_reserved_prefix')
    primary=[row for row in offered if type(row['planned_offset_s']) in (int,float) and 15<=row['planned_offset_s']<75]
    windows={}
    for label,a,b in [('full',0,90),('primary',15,75),('drain',90,120)]:
        completed=[row for row in rows if row['fixed_output_success'] and a<=row['DONE_offset_s']<b]
        windows[label]={'interval_seconds':[a,b],'seconds':b-a,'strict_fixed_output_SSE_DONE':len(completed),
            'SSE_rps':len(completed)/(b-a),'SLO_good_DONE':sum(r['SLO_good'] for r in completed),
            'SLO_goodput_rps':sum(r['SLO_good'] for r in completed)/(b-a)}
    if (run.get('arrival_policy')!='closed_loop' or run.get('duration_s')!=90
        or run.get('primary_start_s')!=15 or run.get('primary_end_s')!=75 or run.get('max_inflight')!=64
        or run['admission_cutoff_mono_ns']-run['start_mono_ns']!=90*10**9
        or run['drain_deadline_mono_ns']-run['start_mono_ns']!=120*10**9):issues.append('fixed_E2_C64_or_90_15_75_30_clock_changed')
    if run.get('end_mono_ns',0)<run['admission_cutoff_mono_ns']:issues.append('fixed_window_ended_early')
    if len(offered)==len(schedule) and run.get('end_mono_ns',0)<run['admission_cutoff_mono_ns']:
        issues.append('reserved_buffer_exhausted_before_fixed_window_end')
    statuses=collections.Counter(row['terminal_status'] for row in rows)
    request_issues=collections.Counter(x for row in rows for x in row['issues'])
    expected_counts=(len(schedule),len(offered),sum(r['dispatched'] for r in rows),sum(r['terminal_status']!='MISSING' for r in rows))
    if tuple(run.get(k) for k in ['planned_count','offered_count','dispatch_count','terminal_count'])!=expected_counts:
        issues.append('client_count_summary_disagrees_with_journal')
    result={'counts':{'reserved_slots':len(rows),'actual_offered':len(offered),'dispatched':sum(r['dispatched'] for r in rows),
        'client_HTTP200_DONE':sum(r['client_HTTP200_DONE'] for r in rows),
        'application_success':sum(r['application_success'] for r in rows),
        'strict_fixed_output_success':sum(r['fixed_output_success'] for r in rows),
        'reserved_unoffered_tail':len(rows)-len(offered),'terminal_statuses_all_reserved':dict(statuses),
        'terminal_statuses_actual_offered':dict(collections.Counter(r['terminal_status'] for r in offered)),
        'errors_actual_offered':dict(collections.Counter(r['error_category'] for r in offered if r['error_category'] is not None))},
        'completion_windows':windows,'full_actual_offered_population':population(offered),
        'primary_offer_cohort':population(primary),'primary_offer_strict_success_population':population([r for r in primary if r['fixed_output_success']]),
        'client_replay_issues':issues,'request_issue_counts':dict(request_issues),
        'client_capture_consistent':not issues and not request_issues,
        'cohort_definition':'Actual closed-loop offers with recorded planned-dispatch clock in[15,75). This clock can include C64 slot wait; no independent exogenous arrival process is inferred.'}
    return result,rows


def expected_cells(plan):
    cells=[]
    for deployment in plan['heldout_deployments']:
        B=deployment['id'].split('/')[-2]
        if B not in ('B1','B4'):raise ValueError('Unknown frozen batch mode')
        split={'1e3pd':'1:3','2e2pd':'2:2','3e1pd':'3:1'}[deployment['id'].split('/')[-1]]
        for wave in deployment['waves']:
            if wave['workload_id'] not in ('mixed_resolution_o8','cold_mmmu_o64'):raise ValueError('Unknown workload')
            cells.append({'B':B,'split':split,'maximum':int(B[1:]),'workload':wave['workload_id'],
                'output_tokens':8 if wave['workload_id']=='mixed_resolution_o8' else 64,
                'deployment':deployment['id'],'wave':wave['id'],'manifest':wave['service_manifest']})
    if len(cells)!=12 or len({(c['B'],c['split'],c['workload']) for c in cells})!=12:
        raise ValueError('Expected exactly twelve frozen E2 cells')
    return cells


def load_cell(inputs,cell):
    base=cell['deployment'];relative=base+'/'+cell['wave']+'/service'
    if not (inputs.root/relative/'run.json').is_file() or not (inputs.root/relative/'events.jsonl').is_file():
        attempted=(inputs.root/base/cell['wave']).exists()
        return {**cell,'status':'INCONCLUSIVE' if attempted else 'NOT_RUN','raw_capture_missing':True,
            'client_capture_consistent':False,'reason':'Expected service run/events absent; retain planned cell.'},[]
    run=inputs.json(relative+'/run.json');events=inputs.jsonl(relative+'/events.jsonl')
    manifest_path='code/e2/prepared/'+cell['manifest'];manifest=inputs.json(manifest_path)
    schedule_path='code/e2/prepared/'+manifest['schedule_file'];schedule=inputs.jsonl(schedule_path)
    result,rows=replay_journal(schedule,events,run,cell['output_tokens'])
    issues=result['client_replay_issues']
    for key,path in [('manifest',manifest_path),('schedule',schedule_path),('entities','code/e2/prepared/'+manifest['entities_file']),
                     ('client','code/patch/harness/client_v2.py'),('wire','code/patch/harness/wire_v2.py')]:
        if run.get('source_sha256',{}).get(key)!=sha(inputs.read(path)):issues.append('run_source_SHA_disagreement:'+key)
    if run.get('events_sha256')!=inputs.sources[relative+'/events.jsonl']:issues.append('event_source_SHA_disagreement')
    if manifest.get('schedule_sha256')!=inputs.sources[schedule_path]:issues.append('schedule_manifest_SHA_disagreement')
    if run.get('phase')!='service' or run.get('deployment_id')!=base or run.get('workload_id')!=cell['workload']:
        issues.append('client_phase_deployment_or_workload_disagreement')
    light=[];native=[]
    for path in sorted((inputs.root/base/'traces').glob('encoder-*/*.jsonl')):
        light.extend(inputs.jsonl(path.relative_to(inputs.root).as_posix()))
    for path in sorted((inputs.root/base/'traces').glob('pd-*/*.jsonl')):
        light.extend(row for row in inputs.jsonl(path.relative_to(inputs.root).as_posix()) if row.get('event')=='physical_forward')
    for path in sorted((inputs.root/base/'epd-profile').glob('encoder-*/*.jsonl')):
        native.extend(row for row in inputs.jsonl(path.relative_to(inputs.root).as_posix()) if row.get('stage')=='worker')
    batch=analyze_batches(light,native,offered_ids=[r['request_id'] for r in rows if r['offered']],
        strict_success_ids=[r['request_id'] for r in rows if r['fixed_output_success']],
        start_ns=run['start_mono_ns'],cutoff_ns=run['admission_cutoff_mono_ns'],
        primary_start_ns=run['start_mono_ns']+15*10**9,primary_end_ns=run['start_mono_ns']+75*10**9,
        capture_end_ns=run['end_mono_ns'],maximum=cell['maximum'])
    drain_path=base+'/drains/'+cell['wave']+'-service.json'
    if (inputs.root/drain_path).is_file():
        drain=inputs.json(drain_path);observations=drain.get('observations',[])
        result['backend_drain']={'complete_claim':drain.get('complete'),'observations':len(observations),
            'last_within_combined_deadline':bool(observations and observations[-1].get('time_ns',run['drain_deadline_mono_ns']+1)<=run['drain_deadline_mono_ns'])}
    else:result['backend_drain']={'complete_claim':None,'observations':0,'last_within_combined_deadline':None}
    result['client_capture_consistent']=not issues and not result['request_issue_counts']
    return {**cell,'status':'RAW_REPLAY_AVAILABLE','run_relative':relative,
        'manifest_sha256':inputs.sources[manifest_path],**result,'batch':batch,
        'native_source_qualification_scope':'Observed physical/GPU/worker consistency only; cache/source/runtime completeness remains separately audited, never replaced by client arithmetic.'},rows


def oracles(cells,forecast):
    groups=[];tie_order=['1:3','2:2','3:1']
    for B in ('B1','B4'):
        for workload in ('mixed_resolution_o8','cold_mmmu_o64'):
            rows=[r for r in cells if r['B']==B and r['workload']==workload]
            complete=len(rows)==3 and all(r.get('client_capture_consistent') for r in rows) and len({r.get('manifest_sha256') for r in rows})==1
            rates={r['split']:r['completion_windows']['primary']['SSE_rps'] for r in rows if r.get('completion_windows')}
            best=max(rates.values()) if complete else None
            ties=[s for s in tie_order if best is not None and abs(rates[s]-best)<=1e-12]
            methods={};frow=next((x for x in forecast['forecasts'] if x['B']==B and x['workload']['workload_id']==workload),None)
            if frow:
                for name,m in frow['methods'].items():
                    action=m.get('conditional_hybrid',{}).get('recommended_split')
                    achieved=rates.get(action) if complete and action in rates else None
                    methods[name]={'frozen_recommendation':action,'selected_observed_SSE_rps':achieved,
                        'relative_regret':(best-achieved)/best if best is not None and best>0 and achieved is not None else None,
                        'regret_rps':best-achieved if best is not None and achieved is not None else None,
                        'hit_observed_best':action in ties if complete and action is not None else None}
            groups.append({'B':B,'workload':workload,'complete_three_split_client_replays':complete,'rates_rps':rates,
                'best_rps':best,'tied_splits':ties,'fixed_tie_choice':ties[0] if ties else None,'methods':methods,
                'scope':'Descriptive finite-C64 client-response comparison conditional on separately valid native/source qualification, not a physical/quality/SLO capacity oracle.'})
    return groups


def bounded_source_records(inputs,plan):
    records=[]
    runtime_sha=sha(inputs.read('qualification/runtime.json')) if (inputs.root/'qualification/runtime.json').is_file() else None
    for deployment in plan['heldout_deployments']:
        base=deployment['id'];maximum=int(base.split('/')[-2][1:]);nE={'1e3pd':1,'2e2pd':2,'3e1pd':3}[base.split('/')[-1]]
        names=[base+'/'+name for name in ['status.json','source-qualification.json','deployment-config.json']]
        if not all((inputs.root/name).is_file() for name in names):
            records.append({'deployment':base,'issues':['missing_closed_source_or_status_record']});continue
        status,q,cfg=map(inputs.json,names);issues=[]
        if (status.get('encoders')!=nE or status.get('pd')!=4-nE or status.get('encoder_max_seqs')!=maximum
            or cfg.get('encoder_max_seqs')!=maximum or cfg.get('settings')!=plan['settings']):issues.append('layout_B_or_settings_disagree')
        if q.get('config_sha256')!=inputs.sources[names[2]] or q.get('runtime_qualification_sha256')!=runtime_sha:
            issues.append('source_certificate_file_binding_disagrees')
        if status.get('native_profile_roles')!={'encoder':'on','pd':'off'} or status.get('role_modes')!={'encoder':'on','pd':'off'}:
            issues.append('native_or_selection_role_modes_disagree')
        for role in status.get('roles',[]):
            if role.get('native_profile_enabled') is not (role.get('role')=='encoder'):
                issues.append('role_native_flag_disagrees')
            file=base+'/'+role['config_file']
            if sha(inputs.read(file))!=role.get('config_sha256'):issues.append('role_config_SHA_disagrees')
        if status.get('execution')!='completed' or any(status.get(k) is not True for k in ['children_reaped','allocated_gpus_idle','ec_directory_removed','metrics_collector_stopped']) or status.get('cleanup_deadline_reached') is not False:
            issues.append('deployment_execution_or_cleanup_incomplete')
        records.append({'deployment':base,'B':maximum,'encoder_roles':nE,'PD_roles':4-nE,
            'certificate_verdict_claim':q.get('audit_verdict'),'execution':status.get('execution'),
            'issues':issues,'scope':'Bounded source/config/role/closure checks; certificate claims do not replace full native/cache audit.'})
    return records


def analyze_closed(capture,output,verified_closed_archive_sha256):
    capture=Path(capture).resolve();output=Path(output).resolve()
    if not isinstance(verified_closed_archive_sha256,str) or len(verified_closed_archive_sha256)!=64 or any(c not in '0123456789abcdef' for c in verified_closed_archive_sha256):
        raise ValueError('Explicit parent-verified closed archive SHA required')
    if output.exists() or output.is_relative_to(capture) or capture.is_relative_to(output):raise ValueError('Fresh output outside capture required')
    # Closure/source proof is checked before any heldout raw files are opened.
    for label in ['capture-inventory.json','host-finished.json','source-identity.json','submission-receipt.json','code/freeze.json']:
        if not (capture/label).is_file():raise ValueError('Not a parent-verified closed capture')
    inputs=Inputs(capture);inventory=inputs.json('capture-inventory.json');inputs.inventory={r['path']:r for r in inventory['files']}
    host=inputs.json('host-finished.json')
    if type(host.get('container_returncode')) is not int or not host.get('finished_utc'):raise ValueError('Host closure still unknown')
    source=inputs.json('source-identity.json');receipt=inputs.json('submission-receipt.json');freeze=inputs.json('code/freeze.json')
    if source.get('public_commit')!=EXPECTED_SOURCE or receipt.get('public_source_commit')!=EXPECTED_SOURCE or source.get('freeze_sha256')!=EXPECTED_FREEZE or inputs.sources['code/freeze.json']!=EXPECTED_FREEZE:
        raise ValueError('Exact repair source/freeze disagreement')
    for row in freeze['files']:
        raw=inputs.read('code/'+row['path'])
        if len(raw)!=row['bytes'] or sha(raw)!=row['sha256']:raise ValueError('Frozen CODE differs')
    plan=inputs.json('code/plan/protocol.json');cells_spec=expected_cells(plan)
    forecast=inputs.json('forecast.json');marker=inputs.json('forecast-frozen.json');ack=inputs.json('forecast-publication-ack.json')
    if inputs.sources['forecast.json']!=EXPECTED_FORECAST or marker.get('forecast_sha256')!=EXPECTED_FORECAST or marker.get('source_freeze_commit')!=EXPECTED_SOURCE or marker.get('heldout_deployments_started')!=0 or any(ack.get(k)!=v for k,v in marker.items()):
        raise ValueError('Pre-heldout frozen forecast/ACK changed')
    source_records=bounded_source_records(inputs,plan)
    cells=[];all_rows=[]
    for spec in cells_spec:
        result,rows=load_cell(inputs,spec);cells.append(result)
        all_rows.extend({'B':spec['B'],'split':spec['split'],'workload':spec['workload'],**row} for row in rows)
    output.mkdir(parents=True,exist_ok=False)
    csv_path=output/'requests.csv'
    if all_rows:
        with csv_path.open('x',encoding='utf-8',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=list(all_rows[0]));writer.writeheader()
            for row in all_rows:writer.writerow({**row,'issues':'|'.join(row['issues'])})
    named=forecast.get('named_estimators',{})
    named_oracles={name:oracles(cells,value) for name,value in named.items() if isinstance(value,dict) and 'forecasts' in value}
    report={'schema_version':1,'kind':'E2_repair_independent_closed_raw_replay','sealed_utc':datetime.now(timezone.utc).isoformat(),
        'scientific_verdict':'INCONCLUSIVE','parent_analysis_outputs_read_before_seal':False,
        'parent_verified_archive_SHA_supplied_not_rehashed_by_this_program':verified_closed_archive_sha256,
        'source_commit':EXPECTED_SOURCE,'CODE_freeze_sha256':EXPECTED_FREEZE,'forecast_sha256':EXPECTED_FORECAST,
        'CODE_listed_leaves_verified':len(freeze['files']),'bounded_source_records':source_records,
        'source_sha256':dict(sorted(inputs.sources.items())),'capture_inventory_issues':inputs.issues,
        'program_sha256':sha(Path(__file__).read_bytes()),'batch_program_sha256':sha(Path(__file__).with_name('batch_membership.py').read_bytes()),
        'cells':cells,'primary_forecast_oracles':oracles(cells,forecast),'named_preheldout_forecast_oracles':named_oracles,
        'counts_semantics':'Closed-loop reserved tail is separate. All actually offered primary IDs remain SLO denominator; no request pseudo-replication or exogenous arrival claim.',
        'source_qualification_scope':'Source-bound CODE/inputs/journals and observed physical batches; not full cache/native source revalidation or service/quality PASS.',
        'author_relationship':'Author also authored shared client/audit slices; separate raw arithmetic replay is not external-author scientific certification.'}
    with (output/'raw-review.json').open('x',encoding='utf-8',newline='\n') as stream:json.dump(report,stream,indent=2,sort_keys=True,allow_nan=False);stream.write('\n')
    seal={'report_sha256':sha((output/'raw-review.json').read_bytes()),'program_sha256':report['program_sha256'],
        'batch_program_sha256':report['batch_program_sha256'],'requests_csv_sha256':sha(csv_path.read_bytes()) if csv_path.is_file() else None,
        'parent_analysis_outputs_read_before_seal':False}
    with (output/'SEALED.json').open('x',encoding='utf-8') as stream:json.dump(seal,stream,indent=2,sort_keys=True);stream.write('\n')
    return seal


if __name__=='__main__':
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--capture',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--verified-closed-archive-sha256',required=True,
        help='Parent-supplied archive identity after exact closure/byte verification; not permission to read a live task')
    args=parser.parse_args();print(json.dumps(analyze_closed(**vars(args))))
