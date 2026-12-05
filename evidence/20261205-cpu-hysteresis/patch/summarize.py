"""Summarize every seed, family, cost scenario and initialization without filtering."""
import argparse
import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--results', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    root = args.results
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    if output.resolve() == root.resolve():
        raise ValueError('Keep derived files outside the raw replay inventory')
    buckets = defaultdict(list)
    for path in sorted((root / 'summaries').glob('*.json')):
        record = json.loads(path.read_text())
        for scenario, result in record['scenarios'].items():
            base = result['policies']['no_hysteresis']['net_modeled_volume']
            fixed = result['policies']['fixed_initial']['net_modeled_volume']
            best = result['best_supported_fixed_ex_post_reference']['net_modeled_volume']
            for policy, row in result['policies'].items():
                buckets[record['platform'], record['family'], scenario, policy].append({
                    'seed': record['seed'], 'W': result['W'], 'T': result['T'],
                    'switch_count': row['switch_count'],
                    'ex_post_nonbeneficial_switch_count': row['ex_post_nonbeneficial_switch_count'],
                    'downtime_minutes': row['window_local_downtime_s'] / 60,
                    'net_modeled_volume': row['net_modeled_volume'],
                    'gain_vs_no_hysteresis_pct': 100 * (row['net_modeled_volume'] / base - 1) if base else None,
                    'gain_vs_fixed_initial_pct': 100 * (row['net_modeled_volume'] / fixed - 1) if fixed else None,
                    'gain_vs_best_supported_fixed_pct': 100 * (row['net_modeled_volume'] / best - 1) if best else None,
                })
    rows = []
    metrics = ['switch_count', 'ex_post_nonbeneficial_switch_count', 'downtime_minutes', 'net_modeled_volume',
               'gain_vs_no_hysteresis_pct', 'gain_vs_fixed_initial_pct', 'gain_vs_best_supported_fixed_pct']
    for (platform, family, scenario, policy), values in sorted(buckets.items()):
        if len(values) != 32 or len({x['seed'] for x in values}) != 32:
            raise ValueError('Incomplete or duplicate seed coverage')
        row = dict(platform=platform, family=family, scenario=scenario, policy=policy,
                   seeds=len(values), W=values[0]['W'], T=values[0]['T'])
        for metric in metrics:
            series = [v[metric] for v in values]
            if any(v is None for v in series):
                row[metric + '_mean'] = row[metric + '_min'] = row[metric + '_max'] = None
            else:
                row[metric + '_mean'] = statistics.fmean(series)
                row[metric + '_min'] = min(series)
                row[metric + '_max'] = max(series)
        rows.append(row)
    with (output / 'aggregate.csv').open('x', encoding='utf-8', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    selected = {(r['platform'], r['family'], r['scenario'], r['policy']): r for r in rows}
    text = ['# Offline replay results', '',
            'All values below are modeled window-local completion opportunity, not measured completed requests or SLO gains. '
            'Means and ranges span all 32 synthetic seeds; they are not hardware confidence intervals. '
            'W=7200s and T=450s unless indicated. Downtime is assumed. Main initial splits are 2:2 / 2:6.', '',
            '| Platform / family | Switches no-hyst → Eq.4 | Assumed downtime saved (min) | Eq.4 modeled volume gain vs no-hyst | Eq.4 vs best supported fixed |',
            '| --- | ---: | ---: | ---: | ---: |']
    for p, f in sorted({(r['platform'], r['family']) for r in rows}):
        eq = selected[p, f, 'primary__primary', 'cost_amortized']
        nh = selected[p, f, 'primary__primary', 'no_hysteresis']
        text.append(f"| {p} / {f} | {nh['switch_count_mean']:.2f} → {eq['switch_count_mean']:.2f} | "
                    f"{nh['downtime_minutes_mean']-eq['downtime_minutes_mean']:.2f} | "
                    f"{eq['gain_vs_no_hysteresis_pct_mean']:+.3f}% | {eq['gain_vs_best_supported_fixed_pct_mean']:+.3f}% |")
    text += ['', '## Mirrored initialization (same traces, W/T)', '',
             '| Platform / family | Eq.4 gain vs no-hyst | Eq.4 vs best supported fixed |',
             '| --- | ---: | ---: |']
    for p, f in sorted({(r['platform'], r['family']) for r in rows}):
        eq = selected[p, f, 'primary__mirror', 'cost_amortized']
        text.append(f"| {p} / {f} | {eq['gain_vs_no_hysteresis_pct_mean']:+.3f}% | {eq['gain_vs_best_supported_fixed_pct_mean']:+.3f}% |")
    text += ['', 'Full signed results for all seeds, both initializations, zero cost, W<=T and the W/T grid are in '
             '[aggregate.csv](aggregate.csv) and [summaries/](replay/summaries/). No unfavorable family, seed or sensitivity is removed.', '',
             'The positive boundary case combines restart avoidance with spending more time in the response-favored incumbent; '
             'it does not isolate downtime alone. Mirrored initialization tests this dependence. '
             'The low-arrival case is an arrival-limited fluid assumption, not new low-load measurement. '
             'Persistent traces assume state-informed forecasts. The 8-GPU inputs are reported-only with an assumed common working point.', '',
             'Real-service performance / publication-strength validation: **INCONCLUSIVE**.', '']
    with (output / 'SUMMARY.md').open('x', encoding='utf-8', newline='\n') as out:
        out.write('\n'.join(text))
    print(json.dumps({'aggregate_rows': len(rows), 'all_seed_count': 32}))


if __name__ == '__main__':
    main()
