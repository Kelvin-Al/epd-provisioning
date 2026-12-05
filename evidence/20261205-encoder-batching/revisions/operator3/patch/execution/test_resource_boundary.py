"""Known-answer admission checks; no scheduler, network or GPUs."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location('batch_host', Path(__file__).with_name('host.py'))
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)

PLAN = {'latest_full_job_start_utc': '2026-12-05T10:30:00+00:00', 'hard_stop_utc': '2026-12-05T12:00:00+00:00',
        'requested_job_seconds': 5400, 'max_cumulative_reserved_gpu_hours': 8}
BASE = 'JobId=100 JobState=RUNNING NumNodes=1 NumCPUs=32 AllocTRES=cpu=32,mem=96G,node=1,gres/gpu=4 StartTime=2026-12-05T09:00:00 EndTime=2026-12-05T10:30:00 TimeLimit=01:30:00'


class ResourceTests(unittest.TestCase):
    def test_valid_ninety_minutes_charges_six_reserved_gpu_hours(self):
        r = host.allocation_record(BASE, '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
        self.assertEqual(r['maximum_reserved_gpu_hours'], 6)
    def test_pending_wrong_job_and_wrong_devices_rejected(self):
        for text in (BASE.replace('RUNNING', 'PENDING'), BASE.replace('JobId=100', 'JobId=101'), BASE.replace('gpu=4', 'gpu=8'), BASE.replace('NumCPUs=32', 'NumCPUs=16')):
            with self.assertRaises(ValueError):
                host.allocation_record(text, '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
    def test_late_start_rejected(self):
        late = BASE.replace('09:00:00', '10:31:00').replace('10:30:00', '12:01:00')
        with self.assertRaises(ValueError):
            host.allocation_record(late, '100', PLAN, host.epoch('2026-12-05T10:31:01Z'))
    def test_shortened_expired_or_overbudget_allocations_rejected(self):
        with self.assertRaises(ValueError):
            host.allocation_record(BASE.replace('10:30:00', '10:00:00'), '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
        with self.assertRaises(ValueError):
            host.allocation_record(BASE, '100', PLAN, host.epoch('2026-12-05T10:30:00Z'))
        plan = copy.deepcopy(PLAN)
        plan['max_cumulative_reserved_gpu_hours'] = 5
        with self.assertRaises(ValueError):
            host.allocation_record(BASE, '100', plan, host.epoch('2026-12-05T09:00:01Z'))

    def test_end_rounding_shortens_effective_end(self):
        text = BASE.replace('EndTime=2026-12-05T10:30:00', 'EndTime=2026-12-05T10:29:58')
        record = host.allocation_record(text, '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
        self.assertEqual(record['allocation_ends_utc'], '2026-12-05T10:29:58+00:00')
        self.assertEqual(record['maximum_reserved_gpu_hours'], 6)

    def test_later_scheduler_end_never_extends_timelimit(self):
        text = BASE.replace('EndTime=2026-12-05T10:30:00', 'EndTime=2026-12-05T10:30:02')
        record = host.allocation_record(text, '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
        self.assertEqual(record['allocation_ends_utc'], '2026-12-05T10:30:00+00:00')

    def test_node_clock_ahead_two_seconds(self):
        # Scheduler StartTime can be ahead of the host's observed wall clock.
        record = host.allocation_record(BASE, '100', PLAN, host.epoch('2026-12-05T08:59:58Z'))
        self.assertEqual(record['host_minus_scheduler_start_seconds'], -2)
        self.assertEqual(record['allocation_ends_utc'], '2026-12-05T10:30:00+00:00')

    def test_large_clock_or_end_difference_rejected(self):
        for ending in ('10:29:29', '10:30:31'):
            with self.assertRaises(ValueError):
                host.allocation_record(BASE.replace('EndTime=2026-12-05T10:30:00', 'EndTime=2026-12-05T'+ending),
                                       '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
        with self.assertRaises(ValueError):
            host.allocation_record(BASE, '100', PLAN, host.epoch('2026-12-05T08:59:29Z'))

    def test_authoritative_time_limit_required(self):
        for limit in ('01:29:59', '01:30:01', 'UNLIMITED', '01:90:00', 'garbage'):
            with self.assertRaises(ValueError):
                host.allocation_record(BASE.replace('01:30:00', limit), '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
        with self.assertRaises(ValueError):
            host.allocation_record(BASE.replace(' TimeLimit=01:30:00', ''), '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))

    def test_exact_twenty_hk_deadline_never_extended(self):
        text = BASE.replace('StartTime=2026-12-05T09:00:00', 'StartTime=2026-12-05T10:30:00').replace('EndTime=2026-12-05T10:30:00', 'EndTime=2026-12-05T12:00:02')
        record = host.allocation_record(text, '100', PLAN, host.epoch('2026-12-05T10:30:01Z'))
        self.assertEqual(record['allocation_ends_utc'], '2026-12-05T12:00:00+00:00')
        with self.assertRaises(ValueError):
            host.allocation_record(text, '100', PLAN, host.epoch('2026-12-05T12:00:00Z'))

    def test_prior_failed_seconds_not_reset(self):
        plan = copy.deepcopy(PLAN)
        plan['prior_allocations'] = [{'job_id': 1, 'state': 'CANCELLED', 'elapsed_seconds': 0, 'gpu_count': 0, 'reserved_gpu_hours': 0},
                                     {'job_id': 2, 'state': 'FAILED', 'elapsed_seconds': 1, 'gpu_count': 4, 'reserved_gpu_hours': 4/3600}]
        record = host.allocation_record(BASE, '100', plan, host.epoch('2026-12-05T09:00:01Z'))
        self.assertEqual(record['prior_reserved_gpu_hours'], 4/3600)
        self.assertEqual(record['cumulative_reserved_gpu_hours_upper_bound'], 6+4/3600)

    def test_prior_budget_overflow_rejected(self):
        plan = copy.deepcopy(PLAN)
        plan['prior_allocations'] = [{'job_id': 1, 'state': 'FAILED', 'elapsed_seconds': 1801, 'gpu_count': 4, 'reserved_gpu_hours': 1801*4/3600}]
        with self.assertRaisesRegex(ValueError, 'full grant'):
            host.allocation_record(BASE, '100', plan, host.epoch('2026-12-05T09:00:01Z'))

    def test_prior_ledger_unknown_nonfinite_or_inconsistent_rejected(self):
        good = {'job_id': 1, 'state': 'FAILED', 'elapsed_seconds': 1, 'gpu_count': 4, 'reserved_gpu_hours': 4/3600}
        for update in ({'state': 'RUNNING'}, {'reserved_gpu_hours': float('nan')}, {'reserved_gpu_hours': 0},
                       {'elapsed_seconds': -1}, {'gpu_count': True}, {'elapsed_seconds': True}):
            with self.subTest(update=update), self.assertRaises(ValueError):
                host.prior_charge({'prior_allocations': [{**good, **update}]})
        with self.assertRaises(ValueError):
            host.prior_charge({'prior_allocations': [good, good]})

    def test_probe_preserves_only_selected_fields_before_invalid_admission(self):
        text = BASE.replace('RUNNING', 'FAILED') + ' NodeList=synthetic-node UserId=synthetic-user(1) WorkDir=/synthetic/private'
        with tempfile.TemporaryDirectory() as temp:
            host.write_admission_probe(Path(temp), text, '100', 1.0)
            with self.assertRaises(ValueError):
                host.allocation_record(text, '100', PLAN, 1.0)
            raw = (Path(temp)/'admission-probe.json').read_text()
            probe = json.loads(raw)
            self.assertEqual(probe['selected_scheduler_fields']['TimeLimit'], '01:30:00')
            self.assertEqual(probe['selected_scheduler_fields']['JobState'], 'FAILED')
            self.assertNotIn('synthetic-node', raw)
            self.assertNotIn('synthetic-user', raw)
            self.assertNotIn('/synthetic/private', raw)
            with self.assertRaises(FileExistsError):
                host.write_admission_probe(Path(temp), text, '100', 2.0)

    def test_main_records_probe_even_when_admission_validation_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'code/plan').mkdir(parents=True)
            (root/'code/plan/protocol.json').write_text(json.dumps(PLAN))
            with mock.patch.dict(host.os.environ, {'EPD_BATCH_ROOT': temp, 'SLURM_JOB_ID': '100'}), \
                 mock.patch.object(host.subprocess, 'check_output', return_value=BASE.replace('RUNNING', 'FAILED')):
                with self.assertRaises(ValueError):
                    host.main()
            self.assertTrue((root/'admission-probe.json').is_file())
            self.assertFalse((root/'allocation.json').exists())
            self.assertFalse((root/'container.log').exists())


if __name__ == '__main__':
    unittest.main()
