"""Execute the frozen task protocol, retaining every attempted phase and arm."""
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

AUTHORIZED_END = datetime(2026, 12, 4, 4, tzinfo=timezone.utc).timestamp()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    for name in ('root', 'code', 'source'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    prepared_manifest = args.root / 'prepared-manifest.json'
    token = json.loads((args.root / 'EXECUTE').read_text())
    if token['prepared_manifest_sha256'] != digest(prepared_manifest):
        raise ValueError('Execution token references different prepared inputs')
    for row in json.loads(prepared_manifest.read_text())['files']:
        if digest(args.root / 'prepared' / row['path']) != row['sha256']:
            raise ValueError('Prepared input changed after publication')
    protocol = json.loads((args.code / 'plan/protocol.json').read_text())
    runtime = json.loads((args.root / 'private-runtime.json').read_text())
    harness = args.code / 'harness'
    results = args.root / 'results'
    results.mkdir()
    state = {'started_utc': datetime.now(timezone.utc).isoformat(), 'execute_token': token,
             'phase': 'starting', 'attempts': [], 'stopped': False,
             'active_calibration_gpus': 2, 'allocated_gpus': 4}
    current = None
    stop = False

    def save():
        write(results / 'status.json', state)

    def on_signal(number, frame):
        nonlocal stop
        stop = True
        state['stopped'] = True
        state['stop_signal'] = number
        if current is not None and current.poll() is None:
            try:
                os.killpg(current.pid, signal.SIGINT)
            except ProcessLookupError:
                pass
        save()

    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, on_signal)
    allocation_end = min(AUTHORIZED_END - 120, int(os.environ.get('SLURM_JOB_END_TIME', AUTHORIZED_END - 120)))

    def execute(label, command, environment, limit_seconds):
        nonlocal current
        record = {'label': label, 'started_utc': datetime.now(timezone.utc).isoformat(), 'execution': 'running'}
        state['attempts'].append(record)
        save()
        with (results / f'{label}.log').open('wb') as stream:
            current = subprocess.Popen(command, env=environment, stdout=stream, stderr=subprocess.STDOUT,
                                       start_new_session=True)
        deadline = min(time.time() + limit_seconds, allocation_end)
        interrupted = False
        while current.poll() is None:
            if stop or time.time() >= deadline:
                interrupted = True
                try:
                    os.killpg(current.pid, signal.SIGINT)
                except ProcessLookupError:
                    pass
                try:
                    current.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    os.killpg(current.pid, signal.SIGKILL)
                    current.wait()
                break
            time.sleep(1)
        record.update({'finished_utc': datetime.now(timezone.utc).isoformat(),
                       'exit_code': current.returncode,
                       'execution': 'interrupted' if interrupted else ('completed' if current.returncode == 0 else 'failed')})
        current = None
        save()
        if interrupted:
            raise InterruptedError('phase_deadline_or_stop_signal')
        return record['exit_code']

    def check_gpu_cleanup():
        devices = os.environ.get('CUDA_VISIBLE_DEVICES', '')
        if not devices:
            raise ValueError('Missing allocated device identity')
        for _ in range(15):
            query = subprocess.run(['nvidia-smi', '--id=' + devices, '--query-compute-apps=pid',
                                    '--format=csv,noheader,nounits'], capture_output=True, text=True)
            pids = [line.strip() for line in query.stdout.splitlines() if line.strip().isdigit()]
            if query.returncode == 0 and not pids:
                return
            time.sleep(2)
        raise RuntimeError('allocated_gpu_processes_remain_after_phase_cleanup')

    try:
        # The baseline and live-serving overlays are distinct. The P0 overlay
        # can replace profiling without breaking the live scheduler audit import.
        base_environment = dict(os.environ)
        base_environment['PYTHONPATH'] = str(args.root / 'runtime/baseline') + os.pathsep + base_environment.get('PYTHONPATH', '')
        base_environment['CUDA_VISIBLE_DEVICES'] = ','.join(os.environ['CUDA_VISIBLE_DEVICES'].split(',')[:2])
        p0 = harness / 'prospective_extrapolation/prospective.py'
        p0_plan = args.root / 'prepared/extrapolation/protocol.json'
        state['phase'] = 'p0_training'
        save()
        p0_end = min(time.time() + 75 * 60, allocation_end)
        training = results / 'p0-training'
        rc = execute('p0-training', [sys.executable, str(p0), 'run', '--plan', str(p0_plan),
            '--phase', 'training', '--engine-root', str(args.source), '--output', str(training),
            '--base-port', '28200', '--startup-timeout', '600'], base_environment, max(1, p0_end - time.time()))
        check_gpu_cleanup()
        if rc == 0:
            state['phase'] = 'p0_freeze'
            frozen = results / 'p0-freeze/predictors.json'
            rc = execute('p0-freeze', [sys.executable, str(p0), 'freeze', '--plan', str(p0_plan),
                '--capture', str(training), '--output', str(frozen)], base_environment, 180)
            if rc == 0:
                (args.root / 'PREDICTORS_FROZEN').write_text(digest(frozen) + '\n')
                state['phase'] = 'awaiting_predictor_publication'
                save()
                until = min(time.time() + 600, p0_end)
                while not (args.root / 'HELDOUT_EXECUTE').exists() and time.time() < until and not stop:
                    time.sleep(2)
                if (args.root / 'HELDOUT_EXECUTE').exists():
                    heldout_token = json.loads((args.root / 'HELDOUT_EXECUTE').read_text())
                    if heldout_token['predictors_sha256'] != digest(frozen):
                        raise ValueError('Held-out token cites a different predictor')
                    state['heldout_token'] = heldout_token
                    state['phase'] = 'p0_heldout'
                    heldout = results / 'p0-heldout'
                    rc = execute('p0-heldout', [sys.executable, str(p0), 'run', '--plan', str(p0_plan),
                        '--phase', 'heldout', '--frozen', str(frozen), '--engine-root', str(args.source),
                        '--output', str(heldout), '--base-port', '28220', '--startup-timeout', '600'],
                        base_environment, max(1, p0_end - time.time()))
                    check_gpu_cleanup()
                    if rc == 0:
                        execute('p0-score', [sys.executable, str(p0), 'score', '--plan', str(p0_plan),
                            '--frozen', str(frozen), '--capture', str(heldout), '--output', str(results / 'p0-results.json')],
                            base_environment, 180)
                else:
                    state['p0_heldout_disposition'] = 'not_run_predictor_publication_or_budget_limit'
            else:
                state['p0_heldout_disposition'] = 'not_run_training_qualification_failed'
        else:
            state['p0_heldout_disposition'] = 'not_run_training_execution_failed'

        state['phase'] = 'p1_long_serving'
        save()
        live_environment = dict(os.environ)
        live_environment['PYTHONPATH'] = str(args.root / 'runtime/serving') + os.pathsep + live_environment.get('PYTHONPATH', '')
        phase = protocol['long_cold_serving']
        serving_end = min(allocation_end, time.time() + phase['gpu_walltime_budget_minutes'] * 60)
        for pair_index, (seed, order) in enumerate(zip(phase['seeds'], phase['orders']), 1):
            # Reserve the whole pair, independent of outcomes, before starting
            # either arm. Unexpected truncation is retained as incomplete.
            worst_arm = 600 + phase['arrival_seconds'] + phase['maximum_drain_seconds'] + 60
            dispatch_cutoff = datetime(2026, 12, 4, 3, 45, tzinfo=timezone.utc).timestamp()
            pair_dispatch_fit = time.time() + worst_arm + 600 + phase['arrival_seconds'] <= dispatch_cutoff
            if stop or not pair_dispatch_fit or time.time() + 2 * worst_arm > serving_end:
                state['serving_budget_stop_before_pair'] = pair_index
                break
            for encoder in order:
                label = f'p1-pair-{pair_index}-seed-{seed}-{encoder}e'
                output = results / label
                manifest = args.root / f'prepared/serving/seed-{seed}/manifest.json'
                command = [sys.executable, str(harness / 'service_pool.py'), '--source', str(args.source),
                    '--client-script', str(harness / 'prospective_serving/benchmark.py'), '--manifest', str(manifest),
                    '--image-root', runtime['cohort_root'], '--output', str(output),
                    '--revision', protocol['model']['snapshot_revision'], '--encoders', str(encoder), '--pd', str(4 - encoder),
                    '--port', str(29000 + pair_index * 20 + encoder * 5)]
                execute(label, command, live_environment, worst_arm)
                check_gpu_cleanup()
        state['phase'] = 'finished'
    except BaseException as error:
        state['phase'] = 'stopped_or_failed'
        state['error_category'] = type(error).__name__
        raise
    finally:
        state['finished_utc'] = datetime.now(timezone.utc).isoformat()
        save()
        (args.root / 'CAMPAIGN_FINISHED').write_text(state['finished_utc'] + '\n')


if __name__ == '__main__':
    main()
