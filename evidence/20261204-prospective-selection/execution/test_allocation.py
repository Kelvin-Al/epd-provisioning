import unittest
from allocation import parse_allocation,stop_reason
from resource_guard import epoch

class AllocationTests(unittest.TestCase):
    def setUp(self):
        self.raw='JobId=99 JobState=RUNNING NumCPUs=32 NumNodes=1 AllocTRES=cpu=32,gres/gpu=4,gres/gpu:h800=4 StartTime=2026-12-04T12:00:00 EndTime=2026-12-04T22:00:00'
        self.prior={'charged_reserved_gpu_hours':0,'remaining_reserved_gpu_hours':40,'all_prior_allocations_terminal':True,'cap_reserved_gpu_hours':40}
        self.auth={'latest_full_budget_actual_start_utc':'2026-12-04T17:30:00Z','gpu_hard_stop_utc':'2026-12-05T03:30:00Z','deadline_utc':'2026-12-05T04:00:00Z','allocation_minutes_total_max':600}
        self.now=epoch('2026-12-04T12:00:01Z')
    def parse(self, raw=None):return parse_allocation(raw or self.raw,99,self.prior,self.auth,self.now)
    def test_running(self):self.assertEqual(self.parse()['gpu_count'],4)
    def test_second_rounding_is_upper_cap(self):self.assertTrue(self.parse(self.raw.replace('22:00:00','21:59:59'))['end_utc'].endswith('21:59:59+00:00'))
    def test_failed_prior_cost_limits_end(self):
        self.prior.update(charged_reserved_gpu_hours=1,remaining_reserved_gpu_hours=39)
        self.assertEqual(self.parse()['end_utc'],'2026-12-04T21:45:00+00:00')
    def test_nonrunning(self):
        with self.assertRaises(ValueError):self.parse(self.raw.replace('RUNNING','COMPLETING'))
    def test_wrong_job(self):
        with self.assertRaises(ValueError):self.parse(self.raw.replace('JobId=99','JobId=100'))
    def test_wrong_cpu(self):
        with self.assertRaises(ValueError):self.parse(self.raw.replace('NumCPUs=32','NumCPUs=31'))
    def test_gpu_conflict(self):
        with self.assertRaises(ValueError):self.parse(self.raw.replace('gres/gpu:h800=4','gres/gpu:h800=8'))
    def test_late_start(self):
        self.auth['latest_full_budget_actual_start_utc']='2026-12-04T11:59:59Z'
        with self.assertRaises(ValueError):self.parse()
    def test_insufficient_complete_science(self):
        self.prior.update(charged_reserved_gpu_hours=8,remaining_reserved_gpu_hours=32)
        with self.assertRaises(ValueError):self.parse()
    def test_ledger_missing_prior_terminal(self):
        self.prior['all_prior_allocations_terminal']=False
        with self.assertRaises(ValueError):self.parse()
    def test_nonfinite_ledger(self):
        self.prior.update(charged_reserved_gpu_hours=float('nan'))
        with self.assertRaises(ValueError):self.parse()
    def test_hard_calendar_minimum(self):
        self.auth['gpu_hard_stop_utc']='2026-12-04T21:30:00Z'
        self.assertEqual(self.parse()['end_utc'],'2026-12-04T21:30:00+00:00')
    def test_container_startup_hang_charged_but_bounded(self):
        self.assertEqual(stop_reason(600,36000,600,False,False,False),'preflight_timeout')
    def test_qualified_science_continues_after_preflight(self):
        self.assertIsNone(stop_reason(601,36000,600,True,False,False))
    def test_calendar_stops_even_qualified_or_disconnected(self):
        self.assertEqual(stop_reason(35990,36000,600,True,False,False),'allocation_or_calendar_stop')
    def test_complete_python_stops_lingering_container(self):
        self.assertEqual(stop_reason(1000,36000,600,True,True,False),'finished_record')

if __name__=='__main__':unittest.main()
