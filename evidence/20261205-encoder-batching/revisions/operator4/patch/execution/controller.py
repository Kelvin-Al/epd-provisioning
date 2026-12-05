"""One allocation, six prespecified deployments, and a public prediction freeze fence."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as out:
        json.dump(data, out, indent=2, allow_nan=False)
        out.write('\n')
        out.flush()
        os.fsync(out.fileno())


def load(path):
    return json.loads(Path(path).read_bytes())


def epoch(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def deployment_base_port(job_id, deployment_index):
    if type(job_id) is not int or job_id <= 0 or type(deployment_index) is not int or not 0 <= deployment_index < 6:
        raise ValueError('Invalid job or deployment port namespace')
    base = 20000 + (job_id % 150)*60 + deployment_index*8
    require(base + 4 < 32768, 'Deployment ports enter the ephemeral range')
    return base


def probe_deployment_ports(base_port, socket_factory=None):
    require(type(base_port) is int and 1024 <= base_port and base_port + 4 < 32768,
            'Invalid loopback deployment port block')
    factory = socket.socket if socket_factory is None else socket_factory
    probes = []
    try:
        for port in range(base_port, base_port + 5):
            sock = factory(socket.AF_INET, socket.SOCK_STREAM)
            probes.append(sock)  # Also close the socket whose bind fails.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', port))
    finally:
        for sock in probes:
            sock.close()


def progress(root, stage, **fields):
    record = {'stage': stage, 'utc': datetime.now(timezone.utc).isoformat(), **fields}
    target = root / 'progress.json'
    temporary = root / 'progress.next.json'
    temporary.write_text(json.dumps(record, indent=2) + '\n')
    os.replace(temporary, target)
    print(json.dumps(record), flush=True)


def invoke(command, log, timeout, env=None):
    require(timeout > 0, 'No execution time remains')
    with log.open('xb') as stream:
        subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout, check=True, env=env)


def inventory(root, document):
    seen = set()
    for row in document['files']:
        label = row['path']
        path = root / label
        require(label not in seen and not Path(label).is_absolute() and '..' not in Path(label).parts,
                'Unsafe or duplicate frozen path')
        seen.add(label)
        require(path.is_file() and path.resolve().is_relative_to(root.resolve()) and not path.is_symlink(), 'Missing or aliased frozen input')
        require(path.stat().st_size == row['bytes'] and sha(path) == row['sha256'], 'Frozen input changed: ' + label)


def prepare_runtime(root, code, plan, stop_epoch):
    from runtime_adapter import install, SIF_SHA256
    from pool import cpu_partition
    q = root / 'qualification'
    q.mkdir()
    inventory(code, load(code / 'freeze.json'))
    require((root / 'container.sha256').read_text().strip() == SIF_SHA256, 'SIF identity changed')
    cpus = cpu_partition(os.sched_getaffinity(0))
    invoke([sys.executable, '-B', str(code / 'patch/harness/collect_environment.py'), '--source', os.environ['EPD_SOURCE'],
            '--output', str(q / 'environment.json')], q / 'environment.log', min(300, stop_epoch-time.time()))
    actual, expected = load(q / 'environment.json'), load(code / 'plan/expected-environment.json')
    for key in ('model_revision', 'model_manifest', 'source_manifest', 'torch', 'vllm', 'cuda_runtime'):
        require(actual[key] == expected[key], 'Actual runtime differs: ' + key)
    require(actual['gpu_count'] == 4 and actual['cpu_affinity_count'] == 32
            and all('H800' in x['name'] for x in actual['gpus']), 'GPU/CPU allocation differs')
    package = root / 'runtime/selection/vllm'
    manifest = install(Path(os.environ['EPD_CAPTURE_ROOT']), Path(os.environ['EPD_BASE_PACKAGE']),
                       package, code / 'patch/harness/runtime_hook.py')
    os.environ['PYTHONPATH'] = os.pathsep.join((str(package.parent), str(code / 'patch/harness'), str(code / 'validator')))
    # Resolve every patched module in a fresh process, before any server launch.
    check = """import hashlib,importlib.util,json,sys
