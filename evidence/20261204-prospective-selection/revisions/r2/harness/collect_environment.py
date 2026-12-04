"""Collect non-identifying runtime metadata and hash actual model bytes."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    args = parser.parse_args()
    import torch
    cache = Path(os.environ['HF_HOME']) / 'hub/models--Qwen--Qwen2.5-VL-3B-Instruct/snapshots'
    snapshots = sorted(p for p in cache.glob('*') if p.is_dir())
    if len(snapshots) != 1:
        raise RuntimeError(f'Expected exactly one local model snapshot; found {len(snapshots)}')
    model = snapshots[0]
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
        'model_repository': 'Qwen/Qwen2.5-VL-3B-Instruct', 'model_revision': model.name,
        'model_manifest': manifest, 'source_manifest': source_manifest,
        'gpu_probe_sum': torch.ones(8, device='cuda').sum().item(),
    }
    args.output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: result[k] for k in ('python', 'torch', 'vllm', 'gpu_count', 'cpu_affinity_count', 'model_revision')}), flush=True)


if __name__ == '__main__':
    main()
