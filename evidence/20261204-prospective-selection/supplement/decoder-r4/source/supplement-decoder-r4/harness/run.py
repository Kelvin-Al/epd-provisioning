"""Independent postplanned decoder replicate; never changes original R3 data."""
import argparse
import importlib
import json
import os
from pathlib import Path
import signal
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'execution'))
import admission as guard


def runtime_check(runtime, control, code):
    guard.require(runtime.get('audit_verdict') == 'PASS' and runtime.get('code_manifest_sha256') == control['aux_manifest_sha256']
                  and runtime.get('runtime_manifest_sha256') == guard.RUNTIME, 'Fresh auxiliary/C1-overlay capability mismatch')
    policy = guard.load(code / 'plan/campaign-policy.json')
    guard.require(runtime.get('sif_sha256') == policy['resources']['container_sha256']
                  and runtime.get('model_revision') == policy['resources']['model_revision'], 'Fresh model/SIF differs')
    cpu = runtime['cpu_policy']
    allocated, client, server = (set(cpu[k]) for k in ('allocated_logical_ids', 'client_logical_ids', 'server_logical_ids'))
    guard.require(len(allocated) == 32 and len(client) == 2 and len(server) == 30 and not client & server
                  and allocated == client | server, 'Fresh logical CPU32/2+30 partition differs')
    for name, file in (('client', 'client_v2.py'), ('wire', 'wire_v2.py'), ('lightweight_hook', 'runtime_hook.py')):
        guard.require(runtime['source_sha256'][name] == guard.sha(code / 'harness' / file), 'Actual scientific program differs')
    return cpu, policy


def independent_paths(root, code, prepared, output):
    root, code, prepared, output = (Path(p).resolve() for p in (root, code, prepared, output))
    guard.require(code == root / 'code' and prepared == root / 'prepared-decoder-r4' and output == root / 'results-decoder-r4'
                  and not output.exists(), 'Fresh fixed independent R4 namespaces required')
    for protected in (code, prepared, root / 'forecasts'):
        guard.require(not output.is_relative_to(protected) and not protected.is_relative_to(output), 'Output overlaps protected input/source')
    guard.require(not (root / 'results').exists() and not (root / 'results-s2').exists(), 'Original outcome trees must not be imported into R4 namespace')
    return root, code, prepared, output


