"""Synthetic utility/provenance tests, never reads new performance outcomes."""
import copy
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sp=importlib.util.spec_from_file_location('R4eval',Path(__file__).with_name('evaluate_supplement.py'));e=importlib.util.module_from_spec(sp);sp.loader.exec_module(e)
CORE=Path(__file__).resolve().parents[2]
base=e.program(CORE/'validator/evaluate_selection.py',e.LEGACY,'test_immutable_legacy')
def put(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d),encoding='utf-8')


class UtilityTests(unittest.TestCase):
    def setUp(self):
        self.values={c:{'qualified':True,'utility_rps':(lo+hi)/2,'per_load':{'low':lo,'high':hi}} for c,(lo,hi) in zip(base.CONFIGS,[(2,4),(6,6),(4,4),(8,10)])}
        self.recs={m:{'status':'frozen_calibration_recommendation' if m=='empirical_short_goodput' else 'conditional_recommendation','recommended_config':'e1m4' if m=='empirical_short_goodput' else 'e2m1'} for m in base.METHODS}
    def test_same_original_equal_load_utility_oracle_and_four_methods(self):
        d=e.selection_summary(base,self.values,self.recs);self.assertTrue(d['oracle_complete']);self.assertEqual(d['oracle_utility_rps'],9);self.assertEqual(d['oracle_ties_in_original_order'],['e2m4'])
        m=d['methods']['components_joint'];self.assertEqual(m['observed_selected_utility_rps'],4);self.assertEqual(m['baseline_ratio'],4/3);self.assertEqual(m['relative_oracle_regret'],5/9);self.assertEqual(m['per_load']['high']['absolute_oracle_regret_rps'],6)
        self.assertEqual(d['methods']['empirical_short_goodput']['observed_selected_utility_rps'],6)
    def test_missing_any_required_window_nulls_all_oracle_metrics_even_complete_load(self):
        self.values['e2m4'].update(qualified=False,utility_rps=None);self.values['e2m4']['per_load']['high']=None;d=e.selection_summary(base,self.values,self.recs)
        self.assertFalse(d['oracle_complete']);self.assertIsNone(d['methods']['components_joint']['relative_oracle_regret']);self.assertIsNone(d['methods']['components_joint']['per_load']['low']['relative_oracle_regret']);self.assertEqual(d['methods']['components_joint']['observed_selected_utility_rps'],4)
    def test_ABSTAIN_never_imputed_zero_or_diagnostic_fallback(self):
        self.recs['components_joint'].update(status='ABSTAIN',recommended_config=None);d=e.selection_summary(base,self.values,self.recs)['methods']['components_joint'];self.assertFalse(d['recommendation_coverage']);self.assertIsNone(d['observed_selected_utility_rps']);self.assertIsNone(d['relative_oracle_regret'])
    def test_zero_baseline_oracle_and_original_tie_order(self):
        for row in self.values.values():row.update(utility_rps=0,per_load={'low':0,'high':0})
        d=e.selection_summary(base,self.values,self.recs);self.assertEqual(d['oracle_ties_in_original_order'],list(base.CONFIGS));m=d['methods']['components_joint'];self.assertIsNone(m['baseline_ratio']);self.assertIsNone(m['relative_oracle_regret']);self.assertTrue(m['top1_correct'])
    def test_original_numerical_tie_tolerance(self):
        self.values['e2m1'].update(utility_rps=9-5e-13,per_load={'low':9-5e-13,'high':9-5e-13});d=e.selection_summary(base,self.values,self.recs);self.assertEqual(d['oracle_ties_in_original_order'],['e2m1','e2m4']);self.assertTrue(d['methods']['X_only_joint']['top1_correct'])


class OrderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.state={'execution':'completed','phase':'finished','attempts':[]}
        for i,(cfg,mode) in enumerate(e.ORDER):
            label=f'results-decoder-r4/{mode}/b1/decoder_jpeg_o64/{cfg}';start=i*1_000_000_000_000;end=start+900_000_000_000
            row={'deployment':label,'workload_id':'decoder_jpeg_o64','config_id':cfg,'mode':mode,'cap_seconds':900,'status':'completed','started_mono_ns':start,'finished_mono_ns':end};self.state['attempts'].append(row);put(self.root/label/'status.json',{'started_mono_ns':start+1,'finished_mono_ns':end-1})
    def test_all_five_exact_isolated_order_and_real_time_containment(self):self.assertEqual(e.attempt_order(self.root,self.state),{'off_order_issues':[],'diagnostic_order_issues':[],'cross_contamination_issues':[]})
    def test_duplicate_wrong_namespace_or_overlap_rejected(self):
        for mutation in ('duplicate','originalnamespace','overlap'):
            state=copy.deepcopy(self.state)
            if mutation=='duplicate':state['attempts'][1]=copy.deepcopy(state['attempts'][0])
            elif mutation=='originalnamespace':state['attempts'][0]['deployment']='results/validation/b1/decoder_jpeg_o64/e2m4'
            else:state['attempts'][1]['started_mono_ns']=1
            self.assertTrue(e.attempt_order(self.root,state)['off_order_issues'])
    def test_partial_actual_data_not_full_oracle_proof(self):
        state=copy.deepcopy(self.state);state['execution']='failed';state['attempts']=state['attempts'][:3];self.assertIn('four_actual_off_attempts_missing',e.attempt_order(self.root,state)['off_order_issues'])
    def test_failed_last_diagnostic_keeps_valid_off_order_separate(self):
        state=copy.deepcopy(self.state);state['execution']='failed';state['attempts'][-1]['status']='failed';d=e.attempt_order(self.root,state);self.assertEqual(d['off_order_issues'],[]);self.assertTrue(d['diagnostic_order_issues'])
    def test_missing_completed_attempt_record_rejected(self):
        state=copy.deepcopy(self.state);state['attempts']=[];self.assertTrue(e.attempt_order(self.root,state)['off_order_issues'])
    def test_actual_controller_row_inclusive900_bound_even_when_pool_fits(self):
        state=copy.deepcopy(self.state);state['attempts'][0]['finished_mono_ns']+=1_000_000_000
        d=e.attempt_order(self.root,state);self.assertIn('actual_attempt_exceeds_inclusive_900s',d['off_order_issues'])
    def test_diagnostic_only_wrong_metadata_or_overlong_keeps_off4_order(self):
        for mutation in ('metadata','overlong','missing','malformed'):
            state=copy.deepcopy(self.state)
            if mutation=='metadata':state['attempts'][-1]['mode']='off'
            elif mutation=='overlong':state['attempts'][-1]['finished_mono_ns']+=1_000_000_000
            elif mutation=='missing':state['attempts'].pop()
            else:state['attempts'][-1]=None
            d=e.attempt_order(self.root,state);self.assertEqual(d['off_order_issues'],[]);self.assertEqual(d['cross_contamination_issues'],[]);self.assertTrue(d['diagnostic_order_issues'])
    def test_explicit_diagnostic_overlap_invalidates_off_comparison(self):
        state=copy.deepcopy(self.state);state['attempts'][-1]['started_mono_ns']=state['attempts'][3]['started_mono_ns']+1
        self.assertTrue(e.attempt_order(self.root,state)['cross_contamination_issues'])



