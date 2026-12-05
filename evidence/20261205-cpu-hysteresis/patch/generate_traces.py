"""Generate every prespecified CPU counterfactual; no serving or GPU access."""
import argparse
import json
import random
from pathlib import Path

SEEDS = list(range(5202601, 5202633))
FAMILIES = {
    'p4': ['boundary_forecast_jitter', 'persistent_state_changes', 'stable_forecasts',
           'low_arrival', 'misleading_forecasts', 'boundary_noise_002', 'boundary_noise_025'],
    'p8': ['boundary_forecast_stress', 'stable_forecasts', 'low_arrival',
           'misleading_forecasts', 'boundary_noise_002', 'boundary_noise_025'],
}


def generate(tables):
    traces = []
    for platform in tables['platforms']:
        name = platform['platform']
        states = {s['state']: s for s in platform['states']}
        default = 'cold' if name == 'p4' else 'reported_single'
        boundary = 2.0 if name == 'p4' else 2.5
        for family in FAMILIES[name]:
            for seed in SEEDS:
                # A fresh equal stream makes cross-family/parameter comparisons paired.
                rng = random.Random(seed)
                windows = []
                for t in range(24):
                    actual = ('cold' if (t // 6) % 2 == 0 else 'mixed') if family == 'persistent_state_changes' else ('low_' + default if family == 'low_arrival' else default)
                    state = states[actual]
                    ratio, mu_pd, lam = state['r_ref'], state['muPD_ref'], state['lambda_actual']
                    jitter = rng.uniform(-0.01, 0.01)
                    if family.startswith('boundary_'):
                        amplitude = 0.02 if family.endswith('_002') else 0.25 if family.endswith('_025') else 0.08
                        ratio = boundary + amplitude * (-1 if t % 2 else 1) + jitter
                    elif family == 'misleading_forecasts':
                        if name == 'p4':
                            ratio, mu_pd = states['mixed']['r_ref'], states['mixed']['muPD_ref']
                        else:
                            ratio = 1.8
                        ratio += jitter
                    elif family == 'low_arrival':
                        ratio = boundary + 0.08 * (-1 if t % 2 else 1) + jitter
                        lam = state['lambda_actual']
                    else:
                        ratio += jitter
                    windows.append({'actual_state': actual, 'lambda_pred': lam,
                                    'r_pred': ratio, 'mu_pd_pred': mu_pd})
                traces.append({'platform': name, 'family': family, 'seed': seed, 'windows': windows})
    return {'schema_version': 1, 'kind': 'frozen_eq4_traces', 'traces': traces,
            'notes': ['Synthetic forecast/stage-state counterfactuals, not measured traffic traces.',
                      'Low-arrival states reuse response upper bounds under an explicit arrival-limited fluid assumption, not a measured low-load response.',
                      'Noise bounds and alternating boundary stress are design assumptions, not estimated errors.',
                      'State-referenced forecasts in persistent traces assume condition knowledge; these are not learned predictions.']}


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--tables', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    tables = json.loads(args.tables.read_text(encoding='utf-8'))
    with args.output.open('x', encoding='utf-8', newline='\n') as out:
        json.dump(generate(tables), out, indent=2, allow_nan=False)
        out.write('\n')


if __name__ == '__main__':
    main()
