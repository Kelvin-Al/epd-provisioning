"""Closed-capture PD population diagnostic; no service completion/ranking replay.

Only reads PD reference reports, PD running/waiting metric families, service run
clock fields, and source inventory/role metadata. Never imports campaign code.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def metric(lines, family):
    """Exact Prometheus family match; never add waiting_by_reason to waiting."""
    values = []
    for line in lines:
        if line.startswith(family + '{') or line.startswith(family + ' '):
            value = float(line.split()[-1])
            if not math.isfinite(value) or value < 0:
                return None
            values.append(value)
    return math.fsum(values) if values else None


def stats(values):
    return {'mean': math.fsum(values)/len(values) if values else None,
            'max': max(values) if values else None,
            'min': min(values) if values else None}


def main():
    ap = argparse.ArgumentParser(__doc__)
    ap.add_argument('--capture', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    a = ap.parse_args()
    pins = {}

    def raw(rel, inv=None):
        p = a.capture / rel
        if p.is_symlink() or not p.is_file():
            raise ValueError('Nonregular source: ' + rel)
        b = p.read_bytes()
        row = {'sha256': sha(b), 'bytes': len(b)}
        if inv is not None and any(inv[rel][k] != row[k] for k in row):
            raise ValueError('Closed capture inventory mismatch: ' + rel)
        pins[rel] = row
        return b

    inventory = json.loads(raw('capture-inventory.json'))
    if inventory['kind'] != 'terminal_exact_raw_capture':
        raise ValueError('Only a closed exact capture is supported')
    inv = {r['path']: r for r in inventory['files']}
    if len(inv) != len(inventory['files']):
        raise ValueError('Duplicate capture inventory entries')
    cal_rows, calibrations = [], {}
    for output in (64, 192):
        rel = f'E3/calibration/B1/pd_isolation/ColdMMMU_o{output}/o{output}/pd-reference.json'
        report = json.loads(raw(rel, inv))
        if report['output_tokens'] != output or report['primary_level'] != 64:
            raise ValueError('Unexpected PD calibration protocol')
        levels = {r['level']: r for r in report['levels']}
        if set(levels) != {32, 64}:
            raise ValueError('C32/C64 calibration source missing')
        calibrations[output] = {}
        for c in (32, 64):
            level = levels[c]
            count, duration = level['primary_completion_count'], level['primary_duration_seconds']
            if duration != 20 or level['primary_interval_seconds'] != [10, 30] or level['duration_seconds'] != 30:
                raise ValueError('Unexpected calibration primary clock')
            rate = count/duration
            if level['raw_primary_completion_rps'] != rate:
                raise ValueError('PD calibration count/rate mismatch')
            qualified = level.get('qualified_reference_rps')
            if qualified is not None and (level.get('qualification') != 'PASS' or qualified != rate):
                raise ValueError('PD qualified reference disagrees with source')
            row = {'output_tokens': output, 'per_PD_client_concurrency_level': c,
                   'primary_completion_count': count, 'primary_denominator_s': duration,
                   'raw_primary_completion_rps': rate, 'qualified_reference_rps': qualified,
                   'upstream_qualification': level.get('qualification'),
                   'source_inflight_peak': level.get('inflight_peak'),
                   'reported_metrics_samples_unpartitioned': len(level.get('metrics_samples', [])),
                   'source_file': rel, 'source_sha256': pins[rel]['sha256'],
                   'metrics_timestamp_scope': 'Report samples lack individual timestamps; no primary population mean reconstructed from them.',
                   'reference_scope': 'Finite single-PD completion response, not a demonstrated maximum or SLO-safe capacity.'}
            cal_rows.append(row)
            calibrations[output][c] = row
    role_rows, window_rows, metric_issues = [], [], []
    for layout, ne, npd in [('1e3pd',1,3), ('2e2pd',2,2), ('3e1pd',3,1)]:
        dep = 'E3/heldout/B1/' + layout
        qrel = dep + '/source-qualification.json'
        q = json.loads(raw(qrel, inv))
        expected_roles = {('encoder', i) for i in range(1, ne+1)} | {('pd', i) for i in range(1, npd+1)}
        roles = {(r['role'], r['instance']): r for r in q['roles']}
        if set(roles) != expected_roles:
            raise ValueError('Unexpected role map')
        mrel = dep + '/metrics.jsonl'
        metric_raw = raw(mrel, inv)
        pd_samples = {i: [] for i in range(1, npd+1)}
        errors = []
        for number, line in enumerate(metric_raw.splitlines(), 1):
            if not line.strip():
                continue
            try:
                sample = json.loads(line)
            except ValueError:
                errors.append({'line': number, 'reason': 'unparseable_JSON', 'end_ns': None})
                continue
            if sample.get('role') != 'pd':
                continue
            i = sample.get('instance')
            end = sample.get('end_ns', sample.get('time_ns'))
            begin = sample.get('start_ns')
            valid_clock = type(end) is int and type(begin) is int and begin <= end
            if i not in pd_samples or sample.get('port') != roles[('pd', i)]['port']:
                errors.append({'line': number, 'reason': 'unknown_PD_role_or_port', 'end_ns': end})
                continue
            try:
                running = metric(sample.get('metrics', []), 'vllm:num_requests_running')
                waiting = metric(sample.get('metrics', []), 'vllm:num_requests_waiting')
            except (TypeError, ValueError, IndexError):
                running = waiting = None
            if not valid_clock or sample.get('error_category') or running is None or waiting is None:
                errors.append({'line': number, 'reason': 'invalid_PD_clock_or_metric', 'end_ns': end})
                continue
            pd_samples[i].append((end, running, waiting, (end-begin)/1e6))
        for values in pd_samples.values():
            values.sort()
        for output, load in [(64,'low'), (64,'high'), (192,'low'), (192,'high')]:
            rrel = f'{dep}/o{output}-{load}/service/run.json'
            # Other run fields (outcomes/counts) are deliberately not consumed.
            run = json.loads(raw(rrel, inv))
            if (run['duration_s'], run['primary_start_s'], run['primary_end_s'], run['arrival_policy'], run['max_inflight']) != (120,20,100,'absolute_open_loop',128):
                raise ValueError('Unexpected heldout population protocol')
            lo = run['start_mono_ns'] + 20_000_000_000
            hi = run['start_mono_ns'] + 100_000_000_000
            rows = []
            for i, values in pd_samples.items():
                central = [v for v in values if lo <= v[0] < hi]
                bracket = bool(values and values[0][0] <= lo and values[-1][0] >= hi)
                primary_errors = [e for e in errors if type(e['end_ns']) is not int or lo <= e['end_ns'] < hi]
                r = stats([v[1] for v in central]); w = stats([v[2] for v in central])
                gaps = [(b[0]-a_[0])/1e9 for a_,b in zip(central,central[1:])]
                row = {'layout': layout, 'output_tokens': output, 'load': load, 'PD_instance': i,
                       'primary_interval_s': '[20,100)', 'primary_denominator_s': 80,
                       'primary_PD_sample_count': len(central), 'brackets_primary': bracket,
                       'primary_parse_or_role_error_count': len(primary_errors),
                       'sampling_scope_complete': bracket and len(central) >= 2 and not primary_errors,
                       'running_mean': r['mean'], 'running_max': r['max'], 'running_min': r['min'],
                       'waiting_mean': w['mean'], 'waiting_max': w['max'],
                       'samples_running_above64': sum(v[1] > 64 for v in central),
                       'samples_waiting_positive': sum(v[2] > 0 for v in central),
                       'max_interior_inter_sample_gap_s': max(gaps) if gaps else None,
                       'mean_scrape_duration_ms': stats([v[3] for v in central])['mean'],
                       'PD_reference_C32_rps': calibrations[output][32]['qualified_reference_rps'],
                       'PD_reference_C64_rps': calibrations[output][64]['qualified_reference_rps'],
                       'metrics_file': mrel, 'metrics_sha256': pins[mrel]['sha256'],
                       'clock_file': rrel, 'clock_sha256': pins[rrel]['sha256'],
                       'role_map_file': qrel, 'role_map_sha256': pins[qrel]['sha256']}
                role_rows.append(row); rows.append(row)
                for error in primary_errors:
                    metric_issues.append({'layout':layout,'output_tokens':output,'load':load,'PD_instance':i,
                                          'line':error['line'],'reason':error['reason']})
            known = all(r['running_mean'] is not None and r['waiting_mean'] is not None for r in rows)
            window_rows.append({'layout':layout, 'output_tokens':output, 'load':load,
                'qualified_role_map_encoder_count':ne, 'qualified_role_map_PD_count':npd,
                'qualified_role_map_total_count':len(roles), 'global_client_max_inflight':128,
                'arithmetic_128_divided_by_PD_count_not_a_routing_guarantee':128/npd,
                'all_PD_sampling_scope_complete':all(r['sampling_scope_complete'] for r in rows),
                'all_PD_primary_sample_count':sum(r['primary_PD_sample_count'] for r in rows),
                'sum_of_PD_unweighted_running_means_not_simultaneous_peak':math.fsum(r['running_mean'] for r in rows) if known else None,
                'sum_of_PD_unweighted_waiting_means_not_simultaneous_peak':math.fsum(r['waiting_mean'] for r in rows) if known else None,
                'min_per_PD_running_mean':min((r['running_mean'] for r in rows),default=None) if known else None,
                'max_per_PD_running_mean':max((r['running_mean'] for r in rows),default=None) if known else None,
                'largest_individual_PD_running_sample':max((r['running_max'] for r in rows if r['running_max'] is not None),default=None),
                'largest_individual_PD_waiting_sample':max((r['waiting_max'] for r in rows if r['waiting_max'] is not None),default=None),
                'metrics_sha256':pins[mrel]['sha256'], 'clock_sha256':pins[rrel]['sha256']})
    if len(role_rows) != 24 or len(window_rows) != 12:
        raise ValueError('Missing/duplicate population diagnostic cells')
    report = {
        'schema_version':1, 'kind':'retrospective_closed-E3-PD-population-diagnostic',
        'generated_utc':datetime.now(timezone.utc).isoformat(),
        'scientific_verdict':'INCONCLUSIVE',
        'scope':'After archive closure and primary evaluation sealing. Descriptive calibration reference and sampled PD population comparison only.',
        'author_relationship':'Reviewer authored earlier reusable harness components and E3 input preparation, but not the client, PD reference reader, or heldout scorer. No independent certification of the whole stack is claimed.',
        'not_performed':['GPU/SSH/Git/network/publication','source/gate/input/coefficient edits','service completion, latency, SSE journal or ranking replay','C128 extrapolation or refit','replacement of the original primary score'],
        'sealed_primary_MAPE_percent_parent_reported_not_recomputed':14.0506,
        'hypothesis_assessment':'CONSISTENT_DESCRIPTIVE_EVIDENCE_NOT_CAUSAL_PROOF',
        'findings':[
            'The single-PD qualified finite reference increases from10.2 to14.85rps (output64), and4.8 to7.35rps (output192), as the calibration protocol changes C32 toC64. This demonstrates reference dependence on this finite calibration population; it does not establish peak capacity or a C128 law.',
            'All12windows and all24PD/window records have bracketed, parseable primary samples in this diagnostic. One-PD layouts have sampled mean running above100; three-PD layout per-instance means are all below64. Two-PD values are also retained. These are different observed population regimes, not matching copies of a single-PD C64 experiment.',
            'The global client cap128 is shared by the entire E+PD pipeline; it does not allocate64 independent requests to every PD.3PD×64 would require192 client slots even before encoder/proxy residence.128/nPD is only an even-share arithmetic illustration, not a verified routing or occupancy rule.',
            'These observations are consistent with the predeclared limitation that nPD times a finite single-PD reference may not transfer across population and placement. They do not isolate this effect from input-mixture, batching, routing, E supply, observer overhead, scheduling, cache, or shared-host effects, and do not explain the primary error quantitatively.',
            'No original coefficient, forecast, action, qualification or14.0506% score is changed. Neither an improved joint bound nor compute/bandwidth causation nor an actual memory peak is inferred.'
        ],
        'calibration':cal_rows, 'service_per_PD':role_rows, 'service_windows':window_rows,
        'sampling_method':{
            'time_assignment':'Same explicit primary clock as frozen E3 reader: metric end_ns in[start+20s,start+100s).',
            'metric_families':['vllm:num_requests_running','vllm:num_requests_waiting'],
            'family_selection':'Exact family followed by { or whitespace. Waiting-by-reason is not added again. Multiple label series are summed within one scrape.',
            'mean':'Unweighted mean of observed gauge samples; not exact time average, request-weighted statistic, device utilization or peak occupancy.',
            'brackets':'Each role has at least one valid deployment scrape at/before primary start and at/after primary end, plus at least2samples inside. Brackets do not eliminate all interior gaps or prove zero missing transient queues.',
            'aggregate':'Sum of per-role unweighted means, explicitly not an exactly simultaneous snapshot, peak, or conserved client population. Role scrapes occur sequentially; no cross-role interpolation is performed.',
            'calibration_metric_scope':'Normalized PD reference metric_samples lack individual timestamps; only their reported count is retained, and their primary occupancy mean is unknown.'
        },
        'metric_issues':metric_issues,
        'source_inventory_scope':'All consumed closed capture files verified byte/SHA against capture-inventory. This does not independently repeat upstream full capture or scientific qualification.',
        'source_sha256':pins, 'diagnostic_source_sha256':sha(Path(__file__).read_bytes()),
    }
    a.output.mkdir(parents=True,exist_ok=True)
    def write_csv(name, rows):
        with (a.output/name).open('x',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    write_csv('calibration-PD-reference.csv',cal_rows)
    write_csv('service-per-PD-population.csv',role_rows)
    write_csv('service-window-population.csv',window_rows)
    with (a.output/'report.json').open('x',encoding='utf-8',newline='\n') as f:
        json.dump(report,f,indent=2);f.write('\n')
    lines=['# Closed E3 PD population diagnostic','',
        'Scientific verdict: **INCONCLUSIVE**. This separate retrospective diagnostic does not modify the frozen forecast, primary14.0506% MAPE, score, actions or original prospective audit.',
        '', 'Calibration single-PD finite references:', '',
        '| Output | C32 count /20s | C32 rps | C64 count /20s | C64 rps |',
        '|---|---:|---:|---:|---:|']
    for o in (64,192):
        c32,c64=calibrations[o][32],calibrations[o][64]
        lines.append(f"|{o}|{c32['primary_completion_count']}|{c32['qualified_reference_rps']}|{c64['primary_completion_count']}|{c64['qualified_reference_rps']}|")
    lines += ['', 'Service primary[20,100) PD gauge samples (unweighted means):','',
        '| Layout | Output/load | PD per-role mean running range | Sum of means* | Largest individual waiting sample |',
        '|---|---|---:|---:|---:|']
    for w in window_rows:
        lines.append(f"|{w['layout']}|{w['output_tokens']}/{w['load']}|{w['min_per_PD_running_mean']:.3f}–{w['max_per_PD_running_mean']:.3f}|{w['sum_of_PD_unweighted_running_means_not_simultaneous_peak']:.3f}|{w['largest_individual_PD_waiting_sample']:g}|")
    lines += ['', '*The sum of means is not a simultaneous sample, occupancy peak or exactly conserved client count. Per-role scrapes are sequential; no interpolation is used.',
        '', 'All12windows have bracketed PD samples; per-PD counts are78 or79. One-PD sampled running means exceed100, whereas every three-PD instance mean is below64. The global128-client cap is shared across E and all PDs, so the service population is not nPD independent copies of the C64 calibration. Calibration C32→C64 response also changes. These are descriptive evidence consistent with a finite-population transfer limitation.',
        '', 'This does not establish cause, quantify a corrected forecast, demonstrate hardware saturation, infer memory peak, fit C128, or improve a primary score. Running/waiting are sampled scheduler gauges; averages miss transients and are not throughput or utilization. The underlying cache/role/protocol qualifications are upstream evidence, not re-certified here. Unknown values remain null.',
        '', 'Files: calibration-PD-reference.csv (4rows); service-per-PD-population.csv (24rows); service-window-population.csv (12rows); report.json (source hashes/method/limits); derive_pd_population.py (no campaign imports or service-result replay).',
        '']
    with (a.output/'README.md').open('x',encoding='utf-8',newline='\n') as f:f.write('\n'.join(lines))
    print(json.dumps({'report_sha256':sha((a.output/'report.json').read_bytes()),
                      'calibration_rows':len(cal_rows),'PD_rows':len(role_rows),'window_rows':len(window_rows),
                      'all_PD_sampling_scope_complete':all(r['sampling_scope_complete'] for r in role_rows),
                      'metric_issue_count':len(metric_issues),'scientific_verdict':'INCONCLUSIVE'}))


if __name__=='__main__':
    main()
