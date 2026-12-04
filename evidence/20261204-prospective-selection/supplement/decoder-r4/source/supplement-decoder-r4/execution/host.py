"""One R4 container, new bounded admission, unchanged C1 ownership helpers."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import admission as guard


def stop_reason(now, end, qualification_end, qualified, finished, interrupted):
    if interrupted or now >= end - 30:
        return 'allocation_or_calendar_stop'
    if not qualified and now >= qualification_end:
        return 'preflight_timeout'
    if finished:
        return 'finished_record'
    return None


def main():
    root = Path(os.environ['EPD_CAMPAIGN_ROOT']).resolve()
    code = root / 'code'; output = root / 'execution'
    output.mkdir(exist_ok=True)
    control_sha = os.environ['EPD_R4_CONTROL_SHA']
    control, plan, approval = guard.source_contract(root, code, control_sha)
    guard.require(Path(__file__).resolve() == code / 'supplement-decoder-r4/execution/host.py', 'Executing host is not frozen task source')
    ledger = guard.load(output / 'prior-resource-ledger.json')
    query = subprocess.run(['scontrol', 'show', 'job', '-o', os.environ['SLURM_JOB_ID']],
                           capture_output=True, text=True, check=True, timeout=15)
    allocation = guard.parse_allocation(query.stdout, os.environ['SLURM_JOB_ID'], ledger, plan, time.time())
    guard.require(guard.epoch(approval['approved_utc']) < guard.epoch(allocation['start_utc']), 'Source/input approval did not predate allocation')
    guard.write_atomic(output / 'allocation.json', allocation)
    guard.write_atomic(output / 'allocation-admission.json', {'status': 'ADMITTED', 'scientific_verdict': 'INCONCLUSIVE',
                       'source_control_sha256': control_sha, 'source_approval_sha256': control['approval_sha256'],
                       'prior_ledger_sha256': guard.sha(output / 'prior-resource-ledger.json'), 'allocation': allocation,
                       'selection_depends_on_R3_gain': False})
    deadline = allocation['qualification_deadline_epoch']
    guard.write_atomic(output / 'qualification-deadline.json', {'epoch': deadline, 'start_clock': allocation['start_utc'],
                       'scope': 'Shared600s inclusive source hash/prepare and host-startup preflight; not reset at process entry'})
    # Whole-file SIF hash is charged inside this same original600s phase.
    digest = __import__('hashlib').sha256()
    with Path(os.environ['EPD_SIF']).open('rb') as source:
        for block in iter(lambda: source.read(8 * 1024 * 1024), b''):
            if time.time() >= deadline:
                raise TimeoutError('Shared preflight deadline while hashing SIF')
            digest.update(block)
    policy = guard.load(code / 'plan/campaign-policy.json')
    guard.require(digest.hexdigest() == policy['resources']['container_sha256'], 'Fresh SIF bytes differ')
    (output / 'container.sha256').write_text(digest.hexdigest() + '\n')
    args = ['apptainer', 'exec', '--nv', '--bind', str(root) + ':' + str(root)]
    for name in ('EPD_SOURCE', 'EPD_PRIOR_ROOT', 'EPD_MECHANISM_ROOT', 'EPD_HF_CACHE'):
        path = os.environ[name]; args += ['--bind', path + ':' + path + ':ro']
    (root / 'tmp').mkdir(exist_ok=True)
    environment = {**os.environ, 'HF_HOME': os.environ['EPD_HF_CACHE'], 'HF_HUB_OFFLINE': '1', 'TRANSFORMERS_OFFLINE': '1',
                   'PYTHONDONTWRITEBYTECODE': '1', 'APPTAINER_TMPDIR': str(root / 'tmp'),
                   'PYTHONPATH': os.pathsep.join((str(code / 'supplement-decoder-r4/execution'), str(code / 'harness')))}
    for name in ('PYTHONPATH', 'HF_HOME', 'HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE', 'PYTHONDONTWRITEBYTECODE', 'EPD_R4_CONTROL_SHA'):
        args += ['--env', name + '=' + environment[name]]
    args += [os.environ['EPD_SIF'], 'python3', '-B', str(code / 'supplement-decoder-r4/execution/run_container.py')]
    sys.path.insert(0, str(code / 'harness'))
    from ownership import process_identity, collect_groups, kill_groups
    known, groups = {}, set()
    interrupted = False
    def signal_stop(number, frame):
        nonlocal interrupted
        interrupted = True
    signal.signal(signal.SIGTERM, signal_stop); signal.signal(signal.SIGINT, signal_stop)
    with (output / 'container.log').open('xb') as log:
        process = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, env=environment, start_new_session=True)
    try:
        known[process.pid] = process_identity(process.pid)['starttime']
    except (FileNotFoundError, ProcessLookupError):
        pass
    end = guard.epoch(allocation['end_utc'])
    reason, partitioned = 'container_exit', False
    try:
        while process.poll() is None:
            groups.update(collect_groups(os.getpid(), known))
            current = guard.load(output / 'allocation.json')
            if current.get('source_qualification_passed') is True and not partitioned:
                runtime = guard.load(root / 'qualification/preflight/runtime.json')
                os.sched_setaffinity(0, runtime['cpu_policy']['server_logical_ids']); partitioned = True
            decision = stop_reason(time.time(), end, deadline, current.get('source_qualification_passed') is True,
                                   (output / 'container-finished.json').is_file(), interrupted)
            if decision:
                reason = decision; break
            time.sleep(.2)
    finally:
        groups.update(collect_groups(os.getpid(), known)); kill_groups(groups, signal.SIGTERM, known)
        if process.poll() is None:
            try:
                process.wait(timeout=max(.01, min(20, end - time.time() - 5)))
            except subprocess.TimeoutExpired:
                groups.update(collect_groups(os.getpid(), known)); kill_groups(groups, signal.SIGKILL, known)
                process.wait(timeout=max(.01, min(4, end - time.time())))
        groups.update(collect_groups(os.getpid(), known)); kill_groups(groups, signal.SIGKILL, known)
        guard.write_atomic(output / 'host-finished.json', {'stop_reason': reason, 'container_returncode': process.returncode,
                           'owned_birth_identities': len(known), 'scientific_verdict': 'INCONCLUSIVE'})
    return 0 if process.returncode == 0 or reason == 'finished_record' else 1


if __name__ == '__main__':
    raise SystemExit(main())
