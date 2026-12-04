"""Pure CPU resource/protocol fixtures; no scheduler, GPU or real outcomes."""
import copy
from datetime import datetime, timezone
import importlib.util
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import admission as a
import host

SOURCE = Path(__file__).resolve().parents[1]
CORE = SOURCE.parent / 'private/frozen-code-r3'
if not CORE.is_dir():
    CORE = SOURCE.parent
PLAN = a.load(SOURCE / 'plan.json')
runner_spec = importlib.util.spec_from_file_location('r4_runner_test_subject', SOURCE / 'harness/run.py')
runner = importlib.util.module_from_spec(runner_spec)
runner_spec.loader.exec_module(runner)


def ledger(third_seconds=27000):
    rows = []; start = a.epoch('2026-12-04T05:00:00Z')
    for job, seconds in zip(PLAN['allocation']['required_prior_job_ids'], (231, 2004, third_seconds)):
        rows.append({'job_id': job, 'state': 'COMPLETED', 'gpu_count': 4, 'elapsed_seconds': int(seconds),
                     'charged_seconds': seconds, 'reserved_gpu_hours': seconds * 4 / 3600,
                     'start_utc': a.iso(start), 'end_utc': a.iso(start + seconds)})
        start += seconds + 60
    used = sum(r['reserved_gpu_hours'] for r in rows)
    return {'authority': 'sacct', 'grant_reserved_gpu_hours_cap': 40, 'reserved_gpu_hours_total': used,
            'remaining_reserved_gpu_hours': 40 - used, 'maximum_simultaneous_allocated_gpus': 4,
            'all_known_allocations_terminal': True, 'jobs': rows}


def scontrol(start='2026-12-05T01:44:00Z', interval=6300):
    t = a.epoch(start)
    return (f'JobId=999999 JobState=RUNNING NumCPUs=32 NumNodes=1 AllocTRES=cpu=32,gres/gpu=4,gres/gpu:h800=4 '
            f'StartTime={a.iso(t)} EndTime={a.iso(t + interval)} TimeLimit=01:45:00')


