"""Independent source/CPU probes; no model, remote, GPU or real outcomes."""
import copy
import importlib.util
import math
from pathlib import Path
import random
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'e2'));sys.path.insert(0,str(ROOT/'predictor'))
import reduce_profile as reducer
import freeze_forecast as forecast


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


raw_fixture=load('independent_raw_fixture',ROOT/'e2/test_reduce_profile.py')
freeze_fixture=load('independent_forecast_fixture',ROOT/'predictor/test_freeze_forecast.py')


class ReviewTests(unittest.TestCase):
    def test_batch_and_thread_denominators_known_answer(self):
        run,events,known,outputs,light,native,roles=raw_fixture.fixture()
        journal=reducer.journal_account(run,events,known,outputs,'backlog')
        reduced=reducer.resource_account(run,journal,light,native,roles,4,{})
        self.assertEqual(reduced['counts']['encoded_images'],2)
        self.assertEqual(reduced['normalized_lane_ms'],{'media_pool':5,'processor':20,'worker_X':100})
        self.assertEqual(reduced['CUDA']['sum_ms_once'],100)
        self.assertEqual(reduced['CUDA_elapsed_ms_per_image'],50)
        self.assertEqual(reduced['physical_forward_histograms']['full_prefix_call_size'],{'2':1})
    def test_missing_member_processor_and_duplicate_forward_fail_closed(self):
        for mutation in ('processor','duplicate_forward'):
            data=list(raw_fixture.fixture())
            if mutation=='processor':
                data[4]=[row for row in data[4] if not (row['event']=='native_processor' and row['request_id'].endswith('000001'))]
            else:data[4].append(copy.deepcopy(next(row for row in data[4] if row['event']=='physical_forward')))
            journal=reducer.journal_account(data[0],data[1],data[2],data[3],'backlog')
            with self.assertRaises(reducer.InvalidEvidence):reducer.resource_account(data[0],journal,data[4],data[5],data[6],4,{})
    def test_aggregate_ready_missing_is_not_API_return_imputation(self):
        data=list(raw_fixture.fixture());data[5]=[row for row in data[5] if row.get('stage')!='output_ready']
        journal=reducer.journal_account(data[0],data[1],data[2],data[3],'backlog')
        reduced=reducer.resource_account(data[0],journal,data[4],data[5],data[6],4,{})
        self.assertFalse(reduced['native_E_ready']['capture_coverage_complete'])
        self.assertIsNone(reduced['native_E_ready']['primary_count'])
    def test_capacity_graph_expectations_and_classic_exact_equality(self):
        rng=random.Random(7121223)
        for _ in range(100):
            values={name:[rng.uniform(.1,5),rng.uniform(0,.2),rng.uniform(0,.01) if degree==2 else 0]
                    for name,degree in forecast.LANE_DEGREES.items()}
            fits={name:{'scaled_coefficients_abc':v,'calibration_range':[1,7744]} for name,v in values.items()}
            tokens=[196,2304,6084,2304]
            target={'expected_V':tokens,'workload_id':'fixture','output_tokens':8}
            result=forecast.forecasts(fits,[target],{('B1','fixture',8):{'rps':17}},'B1')[0]
            expected={name:math.fsum(a+b*(v/4096)+c*(v/4096)**2 for v in tokens)/len(tokens)
                      for name,(a,b,c) in values.items()}
            rate=1000/max(expected[name] for name in ('media_pool','processor','worker_X'))
            self.assertEqual(result['methods']['full_lane']['encoder_reference_rps_per_E'],rate)
            self.assertEqual(result['methods']['full_lane'],result['methods']['same_information_classic'])
            self.assertTrue(result['same_information_classic_exact_equal'])
    def test_hybrid_direct_enumeration_zero_and_tie_policy(self):
        rng=random.Random(7121224)
        for _ in range(100):
            e,p=rng.uniform(.01,100),rng.uniform(0,100)
            result=forecast.hybrid(e,p)
            expected=[min(n*e,(4-n)*p) for n in (1,2,3)]
            self.assertEqual([row['conditional_response_reference_rps'] for row in result['scores']],expected)
            best=max(expected);i=next(i for i,value in enumerate(expected) if best-value<=1e-12)
            self.assertEqual(result['recommended_split'],('1:3','2:2','3:1')[i])
        self.assertEqual(forecast.hybrid(2,0)['status'],'ABSTAIN')
        self.assertIsNone(forecast.hybrid(2,None)['recommended_split'])
    def test_profile_mutation_no_partial_anchor_fit(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture=freeze_fixture.Fixture(Path(temporary))
            fixture.change_report(fixture.index['profiles'][0],'backlog',lambda row:row['normalized_lane_ms'].update(processor=None))
            result=forecast.freeze(fixture.args)
            self.assertEqual(result['fit_models']['B1'],{})
            self.assertTrue(result['fit_models']['B4'])
            self.assertTrue(all(row['methods']['full_lane']['conditional_hybrid']['recommended_split'] is None
                                for row in result['forecasts'] if row['B']=='B1'))
    def test_nested_deployment_inventory_cannot_read_heldout_result(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture=freeze_fixture.Fixture(Path(temporary))
            path=fixture.root/'calibration/B1/heldout/forbidden-result.json'
            identity=freeze_fixture.write(path,{'synthetic_outcome':'must_not_be_read'})
            fixture.change_report(fixture.index['profiles'][0],'backlog',
                lambda row:row['source_sha256'].update({'deployment/heldout/forbidden-result.json':identity}))
            result=forecast.freeze(fixture.args)
            self.assertNotIn('calibration/B1/heldout/forbidden-result.json',result['source_sha256'])
            self.assertFalse(result['fit_models'].get('B1'))
    def test_runtime_descriptor_cannot_directly_read_validation(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture=freeze_fixture.Fixture(Path(temporary))
            identity=freeze_fixture.write(fixture.root/'validation/runtime.json',
                                          (fixture.root/'qualification/runtime.json').read_bytes())
            fixture.index['runtime_descriptor']={'file':'validation/runtime.json','sha256':identity}
            fixture.save_index();result=forecast.freeze(fixture.args)
            self.assertNotIn('validation/runtime.json',result['source_sha256'])
            self.assertEqual(result['status'],'ABSTAIN')
    def test_direct_response_is_same_layout_only_and_zero_is_not_dropped(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture=freeze_fixture.Fixture(Path(temporary));result=forecast.freeze(fixture.args)
            method=result['forecasts'][0]['methods']['direct_calibration_response_polynomial']
            self.assertAlmostEqual(method['same_layout']['response_prediction_rps'],20.)
            self.assertEqual(method['same_layout']['split'],'1:3')
            self.assertIsNone(method['encoder_reference_rps_per_E'])
            self.assertIsNone(method['conditional_hybrid']['recommended_split'])
            entry=fixture.index['profiles'][0]
            def zero(row):row['completion_windows']['primary'].update(SSE_success_DONE_count=0,SSE_success_DONE_rps=0.)
            fixture.change_report(entry,'backlog',zero)
            result=forecast.freeze(fixture.args)
            self.assertNotIn('direct_response',result['fit_models']['B1'])
            self.assertEqual(len(result['fit_models']['B1']['worker_X']['training_V']),5)
            self.assertTrue(all(row['methods']['direct_calibration_response_polynomial']['status']=='ABSTAIN'
                                for row in result['forecasts'] if row['B']=='B1'))


if __name__=='__main__':unittest.main()
