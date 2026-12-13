"""Collect non-identifying runtime metadata and hash actual model bytes."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess

DEFAULT_MODEL_REPOSITORY = 'Qwen/Qwen2.5-VL-3B-Instruct'
DEFAULT_MODEL_REVISION = '66285546d2b821cf421d4f5eb2576359d3770cd3'


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def resolve_model(cache_home, repository, revision):
    if (not isinstance(repository, str) or re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository) is None
            or any(part in ('.', '..') for part in repository.split('/'))
            or not isinstance(revision, str) or re.fullmatch(r'[0-9a-f]{40}', revision) is None):
        raise ValueError('Require an explicit model repository and immutable snapshot revision')
    cache = Path(cache_home)/'hub'/('models--'+repository.replace('/', '--'))/'snapshots'
    model = cache/revision
    if not model.is_dir():
        raise RuntimeError('Declared model snapshot is unavailable in the selected cache')
    return model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--model-repository', default=DEFAULT_MODEL_REPOSITORY)
    parser.add_argument('--model-revision', default=DEFAULT_MODEL_REVISION)
    args = parser.parse_args()
    import torch
    model = resolve_model(os.environ['HF_HOME'], args.model_repository, args.model_revision)
    manifest = []
    for path in sorted(model.rglob('*')):
        if path.is_file():
            manifest.append({'path': path.relative_to(model).as_posix(), 'bytes': path.stat().st_size,
                             'sha256': digest(path)})
    overlay = args.source / 'overrides/vllm'
    source_manifest = [{'path': p.relative_to(args.source).as_posix(), 'sha256': digest(p)}
                       for p in sorted(overlay.rglob('*')) if p.is_file() and '__pycache__' not in p.parts]
    for name in ('run_epd_superpod.py', 'run_epd_calibration.py', 'summarize_epd_superpod.py'):
        path = args.source / name
        if path.is_file():
            source_manifest.append({'path': name, 'sha256': digest(path)})
    result = {
        'recorded_at_utc': datetime.now(timezone.utc).isoformat(),
        'python': platform.python_version(), 'torch': torch.__version__,
        'vllm': importlib.metadata.version('vllm'), 'cuda_runtime': torch.version.cuda,
        'gpu_count': torch.cuda.device_count(),
        'gpus': [{'logical_id': i, 'name': torch.cuda.get_device_name(i),
                  'memory_bytes': torch.cuda.get_device_properties(i).total_memory,
                  'capability': torch.cuda.get_device_capability(i)} for i in range(torch.cuda.device_count())],
        'cpu_affinity_count': len(os.sched_getaffinity(0)),
        'model_repository': args.model_repository, 'model_revision': model.name,
        'model_manifest': manifest, 'source_manifest': source_manifest,
        'gpu_probe_sum': torch.ones(8, device='cuda').sum().item(),
    }
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('python', 'torch', 'vllm', 'gpu_count', 'cpu_affinity_count', 'model_revision')}), flush=True)


if __name__ == '__main__':
    main()
