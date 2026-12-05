"""Synthetic math/data-boundary tests only. No measured response table is read."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from types import ModuleType
from unittest.mock import patch
_spec = importlib.util.spec_from_file_location('replay', Path(__file__).resolve().parents[1] / 'patch' / 'replay.py')
e = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(e)

C=['1:3','2:2']
F={'lambda_pred':10,'r_pred':1,'mu_pd_pred':2}


def platform():return {'gpu_count':4,'states':{'A':{'state':'A','lambda_actual':10,'muPD_ref':111,'r_ref':222,'response_rates':{'1:3':2,'2:2':4}},'B':{'state':'B','lambda_actual':10,'muPD_ref':333,'r_ref':444,'response_rates':{'1:3':5,'2:2':1}}}}


def windows(count=1,state='A',forecast=None):return [{'actual_state':state,**(forecast or F)} for _ in range(count)]


def fixture():
    tables={'schema_version':1,'kind':'finite_response_tables','platforms':[{'platform':'p4','gpu_count':4,'states':list(platform()['states'].values())}]}
    traces={'schema_version':1,'kind':'frozen_eq4_traces','traces':[{'platform':'p4','family':'stable','seed':seed,'windows':windows(2)} for seed in range(32)]}
    config={'schema_version':1,'kind':'eq4_replay_config','response_tables':{'path':'tables.json','sha256':'a'*64},'traces':{'path':'traces.json','sha256':'b'*64},'W':10,'T':6,'platforms':[{'platform':'p4','initialcfg':'1:3','mirror_initialcfg':'2:2','config_order':C}],'expected_cases':[{'platform':'p4','family':'stable'}],'seeds':list(range(32)),'windows_per_trace':2,'sensitivities':[{'id':'T0','W':10,'T':0}]}
    return config,tables,traces


class MathTests(unittest.TestCase):
    def test_arrival_limited_equal_useful_throughput_never_switches(self):
        forecast=dict(F,lambda_pred=.5)
        for policy in e.ADAPTIVE:
            chosen,_=e.decide('2:2',forecast,C,4,10,1,policy);self.assertEqual(chosen,'2:2')
    def test_switch_cost_charged_to_both_adaptive_policies(self):
        result,_=e.simulate(platform(),windows(),C,'1:3',10,6);p=result['policies'];self.assertEqual(p['no_hysteresis']['net_modeled_volume'],16);self.assertEqual(p['cost_amortized']['net_modeled_volume'],20);self.assertEqual(p['no_hysteresis']['charged_switch_seconds'],6);self.assertEqual(p['no_hysteresis']['ex_post_nonbeneficial_switch_count'],1)
    def test_fixed_other_pays_initial_change_not_free_initial_config(self):
        result,rows=e.simulate(platform(),windows(2),C,'1:3',10,6);fixed=result['policies']['fixed_2:2'];self.assertEqual(fixed['net_modeled_volume'],56);self.assertEqual(fixed['switch_count'],1);self.assertEqual(fixed['charged_switch_seconds'],6);self.assertEqual(result['policies']['fixed_initial']['net_modeled_volume'],40)
    def test_W_le_T_cost_policy_holds_and_score_clamps_downtime(self):
        for W in (5,6):
            chosen,_=e.decide('1:3',F,C,4,W,6,'cost_amortized');self.assertEqual(chosen,'1:3')
            score=e.score(W,6,True,10,4,2);self.assertEqual(score['modeled_volume'],0);self.assertEqual(score['window_local_downtime_s'],W)
    def test_T0_adaptive_choices_scores_and_switches_agree(self):
        seq=windows(1)+windows(1,forecast=dict(F,r_pred=4))+windows(1)
        result,rows=e.simulate(platform(),seq,C,'1:3',10,0);a=result['policies']['no_hysteresis'];b=result['policies']['cost_amortized'];self.assertEqual(a,b);self.assertEqual([x['chosen_config'] for x in rows if x['policy']=='no_hysteresis'],[x['chosen_config'] for x in rows if x['policy']=='cost_amortized'])
    def test_exact_amortized_equality_does_not_switch(self):
        chosen,_=e.decide('1:3',F,C,4,10,5,'cost_amortized');self.assertEqual(chosen,'1:3')
    def test_prediction_r_times_muPD_and_fixed_order_among_strict_benefits(self):
        q,cap=e.prediction({'lambda_pred':100,'r_pred':2,'mu_pd_pred':3},C,4);self.assertEqual(cap,{'1:3':6,'2:2':6});self.assertEqual(q,cap);self.assertEqual(e.decide('2:2',{'lambda_pred':100,'r_pred':2,'mu_pd_pred':3},C,4,10,0,'no_hysteresis')[0],'2:2')
        configs=['2:3','3:2','1:4'];forecast={'lambda_pred':100,'r_pred':1,'mu_pd_pred':2};self.assertEqual(e.decide('1:4',forecast,configs,5,10,0,'no_hysteresis')[0],'2:3')
    def test_stable_configuration_has_no_repeated_switches(self):
        result,_=e.simulate(platform(),windows(24),C,'1:3',100,1)
        for policy in e.ADAPTIVE:self.assertEqual(result['policies'][policy]['switch_count'],1)
    def test_capacity_argmax_precedes_arrival_clipping_and_uses_fixed_order(self):
        configs=['3:4','2:5','1:6'];forecast={'lambda_pred':4,'r_pred':3,'mu_pd_pred':1}
        for policy in e.ADAPTIVE:
            self.assertEqual(e.decide('1:6',forecast,configs,7,10,0,policy)[0],'2:5')
            self.assertEqual(e.decide('3:4',forecast,configs,7,10,0,policy)[0],'3:4')
    def test_actual_values_never_change_decision_sequence(self):
        a,arows=e.simulate(platform(),windows(3),C,'1:3',10,1);other=platform();other['states']['A'].update(lambda_actual=0,muPD_ref=1e8,r_ref=1e-8,response_rates={'1:3':100,'2:2':1});b,brows=e.simulate(other,windows(3),C,'1:3',10,1);self.assertEqual([x['chosen_config'] for x in arows],[x['chosen_config'] for x in brows]);self.assertNotEqual(a['policies']['no_hysteresis']['net_modeled_volume'],b['policies']['no_hysteresis']['net_modeled_volume'])
    def test_myopic_amortization_can_lose_over_multiwindow_horizon(self):
        result,_=e.simulate(platform(),windows(2),C,'1:3',10,6);self.assertLess(result['policies']['cost_amortized']['net_modeled_volume'],result['policies']['no_hysteresis']['net_modeled_volume']);self.assertEqual(result['policies']['cost_amortized']['net_modeled_volume'],40)
    def test_one_window_stale_forecast_can_hurt_and_mirror_is_not_suppressed(self):
        # StateB favors1:3 while frozen stale forecast still favors2:2.
        main,_=e.simulate(platform(),windows(1,'B'),C,'1:3',10,1);mirror,_=e.simulate(platform(),windows(1,'B'),C,'2:2',10,1);self.assertLess(main['policies']['no_hysteresis']['net_modeled_volume'],main['policies']['fixed_initial']['net_modeled_volume']);self.assertEqual(mirror['policies']['no_hysteresis']['switch_count'],0)
    def test_zero_arrival_baseline_ratios_are_undefined_not_zero(self):
        p=platform();p['states']['A']['lambda_actual']=0;result,_=e.simulate(p,windows(),C,'1:3',10,1)
        for row in result['policies'].values():self.assertIsNone(row['relative_to_fixed_initial']['ratio']);self.assertIsNone(row['relative_to_fixed_initial']['relative_difference']);self.assertTrue(row['relative_to_fixed_initial']['baseline_zero_ratio_undefined'])
    def test_expost_nonbeneficial_is_not_fed_back_into_next_decision(self):
        p=platform();p['states']['A']['response_rates']={'1:3':5,'2:2':1};result,_=e.simulate(p,windows(3),C,'1:3',10,1);self.assertEqual(result['policies']['no_hysteresis']['switch_count'],1);self.assertEqual(result['policies']['no_hysteresis']['ex_post_nonbeneficial_switch_count'],1)


class InputTests(unittest.TestCase):
    def test_support_intersection_excludes_missing_cfg_and_physical_oracle(self):
        p=platform();p['states']['A']['response_rates']['3:1']=8;candidates,coverage=e.supported(p,['1:3','2:2','3:1']);self.assertEqual(candidates,C);self.assertFalse(coverage['supported_set_is_full_physical_space']);self.assertEqual(coverage['excluded_from_decisions_and_fixed_references'],['3:1'])
    def test_initial_and_mirror_must_belong_to_supported_intersection(self):
        config,tables,traces=fixture();tables['platforms'][0]['states'][0]['response_rates']['3:1']=1;config['platforms'][0].update(initialcfg='3:1',config_order=['1:3','2:2','3:1'])
        with self.assertRaises(ValueError):e.validate(config,tables,traces)
    def test_missing_duplicate_or_extra_seed_never_selectively_omitted(self):
        for change in ('missing','duplicate','extra','boolseed'):
            config,tables,traces=fixture()
            if change=='missing':traces['traces'].pop()
            elif change=='duplicate':traces['traces'][1]=copy.deepcopy(traces['traces'][0])
            elif change=='extra':traces['traces'].append(dict(traces['traces'][0],seed=100))
            else:config['seeds'][0]=False
            with self.assertRaises(ValueError):e.validate(config,tables,traces)
    def test_zero_negative_bool_nonfinite_fields_rejected_explicitly(self):
        for value in (False,None,'1',float('nan'),float('inf'),-1,0):
            with self.assertRaises(ValueError):e.number(value,'positive',True)
        for key in ('r_pred','mu_pd_pred'):
            with self.assertRaises(ValueError):e.prediction(dict(F,**{key:0}),C,4)
        with self.assertRaises(ValueError):e.score(10,1,True,10,0,1)
    def test_forecast_must_not_accept_actual_state_or_reference_covariates(self):
        with self.assertRaises(ValueError):e.prediction(dict(F,actual_state='A'),C,4)
        with self.assertRaises(ValueError):e.prediction(dict(F,muPD_ref=2),C,4)
    def test_bad_schema_type_unmeasured_state_and_truncated_window_rejected(self):
        for change in ('schema','state','window'):
            config,tables,traces=fixture()
            if change=='schema':tables['schema_version']=True
            elif change=='state':traces['traces'][0]['windows'][0]['actual_state']='unmeasured'
            else:traces['traces'][0]['windows'].pop()
            with self.assertRaises(ValueError):e.validate(config,tables,traces)
    def test_duplicate_JSON_and_overflow_are_rejected(self):
        for data in ('{"x":1,"x":2}','{"x":NaN}','{"x":1e999}'):
            with self.assertRaises(ValueError):e.parse(data)
        with self.assertRaises(ValueError):e.prediction({'lambda_pred':1,'r_pred':1e308,'mu_pd_pred':1e308},C,4)
    def test_safe_relative_sourcepins_refuse_escape_and_wronghash(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);(root/'input.json').write_text('{}')
            for label in ('../outside.json','/absolute','C:path',r'a\b'):
                with self.assertRaises(ValueError):e.pin(root,{'path':label,'sha256':'0'*64})
            with self.assertRaises(ValueError):e.pin(root,{'path':'input.json','sha256':'0'*64})
    def test_full_synthetic_execute_all32_seeds_primary_and_mirror(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);inputs=root/'inputs';inputs.mkdir();config,tables,traces=fixture()
            for name,value in [('tables.json',tables),('traces.json',traces)]:
                raw=(json.dumps(value)+'\n').encode();(inputs/name).write_bytes(raw);config['response_tables' if name=='tables.json' else 'traces']['sha256']=hashlib.sha256(raw).hexdigest()
            (inputs/'config.json').write_text(json.dumps(config));output=root/'output';manifest=e.execute(inputs/'config.json',output);self.assertEqual(manifest['seed_summary_count'],32);self.assertEqual(manifest['primary_perwindow_rows'],32*2*5);self.assertEqual(len(list((output/'summaries').glob('*.json'))),32)
            one=json.loads(next((output/'summaries').glob('*.json')).read_bytes());self.assertEqual(set(one['scenarios']),{'primary__primary','primary__mirror','T0__primary','T0__mirror'})
            disk=json.loads((output/'manifest.json').read_bytes());self.assertEqual(manifest,disk);self.assertNotIn('manifest.json',{row['path'] for row in manifest['files']})
            for row in manifest['files']:self.assertEqual(hashlib.sha256((output/row['path']).read_bytes()).hexdigest(),row['sha256'])
            with self.assertRaises(ValueError):e.execute(inputs/'config.json',output)
    def test_import_is_inert_stdlib_and_no_IO_at_import(self):
        source=Path(e.__file__).read_text();self.assertNotIn('import requests',source);self.assertNotIn('import torch',source);self.assertNotIn('import socket',source)
        module=ModuleType('inert_synthetic_import');module.__file__=e.__file__
        with patch('builtins.open',side_effect=AssertionError('I/O forbidden during import')),patch.object(Path,'open',side_effect=AssertionError('Path I/O forbidden during import')),patch.object(e.os,'open',side_effect=AssertionError('OS I/O forbidden during import')):exec(compile(source,e.__file__,'exec'),module.__dict__)
        self.assertEqual(module.VERSION,e.VERSION)


if __name__=='__main__':unittest.main()
