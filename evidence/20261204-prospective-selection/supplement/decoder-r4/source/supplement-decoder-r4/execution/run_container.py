"""Fresh C1-equivalent qualification, R4-only runner and600s postflight."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import admission as guard


def main():
    root = Path(os.environ['EPD_CAMPAIGN_ROOT']).resolve(); code = root / 'code'; output = root / 'execution'
    control_sha = os.environ['EPD_R4_CONTROL_SHA']
    control, plan, approval = guard.source_contract(root, code, control_sha)
    guard.require(Path(__file__).resolve() == code / 'supplement-decoder-r4/execution/run_container.py', 'Wrong auxiliary container entry')
    sys.path.insert(0, str(code / 'harness'))
    from ownership import process_identity, collect_groups, kill_groups
    allocation = guard.load(output / 'allocation.json'); hard_end = guard.epoch(allocation['end_utc'])
    guard.verify_active_allocation(allocation, guard.load(output / 'prior-resource-ledger.json'), plan, approval, time.time())
    guard.require(guard.epoch(approval['approved_utc']) < guard.epoch(allocation['start_utc']), 'Unapproved allocation chronology')
    known, groups = {}, set()
    def interrupted(number, frame):
        raise KeyboardInterrupt('Owned auxiliary allocation stopping')
    signal.signal(signal.SIGTERM, interrupted); signal.signal(signal.SIGINT, interrupted)
    def command(arguments, end):
        end = min(end, hard_end - 35)
        if time.time() >= end:
            raise TimeoutError('Absolute auxiliary command deadline reached')
        process = subprocess.Popen([sys.executable, '-B', *map(str, arguments)], start_new_session=True)
        try:
            known[process.pid] = process_identity(process.pid)['starttime']
        except (FileNotFoundError, ProcessLookupError):
            pass
        try:
            while process.poll() is None:
                groups.update(collect_groups(os.getpid(), known))
                if time.time() >= end:
                    raise TimeoutError('Absolute owned auxiliary phase deadline')
                time.sleep(.1)
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, str(arguments[0]))
        finally:
            if process.poll() is None:
                groups.update(collect_groups(os.getpid(), known)); kill_groups(groups, signal.SIGTERM, known)
                try:
                    process.wait(timeout=max(.01, min(3, hard_end - time.time() - 35)))
                except subprocess.TimeoutExpired:
                    groups.update(collect_groups(os.getpid(), known)); kill_groups(groups, signal.SIGKILL, known)
                    process.wait(timeout=max(.01, min(3, hard_end - time.time() - 32)))
    failure, phase, runtime = None, 'qualification', None
    try:
        qualification_end = guard.load(output / 'qualification-deadline.json')['epoch']
        command([code / 'harness/qualification.py', 'prepare', '--root', root, '--code-root', code,
                 '--epd-source', os.environ['EPD_SOURCE'], '--base-package', Path(os.environ['EPD_MECHANISM_ROOT']) / 'runtime/native/vllm',
                 '--code-manifest', code / 'aux-code-manifest.json', '--code-manifest-sha256', control['aux_manifest_sha256'],
                 '--container-sha256-file', output / 'container.sha256'], qualification_end)
        runtime_path = root / 'qualification/preflight/runtime.json'; runtime = guard.load(runtime_path)
        guard.require(runtime.get('audit_verdict') == 'PASS' and runtime.get('runtime_manifest_sha256') == guard.RUNTIME
                      and runtime.get('code_manifest_sha256') == control['aux_manifest_sha256'], 'Fresh original907 runtime qualification failed')
        allocation.update(source_qualification_passed=True, runtime_qualification_sha256=guard.sha(runtime_path))
        guard.write_atomic(output / 'allocation.json', allocation)
        os.sched_setaffinity(0, runtime['cpu_policy']['server_logical_ids'])
        os.environ['PYTHONPATH'] = os.pathsep.join((str(root / 'runtime/selection'), str(code / 'harness'), str(code / 'supplement-decoder-r4/execution')))
        phase = 'supplement'
        command([code / 'supplement-decoder-r4/harness/run.py', '--root', root, '--code-root', code,
                 '--prepared', root / 'prepared-decoder-r4', '--output', root / 'results-decoder-r4',
                 '--control-sha256', control_sha, '--execution-deadline-utc', guard.iso(hard_end - 600)], hard_end - 600)
    except BaseException as error:
        failure = type(error).__name__
        raise
    finally:
        # A second TERM must not prevent bounded cleanup/receipt. Host independently
        # sends KILL by its own resource end; no unrelated process is signalled.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        record = {'kind': 'independent_decoder_R4_container_closure', 'execution_exception_category': failure,
                  'failed_phase': phase if failure else None, 'scientific_verdict': 'INCONCLUSIVE',
                  'postflight_audit_verdict': 'INCONCLUSIVE', 'source_control_sha256': control_sha}
        try:
            groups.update(collect_groups(os.getpid(), known)); kill_groups(groups, signal.SIGTERM, known)
            time.sleep(min(1, max(0, hard_end - time.time() - 40)))
            groups.update(collect_groups(os.getpid(), known)); kill_groups(groups, signal.SIGKILL, known)
            record['remaining_owned_groups'] = len(collect_groups(os.getpid(), known))
            guard.require(record['remaining_owned_groups'] == 0, 'Owned scientific descendant cleanup unverified')
            guard.source_contract(root, code, control_sha)
            if runtime is not None:
                os.sched_setaffinity(0, runtime['cpu_policy']['allocated_logical_ids'])
            command([code / 'harness/collect_environment.py', '--source', os.environ['EPD_SOURCE'],
                     '--output', output / 'postflight-environment.json'], min(time.time() + 550, hard_end - 40))
            before = guard.load(root / 'qualification/preflight/environment.json'); after = guard.load(output / 'postflight-environment.json')
            fields = ('model_revision', 'model_manifest', 'source_manifest', 'torch', 'vllm', 'cuda_runtime', 'gpu_count', 'cpu_affinity_count')
            record['environment_unchanged'] = all(before[k] == after[k] for k in fields)
            guard.require(record['environment_unchanged'], 'Actual postflight source/model/environment changed')
            visible = os.environ.get('CUDA_VISIBLE_DEVICES', '')
            guard.require(len(set(visible.split(','))) == 4 and all(visible.split(',')), 'Allocated GPU selector incomplete')
            probe = subprocess.run(['nvidia-smi', '--id=' + visible, '--query-compute-apps=pid,used_gpu_memory', '--format=csv,noheader,nounits'],
                                   capture_output=True, text=True, timeout=max(.01, min(5, hard_end - time.time() - 35)))
            record['allocated_gpu_process_count'] = len(probe.stdout.strip().splitlines()) if probe.returncode == 0 else None
            guard.require(probe.returncode == 0 and not probe.stdout.strip(), 'Allocated GPU idle proof missing')
            record['postflight_audit_verdict'] = 'PASS'
        except BaseException as error:
            record['postflight_exception_category'] = type(error).__name__
        guard.write_atomic(output / 'container-finished.json', record)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
