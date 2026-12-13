"""Pure synthetic selection/aggregate-clock checks; no campaign data."""
import copy
import importlib.util
from pathlib import Path
import unittest

p=Path(__file__).with_name('diagnose_encoder.py')
spec=importlib.util.spec_from_file_location('secondary_encoder',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class Tests(unittest.TestCase):
    def fixture(self):
        cells=[];forecast={'forecasts':[]}
        for B in ['B1','B4']:
            for workload in ['synthetic-mixed','synthetic-cold']:
                forecast['forecasts'].append({'B':B,'workload':{'workload_id':workload},'PD':{'rps':20},
                    'methods':{'full_lane':{'encoder_reference_rps_per_E':20}}})
                for split in ['1:3','2:2','3:1']:
                    cells.append({'B':B,'workload':workload,'split':split,'deployment':'synthetic-'+B+'-'+split,'wave':workload,
                        'completion_windows':{'primary':{'SSE_rps':1}}})
        return cells,forecast

    def test_strict_capacity_criterion_selects_all_four_and_excludes_tie(self):
        cells,f=self.fixture();rows=m.classify(cells,f)
        chosen=[x for x in rows if x['selected_by_frozen_reference_only']]
        self.assertEqual(len(chosen),4)
        self.assertTrue(all(x['split']=='1:3' for x in chosen))
        self.assertFalse(any(x['selected_by_frozen_reference_only'] for x in rows if x['split']=='2:2'))

    def test_observed_bad_or_good_results_cannot_change_selection(self):
        cells,f=self.fixture();before=m.classify(cells,f)
        for i,cell in enumerate(cells):cell['completion_windows']['primary']['SSE_rps']=0 if i%2 else 1e6
        self.assertEqual(before,m.classify(cells,f))

    def test_B4_shared_worker_intervals_allow_multiple_points_without_unique_binding(self):
        result=m.feasible_match([(10,20),(10,21)],[11,12])
        self.assertTrue(result['feasible']);self.assertEqual(result['matched'],2)
        self.assertFalse(m.feasible_match([(10,20),(10,21)],[11])['feasible'])

    def test_GET_samples_must_be_fully_contained_and_missing_not_zero(self):
        rows=[{'start_ns':0,'end_ns':11,'waiting':99,'running':1},
              {'start_ns':12,'end_ns':18,'waiting':3,'running':1},
              {'start_ns':19,'end_ns':21,'waiting':99,'running':1}]
        view=m.queue_summary(rows,10,20)
        self.assertEqual(view['fully_contained_GET_samples'],1)
        self.assertEqual(view['waiting_mean'],3)
        self.assertIsNone(m.queue_summary([],10,20)['waiting_mean'])


if __name__=='__main__':unittest.main(verbosity=2)
