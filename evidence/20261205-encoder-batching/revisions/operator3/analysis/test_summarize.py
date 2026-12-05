"""Synthetic postprocessing tests only; no real future experiment read/run."""
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('batching_summary',HERE/'summarize.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)


def put(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value)+'\n',encoding='utf-8')


def fixture(root):
    bindings={}
    for B in ('B1','B4'):
        for phase in ('serial','backlog'):
            path=root/f'calibration/{B}/{phase}-profile.json'
            put(path,{'qualification':'PASS','dominant_audited_lane':'encoder_worker','scope':'synthetic only'})
            bindings[f'calibration_profiles/{B}/{phase}-profile.json']=hashlib.sha256(path.read_bytes()).hexdigest()
    pred={B:{'resource_lane_conditional_ceiling_rps':25 if B=='B1' else 30,'GPU_elapsed_inverse_diagnostic_rps':35 if B=='B1' else 60,'serial_API_inverse_diagnostic_rps':9} for B in ('B1','B4')}
    put(root/'forecast.json',{'qualification':'PASS','analysis_source_sha256':s.ANALYZER_SHA,'source_profiles_sha256':bindings,'predictions':pred})
    for case,pair,B,maximum in s.CASES:
        api={('B1',1):10,('B4',1):20,('B1',2):12,('B4',2):18}[B,pair]
        p={'qualification':'PASS','analysis_version':'batch-analysis-1.0.0','analysis_source_sha256':s.ANALYZER_SHA,
           'encoder_max_seqs':maximum,'checks':{'physical_batch_demonstrated':True,'PD_nonbinding_operational_condition':True},
           'completion_windows':{'primary':{'interval_s':[30,210],'seconds':180,'encoder_API_return_count':api*180,'encoder_API_return_rps':api,
                                            'SSE_success_DONE_count':(api-1)*180,'SSE_success_DONE_rps':api-1}},
           'primary_contained_physical_batch_call_histogram':{'1':100} if B=='B1' else {'4':50},
           'counts':{'actual_offered':4000,'encoded_images':4000,'successful_physical_calls':4000//maximum,'selected_terminal_statuses':{'success':4000}},
           'used_image_sha256':[str(pair)*64],'client_source_sha256':'c'*64,'hook_source_sha256':'d'*64,'runtime_qualification_sha256':'e'*64,
           'PD_nonbinding':{'qualification':'PASS'},'dominant_audited_lane':'encoder_worker','GPU_elapsed_ms_per_image':5,'failures_or_unknown':[]}
        put(root/f'validation/{case}/service-profile.json',p)


class SummaryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='synthetic-batching-summary-');self.addCleanup(temp.cleanup)
        self.base=Path(temp.name);self.root=self.base/'results';self.root.mkdir()

    def test_all_four_order_and_known_pair_differences(self):
        fixture(self.root);r=s.summarize(self.root)
        self.assertEqual([x['case'] for x in r['comparison']],[x[0] for x in s.CASES]);self.assertEqual(r['forecast_bindings_qualification'],'PASS')
        self.assertEqual(r['pairs'][0]['B4_minus_B1_encoder_API_return_rps'],10)
        self.assertEqual(r['pairs'][1]['B4_minus_B1_encoder_API_return_rps'],6)
        self.assertEqual(r['descriptive_pair_statistics']['B4_minus_B1_encoder_API_return_rps']['mean'],8)
        self.assertEqual(r['comparison'][1]['primary_contained_physical_image_histogram_derived'],{'4':200})

    def test_missing_notrun_and_partial_attempt_inconclusive_no_zero_fill(self):
        r=s.summarize(self.root);self.assertEqual([x['measurement_state'] for x in r['comparison']],['NOT_RUN']*4)
        self.assertTrue(all(x['reported_encoder_API_return_rps'] is None for x in r['comparison']))
        put(self.root/'validation/pair1-B1/status.json',{'execution':'failed'})
        self.assertEqual(s.summarize(self.root)['comparison'][0]['measurement_state'],'INCONCLUSIVE')

    def test_unqualified_numeric_preserved_but_not_used_for_pair(self):
        fixture(self.root);path=self.root/'validation/pair1-B4/service-profile.json';p=json.loads(path.read_bytes());p['qualification']='INCONCLUSIVE';p['checks']['physical_batch_demonstrated']=False;put(path,p)
        r=s.summarize(self.root);row=r['comparison'][1]
        self.assertEqual(row['reported_encoder_API_return_rps'],20);self.assertIsNone(row['qualified_encoder_API_return_rps'])
        self.assertIsNone(r['pairs'][0]['B4_minus_B1_encoder_API_return_rps'])
        self.assertEqual(r['descriptive_pair_statistics']['B4_minus_B1_encoder_API_return_rps']['n'],1)

    def test_stale_forecast_calibration_hash_is_not_prospective(self):
        fixture(self.root);put(self.root/'calibration/B4/backlog-profile.json',{'changed':'synthetic'})
        r=s.summarize(self.root);self.assertEqual(r['forecast_bindings_qualification'],'INCONCLUSIVE')
        self.assertFalse(r['comparison'][0]['prospective_comparison_eligible']);self.assertTrue(r['pairs'][0]['observation_pair_eligible'])

    def test_pair_image_mismatch_no_paired_metric_and_zero_denominator(self):
        fixture(self.root);path=self.root/'validation/pair1-B4/service-profile.json';p=json.loads(path.read_bytes());p['used_image_sha256']=['different'];put(path,p)
        r=s.summarize(self.root);self.assertFalse(r['pairs'][0]['observation_pair_eligible']);self.assertIsNone(r['pairs'][0]['B4_over_B1_encoder_API_return_rps'])
        self.assertIsNone(s.ratio(1,0));self.assertEqual(s.ratio(0,1),0)

    def test_negative_paired_difference_is_retained_in_descriptive_statistics(self):
        fixture(self.root);path=self.root/'validation/pair2-B4/service-profile.json';p=json.loads(path.read_bytes())
        p['completion_windows']['primary']['encoder_API_return_rps']=10;put(path,p)
        r=s.summarize(self.root);stat=r['descriptive_pair_statistics']['B4_minus_B1_encoder_API_return_rps']
        self.assertEqual(r['pairs'][1]['B4_minus_B1_encoder_API_return_rps'],-2)
        self.assertEqual(stat,{'n':2,'mean':4.0,'min':-2.0,'max':10.0})

    def test_output_fresh_disjoint_and_source_unchanged(self):
        fixture(self.root);before={p.relative_to(self.root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*') if p.is_file()}
        out=self.base/'report';s.execute(self.root,out)
        after={p.relative_to(self.root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
        with (out/'comparison.csv').open() as stream:self.assertEqual(len(list(csv.DictReader(stream))),4)
        self.assertIn('separately calibrated',(out/'SUMMARY.md').read_text())
        with self.assertRaises(ValueError):s.execute(self.root,out)
        with self.assertRaises(ValueError):s.execute(self.root,self.root/'nested-report')


if __name__=='__main__':unittest.main()
