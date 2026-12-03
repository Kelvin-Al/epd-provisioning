"""Prepare isolated engine overlays and immutable inputs without running inference."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--code', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    args = parser.parse_args()
    harness = args.code / 'harness'
    sys.path.insert(0, str(harness))
    from cold_instrumentation import instrument
    prepared = args.root / 'prepared'
    prepared.mkdir()
    expected_environment = json.loads((args.code / 'qualification/environment.json').read_text())
    actual_environment = json.loads((args.root / 'runtime-qualification.json').read_text())
    for field in ('model_revision', 'model_manifest', 'source_manifest', 'torch', 'vllm', 'cuda_runtime'):
        if actual_environment[field] != expected_environment[field]:
            raise ValueError('Runtime qualification changed: ' + field)
    if actual_environment['gpu_count'] != 4 or any('H800' not in gpu['name'] for gpu in actual_environment['gpus']):
        raise ValueError('The serving allocation does not have four qualified H800 GPUs')
    shutil.copyfile(args.root / 'runtime-qualification.json', prepared / 'runtime-qualification.json')
    shutil.copyfile(args.root / 'runtime-container.sha256', prepared / 'runtime-container.sha256')
    runtime = args.root / 'runtime'
    runtime.mkdir()
    package = Path(next(iter(importlib.util.find_spec('vllm').submodule_search_locations)))
    for label in ('baseline', 'serving'):
        destination = runtime / label / 'vllm'
        destination.mkdir(parents=True)
        subprocess.run(['cp', '-as', str(package) + '/.', str(destination) + '/'], check=True)
        for path in sorted((args.source / 'overrides/vllm').rglob('*')):
            if '__pycache__' in path.parts:
                continue
            target = destination / path.relative_to(args.source / 'overrides/vllm')
            if path.is_dir():
                if target.is_symlink():
                    raise ValueError('Refuse directory symlink materialization without an explicit source identity')
                target.mkdir(parents=True, exist_ok=True)
            elif path.is_file():
                if not target.parent.resolve().is_relative_to(destination.resolve()):
                    raise ValueError('Overlay directory escaped task-owned root')
                if target.exists() or target.is_symlink():
                    target.unlink()
                shutil.copyfile(path, target)
    instrument(runtime / 'serving')
    old = args.code / 'historical/data/frozen-model.json'
    p0 = harness / 'prospective_extrapolation'
    subprocess.run([sys.executable, str(p0 / 'prospective.py'), 'prepare', '--config', str(p0 / 'config.json'),
        '--old-model', str(old), '--legacy-runner', str(args.source / 'run_epd_superpod.py'),
        '--proxy-source', str(args.source / 'examples/disaggregated/disaggregated_encoder/disagg_epd_proxy.py'),
        '--profile-source', str(args.source / 'overrides/vllm/epd_profiling.py'),
        '--output', str(prepared / 'extrapolation')], check=True)
    cohort_root = args.root.parent / 'epd-mmmu-method-nxZcKS'
    cohort = cohort_root / 'cohort/requests.jsonl'
    protocol = json.loads((args.code / 'plan/protocol.json').read_text())
    if digest(cohort) != protocol['long_cold_serving']['dataset']['cohort_sha256']:
        raise ValueError('Historical cohort bytes differ from the predeclared identity')
    image_hash = hashlib.sha256()
    for line in cohort.read_text().splitlines():
        row = json.loads(line)
        for name in row['image_files']:
            path = (cohort_root / name).resolve()
            if not path.is_relative_to(cohort_root.resolve()):
                raise ValueError('Image path is outside the declared cohort')
            image_hash.update(path.read_bytes())
    if image_hash.hexdigest() != protocol['long_cold_serving']['dataset']['image_bytes_sha256']:
        raise ValueError('Historical cohort image bytes changed')
    environment = json.loads((args.code / 'qualification/environment.json').read_text())
    runtime_identity = hashlib.sha256(json.dumps(environment['source_manifest'], sort_keys=True).encode()).hexdigest()
    subprocess.run([sys.executable, str(harness / 'prospective_serving/benchmark.py'), 'freeze',
        '--cohort', str(cohort), '--image-root', str(cohort_root), '--image-encoding', 'jpeg',
        '--model', protocol['model']['repository'], '--model-revision', protocol['model']['snapshot_revision'],
        '--runtime-revision', 'sha256:' + runtime_identity, '--output', str(prepared / 'serving')], check=True)
    (args.root / 'private-runtime.json').write_text(json.dumps({'cohort_root': str(cohort_root),
                                                              'source': str(args.source)}))
    versions = {name: importlib.metadata.version(name) for name in ('numpy', 'scikit-learn', 'scipy', 'joblib', 'aiohttp', 'Pillow', 'vllm', 'torch')}
    (prepared / 'dependency-versions.json').write_text(json.dumps(versions, indent=2) + '\n')
    files = [{'path': path.relative_to(prepared).as_posix(), 'sha256': digest(path), 'bytes': path.stat().st_size}
             for path in sorted(prepared.rglob('*')) if path.is_file() and '__pycache__' not in path.parts]
    manifest = {'prepared_at_utc': datetime.now(timezone.utc).isoformat(),
                'no_new_inference_executed': True, 'files': files,
                'cohort_sha256': digest(cohort), 'cohort_image_bytes_sha256': image_hash.hexdigest()}
    (args.root / 'prepared-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    (args.root / 'PREPARED').write_text(digest(args.root / 'prepared-manifest.json') + '\n')
    print('Inputs prepared and hashed; waiting for publication authorization token.', flush=True)


if __name__ == '__main__':
    main()
