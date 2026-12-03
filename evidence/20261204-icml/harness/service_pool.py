"""Run one frozen long-serving arm with task-owned E/PD workers and audit logs."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def make_proxy(original, destination):
    source = original.read_text(encoding='utf-8')
    anchor = '    mm_items = extract_mm_items(orig_request)\n'
    if source.count(anchor) != 1:
        raise ValueError('Unsupported prepared proxy layout')
    source = source.replace(anchor, anchor +
        '    for _idx, _item in enumerate(mm_items):\n'
        '        _item["uuid"] = hashlib.sha256(f"prospective:{req_id}:{_idx}".encode()).hexdigest()\n', 1)
    compile(source, str(original), 'exec')
    wrapper = f'import sys\nsys.path.insert(0, {str(original.parent)!r})\n__file__ = {str(original)!r}\nexec(compile({source!r}, __file__, "exec"))\n'
    destination.write_text(wrapper, encoding='utf-8')
    return {'source_sha256': hashlib.sha256(original.read_bytes()).hexdigest(),
            'adapted_source_sha256': hashlib.sha256(source.encode()).hexdigest(),
            'wrapper_sha256': hashlib.sha256(destination.read_bytes()).hexdigest()}


def snapshot(port):
    with urlopen(f'http://127.0.0.1:{port}/metrics', timeout=2) as response:
        prefixes = ('vllm:num_requests_running', 'vllm:num_requests_waiting',
                    'vllm:request_success_total', 'vllm:mm_cache_queries_total',
                    'vllm:mm_cache_hits_total', 'vllm:kv_cache_usage_perc', 'vllm:num_preemptions')
        return [line for line in response.read().decode().splitlines() if line.startswith(prefixes)]


def run(args):
    if args.output.exists():
        raise ValueError('Refuse to overwrite any existing arm attempt')
    args.output.mkdir(parents=True)
    cache = args.output / 'ec-cache'
    cache.mkdir()
    processes = []
    status = {'execution': 'starting', 'encoders': args.encoders, 'pd': args.pd,
              'model': args.model, 'pd_kv_cache_bytes': args.kv_bytes,
              'model_revision': args.revision,
              'pd_chunk_tokens': args.chunk, 'max_model_len': args.max_model_len,
              'encoder_max_seqs': 1, 'cpu_affinity_count': len(os.sched_getaffinity(0)),
              'manifest_sha256': hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
              'started_utc': datetime.now(timezone.utc).isoformat()}
    write(args.output / 'runner-status.json', status)
    disk = shutil.disk_usage(args.output)
    write(args.output / 'storage-before.json', {'free_bytes': disk.free, 'total_bytes': disk.total})
    visible = os.environ.get('CUDA_VISIBLE_DEVICES', '').split(',')
    if visible == [''] or len(visible) < args.encoders + args.pd:
        raise ValueError('Require explicitly allocated CUDA_VISIBLE_DEVICES')
    stop = False

    def on_signal(number, frame):
        nonlocal stop
        stop = True
        raise InterruptedError('task_stop_signal')

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, on_signal)

    def start(label, command, environment=None):
        with (args.output / f'{label}.log').open('wb') as log:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                       env=environment, start_new_session=True)
        processes.append(process)
        return process

    def ready(mapping):
        pending = dict(mapping)
        limit = time.monotonic() + args.startup_timeout
        while pending and time.monotonic() < limit:
            for port, process in list(pending.items()):
                if process.poll() is not None:
                    raise RuntimeError('worker_exited_during_startup')
                try:
                    with urlopen(f'http://127.0.0.1:{port}/health', timeout=2):
                        pending.pop(port)
                except (URLError, TimeoutError):
                    pass
            if pending:
                time.sleep(1)
        if pending:
            raise TimeoutError('service_startup_timeout')

    try:
        ports = list(range(args.port + 1, args.port + args.encoders + args.pd + 1))
        status['base_port'] = args.port
        status['worker_roles_by_port'] = {str(port): ('encoder' if index < args.encoders else 'pd')
                                          for index, port in enumerate(ports)}
        workers = {}
        startup_begin = time.monotonic_ns()
        for index, port in enumerate(ports):
            encoder = index < args.encoders
            connector = {'ec_connector': 'ECExampleConnector',
                         'ec_role': 'ec_producer' if encoder else 'ec_consumer',
                         'ec_connector_extra_config': {'shared_storage_path': str(cache)}}
            environment = {**os.environ, 'CUDA_VISIBLE_DEVICES': visible[index]}
            environment.pop('VLLM_EPD_PROFILE_DIR', None)
            environment.pop('VLLM_EPD_PD_DIAGNOSTICS', None)
            if encoder:
                environment['VLLM_MEDIA_LOADING_THREAD_COUNT'] = '1'
                environment['EPD_EC_AUDIT_FILE'] = str(args.output / f'ec-audit-{port}.jsonl')
            command = ['vllm', 'serve', args.model, '--revision', args.revision, '--host', '127.0.0.1', '--port', str(port),
                       '--enforce-eager', '--disable-prefix-caching', '--max-model-len', str(args.max_model_len),
                       '--max-num-seqs', '1' if encoder else '128', '--enable-request-id-headers',
                       '--ec-transfer-config', json.dumps(connector)]
            if encoder:
                command += ['--mm-encoder-only', '--max-num-batched-tokens', '114688', '--renderer-num-workers', '1']
            else:
                command += ['--gpu-memory-utilization', '0.80', '--kv-cache-memory-bytes', str(args.kv_bytes),
                            '--max-num-batched-tokens', str(args.chunk), '--no-async-scheduling']
            workers[port] = start(('encoder' if encoder else 'pd') + f'-{port}', command, environment)
        ready(workers)
        original_proxy = args.source / 'examples/disaggregated/disaggregated_encoder/disagg_epd_proxy.py'
        proxy = args.output / 'cold-proxy.py'
        status['proxy_identity'] = make_proxy(original_proxy, proxy)
        proxy_process = start('proxy', [sys.executable, str(proxy), '--host', '127.0.0.1', '--port', str(args.port),
            '--encode-servers-urls', ','.join(f'http://127.0.0.1:{p}' for p in ports[:args.encoders]),
            '--decode-servers-urls', ','.join(f'http://127.0.0.1:{p}' for p in ports[args.encoders:])])
        ready({args.port: proxy_process})
        status['startup_seconds'] = (time.monotonic_ns() - startup_begin) / 1e9
        status['execution'] = 'measuring'
        write(args.output / 'runner-status.json', status)
        client_output = args.output / 'client'
        client = start('client', [sys.executable, str(args.client_script), 'run',
            '--manifest', str(args.manifest), '--image-root', str(args.image_root),
            '--endpoint', f'http://127.0.0.1:{args.port}/v1/chat/completions',
            '--arm-label', f'{args.encoders}e{args.pd}pd', '--output', str(client_output),
            '--deadline-utc', '2026-12-04T04:00:00Z', '--dispatch-cutoff-utc', '2026-12-04T03:45:00Z'])
        with (args.output / 'metrics.jsonl').open('w', encoding='utf-8') as measurements:
            while client.poll() is None:
                if datetime.now(timezone.utc) >= datetime(2026, 12, 4, 3, 58, tzinfo=timezone.utc):
                    raise TimeoutError('authorization_cleanup_cutoff')
                if proxy_process.poll() is not None:
                    raise RuntimeError('proxy_exited_during_measurement')
                for port, worker in workers.items():
                    if worker.poll() is not None:
                        raise RuntimeError('worker_exited_during_measurement')
                    timestamp = time.monotonic_ns()
                    try:
                        values = snapshot(port)
                        row = {'monotonic_ns': timestamp, 'scrape_end_mono_ns': time.monotonic_ns(),
                               'port': port, 'metrics': values}
                    except (URLError, TimeoutError):
                        row = {'monotonic_ns': timestamp, 'scrape_end_mono_ns': time.monotonic_ns(),
                               'port': port, 'metrics': [], 'error': 'scrape_failed'}
                    measurements.write(json.dumps(row) + '\n')
                measurements.write(json.dumps({'monotonic_ns': time.monotonic_ns(), 'kind': 'host_load',
                                                'load_average': os.getloadavg()}) + '\n')
                measurements.flush()
                time.sleep(1)
        if client.returncode != 0:
            raise RuntimeError('benchmark_client_failed')
        status['execution'] = 'completed'
    except BaseException as error:
        status['execution'] = 'interrupted' if isinstance(error, (InterruptedError, KeyboardInterrupt)) else 'failed'
        status['error_category'] = type(error).__name__
        raise
    finally:
        for process in reversed(processes):
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        limit = time.monotonic() + 15
        for process in reversed(processes):
            try:
                process.wait(timeout=max(0, limit - time.monotonic()))
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
        # A failed API parent can leave its task-owned engine children alive.
        # Kill every process group created above, including exited parents.
        for process in reversed(processes):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        status['finished_utc'] = datetime.now(timezone.utc).isoformat()
        status['children_reaped'] = all(process.poll() is not None for process in processes)
        # This directory was created exclusively for this arm, never an old
        # experiment or caller-supplied EC directory.
        if cache.exists() and not cache.is_symlink() and cache.resolve().parent == args.output.resolve():
            shutil.rmtree(cache)
        status['ec_directory_removed'] = not cache.exists()
        write(args.output / 'runner-status.json', status)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'client-script', 'manifest', 'image-root', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--model', default='Qwen/Qwen2.5-VL-3B-Instruct')
    parser.add_argument('--revision', required=True)
    parser.add_argument('--encoders', type=int, choices=(1, 2), required=True)
    parser.add_argument('--pd', type=int, required=True)
    parser.add_argument('--kv-bytes', type=int, default=1073741824)
    parser.add_argument('--chunk', type=int, default=512)
    parser.add_argument('--max-model-len', type=int, default=8192)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--startup-timeout', type=int, default=600)
    args = parser.parse_args()
    if args.encoders + args.pd != 4:
        parser.error('The frozen long-serving experiment uses exactly four GPUs')
    run(args)
