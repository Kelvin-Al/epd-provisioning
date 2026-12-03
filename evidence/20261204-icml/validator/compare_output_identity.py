"""Describe joint-success output identity; never infer semantic answer quality."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def load(path):
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    terminal = [row for row in rows if row.get('event') in ('result', 'not_dispatched')]
    result = {row['request_id']: row for row in terminal}
    if len(result) != len(terminal):
        raise ValueError('Duplicate terminal request identities')
    return result


def describe(first, second, primary):
    a = {key: row for key, row in first.items() if not primary or row['in_primary']}
    b = {key: row for key, row in second.items() if not primary or row['in_primary']}
    common = set(a) & set(b)
    jointly_successful = [key for key in sorted(common) if a[key]['status'] == b[key]['status'] == 'success'
                          and a[key].get('finish_reason') in ('stop', 'length')
                          and b[key].get('finish_reason') in ('stop', 'length')]
    if any(a[key]['payload_sha256'] != b[key]['payload_sha256'] for key in common):
        raise ValueError('Paired request payload identity differs')
    hashes = [key for key in jointly_successful if a[key].get('text_sha256') and b[key].get('text_sha256')]
    known = [key for key in jointly_successful if all(type(row.get(field)) is int and row[field] >= 0
             for row in (a[key], b[key]) for field in ('input_tokens', 'output_tokens'))]
    return {'primary_only': primary, 'reference_terminals': len(a), 'comparison_terminals': len(b),
            'same_terminal_request_set': set(a) == set(b), 'common_terminal_ids': len(common),
            'reference_status_counts': dict(Counter(row['status'] for row in a.values())),
            'comparison_status_counts': dict(Counter(row['status'] for row in b.values())),
            'joint_success_count': len(jointly_successful), 'joint_success_with_text_hashes': len(hashes),
            'equal_text_hashes': sum(a[key]['text_sha256'] == b[key]['text_sha256'] for key in hashes),
            'joint_success_with_known_lengths': len(known),
            'equal_input_token_counts': sum(a[key]['input_tokens'] == b[key]['input_tokens'] for key in known),
            'equal_output_token_counts': sum(a[key]['output_tokens'] == b[key]['output_tokens'] for key in known),
            'equal_both_token_counts': sum(all(a[key][field] == b[key][field] for field in ('input_tokens','output_tokens')) for key in known),
            'reference_zero_output_in_known_joint_success': sum(a[key]['output_tokens'] == 0 for key in known),
            'comparison_zero_output_in_known_joint_success': sum(b[key]['output_tokens'] == 0 for key in known)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path, required=True)
    parser.add_argument('--comparison', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists(): raise ValueError('Refuse to overwrite an earlier comparison')
    first, second = load(args.reference), load(args.comparison)
    report = {'schema_version': 1, 'campaign_verdict': 'INCONCLUSIVE',
              'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'reference_events_sha256': hashlib.sha256(args.reference.read_bytes()).hexdigest(),
              'comparison_events_sha256': hashlib.sha256(args.comparison.read_bytes()).hexdigest(),
              'all_arrivals': describe(first, second, False), 'primary_arrivals': describe(first, second, True),
              'limits': ['Exact text and token-count identity are descriptive observations on joint successes only.',
                         'Missing, failed and nonjoint successes remain in the full outcome counts; agreement is not imputed to them.',
                         'This does not score answer correctness, semantic equivalence or quality preservation, and adds no acceptance threshold.']}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report['primary_arrivals']))


if __name__ == '__main__':
    main()