class BindingTests(unittest.TestCase):
    def test_byte_exact_reviewed_dependency_is_inert(self):
        p=Path(__file__).with_name('diagnostic_support.py');self.assertEqual(e.sha(p),e.SUPPORT);support=e.program(p,e.SUPPORT,'test_support');self.assertTrue(callable(support.qualified_window))
    def test_global_missing_capture_is_INCONCLUSIVE_without_imputed_rows(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/'capture';root.mkdir();out=Path(t)/'analysis.json'
            with contextlib.redirect_stdout(io.StringIO()):e.main(['--root',str(root),'--aux-manifest-sha256','0'*64,'--control-sha256','0'*64,'--approval-sha256','0'*64,'--output',str(out)])
            d=json.loads(out.read_bytes());self.assertEqual(d['supplement_status'],'INCONCLUSIVE');self.assertTrue(d['no_observations_imputed']);self.assertNotIn('selection_descriptive',d)
    def proof_fixture(self,root,third_seconds=32000):
        admission=Path(__file__).parents[1]/'execution/admission.py';guard=e.program(admission,e.sha(admission),'proof_real_R4_guard')
        rows=[];start=guard.epoch('2026-12-04T05:00:00Z')
        for job,seconds in zip((849300,849407,850989),(231,2004,third_seconds)):
            rows.append({'job_id':job,'state':'COMPLETED','gpu_count':4,'elapsed_seconds':seconds,'charged_seconds':seconds,'reserved_gpu_hours':seconds*4/3600,'start_utc':guard.iso(start),'end_utc':guard.iso(start+seconds)});start+=seconds+60
        used=sum(r['reserved_gpu_hours'] for r in rows)
        ledger={'authority':'sacct','grant_reserved_gpu_hours_cap':40,'all_known_allocations_terminal':True,'jobs':rows,'reserved_gpu_hours_total':used,'remaining_reserved_gpu_hours':40-used,'maximum_simultaneous_allocated_gpus':4}
        path=root/'execution/prior-resource-ledger.json';put(path,ledger)
        proof={'status':'NOT_RUN','plan_sha256':e.PLAN,'logical_block':4,'sampling_started':False,'source_control_sha256':'c'*64,'source_approval_sha256':'a'*64,'prior_ledger_sha256':e.sha(path),'reason':'remaining whole grant insufficient'}
        put(root/'execution/not-run.json',proof)
        return {'guard':guard,'control_sha256':'c'*64,'approval_sha256':'a'*64,'plan':{'allocation':{'required_prior_job_ids':[849300,849407,850989]}},'source_sha256':{'code/aux-frozen-identities.json':'c'*64}},ledger,proof
    def test_bound_nonadmission_replays_real_ledger_below_admission_floor(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);context,ledger,proof=self.proof_fixture(root);d=e.not_run_proof(root,context)
            self.assertEqual(d['supplement_status'],'NOT_RUN');self.assertLess(d['prior_remaining_reserved_gpu_hours'],7.05);self.assertNotIn('selection_descriptive',d)
    def test_actual_partial_sampling_cannot_be_erased_by_NOT_RUN_proof(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);context,_,_=self.proof_fixture(root);(root/'results-decoder-r4').mkdir();self.assertIsNone(e.not_run_proof(root,context))
    def test_stale_or_unbound_NOT_RUN_control_approval_ledger_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);context,_,original=self.proof_fixture(root)
            for key in ('source_control_sha256','source_approval_sha256','prior_ledger_sha256'):
                proof=copy.deepcopy(original);proof[key]='0'*64;put(root/'execution/not-run.json',proof)
                with self.assertRaisesRegex(ValueError,'binding'):e.not_run_proof(root,context)
    def test_bound_hash_cannot_conceal_reset_nonterminal_or_incomplete_ledger(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);context,original,proof=self.proof_fixture(root)
            for change in ('reset','nonterminal','missing'):
                ledger=copy.deepcopy(original)
                if change=='reset':ledger['jobs'][0]['charged_seconds']=0
                elif change=='nonterminal':ledger['jobs'][0]['state']='RUNNING'
                else:ledger['jobs'].pop()
                put(root/'execution/prior-resource-ledger.json',ledger);proof['prior_ledger_sha256']=e.sha(root/'execution/prior-resource-ledger.json');put(root/'execution/not-run.json',proof)
                with self.assertRaises(ValueError):e.not_run_proof(root,context)
    def test_NOT_RUN_cannot_bypass_external_source_header(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self.proof_fixture(root)
            with patch.object(e,'source_header',side_effect=ValueError('external source differs')) as source:
                with self.assertRaisesRegex(ValueError,'external source'):e.evaluate(SimpleNamespace(root=root,aux_manifest_sha256='x',control_sha256='y',approval_sha256='z'))
                source.assert_called_once()
    def test_wrong_valid40hex_forecast_publication_rejected_before_runtime(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);put(root/'code/aux-code-manifest.json',{'files':[{'path':'supplement-decoder-r4/execution/admission.py','sha256':'g'*64}]})
            guard=SimpleNamespace(source_contract=lambda *_:({},{},{'forecast_public_commit':'0'*40}))
            with patch.object(e,'sha',side_effect=lambda p:'a'*64 if Path(p).name=='aux-code-manifest.json' else 'c'*64),patch.object(e,'program',return_value=guard):
                with self.assertRaisesRegex(ValueError,'publication'):e.source_header(root,'a'*64,'c'*64,'x'*64)



if __name__=='__main__':unittest.main()
