"""Check all files bound by the pre-execution freeze commit."""
import hashlib
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    frozen = json.loads((root / 'plan/freeze.json').read_bytes())
    for row in frozen['files']:
        path = root / row['path']
        if not path.resolve().is_relative_to(root) or path.is_symlink():
            raise ValueError('Unsafe frozen path')
        raw = path.read_bytes()
        if len(raw) != row['bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
            raise ValueError('Frozen file mismatch: ' + row['path'])
    print(json.dumps({'frozen_file_consistency': 'PASS', 'files': len(frozen['files']),
                      'scientific_campaign_verdict': 'INCONCLUSIVE'}))


if __name__ == '__main__':
    main()