class AdmissionTests(unittest.TestCase):
    def test_actual_plan_fixed_order_window_and_budget(self):
        self.assertEqual([(r['config_id'], r['mode']) for r in a.validate_plan(PLAN)], list(a.ORDER))
        self.assertEqual(sum(PLAN['allocation']['envelope_seconds'].values()), 6300)

    def test_unmodified_C1_full_protected_source_inventory(self):
        root = CORE
        rows = a.inventory(root, root / 'freeze-manifest.json', a.CORE_MANIFEST)
        self.assertEqual(len(rows), 176)
        self.assertEqual(a.sha(root / 'execution/frozen-identities.json'), a.CORE_CONTROL)

    def test_terminal_three_job_costs_recomputed_and_not_reset(self):
        doc = ledger(); used, remaining = a.prior_ledger(doc, PLAN['allocation']['required_prior_job_ids'])
        self.assertAlmostEqual(used + remaining, 40)
        self.assertGreater(remaining, 7.05)
        changed = copy.deepcopy(doc); changed['jobs'][0]['charged_seconds'] = 0
        with self.assertRaisesRegex(ValueError, 'reset'):
            a.prior_ledger(changed, PLAN['allocation']['required_prior_job_ids'])

    def test_nonterminal_duplicate_missing_foreign_or_summary_reset_rejected(self):
        original = ledger()
        for mutation in ('active', 'duplicate', 'missing', 'foreign', 'reset'):
            doc = copy.deepcopy(original)
            if mutation == 'active': doc['jobs'][2]['state'] = 'RUNNING'
            elif mutation == 'duplicate': doc['jobs'][2] = copy.deepcopy(doc['jobs'][1])
            elif mutation == 'missing': doc['jobs'].pop()
            elif mutation == 'foreign': doc['jobs'][2]['job_id'] = 123456
            else: doc['reserved_gpu_hours_total'] = 0; doc['remaining_reserved_gpu_hours'] = 40
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                a.prior_ledger(doc, PLAN['allocation']['required_prior_job_ids'])

    def test_remaining7_05_boundary_is_admission_not_perf(self):
        with self.assertRaisesRegex(ValueError, '7.05'):
            a.prior_ledger(ledger(27421), PLAN['allocation']['required_prior_job_ids'])

    def test_host_startup_consumes_preflight_not_full_request_minimum(self):
        start = a.epoch('2026-12-05T01:44:00Z')
        allocation = a.parse_allocation(scontrol(), 999999, ledger(), PLAN, start + 5)
        self.assertEqual(a.epoch(allocation['end_utc']) - start, 6300)
        self.assertEqual(allocation['qualification_deadline_epoch'], start + 600)
        self.assertEqual(allocation['maximum_new_reserved_gpu_hours'], 7)

    def test_scheduler_second_quantization_does_not_shorten_science(self):
        start = a.epoch('2026-12-05T01:44:00Z')
        allocation = a.parse_allocation(scontrol(interval=6299), 999999, ledger(), PLAN, start + 5)
        self.assertEqual(allocation['qualification_deadline_epoch'], start + 599)
        self.assertEqual(a.epoch(allocation['end_utc']) - allocation['qualification_deadline_epoch'], 5700)

    def test_late_short_wrong_resource_and_wrong_timelimit_rejected(self):
        start = a.epoch('2026-12-05T01:44:00Z')
        texts = [scontrol('2026-12-05T01:45:01Z'), scontrol(interval=6200),
                 scontrol().replace('NumCPUs=32', 'NumCPUs=31'), scontrol().replace('TimeLimit=01:45:00', 'TimeLimit=01:44:00'),
                 scontrol().replace('gres/gpu=4', 'gres/gpu=4,gres/gpu=4')]
        for text in texts:
            with self.assertRaises(ValueError):
                a.parse_allocation(text, 999999, ledger(), PLAN, max(start + 5, a.epoch('2026-12-05T01:45:02Z')))

    def test_current_allocation_cannot_overlap_terminal_prior(self):
        doc = ledger(); start = a.epoch(doc['jobs'][-1]['end_utc']) - 1
        with self.assertRaisesRegex(ValueError, 'overlap'):
            a.parse_allocation(scontrol(a.iso(start)), 999999, doc, PLAN, start + .5)

    def test_approval_naive_or_missing_timezone_rejected(self):
        with self.assertRaises(ValueError):
            a.epoch('2026-12-05T00:00:00')
        self.assertEqual(a.epoch('2026-12-05T00:00:00', True), a.epoch('2026-12-05T00:00:00Z'))

    def test_active_recheck_rejects_expanded_deadline_and_reset_charge(self):
        start = a.epoch('2026-12-05T01:44:00Z'); doc = ledger()
        allocation = a.parse_allocation(scontrol(), 999999, doc, PLAN, start + 5)
        approval = {'approved_utc': '2026-12-05T00:00:00Z'}
        a.verify_active_allocation(allocation, doc, PLAN, approval, start + 10)
        for field, value in (('end_utc', a.iso(start + 6301)), ('prior_charged_reserved_gpu_hours', 0), ('gpu_count', 8)):
            bad = dict(allocation); bad[field] = value
            with self.assertRaises(ValueError):
                a.verify_active_allocation(bad, doc, PLAN, approval, start + 10)

    def test_host_independent_TERM30_and_preflight_guard(self):
        self.assertEqual(host.stop_reason(970, 1000, 600, True, False, False), 'allocation_or_calendar_stop')
        self.assertEqual(host.stop_reason(600, 1000, 600, False, False, False), 'preflight_timeout')
        self.assertEqual(host.stop_reason(700, 1000, 600, True, True, False), 'finished_record')
        self.assertIsNone(host.stop_reason(700, 1000, 600, True, False, False))

    def test_independent_namespaces_reject_original_results_and_existing_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            values = (root, root / 'code', root / 'prepared-decoder-r4', root / 'results-decoder-r4')
            runner.independent_paths(*values)
            (root / 'results').mkdir()
            with self.assertRaises(ValueError): runner.independent_paths(*values)
            (root / 'results').rmdir(); (root / 'results-decoder-r4').mkdir()
            with self.assertRaises(ValueError): runner.independent_paths(*values)

    def test_runtime907_and_aux_identity_and_32_2_30_are_all_required(self):
        code = CORE
        policy = a.load(code / 'plan/campaign-policy.json')
        runtime = {'audit_verdict': 'PASS', 'code_manifest_sha256': 'aux', 'runtime_manifest_sha256': a.RUNTIME,
                   'sif_sha256': policy['resources']['container_sha256'], 'model_revision': policy['resources']['model_revision'],
                   'cpu_policy': {'allocated_logical_ids': list(range(32)), 'client_logical_ids': [30, 31], 'server_logical_ids': list(range(30))},
                   'source_sha256': {key: a.sha(code / 'harness' / file) for key, file in
                                    (('client', 'client_v2.py'), ('wire', 'wire_v2.py'), ('lightweight_hook', 'runtime_hook.py'))}}
        runner.runtime_check(runtime, {'aux_manifest_sha256': 'aux'}, code)
        for mutation in ('overlay', 'aux', 'cpus'):
            changed = copy.deepcopy(runtime)
            if mutation == 'overlay': changed['runtime_manifest_sha256'] = 'wrong'
            elif mutation == 'aux': changed['code_manifest_sha256'] = a.CORE_MANIFEST
            else: changed['cpu_policy']['client_logical_ids'] = [29, 30]
            with self.assertRaises(ValueError): runner.runtime_check(changed, {'aux_manifest_sha256': 'aux'}, code)


class SourceContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.code = self.root / 'code'
        shutil.copytree(CORE, self.code)
        # Synthetic prediction bytes isolate the graph mechanics. The protected
        # actual C1 source inventory is copied and verified without alteration.
        (self.root / 'forecasts').mkdir()
        (self.root / 'forecasts/candidate-freeze.json').write_text('{"synthetic":"candidate"}')
        (self.root / 'forecasts/all-methods-freeze.json').write_text('{"synthetic":"allmethods"}')
        self.patches = [patch.object(a, 'CANDIDATE', a.sha(self.root / 'forecasts/candidate-freeze.json')),
                        patch.object(a, 'ALL_METHODS', a.sha(self.root / 'forecasts/all-methods-freeze.json'))]
        for mocked in self.patches: mocked.start(); self.addCleanup(mocked.stop)
        plan = copy.deepcopy(PLAN); plan['original_candidate_sha256'] = a.CANDIDATE; plan['original_all_methods_sha256'] = a.ALL_METHODS
        target = self.code / 'supplement-decoder-r4/plan.json'; target.parent.mkdir(parents=True, exist_ok=True)
        a.write_atomic(target, plan)
        self.control = {'kind': 'decoder_r4_frozen_execution_control', 'core_manifest_sha256': a.CORE_MANIFEST,
                        'core_control_sha256': a.CORE_CONTROL, 'policy_sha256': a.POLICY,
                        'candidate_sha256': a.CANDIDATE, 'all_methods_sha256': a.ALL_METHODS,
                        'prepared_manifest_sha256': '1' * 64, 'plan_sha256': a.sha(target)}
        self.freeze()

    def freeze(self):
        rows = [{'path': p.relative_to(self.code).as_posix(), 'sha256': a.sha(p), 'bytes': p.stat().st_size}
                for p in sorted(self.code.rglob('*')) if p.is_file() and p.name not in ('aux-code-manifest.json', 'aux-frozen-identities.json')]
        a.write_atomic(self.code / 'aux-code-manifest.json', {'files': rows})
        self.control['aux_manifest_sha256'] = a.sha(self.code / 'aux-code-manifest.json')
        approval = {k: self.control[k] for k in ('aux_manifest_sha256', 'plan_sha256', 'prepared_manifest_sha256', 'core_manifest_sha256',
                                               'core_control_sha256', 'policy_sha256', 'candidate_sha256', 'all_methods_sha256')}
        approval.update(kind='decoder_r4_source_input_approval', audit_verdict='PASS', approved_utc='2026-12-05T00:00:00Z', forecast_public_commit=a.FORECAST_PUBLIC_COMMIT)
        a.write_atomic(self.root / 'r4-approval.json', approval)
        self.control['approval_sha256'] = a.sha(self.root / 'r4-approval.json')
        a.write_atomic(self.code / 'aux-frozen-identities.json', self.control)
        self.control_sha = a.sha(self.code / 'aux-frozen-identities.json')

    def test_positive_new_control_old_C1_and_approval_graph(self):
        control, plan, approval = a.source_contract(self.root, self.code, self.control_sha)
        self.assertEqual(control['core_manifest_sha256'], a.CORE_MANIFEST)
        self.assertEqual(plan['logical_block'], 4)
        self.assertEqual(approval['aux_manifest_sha256'], control['aux_manifest_sha256'])

    def test_new_aux_manifest_cannot_reapprove_mutated_original_C1(self):
        target = self.code / 'harness/driver.py'; target.write_bytes(target.read_bytes() + b'\n# synthetic forbidden core change\n')
        self.freeze()
        with self.assertRaisesRegex(ValueError, 'Inventory leaf'):
            a.source_contract(self.root, self.code, self.control_sha)

    def test_wellformed_but_wrong_public_forecast_commit_rejected_even_if_rebound(self):
        path = self.root / 'r4-approval.json'; approval = a.load(path)
        approval['forecast_public_commit'] = 'f' * 40
        a.write_atomic(path, approval)
        self.control['approval_sha256'] = a.sha(path)
        a.write_atomic(self.code / 'aux-frozen-identities.json', self.control)
        changed_external_pin = a.sha(self.code / 'aux-frozen-identities.json')
        with self.assertRaisesRegex(ValueError, 'forecast graph'):
            a.source_contract(self.root, self.code, changed_external_pin)

    def test_unbound_approval_forecast_or_extra_source_rejected(self):
        for mutation in ('approval', 'forecast', 'extra'):
            with self.subTest(mutation=mutation):
                if mutation == 'approval':
                    path = self.root / 'r4-approval.json'
                elif mutation == 'forecast':
                    path = self.root / 'forecasts/candidate-freeze.json'
                else:
                    path = self.code / 'unapproved.py'
                original = path.read_bytes() if path.exists() else None
                path.write_bytes(b'{"synthetic":"changed"}')
                with self.assertRaises(ValueError):
                    a.source_contract(self.root, self.code, self.control_sha)
                if original is None: path.unlink()
                else: path.write_bytes(original)


