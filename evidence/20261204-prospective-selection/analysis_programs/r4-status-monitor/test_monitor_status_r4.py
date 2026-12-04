import copy
import importlib.util
from pathlib import Path
import unittest
import json
from types import SimpleNamespace

p = Path(__file__).with_name('monitor_status_r4.py')
s = importlib.util.spec_from_file_location('monitor_r4_test_subject', p)
m = importlib.util.module_from_spec(s); s.loader.exec_module(m)
m.R4_JOB = 999999
m.JOB_IDS = [849300, 849407, 850989, 999999]


class AuxiliaryMonitorTests(unittest.TestCase):
    def setUp(self):
        self.status = {'active_attempt': 'attempts/r4', 'jobs': [
            {'job_id': j, 'state': 'RUNNING' if j == m.R4_JOB else 'COMPLETED',
             'gpu_count': 4, 'reserved_gpu_hours': 4, 'elapsed_seconds': 3600, 'charged_seconds': 3600,
             'start_utc': '2026-12-04T12:00:00', 'end_utc': '2026-12-04T13:00:00'} for j in m.JOB_IDS],
            'ledger': {'authority': 'sacct', 'grant_reserved_gpu_hours_cap': 40,
                       'reserved_gpu_hours_total': 16, 'remaining_reserved_gpu_hours': 24,
                       'maximum_simultaneous_allocated_gpus': 4, 'all_known_allocations_terminal': False},
            'execution/allocation.json': {'job_id': str(m.R4_JOB), 'source_qualification_passed': True},
            'qualification/preflight/runtime.json': {'audit_verdict': 'PASS'},
            'results-decoder-r4/status.json': {'phase': 'supplement_validation', 'execution': 'running', 'attempts': [
                {'deployment': 'results-decoder-r4/off/b1/decoder_jpeg_o64/e2m4', 'status': 'completed'},
                {'deployment': 'results-decoder-r4/on/b1/decoder_jpeg_o64/e2m1', 'status': 'running'}]}}

    def test_four_job_ledger_and_independent_counts(self):
        clean = m.sanitize(self.status)
        self.assertTrue(m.accounting_valid(clean))
        report = m.compact(clean)
        self.assertEqual(report['state'], 'RUNNING')
        self.assertEqual(report['job'], str(m.R4_JOB))
        self.assertEqual(report['counts']['off_completed'], 1)
        self.assertEqual(report['counts']['on_completed'], 0)
        self.assertIsNone(m.stop_reason(clean))

    def test_missing_old_cost_is_not_valid_accounting(self):
        status = copy.deepcopy(self.status); status['jobs'].pop(0)
        self.assertFalse(m.accounting_valid(status))
        self.assertIsNone(m.compact(status)['used_GPUh'])

    def test_wrong_or_duplicate_job_and_summary_rejected(self):
        status = copy.deepcopy(self.status); status['jobs'][0]['job_id'] = m.R4_JOB
        self.assertFalse(m.accounting_valid(status))
        status = copy.deepcopy(self.status); status['ledger']['reserved_gpu_hours_total'] = 3
        self.assertFalse(m.accounting_valid(status))

    def test_new_job_terminal_not_prior_terminal_controls_exit(self):
        self.assertIsNone(m.stop_reason(self.status))
        self.status['jobs'][-1]['state'] = 'COMPLETED'
        self.assertEqual(m.stop_reason(self.status), 'allocation_terminal')

    def test_private_and_performance_fields_not_retained(self):
        self.status['queue_rows'] = ['private scheduler free text']
        self.status['results-decoder-r4/status.json']['performance'] = 123
        self.status['execution/allocation.json']['host'] = 'private identity'
        clean = m.sanitize(self.status)
        self.assertNotIn('queue_rows', clean)
        self.assertNotIn('performance', clean['results-decoder-r4/status.json'])
        self.assertNotIn('host', clean['execution/allocation.json'])

    def test_handoff_preserves_grant_and_original_result_history(self):
        state = {'grant': {'max_cumulative_reserved_gpu_hours': 40},
                 'r3_known_qualification_failure': {'strict_verdict': 'INCONCLUSIVE'}}
        result = m.merged_handoff(state, {'status': self.status, 'captured_utc': '2026-12-05T00:00:00Z'}, 'private/status-snapshots-r4/test.json')
        self.assertEqual(result['grant'], state['grant'])
        self.assertEqual(result['r3_known_qualification_failure'], state['r3_known_qualification_failure'])
        self.assertEqual(result['known_new_gpu_jobs'], m.JOB_IDS)
        self.assertEqual(result['current_total_gpu_hours'], 16)

    def test_cost_reset_is_rejected_even_with_consistent_summary(self):
        for job in (849300, 849407):
            status = copy.deepcopy(self.status)
            row = next(x for x in status['jobs'] if x['job_id'] == job)
            row.update(elapsed_seconds=0, charged_seconds=1, reserved_gpu_hours=4 / 3600,
                       start_utc='2026-12-04T12:00:00', end_utc='2026-12-04T12:00:00')
            status['ledger'].update(reserved_gpu_hours_total=12 + 4 / 3600, remaining_reserved_gpu_hours=28 - 4 / 3600)
            self.assertFalse(m.accounting_valid(status))

    def test_wrong_active_allocation_registry_authority_or_old_nonterminal(self):
        for mutate in (
            lambda s: s.update(active_attempt='attempts/r3'),
            lambda s: s['execution/allocation.json'].update(job_id='850989'),
            lambda s: s['ledger'].update(authority='unknown'),
            lambda s: s['jobs'][0].update(state='RUNNING'),
            lambda s: s['jobs'][0].update(charged_seconds=3599),
        ):
            status = copy.deepcopy(self.status); mutate(status)
            self.assertFalse(m.accounting_valid(status))

    def test_wrong_identity_capture_never_stops_or_updates_active_handoff(self):
        for mutate in (
            lambda s: s.update(active_attempt='attempts/r3'),
            lambda s: s['execution/allocation.json'].update(job_id='850989'),
            lambda s: s['jobs'].pop(),
        ):
            status = copy.deepcopy(self.status); mutate(status)
            status['execution/container-finished.json'] = {'postflight_audit_verdict': 'PASS'}
            status['results-decoder-r4/status.json'].update(execution='completed', phase='finished')
            def fake_run(*a, **k):
                return SimpleNamespace(returncode=0, stdout=json.dumps(status).encode())
            captured = m.capture(Path('.'), Path('unused'), runner=fake_run)
            self.assertEqual(captured['error'], 'status_identity_mismatch')
            self.assertEqual(captured['status'], {})
            self.assertIsNone(captured['stop_reason'])
            previous = {'active_job': str(m.R4_JOB), 'active_phase': 'supplement_validation'}
            merged = m.merged_handoff(previous, captured, 'private/test.json')
            self.assertEqual(merged['active_job'], previous['active_job'])
            self.assertEqual(merged['active_phase'], previous['active_phase'])


if __name__ == '__main__':
    unittest.main()
