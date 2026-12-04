import unittest
from resource_guard import admit_next,epoch,gpu_count,normalize_sacct,summarize

class Guards(unittest.TestCase):
    def rows(self,text,ids=(1,),now='2026-12-05T03:30:00Z'):
        return normalize_sacct(text,ids,epoch(now))
    def test_all_failed_and_cancelled_costs_retained(self):
        text='1|CANCELLED by 999999|0||None|2026-12-04T12:00:00|\n2|FAILED|1|gres/gpu=4|2026-12-04T12:00:00|2026-12-04T12:00:01|'
        result=summarize(self.rows(text,(1,2)))
        self.assertAlmostEqual(result['reserved_gpu_hours_total'],4/3600)
        self.assertEqual(result['jobs'][0]['state'],'CANCELLED')
        self.assertNotIn('999999',str(result))
    def test_conservative_elapsed_and_interval(self):
        result=self.rows('1|COMPLETED|3599|gres/gpu=4|2026-12-04T12:00:00|2026-12-04T13:00:00|')
        self.assertEqual(result[0]['reserved_gpu_hours'],4)
    def test_no_typed_gpu_double_count(self):
        self.assertEqual(gpu_count('cpu=32,gres/gpu=4,gres/gpu:h800=4'),4)
        self.assertEqual(gpu_count('gres/gpu:h800=4'),4)
        with self.assertRaises(ValueError):gpu_count('gres/gpu=4,gres/gpu:h800=8')
    def test_subsecond_allocated_failure_is_not_free_or_invisible(self):
        result=summarize(self.rows('1|FAILED|0|gres/gpu=4|2026-12-04T12:00:00|2026-12-04T12:00:00|'))
        self.assertEqual(result['jobs'][0]['charged_seconds'],1)
        self.assertEqual(result['maximum_simultaneous_allocated_gpus'],4)
    def test_nonfinite_and_fractional_admission_rejected(self):
        for key in ('now','end','latest','requested','required'):
            for bad in (float('nan'),float('inf'),True):
                args={'now':0,'end':36000,'latest':0,'requested':36000,'required':36000};args[key]=bad
                with self.subTest(key=key,bad=bad),self.assertRaises(ValueError):admit_next(summarize([]),*args.values())
        with self.assertRaises(ValueError):admit_next(summarize([]),0,36000,0,36000,.5)
    def test_invalid_ledger_rejected(self):
        for field,value in (('remaining_reserved_gpu_hours',float('nan')),('reserved_gpu_hours_total',-1),('grant_reserved_gpu_hours_cap',41),('all_known_allocations_terminal','True')):
            ledger=summarize([]);ledger[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):admit_next(ledger,0,36000,0,36000,36000)
    def test_step_unknown_duplicate_missing_rejected(self):
        for text in ('1.batch|COMPLETED|0||None|None|','2|COMPLETED|0||None|None|','1|COMPLETED|0||None|None|\n1|COMPLETED|0||None|None|',''):
            with self.subTest(text=text),self.assertRaises(ValueError):self.rows(text)
    def test_nonzero_unknown_gpu_rejected(self):
        with self.assertRaises(ValueError):self.rows('1|FAILED|1||2026-12-04T12:00:00|2026-12-04T12:00:01|')
    def test_terminal_unknown_interval_rejected(self):
        with self.assertRaises(ValueError):self.rows('1|FAILED|1|gres/gpu=4|2026-12-04T12:00:00|Unknown|')
    def test_peak_eight_rejected(self):
        text='1|COMPLETED|60|gres/gpu=4|2026-12-04T12:00:00|2026-12-04T12:01:00|\n2|COMPLETED|60|gres/gpu=4|2026-12-04T12:00:30|2026-12-04T12:01:30|'
        with self.assertRaises(ValueError):summarize(self.rows(text,(1,2)))
    def test_contiguous_allocations_not_overlap(self):
        text='1|COMPLETED|60|gres/gpu=4|2026-12-04T12:00:00|2026-12-04T12:01:00|\n2|COMPLETED|60|gres/gpu=4|2026-12-04T12:01:00|2026-12-04T12:02:00|'
        self.assertEqual(summarize(self.rows(text,(1,2)))['maximum_simultaneous_allocated_gpus'],4)
    def test_running_prevents_replacement(self):
        ledger=summarize(self.rows('1|RUNNING|60|gres/gpu=4|2026-12-05T03:29:00|Unknown|'),now_epoch=epoch('2026-12-05T03:30:00Z'))
        with self.assertRaises(ValueError):admit_next(ledger,0,600,600,60,60)
    def test_exact_budget_and_deadline(self):
        ledger=summarize([])
        self.assertEqual(admit_next(ledger,0,36000,0,36000,36000)['requested_seconds'],36000)
        for arguments in ((1,36000,0,35999,1),(0,35999,0,36000,36000),(0,36000,0,1,2)):
            with self.subTest(args=arguments),self.assertRaises(ValueError):admit_next(ledger,*arguments)
    def test_budget_excess_rejected(self):
        with self.assertRaises(ValueError):summarize(self.rows('1|COMPLETED|36001|gres/gpu=4|2026-12-04T12:00:00|2026-12-04T22:00:00|'))
    def test_full_latest_start_matches_hard_end(self):
        lo=epoch('2026-12-05T01:30:00+08:00');hi=epoch('2026-12-05T11:30:00+08:00')
        self.assertEqual(admit_next(summarize([]),lo,hi,lo,36000,36000)['maximum_four_gpu_reservation_seconds'],36000)

if __name__=='__main__':unittest.main()
