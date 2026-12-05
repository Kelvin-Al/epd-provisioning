"""Known-answer admission checks; no scheduler, network or GPUs."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('batch_host', Path(__file__).with_name('host.py'))
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)

PLAN = {'latest_full_job_start_utc': '2026-12-05T09:30:00+00:00', 'hard_stop_utc': '2026-12-05T11:00:00+00:00',
        'requested_job_seconds': 5400, 'max_cumulative_reserved_gpu_hours': 8}
BASE = 'JobId=100 JobState=RUNNING NumNodes=1 NumCPUs=32 AllocTRES=cpu=32,mem=96G,node=1,gres/gpu=4 StartTime=2026-12-05T09:00:00 EndTime=2026-12-05T10:30:00'


class ResourceTests(unittest.TestCase):
    def test_valid_ninety_minutes_charges_six_reserved_gpu_hours(self):
        r = host.allocation_record(BASE, '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
        self.assertEqual(r['maximum_reserved_gpu_hours'], 6)
    def test_pending_wrong_job_and_wrong_devices_rejected(self):
        for text in (BASE.replace('RUNNING', 'PENDING'), BASE.replace('JobId=100', 'JobId=101'), BASE.replace('gpu=4', 'gpu=8'), BASE.replace('NumCPUs=32', 'NumCPUs=16')):
            with self.assertRaises(ValueError):
                host.allocation_record(text, '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
    def test_late_start_or_end_rejected(self):
        late = BASE.replace('09:00:00', '10:00:00').replace('10:30:00', '11:30:00')
        with self.assertRaises(ValueError):
            host.allocation_record(late, '100', PLAN, host.epoch('2026-12-05T10:00:01Z'))
    def test_shortened_expired_or_overbudget_allocations_rejected(self):
        with self.assertRaises(ValueError):
            host.allocation_record(BASE.replace('10:30:00', '10:00:00'), '100', PLAN, host.epoch('2026-12-05T09:00:01Z'))
        with self.assertRaises(ValueError):
            host.allocation_record(BASE, '100', PLAN, host.epoch('2026-12-05T10:30:00Z'))
        plan = copy.deepcopy(PLAN)
        plan['max_cumulative_reserved_gpu_hours'] = 5
        with self.assertRaises(ValueError):
            host.allocation_record(BASE, '100', plan, host.epoch('2026-12-05T09:00:01Z'))


if __name__ == '__main__':
    unittest.main()
