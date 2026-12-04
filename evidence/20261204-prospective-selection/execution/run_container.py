"""Fresh qualification, bounded driver, and final integrity in the actual SIF."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
import tempfile


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(8*1024*1024), b''): h.update(block)
    return h.hexdigest()


def write_record(path, value):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as stream:
        json.dump(value,stream,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno());temporary=stream.name
    os.replace(temporary,path)


def main():
    root = Path(os.environ['EPD_CAMPAIGN_ROOT']); code = root / 'code'
    sys.path.insert(0, str(code / 'harness'))
    from ownership import process_identity, collect_groups, kill_groups
    from qualification import verify_inventory
    from resource_guard import epoch
    config = json.loads((code / 'execution/frozen-identities.json').read_bytes())
    authority = json.loads((code / 'plan/authority.json').read_bytes())
    allocation_path = root / 'execution/allocation.json'
    allocation = json.loads(allocation_path.read_bytes()); hard_end = epoch(allocation['end_utc'])
    known = {}; groups = set()
    def command(args, timeout):
        process = subprocess.Popen([sys.executable, '-B', *map(str, args)], start_new_session=True)
        known[process.pid] = process_identity(process.pid)['starttime']
        stop = min(time.time() + timeout, hard_end - 10)
        try:
            while process.poll() is None:
                groups.update(collect_groups(os.getpid(), known))
                if time.time() >= stop: raise TimeoutError('Absolute owned-phase deadline')
                time.sleep(.1)
            if process.returncode: raise subprocess.CalledProcessError(process.returncode, str(args[0]))
        finally:
            if process.poll() is None:
                groups.update(collect_groups(os.getpid(), known)); kill_groups(groups, signal.SIGTERM, known)
                try: process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    groups.update(collect_groups(os.getpid(), known)); kill_groups(groups, signal.SIGKILL, known)
                    process.wait(timeout=3)
    failed = None
    try:
        preflight_deadline=json.loads((root/'execution/qualification-deadline.json').read_bytes())['epoch']
        if time.time()>=preflight_deadline:raise TimeoutError('Shared preflight budget exhausted')
        command([code/'harness/qualification.py', 'prepare', '--root',root,'--code-root',code,
                 '--epd-source',os.environ['EPD_SOURCE'], '--base-package',Path(os.environ['EPD_MECHANISM_ROOT'])/'runtime/native/vllm',
                 '--code-manifest',code/'freeze-manifest.json','--code-manifest-sha256',config['code_manifest_sha256'],
                 '--container-sha256-file',root/'execution/container.sha256'],preflight_deadline-time.time())
        runtime = root/'qualification/preflight/runtime.json'
        runtime_record=json.loads(runtime.read_bytes())
        if runtime_record.get('audit_verdict') != 'PASS': raise ValueError('Qualification incomplete')
        allocation.update(source_qualification_passed=True, runtime_qualification_sha256=sha(runtime))
        write_record(allocation_path,allocation)
        os.sched_setaffinity(0,runtime_record['cpu_policy']['server_logical_ids'])
        os.environ['PYTHONPATH'] = os.pathsep.join([str(root/'runtime/selection'),str(code/'harness'),str(code/'execution')])
        command([code/'harness/driver.py','--root',root,'--code-root',code,'--prepared',root/'prepared-v2',
                 '--output',root/'results','--authority',code/'plan/authority.json','--policy',code/'plan/campaign-policy.json',
                 '--allocation',allocation_path,'--prior-ledger',root/'execution/prior-ledger.json',
                 '--runtime-qualification',runtime,'--code-manifest',code/'freeze-manifest.json',
                 '--code-manifest-sha256',config['code_manifest_sha256'],'--policy-sha256',config['policy_sha256'],
                 '--input-manifest-sha256',config['input_manifest_sha256'],'--allocation-id',allocation['job_id'],
                 '--deadline-utc',authority['gpu_hard_stop_utc'],'--last-dispatch-utc',authority['gpu_hard_stop_utc'],
                 '--execution-deadline-utc',datetime.fromtimestamp(hard_end-600,timezone.utc).isoformat(),
                 '--last-full-start-utc',authority['latest_full_budget_actual_start_utc'],
                 '--max-gpu-hours','40','--max-wall-seconds','36000'],max(1,hard_end-time.time()-600))
    except BaseException as e:
        failed = type(e).__name__
        raise
    finally:
        record={'scientific_verdict':'INCONCLUSIVE','driver_exception_category':failed,'postflight_audit_verdict':'INCONCLUSIVE'}
        try:
            groups.update(collect_groups(os.getpid(),known)); kill_groups(groups,signal.SIGTERM,known)
            time.sleep(1)
            groups.update(collect_groups(os.getpid(),known)); kill_groups(groups,signal.SIGKILL,known)
            record['frozen_code_leaves']=verify_inventory(code,code/'freeze-manifest.json',config['code_manifest_sha256'])
            # After all scientific descendants stop, restore the preflight set
            # for comparable final hardware/environment collection.
            if 'runtime_record' in locals():os.sched_setaffinity(0,runtime_record['cpu_policy']['allocated_logical_ids'])
            command([code/'harness/collect_environment.py','--source',os.environ['EPD_SOURCE'],
                     '--output',root/'execution/postflight-environment.json'], min(580,max(1,hard_end-time.time()-15)))
            before=json.loads((root/'qualification/preflight/environment.json').read_bytes())
            after=json.loads((root/'execution/postflight-environment.json').read_bytes())
            fields=('model_revision','model_manifest','source_manifest','torch','vllm','cuda_runtime','gpu_count','cpu_affinity_count')
            record['environment_unchanged']=all(before[k]==after[k] for k in fields)
            if not record['environment_unchanged']: raise ValueError('Postflight environment changed')
            record['postflight_audit_verdict']='PASS'
        except BaseException as e: record['postflight_exception_category']=type(e).__name__
        write_record(root/'execution/container-finished.json',record)
    return 0


if __name__=='__main__': raise SystemExit(main())
