"""Bound a single owned Slurm allocation and container to the issue-scoped grant."""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

CLOCK_TOLERANCE_SECONDS = 30
TERMINAL_STATES = {'COMPLETED', 'FAILED', 'CANCELLED', 'TIMEOUT', 'OUT_OF_MEMORY',
                   'NODE_FAIL', 'PREEMPTED', 'BOOT_FAIL', 'DEADLINE', 'REVOKED', 'SPECIAL_EXIT'}


def epoch(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return parsed.replace(tzinfo=timezone.utc).timestamp() if parsed.tzinfo is None else parsed.timestamp()


def time_limit_seconds(value):
    if not isinstance(value, str):
        raise ValueError('Missing authoritative TimeLimit')
    match = re.fullmatch(r'(?:(\d+)-)?(\d+):(\d{2}):(\d{2})', value)
    if match is None or int(match[3]) >= 60 or int(match[4]) >= 60:
        raise ValueError('Unsupported authoritative TimeLimit')
    return int(match[1] or 0)*86400 + int(match[2])*3600 + int(match[3])*60 + int(match[4])


def prior_charge(plan):
    if plan.get('module') in ('E2','E3') and (plan.get('prior_ledger_state') != 'RECONCILED_TERMINAL'
            or 'prior_allocations' not in plan):
        raise ValueError('Later stages require an explicitly closed prior allocation ledger')
    records = plan.get('prior_allocations', [])
    if not isinstance(records, list):
        raise ValueError('Prior allocation ledger is not a list')
    charges, seen = [], set()
    for row in records:
        if not isinstance(row, dict) or type(row.get('job_id')) is not int or row['job_id'] <= 0 or row['job_id'] in seen:
            raise ValueError('Invalid or duplicate prior job identity')
        seen.add(row['job_id'])
        elapsed, gpus, charged = row.get('elapsed_seconds'), row.get('gpu_count'), row.get('reserved_gpu_hours')
        if (row.get('state') not in TERMINAL_STATES or type(elapsed) is not int or elapsed < 0
                or type(gpus) is not int or not 0 <= gpus <= 4 or (elapsed > 0 and gpus == 0)
                or type(charged) not in (int, float) or not math.isfinite(charged) or charged < 0
                or not math.isclose(charged, elapsed*gpus/3600, rel_tol=0, abs_tol=1e-12)):
            raise ValueError('Unknown, nonterminal, or inconsistent prior allocation charge')
        charges.append(charged)
    return math.fsum(charges)


def write_admission_probe(root, text, job_id, now):
    fields = dict(x.split('=', 1) for x in text.split() if '=' in x)
    selected = {key: fields.get(key) for key in ('JobId', 'JobState', 'NumNodes', 'NumCPUs',
                                               'AllocTRES', 'StartTime', 'EndTime', 'TimeLimit')}
    with (Path(root) / 'admission-probe.json').open('x', encoding='utf-8') as out:
        json.dump({'schema_version': 1, 'requested_job_id': str(job_id), 'host_epoch': now,
                   'selected_scheduler_fields': selected,
                   'scope': 'Pre-validation operator diagnostic; not allocation or scientific qualification'},
                  out, indent=2, allow_nan=False)
        out.write('\n')
        out.flush()
        os.fsync(out.fileno())


def allocation_record(text, job_id, plan, now):
    fields = dict(x.split('=', 1) for x in text.split() if '=' in x)
    if fields.get('JobId') != str(job_id) or fields.get('JobState') != 'RUNNING':
        raise ValueError('Require the actual running task job')
    if fields.get('NumNodes') != '1' or fields.get('NumCPUs') != '16':
        raise ValueError('Allocation CPU/node count differs')
    allocated = dict(x.split('=', 1) for x in fields.get('AllocTRES', '').split(',') if '=' in x)
    if allocated.get('gres/gpu') != '2':
        raise ValueError('Exactly two allocated GPUs required')
    requested = plan['requested_job_seconds']
    if type(requested) is not int or requested != 900 or time_limit_seconds(fields.get('TimeLimit')) != requested:
        raise ValueError('Authoritative TimeLimit differs from frozen requested seconds')
    start, scheduler_end = epoch(fields['StartTime']), epoch(fields['EndTime'])
    hard_stop = epoch(plan['hard_stop_utc'])
    end = min(scheduler_end, start + requested, hard_stop)
    if type(now) not in (int, float) or not math.isfinite(now):
        raise ValueError('Invalid host clock')
    if start > epoch(plan['latest_full_job_start_utc']):
        raise ValueError('Allocation starts after frozen latest full start')
    if abs((scheduler_end-start)-requested) > CLOCK_TOLERANCE_SECONDS:
        raise ValueError('Scheduler interval differs significantly from authoritative TimeLimit')
    if start > now + CLOCK_TOLERANCE_SECONDS or now >= end or end <= start:
        raise ValueError('Allocation has expired or its start clock is inconsistent')
    previous = prior_charge(plan)
    predecessor = plan['preceding_job']
    if predecessor['gpu_count']!=4 or predecessor['requested_seconds']!=15600 or predecessor['maximum_reserved_gpu_hours']!=15600*4/3600:
        raise ValueError('Predecessor reservation differs')
    previous += 15600*4/3600  # Upper bound, not reported as actual elapsed time.
    budget = plan['max_cumulative_reserved_gpu_hours']
    if type(budget) not in (int, float) or not math.isfinite(budget) or budget != 44:
        raise ValueError('Invalid cumulative Issue7 GPU-hour budget')
    reserved = requested*2/3600
    if previous + reserved > budget:
        raise ValueError('Allocation exceeds full grant budget')
    return {'job_id': int(job_id), 'gpu_count': 2, 'CPU_count': 16,
            'allocation_started_utc': datetime.fromtimestamp(start, timezone.utc).isoformat(),
            'allocation_ends_utc': datetime.fromtimestamp(end, timezone.utc).isoformat(),
            'scheduler_allocation_ends_utc': datetime.fromtimestamp(scheduler_end, timezone.utc).isoformat(),
            'time_limit_seconds': requested, 'clock_tolerance_seconds': CLOCK_TOLERANCE_SECONDS,
            'host_minus_scheduler_start_seconds': now-start,
            'maximum_reserved_gpu_hours': reserved, 'prior_upper_bound_gpu_hours': previous,
            'cumulative_reserved_gpu_hours_upper_bound': previous+reserved,
            'scope': 'Effective end is min(scheduler end,start+TimeLimit,hard stop); no clock tolerance extends it. Prior frozen charges retained; final actual cost follows sacct.'}


def main():
    root = Path(os.environ['EPD_TASK_ROOT'])
    code = root / 'code'
    plan = json.loads((code / 'plan/protocol.json').read_bytes())
    identity=json.loads((root/'source-identity.json').read_bytes())
    freeze=(code/'freeze.json').read_bytes()
    if hashlib.sha256(freeze).hexdigest()!=identity['freeze_sha256']:raise ValueError('Probe freeze identity')
    for _ in range(30):
        if (root/'submission-receipt.json').is_file():break
        time.sleep(.5)
    receipt=json.loads((root/'submission-receipt.json').read_bytes())
    if (receipt['public_source_commit']!=identity['public_commit'] or receipt['afterany_job_id']!=plan['preceding_job']['job_id']
        or str(receipt['job_id'])!=os.environ['SLURM_JOB_ID'] or receipt['gpu_count']!=2 or receipt['requested_seconds']!=900):
        raise ValueError('Probe and dependency identity differ')
    for row in json.loads(freeze)['files']:
        p=code/row['path']
        if p.is_symlink() or not p.resolve().is_relative_to(code.resolve()) or hashlib.sha256(p.read_bytes()).hexdigest()!=row['sha256']:
            raise ValueError('Probe source differs')
    query = subprocess.check_output(['scontrol', 'show', 'job', '-o', os.environ['SLURM_JOB_ID']], text=True)
    observed = time.time()
    write_admission_probe(root, query, os.environ['SLURM_JOB_ID'], observed)
    record = allocation_record(query, os.environ['SLURM_JOB_ID'], plan, observed)
    with (root / 'allocation.json').open('x') as out:
        json.dump(record, out, indent=2)
        out.write('\n')
    stop = min(epoch(record['allocation_ends_utc']), epoch(plan['hard_stop_utc']))
    qualification_limit = min(time.time()+300, stop-120)
    digest = hashlib.sha256()
    with Path(os.environ['EPD_SIF']).open('rb') as stream:
        for block in iter(lambda: stream.read(8*1024*1024), b''):
            if time.time() >= qualification_limit:
                raise TimeoutError('SIF qualification deadline')
            digest.update(block)
    if digest.hexdigest() != '9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0':
        raise ValueError('Container identity changed')
    (root / 'container.sha256').write_text(digest.hexdigest()+'\n')
    sys.path.insert(0, str(code / 'probe/harness'))
    from ownership import process_identity, collect_groups, kill_groups
    env = {**os.environ, 'HF_HOME': os.environ['EPD_HF_CACHE'], 'HF_HUB_OFFLINE': '1',
           'TRANSFORMERS_OFFLINE': '1', 'HF_HUB_DISABLE_TELEMETRY': '1', 'VLLM_NO_USAGE_STATS': '1',
           'VLLM_ENABLE_CUDA_COMPATIBILITY': '0', 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1',
           'PYTHONPATH': os.pathsep.join((str(code / 'probe/harness'), str(code / 'validator'))),
           'XDG_CACHE_HOME': str(root / 'cache'), 'APPTAINER_TMPDIR': str(root / 'tmp'),
           'OMP_NUM_THREADS': '1', 'MKL_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1'}
    (root / 'tmp').mkdir()
    (root / 'cache').mkdir()
    command = ['apptainer', 'exec', '--nv', '--bind', str(root)+':'+str(root)]
    for key in ('EPD_BASE_PACKAGE','EPD_HF_CACHE'):
        value = os.environ[key]
        command += ['--bind', value+':'+value+':ro']
    for key in ('PYTHONPATH', 'HF_HOME', 'HF_HUB_OFFLINE', 'TRANSFORMERS_OFFLINE', 'PYTHONDONTWRITEBYTECODE',
                'VLLM_ENABLE_CUDA_COMPATIBILITY', 'XDG_CACHE_HOME', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS'):
        command += ['--env', key+'='+env[key]]
    cache=Path(os.environ['EPD_HF_CACHE'])
    model=cache/'hub/models--OpenGVLab--InternVL2_5-8B/snapshots/e9e4c0dc1db56bfab10458671519b7fa3dd29463'
    command += [os.environ['EPD_SIF'],'python3','-B',str(code/'probe/iv_probe.py'),
                '--runtime-base',os.environ['EPD_BASE_PACKAGE'],'--model-dir',str(model),
                '--model-manifest',str(code/'plan/iv25-model-manifest.json'),
                '--model-review',str(code/'plan/iv25-static-review.json'),
                '--allocation-record',str(root/'allocation.json'),'--container-sha256-record',str(root/'container.sha256'),
                '--output',str(root/'probe-run'),'--package-manifest-sha256',plan['package_sha256'],
                '--model-manifest-sha256',plan['model_metadata_sha256'],'--model-review-sha256',plan['model_review_sha256'],
                '--deadline-utc',datetime.fromtimestamp(stop-10,timezone.utc).isoformat(),
                '--port',str(20000+int(record['job_id'])%80*128)]
    known, groups, interrupted = {}, set(), False
    def stopping(*_):
        nonlocal interrupted
        interrupted = True
    signal.signal(signal.SIGTERM, stopping)
    signal.signal(signal.SIGINT, stopping)
    reason = 'container_exit'
    with (root / 'container.log').open('xb') as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    known[process.pid] = process_identity(process.pid)['starttime']
    try:
        while process.poll() is None:
            groups.update(collect_groups(os.getpid(), known))
            if interrupted or time.time() >= stop-30:
                reason = 'signal_or_calendar_stop'
                break
            if not (root / 'probe-run/qualification.json').exists() and time.time() >= qualification_limit:
                reason = 'runtime_qualification_timeout'
                break
            time.sleep(.5)
    finally:
        if process.poll() is None:
            groups.update(collect_groups(os.getpid(), known))
            kill_groups(groups, signal.SIGTERM, known)
            try:
                process.wait(timeout=min(75, max(1, stop-time.time()-5)))
            except subprocess.TimeoutExpired:
                groups.update(collect_groups(os.getpid(), known))
                kill_groups(groups, signal.SIGKILL, known)
                process.wait(timeout=3)
        # Reap only birth-matched descendants; other jobs and sessions are never targets.
        groups.update(collect_groups(os.getpid(), known))
        kill_groups(groups, signal.SIGKILL, known)
        with (root / 'host-finished.json').open('x') as out:
            json.dump({'stop_reason': reason, 'container_returncode': process.returncode,
                       'finished_utc': datetime.now(timezone.utc).isoformat(),
                       'known_owned_processes': len(known), 'scientific_verdict': 'INCONCLUSIVE'}, out, indent=2)
            out.write('\n')
    return 0 if process.returncode == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
