"""Known-answer and tamper tests; all input/runner runs are synthetic only."""
import copy
import csv
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('independent_replay_checker',HERE/'check_replay.py')
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
RUNNER_SHA='e8d6dc1f63eb379808b2d4d9d3714f022c668af548fced031694f88cfcc0fb04'
RUNNER=HERE/'replay.py' if (HERE/'replay.py').is_file() else HERE.parent/'patch/replay.py'


def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')


def simple(actual=10):
    return {'gpu_count':4,'states':{'s':{'lambda_actual':actual,'response_rates':{'1:3':6.0,'2:2':8.0}}}}


def window():
    return {'actual_state':'s','lambda_pred':100,'r_pred':1.5,'mu_pd_pred':10}


class KnownAnswers(unittest.TestCase):
    def test_cost_can_hurt_over_multiwindow_horizon(self):
        summary,rows=c.independent_simulation(simple(),[window(),window()],['1:3','2:2'],'1:3',100,30)
        self.assertEqual(summary['policies']['no_hysteresis']['net_modeled_volume'],1360)
        self.assertEqual(summary['policies']['cost_amortized']['net_modeled_volume'],1200)
        self.assertEqual(summary['policies']['no_hysteresis']['ex_post_nonbeneficial_switch_count'],1)
        self.assertEqual(summary['policies']['fixed_2:2']['net_modeled_volume'],1360)

    def test_fixed_other_charged_once_and_score_independent_of_prediction(self):
        summary,rows=c.independent_simulation(simple(),[window(),window()],['1:3','2:2'],'1:3',100,30)
        fixed=[r for r in rows if r['policy']=='fixed_2:2']
        self.assertEqual([r['charged_switch_seconds'] for r in fixed],[30,0])
        self.assertEqual([r['modeled_volume'] for r in fixed],[560,800])
        altered=simple();altered['states']['s']['response_rates']={'1:3':1.0,'2:2':2.0}
        _,other=c.independent_simulation(altered,[window(),window()],['1:3','2:2'],'1:3',100,30)
        self.assertEqual([r['chosen_config'] for r in rows],[r['chosen_config'] for r in other])
        self.assertNotEqual([r['modeled_volume'] for r in rows],[r['modeled_volume'] for r in other])

    def test_capacity_candidate_precedes_arrival_clipping(self):
        p={'gpu_count':6,'states':{'s':{'lambda_actual':100,'response_rates':{'1:5':10,'2:4':20,'3:3':30}}}}
        w={'actual_state':'s','lambda_pred':15,'r_pred':1,'mu_pd_pred':10}
        _,rows=c.independent_simulation(p,[w],['1:5','2:4','3:3'],'1:5',100,0)
        self.assertEqual(rows[0]['chosen_config'],'3:3')
        self.assertEqual(rows[0]['predicted_best_candidate'],'3:3')

    def test_zero_cost_equivalence_light_load_and_short_window(self):
        a,_=c.independent_simulation(simple(),[window()],['1:3','2:2'],'1:3',100,0)
        self.assertEqual(a['policies']['no_hysteresis'],a['policies']['cost_amortized'])
        w=window();w['lambda_pred']=1
        _,rows=c.independent_simulation(simple(),[w],['1:3','2:2'],'1:3',100,30)
        self.assertFalse(rows[0]['switched']);self.assertEqual(rows[0]['predicted_best_candidate'],'2:2')
        a,_=c.independent_simulation(simple(),[window()],['1:3','2:2'],'1:3',30,30)
        self.assertEqual(a['policies']['cost_amortized']['switch_count'],0)

    def test_zero_reference_undefined_ratio_and_nonfinite_rejection(self):
        a,_=c.independent_simulation(simple(0),[window()],['1:3','2:2'],'1:3',100,30)
        self.assertIsNone(a['policies']['no_hysteresis']['relative_to_fixed_initial']['ratio'])
        with self.assertRaises(ValueError):c.real(True,'x')
        with self.assertRaises(ValueError):c.real(float('nan'),'x')


class SyntheticClosedOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='synthetic-independent-replay-');cls.base=Path(cls.temp.name)
        cls.inputs=cls.base/'inputs';cls.inputs.mkdir();cls.results=cls.base/'results'
        def state(name,lam,r,pd,rates):return {'state':name,'lambda_actual':lam,'r_ref':r,'muPD_ref':pd,'response_rates':rates,'provenance':'synthetic fixture only'}
        cold=state('cold',34.27,1.5,10,{'1:3':6.0,'2:2':8.0,'3:1':4.0})
        mixed=state('mixed',15.034,3,5,{'1:3':7.0,'2:2':4.0})
        low=copy.deepcopy(cold);low.update(state='low_cold',lambda_actual=2.0)
        one=state('reported_single',103,3.986,14.3,{'2:6':12.0,'3:5':10.0})
        low8=copy.deepcopy(one);low8.update(state='low_reported_single',lambda_actual=5.0)
        tables={'schema_version':1,'kind':'finite_response_tables','platforms':[{'platform':'p4','gpu_count':4,'states':[cold,mixed,low]},
                                                                         {'platform':'p8','gpu_count':8,'states':[one,low8]}]}
        traces=[]
        for p in tables['platforms']:
            states={s['state']:s for s in p['states']}
            for family in c.FAMILIES[p['platform']]:
                for seed in c.SEEDS:
                    traces.append({'platform':p['platform'],'family':family,'seed':seed,'windows':c.trace_contract(p['platform'],family,seed,states)})
        trace_doc={'schema_version':1,'kind':'frozen_eq4_traces','traces':traces}
        save(cls.inputs/'tables.json',tables);save(cls.inputs/'traces.json',trace_doc)
        config={'schema_version':1,'kind':'eq4_replay_config','response_tables':{'path':'tables.json','sha256':c.digest((cls.inputs/'tables.json').read_bytes())},
                'traces':{'path':'traces.json','sha256':c.digest((cls.inputs/'traces.json').read_bytes())},'W':7200,'T':450,'windows_per_trace':24,'seeds':c.SEEDS,
                'platforms':[{'platform':'p4','initialcfg':'2:2','mirror_initialcfg':'1:3','config_order':['1:3','2:2','3:1']},
                             {'platform':'p8','initialcfg':'2:6','mirror_initialcfg':'3:5','config_order':['2:6','3:5']}],
                'expected_cases':[{'platform':p,'family':f} for p,fs in c.FAMILIES.items() for f in fs],
                'sensitivities':[{'id':'T0','W':7200,'T':0},{'id':'equal','W':450,'T':450},{'id':'small','W':1800,'T':300}]}
        save(cls.inputs/'config.json',config);cls.config_sha=c.digest((cls.inputs/'config.json').read_bytes())
        need_source=RUNNER.read_bytes()
        if c.digest(need_source)!=RUNNER_SHA:raise RuntimeError('Synthetic test expected final paused runner source')
        # Standalone CLI process on fictional inputs, never importing runner math.
        done=subprocess.run([sys.executable,'-B',str(RUNNER),'--config',str(cls.inputs/'config.json'),'--output',str(cls.results)],
                            capture_output=True,text=True,timeout=60)
        if done.returncode:raise RuntimeError('Synthetic fixture runner failed: '+done.stderr)

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def check(self,path=None):
        return c.check(self.inputs/'config.json',self.config_sha,RUNNER,RUNNER_SHA,path or self.results)

    def modified(self,label,mutator):
        out=self.base/self.id().split('.')[-1];shutil.copytree(self.results,out)
        p=out/label;doc=json.loads(p.read_bytes());mutator(doc);save(p,doc)
        m=json.loads((out/'manifest.json').read_bytes())
        for row in m['files']:
            if row['path']==label:row.update(bytes=p.stat().st_size,sha256=c.digest(p.read_bytes()))
        save(out/'manifest.json',m);return out

    def test_complete_synthetic_outputs(self):
        report=self.check();self.assertEqual(report['arithmetic_and_source_consistency_verdict'],'PASS')
        self.assertEqual(report['seed_summaries_checked'],416);self.assertEqual(report['primary_CSV_rows_checked'],49920)
        self.assertEqual(report['scientific_campaign_verdict'],'INCONCLUSIVE')

    def test_rehashed_wrong_net_volume_rejected(self):
        label='summaries/p4__boundary_forecast_jitter__seed-5202601.json'
        def mutate(d):d['scenarios']['primary__primary']['policies']['cost_amortized']['net_modeled_volume']+=1
        with self.assertRaisesRegex(ValueError,'Numeric mismatch'):self.check(self.modified(label,mutate))

    def test_rehashed_missing_mirror_rejected(self):
        label='summaries/p4__boundary_forecast_jitter__seed-5202601.json'
        with self.assertRaisesRegex(ValueError,'Object schema'):self.check(self.modified(label,lambda d:d['scenarios'].pop('primary__mirror')))

    def test_missing_seed_and_extra_leaf_rejected(self):
        out=self.base/'extra-output';shutil.copytree(self.results,out);(out/'surplus.txt').write_text('synthetic extra')
        with self.assertRaisesRegex(ValueError,'Unexpected/missing'):self.check(out)
        out=self.base/'missing-output';shutil.copytree(self.results,out)
        (out/'summaries/p4__boundary_forecast_jitter__seed-5202601.json').unlink()
        with self.assertRaisesRegex(ValueError,'Missing regular'):self.check(out)

    def test_wrong_external_input_or_source_pin_rejected(self):
        with self.assertRaisesRegex(ValueError,'config pin'):c.check(self.inputs/'config.json','0'*64,self.inputs/'nonrunner.py',RUNNER_SHA,self.results)
        with self.assertRaisesRegex(ValueError,'runner pin'):c.check(self.inputs/'config.json',self.config_sha,RUNNER,'0'*64,self.results)


if __name__=='__main__':unittest.main()
