"""Read immutable Git objects and verify the three executed source inventories."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument('--repository', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
if args.output.exists():
    raise FileExistsError(args.output)
prefix = 'evidence/20261204-icml/'
freezes = [
    ('original', '3af3f4b2f4cb0418f85304ac9254491be8b8c847', '', 'code-manifest.json'),
    ('followup', '7d08515fa1a1715f8d9ab778d73712437fb4337e', 'followup/controller/', 'code-manifest.json'),
    ('stability', 'f2f44a1b018d6857844649647d048fed78e2c81c', 'stability/controller/', 'code-manifest.json'),
]

def blob(revision, path):
    return subprocess.run(['git', '-C', str(args.repository), 'show', revision + ':' + path],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout

results = []
for name, revision, directory, manifest_name in freezes:
    # SHA values are immutable source provenance, not numerical acceptance gates.
    raw = blob(revision, prefix + directory + manifest_name)
    manifest = json.loads(raw)
    entries = []
    for entry in manifest['files']:
        path = entry['path']
        if Path(path).is_absolute() or '..' in Path(path).parts:
            raise ValueError('Unbounded manifest path')
        content = blob(revision, prefix + directory + path)
        sha = hashlib.sha256(content).hexdigest()
        entries.append({'path': path, 'sha256': sha, 'bytes': len(content),
                        'sha256_matches': sha == entry['sha256'],
                        'size_matches': len(content) == entry['bytes']})
    results.append({'name': name, 'revision': revision,
                    'manifest': directory + manifest_name,
                    'manifest_sha256': hashlib.sha256(raw).hexdigest(),
                    'entry_count': len(entries), 'entries': entries,
                    'all_match': all(x['sha256_matches'] and x['size_matches'] for x in entries)})
result = {'audit': 'immutable_git_source_inventory_replay',
          'scope': 'Git object bytes at declared freezes, independent of working-tree newline conversion or later analysis additions.',
          'all_match': all(x['all_match'] for x in results), 'freezes': results,
          'limits': ['This verifies source inventory integrity, not experimental superiority or runtime execution on its own.',
                     'Compare runtime execution records and spooled Slurm script separately; the main spooled wrapper predates its later template correction.']}
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_bytes((json.dumps(result, indent=2) + '\n').encode())
print(json.dumps({'all_match': result['all_match'],
                  'freezes': [{'name': x['name'], 'entries': x['entry_count'], 'all_match': x['all_match']} for x in results]}))
