"""Independent CPU counterexamples and real-reducer schema seam; no outcomes."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'analysis'))
sys.path.insert(0,str(ROOT/'e2'))
import evaluate_heldout as e
from test_evaluate_heldout import Fixture,write
import reduce_profile as reducer
import test_reduce_profile as reducer_fixture


class RowSeamInputs:
    """Schema seam only, not a substitute for the separately tested Inputs seal."""
    def __init__(self,root,code,token):
        self.root,self.code,self.token=root,code,token
        self.sources={};self.capture_files={}
    def read(self,path,expected=None,unbound=False):
        path=Path(path)
        if path.parent==self.code/'plan' and path.name in ('traffic-features.json',self.token.name):path=self.token
        raw=path.read_bytes();digest=e.sha(raw)
        if expected is not None:e.require(digest==expected,'independent_seam_source_SHA')
        if path.is_relative_to(self.root):self.sources[path.relative_to(self.root).as_posix()]=digest
        return raw
    def doc(self,path,expected=None,unbound=False):return e.document(self.read(path,expected,unbound))


class IndependentHeldoutTests(unittest.TestCase):
    def test_all_inventory_runtime_leaves_are_checked_not_only_report_sources(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'validator') as temp:
            f=Fixture(Path(temp))
            write(f.root/'unused-runtime.json',{'closed':True});f.seal()
            write(f.root/'unused-runtime.json',{'closed':False})
            with self.assertRaises(e.Invalid):e.evaluate(f.args)

    def test_actual_reducer_report_to_evaluate_cell_schema(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'validator') as temp:
            base=Path(temp);args=reducer_fixture.file_fixture(base)
            token,_=reducer_fixture.FileTests().token_log(base,args)
            actual=reducer.analyze(args)
            self.assertEqual(actual['qualification']['source_capture_protocol'],'PASS')
            self.assertTrue(actual['qualification']['capture_complete'])
            self.assertEqual(actual['completion_windows']['primary']['SSE_success_DONE_count'],0)
            self.assertEqual(actual['completion_windows']['full']['SSE_success_DONE_count'],2)
            profile='profile.json';write(base/profile,actual)
            manifest=e.document(args.manifest.read_bytes());inventory=e.document((args.inputs/'prepared-manifest.json').read_bytes())
            plan={'settings':e.document((args.deployment/'deployment-config.json').read_bytes())['settings']}
            cell={'cell_id':'dep/service','deployment_dir':'dep','B':'B4','split':'2:2','encoders':2,'pd':2,
                  'workload_id':'synthetic_fixture','load_id':'service','wave_id':'service','manifest':'manifest.json',
                  'profile_file':profile,'closed_index_file':'closed.json'}
            entry={'file':profile,'phase':'heldout','B':'B4','workload_id':'synthetic_fixture','deployment_dir':'dep',
                   'run_dir':'service/service','manifest':'manifest.json','profile_id':profile,'sha256':e.sha((base/profile).read_bytes())}
            forecast={'methods':{'full_lane':{'conditional_hybrid':{'status':'conditional_hybrid_prediction',
                       'recommended_split':'2:2','scores':[{'split':split,'conditional_response_reference_rps':rate} for split,rate in zip(e.SPLITS,(2,3,1))]}}}}
            source=RowSeamInputs(base,ROOT,token);source.capture_files[profile]={}
            context=(args.inputs,e.Inputs.inventory(inventory),actual['static_inputs_sha256'],actual['input_inventory_sha256'])
            row=e.evaluate_cell(source,'e2',plan,cell,{profile:entry},{profile:entry},forecast,True,context,[])
            self.assertTrue(row['qualified_for_comparison'],row['issues'])
            self.assertEqual(row['raw_metrics']['latency_all_primary_offer_cohort'],actual['latency_all_primary_offer_cohort'])
            self.assertEqual(row['raw_metrics']['SLO_reference'],actual['SLO_reference'])
            self.assertEqual(row['raw_metrics']['native_E_ready'],actual['native_E_ready'])
            gap=row['methods']['full_lane']['qualified_comparison']['response_prediction_gap']
            self.assertEqual(gap['absolute_rps'],3);self.assertIsNone(gap['absolute_relative'])

    def test_e3_capped_ties_do_not_change_frozen_action_and_partial_has_no_oracle(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'validator') as temp:
            f=Fixture(Path(temp),'e3');result=e.evaluate(f.args)
            for row in result['cells']:
                if row['load_id']=='low':
                    value=row['methods']['full_lane']
                    self.assertEqual(value['response_prediction_rps'],10)
                    self.assertEqual(value['frozen_recommended_split'],'2:2')
            f.change_report(0,lambda report:report['qualification'].update(capture_complete=False))
            result=e.evaluate(f.args);group=result['groups'][0]
            self.assertFalse(group['complete_oracle_available']);self.assertIsNone(group['observed_oracle'])
            self.assertTrue(all(x['absolute_regret_rps'] is None for x in group['methods'].values()))
            self.assertIsNotNone(result['cells'][0]['raw_metrics'])


if __name__=='__main__':unittest.main(verbosity=2)