def run(args):
    root, code, prepared, output = independent_paths(args.root, args.code_root, args.prepared, args.output)
    control, plan, approval = guard.source_contract(root, code, args.control_sha256)
    guard.require(Path(__file__).resolve() == code / 'supplement-decoder-r4/harness/run.py', 'Executing auxiliary runner is not inventoried task source')
    allocation = guard.load(root / 'execution/allocation.json')
    ledger = guard.load(root / 'execution/prior-resource-ledger.json')
    guard.verify_active_allocation(allocation, ledger, plan, approval, time.time())
    guard.require(allocation.get('source_qualification_passed') is True and guard.epoch(approval['approved_utc']) < guard.epoch(allocation['start_utc']),
                  'New source approval must predate this fresh allocation')
    hard_end = guard.epoch(allocation['end_utc'])
    execution_end = guard.epoch(args.execution_deadline_utc)
    guard.require(execution_end <= hard_end - 600 and execution_end <= guard.epoch(guard.HARD_END) - 600
                  and time.time() + 5100 <= execution_end, 'Full4500s deployments+600s audit and600s postflight cannot fit')
    runtime_path = root / 'qualification/preflight/runtime.json'
    runtime = guard.load(runtime_path)
    guard.require(allocation.get('runtime_qualification_sha256') == guard.sha(runtime_path), 'Fresh runtime/allocation binding differs')
    cpu, policy = runtime_check(runtime, control, code)
    runtime['record_sha256'] = guard.sha(runtime_path)
    sys.path.insert(0, str(code / 'harness'))
    driver = importlib.import_module('driver')
    guard.require(Path(driver.__file__).resolve() == code / 'harness/driver.py', 'Wrong C1 Controller import')
    source_args = SimpleNamespace(code_manifest=code / 'aux-code-manifest.json', code_manifest_sha256=control['aux_manifest_sha256'],
                                  input_manifest_sha256=plan['source_original_static_manifest_sha256'], policy_sha256=guard.POLICY,
                                  last_dispatch_utc=guard.HARD_END)

    class Supplement(driver.Controller):
        def __init__(self):
            self.args = source_args
            self.root, self.code, self.prepared, self.output = root, code, prepared, output
            self.policy, self.cpu, self.runtime = policy, cpu, runtime
            resource = policy['resources']
            self.settings = {'model': resource['model'], 'revision': resource['model_revision'],
                             'kv_bytes': resource['PD_KV_cache_bytes_each'], 'chunk_tokens': resource['PD_chunk_tokens'],
                             'max_model_len': resource['max_model_len'],
                             'mm_processor_kwargs': {'min_pixels': resource['min_pixels'], 'max_pixels': resource['max_pixels']}}
            self.deadline = time.monotonic() + execution_end - time.time()
            self.phase_deadline = self.deadline - 20
            self.frozen_artifacts = {}
            self.frozen_prepared_sha256 = control['prepared_manifest_sha256']
            self.inputs_check()
            output.mkdir()
            self.state = {'schema_version': 1, 'kind': 'independent_postplanned_decoder_logical_block4', 'logical_block': 4,
                          'native_block': 1, 'scientific_verdict': 'INCONCLUSIVE', 'original_primary_unchanged': True,
                          'phase': 'supplement_validation', 'execution': 'running', 'allocation_id': str(allocation['job_id']),
                          'attempts': [], 'cost_intervals': [], 'planned_attempts': plan['deployments'],
                          'started_mono_ns': time.monotonic_ns(), 'deadline_utc': guard.iso(execution_end),
                          'forecast_public_commit': approval['forecast_public_commit'],
                          'plan_sha256': control['plan_sha256'], 'prepared_manifest_sha256': control['prepared_manifest_sha256'],
                          'source_sha256': {'aux_control': args.control_sha256, 'aux_manifest': control['aux_manifest_sha256'],
                              'core_manifest': guard.CORE_MANIFEST, 'core_control': guard.CORE_CONTROL, 'policy': guard.POLICY,
                              'source_approval': control['approval_sha256'], 'candidate': guard.CANDIDATE, 'all_methods': guard.ALL_METHODS,
                              'runtime': runtime['record_sha256'], 'prior_ledger': guard.sha(root / 'execution/prior-resource-ledger.json'),
                              'runner': guard.sha(Path(__file__)), 'qualified_driver': guard.sha(code / 'harness/driver.py')},
                          'audit_planned': [row['relative_result'] + '/' + level + '-audit.json' for row in plan['deployments'] for level in ('low', 'high')],
                          'audit_reports': []}
            self.commands = driver.Commands(self)
            self.active = None
            self.save()

        def inputs_check(self, final=False):
            guard.source_contract(root, code, args.control_sha256)
            guard.inventory(prepared, prepared / 'prepared-manifest.json', control['prepared_manifest_sha256'])
            guard.require(guard.sha(prepared / 'input-manifest.json') == plan['source_original_static_manifest_sha256'], 'Original static image/entity inventory changed')
            guard.require(guard.sha(prepared / 'entities/decoder_jpeg_o64/heldout.jsonl') == plan['source_original_heldout_entities_sha256'], 'Original32 decoder cohort changed')
            driver.profile_inputs_check(code, prepared, plan['source_original_static_manifest_sha256'])

    controller = Supplement()
    completed = []
    try:
        for index, row in enumerate(plan['deployments']):
            remaining = 5 - index
            guard.require(time.monotonic() + remaining * 900 + 600 <= controller.deadline,
                          'Full remaining deployment/audit budgets cannot fit; no partial launch')
            def action(pool):
                for i, level in enumerate(('low', 'high')):
                    controller.client(pool, prepared / f'windows/decoder_jpeg_o64/b1/{level}/manifest.json', pool.root / level,
                                      pool.arm_deadline - 60, level, remaining_windows=1 - i)
            pool = controller.deployment(row['relative_result'], 'decoder_jpeg_o64', row['config_id'], 900, 180, row['mode'], action)
            completed.append(pool.root)
        # Offline native/client auditing has a single600s envelope, including
        # the existing core command bookkeeping margins. GPUs are already idle.
        controller.state['phase'] = 'offline_audit'; controller.save()
        controller.phase_deadline = min(controller.deadline - 20, time.monotonic() + 580)
        for deployment in completed:
            for level in ('low', 'high'):
                audit_path = controller.audit(deployment, deployment / level, prepared / f'windows/decoder_jpeg_o64/b1/{level}/manifest.json', level)
                report = guard.load(audit_path)
                controller.state['audit_reports'].append({'file': audit_path.relative_to(root).as_posix(), 'sha256': guard.sha(audit_path),
                                                          'audit_verdict': report.get('audit_verdict'), 'qualified': report.get('qualified')})
                controller.save()
        controller.state.update(execution='completed', phase='finished', finished_mono_ns=time.monotonic_ns())
    except BaseException as error:
        controller.state.update(execution='failed', error_category=type(error).__name__, finished_mono_ns=time.monotonic_ns())
        raise
    finally:
        attempted = {r['deployment'] for r in controller.state['attempts']}
        controller.state['not_started'] = [r['relative_result'] for r in plan['deployments']
                                          if 'results-decoder-r4/' + r['relative_result'] not in attempted]
        controller.save()


if __name__ == '__main__':
    def controlled_stop(number, frame):
        raise KeyboardInterrupt('Owned supplemental allocation stopping')
    signal.signal(signal.SIGTERM, controlled_stop)
    signal.signal(signal.SIGINT, controlled_stop)
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('root', 'code-root', 'prepared', 'output'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--control-sha256', required=True)
    p.add_argument('--execution-deadline-utc', required=True)
    run(p.parse_args())