class SequenceTests(unittest.TestCase):
    def protocol(self, fail_at=None, execution_seconds=5600):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); code = root / 'code'; prep = root / 'prepared-decoder-r4'; out = root / 'results-decoder-r4'
            (root / 'execution').mkdir(); (root / 'qualification/preflight').mkdir(parents=True)
            now = time.time(); hard_end = now + 6200
            a.write_atomic(root / 'execution/allocation.json', {'source_qualification_passed': True, 'start_utc': a.iso(now - 100),
                           'end_utc': a.iso(hard_end), 'runtime_qualification_sha256': 'runtime', 'job_id': '999999'})
            a.write_atomic(root / 'execution/prior-resource-ledger.json', {})
            a.write_atomic(root / 'qualification/preflight/runtime.json', {})
            control = {'aux_manifest_sha256': 'aux', 'prepared_manifest_sha256': 'prepared', 'plan_sha256': 'plan', 'approval_sha256': 'approval'}
            approval = {'approved_utc': a.iso(now - 1000), 'forecast_public_commit': 'f' * 40}
            policy = a.load(CORE / 'plan/campaign-policy.json')
            cpu = {'allocated_logical_ids': list(range(32)), 'client_logical_ids': [30, 31], 'server_logical_ids': list(range(30))}
            calls, clients = [], []
            class FakeController:
                def save(self): a.write_atomic(self.output / 'status.json', self.state)
                def deployment(self, relative, workload, config, cap, setup, mode, action):
                    self.inputs_check()
                    index = len(calls); calls.append((relative, workload, config, cap, setup, mode))
                    row = {'deployment': 'results-decoder-r4/' + relative, 'status': 'running'}; self.state['attempts'].append(row)
                    if fail_at == index:
                        row['status'] = 'failed'; raise RuntimeError('synthetic source/phase failure')
                    path = self.output / relative; path.mkdir(parents=True)
                    pool = SimpleNamespace(root=path, arm_deadline=time.monotonic() + 900)
                    action(pool); row['status'] = 'completed'; return pool
                def client(self, pool, manifest, output, deadline, label, remaining_windows):
                    clients.append((manifest.relative_to(prep).as_posix(), label, remaining_windows))
                def audit(self, deployment, phase, manifest, label):
                    path = deployment / (label + '-audit.json')
                    a.write_atomic(path, {'audit_verdict': 'INCONCLUSIVE', 'qualified': False})
                    return path
            fake_driver = SimpleNamespace(__file__=str(code / 'harness/driver.py'), Controller=FakeController,
                                          Commands=lambda controller: None, profile_inputs_check=lambda *args: None)
            def digest(path):
                if Path(path).name == 'runtime.json': return 'runtime'
                if Path(path).name == 'input-manifest.json': return PLAN['source_original_static_manifest_sha256']
                if Path(path).name == 'heldout.jsonl': return PLAN['source_original_heldout_entities_sha256']
                return 'synthetic'
            args = SimpleNamespace(root=root, code_root=code, prepared=prep, output=out, control_sha256='control',
                                   execution_deadline_utc=a.iso(now + execution_seconds))
            with patch.object(runner, '__file__', str(code / 'supplement-decoder-r4/harness/run.py')), \
                    patch.object(runner.guard, 'source_contract', return_value=(control, PLAN, approval)), \
                    patch.object(runner.guard, 'verify_active_allocation'), patch.object(runner.guard, 'inventory'), \
                    patch.object(runner.guard, 'sha', side_effect=digest), patch.object(runner, 'runtime_check', return_value=(cpu, policy)), \
                    patch.dict(sys.modules, {'driver': fake_driver}):
                error = None
                try: runner.run(args)
                except BaseException as caught: error = type(caught).__name__
            return calls, clients, a.load(out / 'status.json') if out.exists() else None, error

    def test_exact_five_cases_two_full_windows_and_all_10_qualified_states_retained(self):
        calls, clients, state, error = self.protocol()
        self.assertIsNone(error)
        self.assertEqual([(c[2], c[5]) for c in calls], list(a.ORDER))
        self.assertTrue(all(c[3:5] == (900, 180) for c in calls))
        self.assertEqual(len(clients), 10)
        self.assertEqual([c[2] for c in clients], [1, 0] * 5)
        self.assertTrue(all('/b1/' in c[0] for c in clients))
        self.assertEqual((state['native_block'], state['logical_block']), (1, 4))
        self.assertEqual(len(state['audit_reports']), 10)
        self.assertTrue(all(x['audit_verdict'] == 'INCONCLUSIVE' for x in state['audit_reports']))
        self.assertEqual(state['execution'], 'completed')
        self.assertEqual(state['scientific_verdict'], 'INCONCLUSIVE')

    def test_failed_started_case_retained_and_later_cases_not_retried(self):
        calls, clients, state, error = self.protocol(fail_at=2)
        self.assertEqual(error, 'RuntimeError'); self.assertEqual(len(calls), 3)
        self.assertEqual([x['status'] for x in state['attempts']], ['completed', 'completed', 'failed'])
        self.assertEqual(len(state['not_started']), 2)
        self.assertEqual(state['execution'], 'failed')

    def test_no_partial_scientific_launch_when_whole_budget_insufficient(self):
        calls, clients, state, error = self.protocol(execution_seconds=5000)
        self.assertEqual(error, 'ValueError')
        self.assertEqual(calls, []); self.assertEqual(clients, []); self.assertIsNone(state)


if __name__ == '__main__':
    unittest.main()
