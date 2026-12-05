"""Render closed-R3 report values only; no raw run, fitting or evaluator import.

Run: python -B generator.py [--input-root ../r3-final] [--output NEW_DIRECTORY]
CSV empty cells are missing/null values, never imputed zeros.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import platform
import statistics

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

VERSION = 'closed-r3-figures-1.0.0'
PIN = {
    'primary-selection.json': '614267b221223ccfa8e17c9432094c06c7dc7deedb6430e9ef157838e21c6687',
    'diagnostics-and-S2.json': 'e70c3ce851cf6a6d53dd873c844b20b34f875f44a45118d40fb1a0e3ca3f7d55',
}
METHODS = ['components_joint', 'classic_same_information_joint', 'X_only_joint', 'empirical_short_goodput']
LABELS = ['Components', 'Classic\n(same info)', 'X-only', 'Short-probe\nempirical']
COLORS = ['#1768AC', '#D3851E', '#8C5E9E', '#238A74']
WORKLOADS = ['frontend_png_o8', 'decoder_jpeg_o64']
W_LABELS = ['Frontend PNG · output 8', 'Decoder JPEG · output 64']

def require(condition, label):
    if not condition:
        raise ValueError(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    if value is None:
        return ''
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def write_json(path, obj):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def csv_rows(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: canonical(v) for k, v in row.items()} for row in rows)
    # Exact textual round-trip includes null/zero distinction and source refs.
    with path.open(encoding='utf-8', newline='') as stream:
        saved = list(csv.DictReader(stream))
    require(len(saved) == len(rows), 'CSV row count changed')
    for original, copied in zip(rows, saved):
        require(all(copied[k] == canonical(original.get(k)) for k in fields), 'CSV round-trip mismatch')
    return {'rows': len(rows), 'columns': fields, 'exact_roundtrip': True}


def common(source, pointer):
    return {'source_file': source, 'source_sha256': PIN[source], 'source_json_pointer': pointer}


def interval_fields(win, *, qualified, observed=None):
    seconds = win['seconds']
    require(seconds in (180, 300), 'Unexpected completion window duration')
    require(win['interval_s'] == ([60, 240] if seconds == 180 else [0, 300]), 'Unexpected completion clock')
    good = win['SSE_goodput_count']; success = win['SSE_success_count']
    require(type(good) is int and type(success) is int and 0 <= good <= success, 'Invalid count')
    require(math.isclose(win['SSE_goodput_rps'], good / seconds, abs_tol=1e-12), 'Reported rate/count disagreement')
    t = win.get('offered_TTFT_ms', {}); p = win.get('TPOT_ms', {})
    return {
        'completion_interval_start_s': win['interval_s'][0], 'completion_interval_end_s': win['interval_s'][1],
        'completion_denominator_s': seconds,
        'reported_SSE_goodput_count': good, 'reported_SSE_goodput_rps': win['SSE_goodput_rps'],
        'reported_SSE_success_count': success, 'reported_SSE_success_rps': success / seconds,
        'qualified_SSE_goodput_rps': win.get('qualified_SSE_goodput_rps', good / seconds if qualified else None),
        'qualified_SSE_success_rps': win.get('qualified_SSE_success_rps', success / seconds if qualified else None),
        'offered_TTFT_n_successful_DONE_cohort': t.get('n'),
        'offered_TTFT_p50_ms': t.get('p50'), 'offered_TTFT_p95_ms': t.get('p95'),
        'TPOT_n_successful_DONE_cohort': p.get('n'), 'TPOT_p50_ms': p.get('p50'), 'TPOT_p95_ms': p.get('p95'),
        'latency_quantile_method': t.get('quantile_method'),
        'latency_missing_reason': None if t else 'not_in_primary_selection_report; not_recomputed',
        'offered_cohort_source': win.get('offered_cohort'),
        'latency_scope': None if observed is None else observed['latency_scope'],
    }


def collect(primary, extra):
    summary_rows = []; block_rows = []; load_rows = []; window_rows = []; descriptive = {'diagnostic': [], 'S2': []}
    plot_primary = []; plot_s2 = []
    for i, row in enumerate(primary['summaries']):
        out = common('primary-selection.json', f'/summaries/{i}')
        out.update({k: row[k] for k in ['workload_id', 'method', 'planned_validation_blocks', 'complete_oracle_blocks',
                                        'oracle_metric_blocks', 'recommendation_coverage', 'all3_oracle_blocks_complete',
                                        'all3_selected_comparison_blocks_available']})
        out.update({'recommended_config': row['frozen_recommendation'].get('recommended_config'),
                    'recommendation_status': row['frozen_recommendation']['status'],
                    'recommendation_reasons_json': row['frozen_recommendation']['reasons']})
        for name in ['selected_utility_rps', 'baseline_absolute_difference_rps', 'baseline_ratio', 'relative_oracle_regret', 'top1_correct']:
            for key, value in row[name].items(): out[name + '_' + key] = value
        out['source_summary_exact_json'] = row
        summary_rows.append(out)
        values = [b['methods'][row['method']]['selected_utility_rps'] for b in primary['blocks'] if b['workload_id'] == row['workload_id']]
        values = [x for x in values if x is not None]
        s = row['selected_utility_rps']
        require(len(values) == s['n'] and math.isclose(statistics.mean(values), s['mean'], abs_tol=1e-12)
                and min(values) == s['min'] and max(values) == s['max'], 'Primary summary differs from original block values')
        plot_primary.append({**common('primary-selection.json', f'/summaries/{i}/selected_utility_rps'),
                             'workload_id': row['workload_id'], 'method': row['method'], 'recommended_config': out['recommended_config'],
                             **s, 'block_values': values})
    for i, block in enumerate(primary['blocks']):
        for method in METHODS:
            original = block['methods'][method]
            row = {**common('primary-selection.json', f'/blocks/{i}/methods/{method}'), 'workload_id': block['workload_id'],
                   'block': block['block'], 'method': method, **{k: v for k, v in original.items() if k != 'per_load'}}
            block_rows.append(row)
            for load, metrics in original['per_load'].items():
                load_rows.append({**common('primary-selection.json', f'/blocks/{i}/methods/{method}/per_load/{load}'),
                                  'workload_id': block['workload_id'], 'block': block['block'], 'method': method, 'load_id': load,
                                  'recommended_config': original.get('recommended_config'), 'whole_block_oracle_complete': block['oracle_complete'], **metrics})
    for i, arm in enumerate(primary['arms']):
        for interval, win in arm['reported_windows'].items():
            window_rows.append({**common('primary-selection.json', f'/arms/{i}'),
                                **{k: arm[k] for k in ['workload_id', 'block', 'config_id', 'load_id', 'qualified', 'status']},
                                'interval': interval, 'source_arm_primary_utility_rps': arm['utility_rps'],
                                **interval_fields(win, qualified=arm['qualified']),
                                'outcomes_full_arrival_run_plus_drain_json': arm['reported_outcomes'],
                                'unqualified_reason': arm.get('reason'),
                                'dispatch_lag_p50_ms': arm.get('dispatch_lag_ms', {}).get('median'),
                                'dispatch_lag_p95_ms': arm.get('dispatch_lag_ms', {}).get('p95'),
                                'audit_report_sha256': arm.get('audit_sha256')})

    def append_observed(record, pointer, category):
        obs = record['observed']
        for interval, win in obs['windows'].items():
            descriptive[category].append({**common('diagnostics-and-S2.json', pointer),
                **{k: record[k] for k in ['namespace', 'deployment', 'workload_id', 'block', 'config_id', 'load_id', 'mode', 'qualified', 'status']},
                'offered_rate_rps': record['input_identity']['rate_rps'], 'interval': interval,
                **interval_fields(win, qualified=record['qualified'], observed=obs),
                'planned_full_run': obs['planned'], 'offered_full_run': obs['offered'], 'dispatched_full_run': obs['dispatched'],
                'terminals_full_run': obs['terminals'], 'outcomes_full_arrival_run_plus_drain_json': obs['outcomes'],
                'successful_DONE_after_admission_cutoff': obs['successful_DONE_after_admission_cutoff'],
                'upstream_audit_sha256': record.get('audit_sha256', record.get('upstream_audit', {}).get('sha256')),
                'input_identity_json': record['input_identity']})
    for i, pair in enumerate(extra['diagnostic_pairs']):
        for mode in ['off', 'on']:
            for load, record in pair[mode]['windows'].items():
                append_observed(record, f'/diagnostic_pairs/{i}/{mode}/windows/{load}', 'diagnostic')
    secondary = extra['secondary_S2']
    require(secondary['status'] == 'DESCRIPTIVE_COMPLETE' and len(secondary['deployments']) == 4, 'S2 descriptive capture incomplete')
    entities = set()
    for i, dep in enumerate(secondary['deployments']):
        for load, record in dep['windows'].items():
            require(record['qualified'] is True and record['namespace'] == 'secondary-prepared', 'S2 qualification/namespace mismatch')
            require(record['input_identity']['rate_rps'] == secondary['rates_rps_exact'][load], 'S2 rate mismatch')
            entities.add(record['input_identity']['entities'])
            append_observed(record, f'/secondary_S2/deployments/{i}/windows/{load}', 'S2')
            win = record['observed']['windows']['primary']
            plot_s2.append({**common('diagnostics-and-S2.json', f'/secondary_S2/deployments/{i}/windows/{load}/observed/windows/primary'),
                            'block': dep['block'], 'config_id': dep['config_id'], 'load_id': load,
                            'offered_rate_rps': record['input_identity']['rate_rps'], 'goodput_count': win['SSE_goodput_count'],
                            'success_count': win['SSE_success_count'], 'denominator_s': win['seconds'],
                            'goodput_rps': win['SSE_goodput_rps'], 'success_rps': win['SSE_success_count'] / win['seconds']})
    require(len(entities) == 1 and len(plot_s2) == 8, 'S2 source identity/point count mismatch')
    s2_summary = []
    for cfg in ['e2m1', 'e2m4']:
        for load in ['low', 'high']:
            points = [x for x in plot_s2 if x['config_id'] == cfg and x['load_id'] == load]
            require({x['block'] for x in points} == {1, 2}, 'Missing paired S2 block')
            for metric in ['goodput_rps', 'success_rps']:
                values = [x[metric] for x in points]
                s2_summary.append({**common('diagnostics-and-S2.json', '/secondary_S2/deployments'),
                                   'config_id': cfg, 'load_id': load, 'offered_rate_rps': points[0]['offered_rate_rps'],
                                   'metric': metric, 'n_deployment_blocks': 2, 'mean': statistics.mean(values), 'min': min(values), 'max': max(values),
                                   'block1_value': points[0][metric], 'block2_value': points[1][metric], 'unit': 'requests/second',
                                   'aggregation': 'descriptive equal-weight deployment blocks; range, not CI'})
    require(len(summary_rows) == 8 and len(block_rows) == 24 and len(load_rows) == 48 and len(window_rows) == 96,
            'Unexpected original primary dimensions')
    require(sum(not x['qualified'] for x in primary['arms']) == 4 and all(x['utility_rps'] is None for x in primary['arms'] if not x['qualified']),
            'Original unqualified observations were replaced')
    return {'primary_summary.csv': summary_rows, 'primary_method_blocks.csv': block_rows, 'primary_method_loads.csv': load_rows,
            'primary_window_counts.csv': window_rows, 'diagnostic_window_details.csv': descriptive['diagnostic'],
            'S2_window_details.csv': descriptive['S2'], 'S2_metric_summary.csv': s2_summary}, plot_primary, plot_s2


def style():
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11, 'axes.titlesize': 12.5,
                         'axes.labelsize': 11, 'xtick.labelsize': 10, 'ytick.labelsize': 10,
                         'svg.fonttype': 'none', 'svg.hashsalt': VERSION, 'axes.spines.top': False,
                         'axes.spines.right': False, 'axes.axisbelow': True})


def save(fig, output, name):
    fig.savefig(output / (name + '.png'), dpi=300, facecolor='white', metadata={'Software': VERSION})
    fig.savefig(output / (name + '.svg'), facecolor='white', metadata={'Date': None, 'Creator': VERSION})
    plt.close(fig)


def primary_figure(points, output):
    fig, axes = plt.subplots(1, 2, figsize=(12.8, 5.7))
    fig.subplots_adjust(left=.075, right=.985, top=.80, bottom=.34, wspace=.24)
    fig.suptitle('Frozen selection methods: primary observed utility', y=.965, fontsize=16, weight='bold')
    fig.text(.5, .905, 'Components and the classic same-information model make identical recommendations.', ha='center', fontsize=11)
    for ax, workload, title in zip(axes, WORKLOADS, W_LABELS):
        selected = [next(x for x in points if x['workload_id'] == workload and x['method'] == m) for m in METHODS]
        for pos, item in enumerate(selected):
            ax.bar(pos, item['mean'], width=.58, color=COLORS[pos], alpha=.85, edgecolor='white', zorder=2)
            ax.errorbar(pos, item['mean'], yerr=[[item['mean']-item['min']], [item['max']-item['mean']]], fmt='none', ecolor='#202020', capsize=5, lw=1.4, zorder=4)
            values = item['block_values']
            for j, value in enumerate(values):
                ax.scatter(pos + (j - (len(values)-1)/2)*.075, value, s=17, color='#282828', zorder=5)
            ax.text(pos, max(item['max'], item['mean']) + (0.43 if workload == WORKLOADS[0] else .85), f"{item['mean']:.5f}", ha='center', fontsize=10)
        n = selected[0]['n']
        ax.set_title(title + f'\n{n} of 3 deployment blocks available', pad=11)
        ax.set_xticks(range(4), [LABELS[i] + '\n' + selected[i]['recommended_config'] for i in range(4)])
        ax.set_ylim(0, 13.4 if workload == WORKLOADS[0] else 32)
        ax.set_ylabel('Selected utility (SLO-compliant requests/s)')
        ax.grid(axis='y', color='#E2E6EA', lw=.7)
    fig.text(.075, .205, 'Bars: reported mean; whiskers: min–max; dots: deployment blocks. These ranges are not confidence intervals.', fontsize=10.1)
    fig.text(.075, .150, 'Utility = equal-weight mean of low/high goodput. DONE completions in [60,240) s / 180 s; planned-offer TTFT ≤ 2 s and TPOT ≤ 50 ms.', fontsize=9.4)
    fig.text(.075, .099, 'Primary methods are near parity: frontend mean difference 0.00463 requests/s; decoder all-method spread 0.00694 requests/s.', fontsize=9.7)
    fig.text(.075, .048, 'Original primary: 44/48 qualified windows. Decoder block 1 remains incomplete and is not imputed as zero. Scientific verdict: INCONCLUSIVE.', fontsize=9.3)
    save(fig, output, 'figure1_primary_selection')


def secondary_figure(points, output):
    fig, axes = plt.subplots(1, 2, figsize=(12.8, 5.7))
    fig.subplots_adjust(left=.075, right=.985, top=.80, bottom=.285, wspace=.22)
    fig.suptitle('S2 stress arrivals: SLO goodput and raw successful completions', y=.967, fontsize=15, weight='bold')
    fig.text(.5, .907, 'Frontend only · same 32 held-out sources · two reversed paired deployment blocks · two configurations', ha='center', fontsize=10.6)
    cfg_colors = {'e2m1': '#D07924', 'e2m4': '#1768AC'}
    for ax, metric, title in zip(axes, ['goodput_rps', 'success_rps'], ['Strict SLO goodput', 'Raw successful SSE completion rate']):
        for i, load in enumerate(['low', 'high']):
            for cfg, off in [('e2m1', -.14), ('e2m4', .14)]:
                rows = sorted([x for x in points if x['load_id'] == load and x['config_id'] == cfg], key=lambda x: x['block'])
                values = [x[metric] for x in rows]; center = statistics.mean(values); x = i + off
                ax.errorbar(x, center, yerr=[[center-min(values)], [max(values)-center]], fmt='D', color=cfg_colors[cfg], ms=6, capsize=5, lw=1.5, zorder=5, clip_on=False)
                for row, shift, marker in zip(rows, [-.035, .035], ['o', '^']):
                    ax.scatter(x+shift, row[metric], marker=marker, s=40, facecolor='white', edgecolor=cfg_colors[cfg], lw=1.4, zorder=6, clip_on=False)
                ax.text(x, max(values)+.75, f'{center:.3f}', ha='center', color=cfg_colors[cfg], fontsize=10.1)
        ax.set_title(title, pad=12)
        ax.set_xticks([0, 1], ['26.693', '36.703'])
        ax.set_xlim(-.45, 1.45); ax.set_ylim(0, 37)
        ax.set_xlabel('Frozen offered rate (requests/s)')
        ax.set_ylabel('Requests/s')
        ax.grid(axis='y', color='#E2E6EA', lw=.7)
    axes[0].text(.98, .91, 'High-load good completions (b1 / b2):\ne2m1: 0 / 0; e2m4: 13 / 0', transform=axes[0].transAxes, ha='right', va='top', fontsize=9.2,
                 bbox={'facecolor':'white', 'edgecolor':'#D8DDE2', 'boxstyle':'round,pad=.45'})
    handles = [Line2D([], [], marker='D', color=cfg_colors[c], lw=1.3, label=c+' (2E2PD, m='+c[-1]+')') for c in ['e2m1','e2m4']]
    handles += [Line2D([], [], marker=m, color='#62676C', markerfacecolor='white', ls='none', label='Block '+str(i)) for i,m in [(1,'o'),(2,'^')]]
    fig.legend(handles=handles, loc='lower center', bbox_to_anchor=(.53,.158), ncol=4, frameon=False, fontsize=10)
    fig.text(.075,.113, 'Points: original blocks; diamonds/whiskers: mean/min–max (n=2), not CI. No interpolation, speedup ratio, or four-configuration oracle.',fontsize=9.8)
    fig.text(.075,.071, 'DONE completions in [60,240) s / 180 s. Goodput adds planned-offer TTFT ≤ 2 s and TPOT ≤ 50 ms; raw completions do not.',fontsize=9.6)
    fig.text(.075,.029, 'Calibration-informed secondary protocol registered before held-out validation; kept separate from the original primary comparison. No gain PASS.',fontsize=9.5)
    save(fig, output, 'figure2_S2_goodput_and_success')


def verify_saved(output, primary, extra):
    """Re-read exported CSVs and compare values to report records, not tables."""
    def read(name):
        with (output/name).open(encoding='utf-8', newline='') as stream:
            return list(csv.DictReader(stream))
    def equal(actual, expected):
        require(actual == canonical(expected), 'Saved CSV disagrees with report')
    summary = {(x['workload_id'], x['method']):x for x in primary['summaries']}
    for saved in read('primary_summary.csv'):
        original = summary[saved['workload_id'],saved['method']]
        require(json.loads(saved['source_summary_exact_json']) == original, 'Original source summary changed')
        for field in ['selected_utility_rps','relative_oracle_regret','top1_correct','baseline_ratio','baseline_absolute_difference_rps']:
            for key,value in original[field].items():equal(saved[field+'_'+key],value)
    arm = {(x['workload_id'],str(x['block']),x['config_id'],x['load_id']):x for x in primary['arms']}
    null_primary_rows = 0
    for saved in read('primary_window_counts.csv'):
        original = arm[saved['workload_id'],saved['block'],saved['config_id'],saved['load_id']]
        win = original['reported_windows'][saved['interval']]
        for field in ['SSE_goodput_count','SSE_goodput_rps','SSE_success_count']:
            equal(saved['reported_'+field],win[field])
        equal(saved['qualified_SSE_goodput_rps'],win['qualified_SSE_goodput_rps'])
        equal(saved['source_arm_primary_utility_rps'],original['utility_rps'])
        equal(saved['outcomes_full_arrival_run_plus_drain_json'],original['reported_outcomes'])
        require(saved['offered_TTFT_p50_ms']==saved['offered_TTFT_p95_ms']==saved['TPOT_p50_ms']==saved['TPOT_p95_ms']=='', 'Unavailable primary quantiles invented')
        if not original['qualified']:
            null_primary_rows += 1
            require(saved['source_arm_primary_utility_rps']==saved['qualified_SSE_goodput_rps']=='', 'Unqualified primary zero-imputed')
    require(null_primary_rows==8,'Original four unqualified windows not preserved at both intervals')
    s2 = {(str(x['block']),x['config_id'],load):record for x in extra['secondary_S2']['deployments'] for load,record in x['windows'].items()}
    for saved in read('S2_window_details.csv'):
        original=s2[saved['block'],saved['config_id'],saved['load_id']];win=original['observed']['windows'][saved['interval']]
        equal(saved['reported_SSE_goodput_count'],win['SSE_goodput_count'])
        equal(saved['reported_SSE_success_count'],win['SSE_success_count'])
        equal(saved['offered_rate_rps'],original['input_identity']['rate_rps'])
        equal(saved['outcomes_full_arrival_run_plus_drain_json'],original['observed']['outcomes'])
        for source,prefix in [('offered_TTFT_ms','offered_TTFT'),('TPOT_ms','TPOT')]:
            for quantile in ['p50','p95']:equal(saved[prefix+'_'+quantile+'_ms'],win[source][quantile])
    from PIL import Image
    sizes={}
    for name in ['figure1_primary_selection','figure2_S2_goodput_and_success']:
        with Image.open(output/(name+'.png')) as image:
            require(image.size==(3840,1710) and all(abs(x-300)<.01 for x in image.info['dpi']), 'PNG export size/dpi differs')
            sizes[name]={'pixels':list(image.size),'dpi':list(image.info['dpi'])}
        require('<svg' in (output/(name+'.svg')).read_text(encoding='utf-8'), 'SVG missing')
    return {'verification_verdict':'PASS','scientific_campaign_verdict':'INCONCLUSIVE',
            'saved_summary_rows_against_source':8,'saved_primary_interval_rows_against_source':96,
            'saved_S2_interval_rows_against_source':16,'original_unqualified_interval_rows_preserved':8,
            'unavailable_primary_quantiles_remain_empty':True,'true_S2_zero_goodput_preserved':True,
            'source_sha256':PIN,'image_export_checks':sizes,
            'development_correction':'Initial rendering probe assumed audit_sha256 exists on unqualified diagnostic records. Export now reads their existing upstream_audit.sha256; both INCONCLUSIVE records are retained. No report, algorithm or qualification changed.'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--input-root', type=Path, default=Path(__file__).resolve().parent.parent/'r3-final')
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    require(not (output/'artifact-manifest.json').exists() and not any(output.glob('*.csv'))
            and not any(output.glob('figure*.png')) and not any(output.glob('figure*.svg')), 'Output must be fresh')
    docs = {}
    for name, expected in PIN.items():
        raw = (args.input_root/name).read_bytes(); require(sha(raw) == expected, 'Frozen input SHA mismatch: '+name); docs[name] = json.loads(raw)
    require(all(d['scientific_campaign_verdict'] == 'INCONCLUSIVE' for d in docs.values()), 'Input verdict changed')
    tables, primary_points, s2_points = collect(docs['primary-selection.json'], docs['diagnostics-and-S2.json'])
    csv_checks = {name: csv_rows(output/name, rows) for name, rows in tables.items()}
    write_json(output/'plotted-points.json', {'primary': primary_points, 'S2': s2_points, 'units':'requests/second', 'source_sha256':PIN})
    # Re-read points to verify serialization, not just in-memory plotting values.
    saved = json.loads((output/'plotted-points.json').read_bytes())
    require(saved['primary'] == primary_points and saved['S2'] == s2_points, 'Plot-point serialization differs')
    style(); primary_figure(primary_points,output); secondary_figure(s2_points,output)
    readme = '''# Closed R3 figures and data

These figures reproduce the two SHA-pinned final reports only. They do not refit a predictor, rerank configurations, read raw/live experiments, or change qualification. Scientific verdict remains INCONCLUSIVE.

- Figure 1: four frozen methods, equal-weight low/high selected utility, reported mean/min/max and original deployment-block points. Both y axes start at zero. Components and classic have identical recommendations/utility. Frontend n=3; decoder n=2, with original block 1 incomplete.
- Figure 2: independent S2 frontend stress protocol, e2m1/e2m4 only, two reversed deployment blocks at frozen offered rates 26.6933333333/36.7033333333. Strict SLO goodput and raw successful SSE completions are shown separately; high-load near-zero goodput is retained.
- Completion denominators: primary DONE clock [60,240), 180 seconds; full clock [0,300), 300 seconds. Goodput requires planned-offer TTFT <=2000 ms and TPOT <=50 ms. Ranges are descriptive, not confidence intervals. There is no p-value, speedup ratio, interpolated curve or four-configuration S2 oracle.
- CSV missing/null fields are empty, never replaced by zero. True observed zero goodput remains numeric 0. Primary-report latency p50/p95 are absent and explicitly marked not_in_primary_selection_report; no quantiles were reconstructed. Diagnostic/S2 report quantiles are copied with their conditional successful-DONE cohort scope and millisecond units.
- primary_summary.csv preserves source mean/min/max/n, regret, baseline ratios, top1 and coverage. primary_method_blocks.csv and primary_method_loads.csv retain incomplete original block values. primary_window_counts.csv retains all 48 windows at primary/full intervals, including four unqualified high windows and raw reported counts. Diagnostic/S2 CSVs preserve outcomes over full arrival run plus drain separately from completion-window counts.
- Static e1m1 is not plotted as an extra method. Original per-block baseline values/ratios remain in the CSVs; no ratio-of-means baseline was invented.
- generator.py uses only Matplotlib/Python, preserves 300 dpi PNG plus editable-text SVG, and refuses existing generated outputs. Reproduce to a new directory with python -B generator.py --input-root ../r3-final --output NEW_DIRECTORY.

This plotting author also authored parts of the execution harness; this rendering/serialization check is not an independent scientific validation or a gain claim. All source facts are traceable to JSON pointers and input SHA256 in CSVs and artifact-manifest.json. No active R4 data was accessed.
'''
    with (output/'README.md').open('x',encoding='utf-8') as stream:stream.write(readme)
    write_json(output/'verification.json',verify_saved(output,docs['primary-selection.json'],docs['diagnostics-and-S2.json']))
    artifacts = {p.name:{'sha256':sha(p.read_bytes()),'bytes':p.stat().st_size} for p in sorted(output.iterdir()) if p.is_file() and p.name!='artifact-manifest.json'}
    manifest = {'schema_version':1,'generator_version':VERSION,'generator_sha256':sha(Path(__file__).read_bytes()),'input_sha256':PIN,
                'scientific_campaign_verdict':'INCONCLUSIVE','arithmetic_and_serialization_check':'PASS',
                'CSV_checks':csv_checks,'primary_point_count':len(primary_points),'S2_original_point_count':len(s2_points),
                'no_zero_imputation':True,'PNG_dpi':300,'image_formats':['PNG','SVG'],'error_bars':'observed min–max; not CI',
                'environment':{'python':platform.python_version(),'matplotlib':matplotlib.__version__},
                'coverage':docs['primary-selection.json']['coverage'],'artifacts':artifacts,
                'limits':['Report-derived figures only; no scientific re-evaluation or numeric gain PASS.', 'No new native observer or independent hardware run.',
                          'Main decoder n=2/3 remains incomplete; S2 is separate two-configuration evidence.']}
    write_json(output/'artifact-manifest.json',manifest)
    print(json.dumps({'output':str(output),'artifact_manifest_sha256':sha((output/'artifact-manifest.json').read_bytes()),
                      'CSV_rows':{k:v['rows'] for k,v in csv_checks.items()},'scientific_campaign_verdict':'INCONCLUSIVE'}))


if __name__ == '__main__':
    main()