from pathlib import Path
package=Path(sys.argv[1]);manifest=json.loads(Path(sys.argv[2]).read_bytes())
rows=[]
for row in manifest['files']:
 rel=Path(row['path']).relative_to('vllm');name='vllm.'+'.'.join(rel.with_suffix('').parts)
 spec=importlib.util.find_spec(name)
 if spec is None or spec.origin is None:raise ValueError('Patched module unresolved')
 actual=Path(spec.origin)
 if actual.resolve()!=(package/rel).resolve() or hashlib.sha256(actual.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('Wrong patched module resolution')
 rows.append({'module':name,'sha256':row['sha256'],'resolved_in_task_package':True})
Path(sys.argv[3]).write_text(json.dumps({'modules':rows,'all_verified':True},indent=2)+'\\n')
"""
    invoke([sys.executable, '-B', '-c', check, str(package), str(package.parent / 'selection-patch-manifest.json'),
            str(q / 'module-resolution.json')], q / 'module-resolution.log', min(120, stop_epoch-time.time()))
    result = {'audit_verdict': 'PASS', 'scope': 'Source/runtime capability only', 'cpu_policy': cpus,
              'model_revision': actual['model_revision'], 'environment_sha256': sha(q / 'environment.json'),
              'runtime_manifest_sha256': sha(package.parent / 'selection-patch-manifest.json'),
              'hook_sha256': manifest['runtime_hook_sha256'], 'module_resolution_sha256': sha(q / 'module-resolution.json')}
    dump(q / 'runtime.json', result)
    result['record_sha256'] = sha(q / 'runtime.json')
    return result


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--code', type=Path, required=True)
    args = parser.parse_args()
    root, code = args.root.resolve(), args.code.resolve()
    plan = load(code / 'plan/protocol.json')
    allocation = load(root / 'allocation.json')
    hard_stop = min(epoch(plan['hard_stop_utc']), epoch(allocation['allocation_ends_utc']))
    # Leave the owned pool its full cleanup boundary before scheduler termination.
    scientific_stop = hard_stop - 90
    require(not (root / 'progress.json').exists(), 'Do not resume or overwrite a prior attempt')
    require(time.time() < scientific_stop, 'Allocation has no usable time')
    def stopped(*_):
        raise KeyboardInterrupt('task_stop_signal')
    signal.signal(signal.SIGTERM, stopped)
    signal.signal(signal.SIGINT, stopped)
    progress(root, 'preflight')
    qualification = prepare_runtime(root, code, plan, scientific_stop)
    from pool import Pool, affinity_command
    cpus = qualification['cpu_policy']
    os.sched_setaffinity(0, cpus['server_logical_ids'])
    inputs = code / 'plan/inputs'
    analyzer = code / 'validator/batch_analysis.py'
    completed = []
    freeze_record = None
    try:
        for index, spec in enumerate(plan['deployment_order']):
            if index == 2:
                forecast = root / 'forecast.json'
                invoke([sys.executable, '-B', str(analyzer), 'freeze',
                        '--b1-profile', str(root / 'calibration/B1/backlog-profile.json'),
                        '--b4-profile', str(root / 'calibration/B4/backlog-profile.json'),
                        '--b1-serial', str(root / 'calibration/B1/serial-profile.json'),
                        '--b4-serial', str(root / 'calibration/B4/serial-profile.json'),
                        '--output', str(forecast)], root / 'freeze-analysis.log', 60)
                require(load(forecast).get('qualification') == 'PASS',
                        'Calibration did not qualify; preserve its diagnostics without spending on unqualified held-out claims')
                # The content hash is fixed before any held-out deployment.
                freeze_record = {'forecast_sha256': sha(forecast), 'frozen_utc': datetime.now(timezone.utc).isoformat(),
                                 'heldout_deployments_started': 0, 'source_freeze_commit': load(root / 'source-identity.json')['public_commit']}
                dump(root / 'forecast-frozen.json', freeze_record)
                progress(root, 'awaiting_public_forecast_ack', **freeze_record)
                deadline = min(time.time() + 600, scientific_stop - 2400)
                while not (root / 'forecast-publication-ack.json').exists():
                    require(time.time() < deadline, 'No timely immutable forecast publication; held-out cases remain NOT_RUN')
                    time.sleep(2)
                ack = load(root / 'forecast-publication-ack.json')
                require(ack.get('forecast_sha256') == freeze_record['forecast_sha256']
                        and isinstance(ack.get('public_commit'), str) and len(ack['public_commit']) == 40,
                        'Publication acknowledgement does not bind frozen predictions')
                progress(root, 'forecast_publication_verified', **ack)
            dep = root / spec['id']
            require(time.time() + (660 if spec['kind'] == 'calibration' else 840) < scientific_stop,
                    'Insufficient time for a complete deployment; no shortened window')
            progress(root, 'deployment_start', deployment=spec['id'], B=spec['B'])
            arm_end = min(time.monotonic() + (660 if spec['kind'] == 'calibration' else 840),
                          time.monotonic() + scientific_stop - time.time())
            base_port = deployment_base_port(int(allocation['job_id']), index)
            probe_deployment_ports(base_port)
            phases = ['warm', 'serial', 'backlog'] if spec['kind'] == 'calibration' else ['warm', 'service']
            with Pool(dep, root, code / 'patch', 'e1m4', 'batching-V4096', plan['settings'], cpus,
                      min(time.monotonic() + plan['setup_cap_seconds'], arm_end - 120), arm_end,
                      mode='on', role_modes=plan['instrumentation'], base_port=base_port,
                      encoder_max_seqs=spec['B']) as pool:
                for phase in phases:
                    manifest = inputs / spec['id'] / phase / 'manifest.json'
                    command = [sys.executable, '-B', str(code / 'patch/harness/client_v2.py'), 'run-profile',
                               '--inputs', str(inputs), '--manifest', str(manifest),
                               '--endpoint', f'http://127.0.0.1:{base_port}/v1/chat/completions',
                               '--output', str(dep / phase), '--deployment-id', spec['id'], '--drain', '30',
                               '--deadline-utc', datetime.fromtimestamp(scientific_stop, timezone.utc).isoformat(),
                               '--last-dispatch-utc', datetime.fromtimestamp(scientific_stop - 30, timezone.utc).isoformat(),
                               '--cpu-affinity', ','.join(map(str, cpus['client_logical_ids']))]
                    invoke(affinity_command(code / 'patch', command, cpus['client_logical_ids']), dep / (phase + '-client.log'),
                           min(load(manifest)['duration_s'] + 60, arm_end - time.monotonic() - 60))
                    pool.drain(min(time.monotonic() + 30, arm_end - 60), phase)
                    if phase == 'warm':
                        pool.source_qualification(code / 'patch/harness/client_v2.py', qualification)
            # All servers and metric writers are now closed; source hashes cannot drift.
            for phase in phases:
                if phase == 'warm':
                    continue
                invoke([sys.executable, '-B', str(analyzer), 'analyze', '--deployment', str(dep),
                        '--run-dir', str(dep / phase), '--manifest', str(inputs / spec['id'] / phase / 'manifest.json'),
                        '--inputs', str(inputs), '--output', str(dep / (phase + '-profile.json'))],
                       dep / (phase + '-analysis.log'), 120)
            completed.append(spec['id'])
            progress(root, 'deployment_complete', deployment=spec['id'], completed=completed)
        dump(root / 'controller-final.json', {'execution': 'completed', 'completed': completed,
             'forecast_freeze': freeze_record, 'new_general_service_verdict': 'INCONCLUSIVE'})
        progress(root, 'completed', completed=completed)
    except BaseException as error:
        dump(root / 'controller-final.json', {'execution': 'failed_or_incomplete', 'completed': completed,
             'error_category': type(error).__name__, 'message': str(error), 'new_general_service_verdict': 'INCONCLUSIVE',
             'preserve_all_attempts_and_costs': True})
        progress(root, 'failed_or_incomplete', completed=completed, error_category=type(error).__name__)
        raise


if __name__ == '__main__':
    main()
