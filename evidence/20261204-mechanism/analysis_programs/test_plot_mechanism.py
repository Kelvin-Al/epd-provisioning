"""Synthetic source binding tests; no experimental observations are used."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('plot_mechanism',Path(__file__).with_name('plot_mechanism.py'))
plot=importlib.util.module_from_spec(spec);spec.loader.exec_module(plot)


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value),encoding='utf-8')


class PlotTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.comparison=self.root/'comparison.json';self.index=self.root/'index.json'
        self.report=self.root/'reports'/'9120401-X1'/'attainment.json'
        self.b=self.root/'B.json';self.raw=self.root/'validation'
        (self.raw/'9120401-X1').mkdir(parents=True)
        (self.raw/'9120401-X1'/'status.json').write_bytes(b'{"done":true}')
        caps={name:True for name in ('service_readiness_conservation_checked','service_readiness_conservation_complete',
                                    'current_capture_consistency_binding_checked','current_capture_consistency_binding_complete')}
        self.r={'schema_version':2,'placement':'X','pool_workers':1,'seed':9120401,'cell':'X1','phase':'service',
                'qualification':{'capture_complete':True,'consistency_audit_verdict':'PASS'},'capabilities':caps,
                'isolated':{'native_output_ready_mean_ms':150.0},
                'observed':{'full':{'interval_s':[0,300]},'primary':{'interval_s':[60,240],'e_ready_completion_rps':8.0,'sse_success_completion_rps':7.5}},
                'source_sha256':{'status.json':plot.sha(self.raw/'9120401-X1'/'status.json')}}
        predictions=[]
        for cell in plot.CASES:
            method={'rate_bound_rps':10.0,'normalized_resource_ms':dict(zip(plot.RESOURCES,[10,20,100,40]))}
            predictions.append({'case_id':cell,'methods':{'components':method,'trace_operational_same_basis':copy.deepcopy(method)}})
        write(self.b,{'predictions':predictions})
        self.c={'schema_version':2,'kind':'semantics_separated_fixed_prediction_comparison','arms':[
            {'placement':'X','pool_workers':1,'seed':9120401,'status':'completed','eligible':True,
             'isolated_e_ingress_to_ready_ms':150.0,'primary_completion_rps':8.0,'primary_sse_completion_rps':7.5,
             'methods':{'B':{'components':{'frozen_value_rps':10.0},'trace_operational_same_basis':{'frozen_value_rps':10.0}}}}]}
        self.sync()

    def tearDown(self):self.temp.cleanup()

    def sync(self):
        write(self.report,self.r)
        write(self.index,{'schema_version':1,'arms':[{'file':'9120401-X1/attainment.json','sha256':plot.sha(self.report)}]})
        self.c['input_files']=[{'file':p.name,'sha256':plot.sha(p)} for p in (self.b,self.index,self.report)]
        write(self.comparison,self.c)

    def build(self):
        return plot.build_data(self.comparison,self.index,self.root/'reports',self.b,self.raw,plot.sha(self.b))

    def test_twelve_slots_missing_preserved(self):
        data=self.build()
        self.assertEqual((data['qualified_slots'],data['missing_or_unqualified_slots']),(1,11))
        self.assertEqual(len(data['slots']),12)
        self.assertIsNone(next(row for row in data['slots'] if row['cell']=='N1')['primary_encoder_ready_rps'])
        self.assertEqual(data['same_basis_classic_max_absolute_difference_rps'],0)

    def test_no_eligible_slot_without_bound_report(self):
        row=copy.deepcopy(self.c['arms'][0]);row.update(placement='P');self.c['arms'].append(row);self.sync()
        with self.assertRaisesRegex(ValueError,'no SHA-bound'):self.build()

    def test_report_tamper(self):
        self.report.write_bytes(self.report.read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError,'identity'):self.build()

    def test_raw_tamper(self):
        (self.raw/'9120401-X1'/'status.json').write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError,'Raw source'):self.build()

    def test_natural_windows_rejected(self):
        self.r['observed']['primary']['interval_s']=[30,150];self.sync()
        with self.assertRaisesRegex(ValueError,'cannot be mixed'):self.build()

    def test_readiness_conservation_required(self):
        self.r['capabilities']['service_readiness_conservation_complete']=False;self.sync()
        with self.assertRaisesRegex(ValueError,'unsupported arm'):self.build()

    def test_metric_mismatch(self):
        self.c['arms'][0]['primary_completion_rps']=9.0;self.sync()
        with self.assertRaisesRegex(ValueError,'metric differs'):self.build()

    def test_frozen_value_mismatch(self):
        self.c['arms'][0]['methods']['B']['components']['frozen_value_rps']=12.0;self.sync()
        with self.assertRaisesRegex(ValueError,'frozen B numeric'):self.build()

    def test_old_qualifier_rejected(self):
        self.r['schema_version']=1;self.sync()
        with self.assertRaisesRegex(ValueError,'qualification v2'):self.build()

    def test_path_escape_rejected(self):
        with self.assertRaises(ValueError):plot.owned_path(self.root,'../outside')

    def test_existing_output_not_overwritten(self):
        output=self.root/'already-exists';output.mkdir();marker=output/'keep.txt';marker.write_bytes(b'keep')
        args=['plot_mechanism.py','--comparison',str(self.comparison),'--arms-index',str(self.index),
              '--arm-root',str(self.root/'reports'),'--frozen-b',str(self.b),'--output',str(output)]
        with patch('sys.argv',args),self.assertRaisesRegex(ValueError,'existing plot output'):
            plot.main()
        self.assertEqual(marker.read_bytes(),b'keep')
        self.assertEqual(len(list(output.iterdir())),1)


if __name__=='__main__':unittest.main()
