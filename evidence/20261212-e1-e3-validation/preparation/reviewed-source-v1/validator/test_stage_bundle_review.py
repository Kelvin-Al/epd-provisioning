"""Independent CPU fixtures for stage plans/bundle; no real publication writes."""
import copy
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


bundle=load('reviewed_bundle',ROOT/'private/build_stage_bundle.py')
plans=load('reviewed_plans',ROOT/'private/build_stage_plans.py')


class FixtureClock(datetime):
    @classmethod
    def now(cls,tz=None):
        value=cls(2026,12,12,12,0,0,tzinfo=timezone.utc)
        return value if tz is None else value.astimezone(tz)


def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(value if isinstance(value,bytes) else (json.dumps(value,indent=2)+'\n').encode())


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def ledger(self):
        return [{'job_id':101,'state':'CANCELLED','elapsed_seconds':0,'gpu_count':0,'reserved_gpu_hours':0},
                {'job_id':102,'state':'FAILED','elapsed_seconds':1,'gpu_count':4,'reserved_gpu_hours':4/3600}]
    def test_exact_accepted_ledger_and_full_reservation(self):
        self.assertEqual(bundle.check_ledger(self.ledger(),{101,102},6000,0,10000),4/3600)
        for ids in ({101},{101,102,103}):
            with self.subTest(ids=ids),self.assertRaises(ValueError):bundle.check_ledger(self.ledger(),ids,6000,0,10000)
        with self.assertRaises(ValueError):bundle.check_ledger(self.ledger()*2,{101,102},6000,0,10000)
    def test_nonterminal_and_malformed_resource_charge_rejected(self):
        for mutation in ({'state':'RUNNING'},{'elapsed_seconds':-1},{'elapsed_seconds':1.0},
                         {'gpu_count':True},{'reserved_gpu_hours':0},{'reserved_gpu_hours':float('nan')}):
            rows=self.ledger();rows[1].update(mutation)
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):bundle.check_ledger(rows,{101,102},6000,0,10000)
    def test_budget_and_calendar_cannot_shrink_or_extend_window(self):
        rows=[{'job_id':101,'state':'COMPLETED','elapsed_seconds':18000,'gpu_count':4,'reserved_gpu_hours':20}]
        with self.assertRaises(ValueError):bundle.check_ledger(rows,{101},6000,0,10000)
        with self.assertRaises(ValueError):bundle.check_ledger(self.ledger(),{101,102},6000,4001,10000)
        self.assertEqual(bundle.check_ledger(self.ledger(),{101,102},6000,4000,10000),4/3600)
    def test_frozen_historical_review_label_maps_exact_bytes(self):
        historical=self.root/'publication-staging'/bundle.PREFIX/'stages/e1-calendar3/patch/harness/pool.py'
        write(historical,b'historical pool\n');review=self.root/'review.json'
        write(review,{'source_CPU_review_verdict':'PASS','reviewed_source_sha256':{'frozen_E1_calendar3/patch/harness/pool.py':sha(historical)}})
        with mock.patch.object(bundle,'ROOT',self.root):bundle.verify_review(review)
        write(historical,b'changed\n')
        with mock.patch.object(bundle,'ROOT',self.root),self.assertRaises(ValueError):bundle.verify_review(review)
    def test_review_FAIL_remaining_blocker_and_unchecked_identity_rejected(self):
        source=self.root/'source.py';write(source,b'code\n');review=self.root/'review.json'
        base={'source_CPU_review_verdict':'PASS','source_sha256':{'source.py':sha(source)}}
        for change in ({'source_CPU_review_verdict':'FAIL'},{'remaining_blockers':['known']},
                       {'unresolved_blockers':['known']},{'source_sha256':{'missing':'bad'}}):
            write(review,{**base,**change})
            with self.subTest(change=change),mock.patch.object(bundle,'ROOT',self.root),self.assertRaises(ValueError):bundle.verify_review(review)
    def prepare_plan_fixture(self):
        for relative in ['e2/prepared/input-plan.json','e3/prepared-v2/input-plan.json','e2/protocol.json',
                         'plan/e1-run.json','plan/e1-expected-environment.json','plan/9b-model-identity.json']:
            write(self.root/relative,(ROOT/relative).read_bytes())
    def test_actual_plan_reconstruction_counterbalance_and_hard_stop(self):
        self.prepare_plan_fixture()
        with mock.patch.object(plans,'ROOT',self.root):
            for stage in ('e2','e3'):
                plans.build(stage)
                actual=json.loads((ROOT/f'plan/{stage}-run.json').read_bytes())
                generated=json.loads((self.root/f'plan/{stage}-run.json').read_bytes())
                self.assertEqual(generated,actual)
                start=datetime.fromisoformat(actual['latest_full_job_start_utc']).timestamp()
                stop=datetime.fromisoformat(actual['hard_stop_utc']).timestamp()
                self.assertEqual(start+actual['requested_job_seconds'],stop)
                self.assertEqual(actual['max_cumulative_reserved_gpu_hours'],20)
                self.assertEqual(actual['PD_clock'],{'duration_seconds':30,'primary_seconds':[10,30],'combined_drain_seconds':30})
        e2=json.loads((self.root/'plan/e2-run.json').read_bytes())
        self.assertEqual([(d['B'],d['config_id']) for d in e2['heldout_deployments']],
                         [(1,'e1m4'),(4,'e1m4'),(4,'e2m4'),(1,'e2m4'),(1,'e3m4'),(4,'e3m4')])
        e3=json.loads((self.root/'plan/e3-run.json').read_bytes())
        self.assertEqual([[w['output_tokens'] for w in d['waves']] for d in e3['heldout_deployments']],
                         [[64,64,192,192],[192,192,64,64],[64,64,192,192]])
    def prepare_bundle_fixture(self,stage):
        self.prepare_plan_fixture()
        with mock.patch.object(plans,'ROOT',self.root):plans.build(stage)
        for relative in ['patch/harness/pool.py','patch/execution/campaign.sbatch',
            'e2/reduce_profile.py','e2/test_reduce_profile.py','e2/REDUCER.md','e2/reducer-author-validation.json',
            'e2/forecast_math.py','e2/test_forecast_math.py','e3/single_pd_profile.py','e3/test_single_pd_profile.py',
            'e3/single-pd-reference-v102.md','e3/single-pd-author-warmup-v102.json','predictor/freeze_forecast.py',
            'predictor/test_freeze_forecast.py','predictor/FORECAST-FREEZE.md','predictor/forecast-author-validation.json',
            'predictor/traffic_features.py','e2/prepare_inputs.py','e2/cpu-consistency.json',
            'e3/prepare_inputs.py','e3/test_prepare_inputs.py','e3/protocol.json','e3/input-author-validation.json']:
            write(self.root/relative,b'# synthetic fixture\n')
        # Required source context and schema objects use harmless minimal bytes.
        for relative in [f'plan/{stage}-expected-environment.json',f'plan/{stage}-traffic-features.json',
            f'plan/{stage}-processor-policy.json','plan/source-import.json','plan/current-sif-identity.json',
            'plan/smart-resize-source.json','plan/resize-source-lineage.json','plan/9b-processor-metadata.json','plan/9b-thinking-template-source.json']:
            write(self.root/relative,{'fixture':True})
        prepared=self.root/('e3/prepared-v2' if stage=='e3' else 'e2/prepared')
        write(prepared/'prepared-manifest.json',{'files':[]});write(prepared/'image.jpg',b'synthetic image bytes')
        for name in ['stage-execution-independent-review.json','calibration-predictor-independent-review.json',
                     'single-pd-clock-v102-independent-review.json','traffic-inputs-independent-review.json',
                     'pool-processor-defaults-independent-review.json']:
            write(self.root/'validator'/name,{'source_CPU_review_verdict':'PASS','source_sha256':{'patch/harness/pool.py':sha(self.root/'patch/harness/pool.py')}})
        write(self.root/'private/first/submission-receipt.json',{'job_id':101})
        write(self.root/'ledger.json',[self.ledger()[0]])
        return prepared
    def test_synthetic_bundle_canonical_copy_freeze_hashes_and_no_overwrite(self):
        prepared=self.prepare_bundle_fixture('e3')
        with mock.patch.object(bundle,'ROOT',self.root),mock.patch.object(bundle,'datetime',FixtureClock):
            result=bundle.build('e3',self.root/'ledger.json')
            with self.assertRaises(FileExistsError):bundle.build('e3',self.root/'ledger.json')
        destination=self.root/'publication-staging'/bundle.PREFIX/'stages/e3'
        self.assertEqual((destination/'e3/prepared/image.jpg').read_bytes(),(prepared/'image.jpg').read_bytes())
        self.assertFalse((destination/'predictor/forecast_math.py').exists())
        self.assertTrue((destination/'e2/forecast_math.py').is_file())
        frozen=json.loads((destination/'freeze.json').read_bytes())
        for row in frozen['files']:
            path=destination/row['path'];self.assertEqual(sha(path),row['sha256']);self.assertEqual(path.stat().st_size,row['bytes'])
        self.assertEqual(frozen['scientific_verdict'],'INCONCLUSIVE')
        self.assertIn('e3/prepared-v2/',frozen['source_label_mappings'])
        executable=json.loads((destination/'plan/protocol.json').read_bytes())
        self.assertEqual(executable['prior_allocations'],[self.ledger()[0]])
        self.assertEqual(executable['prior_ledger_state'],'RECONCILED_TERMINAL')
        self.assertEqual(result['prior_reserved_gpu_hours'],0)
    def test_synthetic_private_text_prevents_freeze(self):
        self.prepare_bundle_fixture('e2')
        source=self.root/'patch/harness/pool.py';write(source,('/ho'+'me/synthetic/private\n').encode())
        # Review must bind the actual fixture source, before privacy inspection.
        for review in (self.root/'validator').glob('*.json'):
            write(review,{'source_CPU_review_verdict':'PASS','source_sha256':{'patch/harness/pool.py':sha(source)}})
        with mock.patch.object(bundle,'ROOT',self.root),mock.patch.object(bundle,'datetime',FixtureClock),self.assertRaises(ValueError):bundle.build('e2',self.root/'ledger.json')
        dest=self.root/'publication-staging'/bundle.PREFIX/'stages/e2'
        self.assertFalse((dest/'freeze.json').exists())
    def test_CRLF_sbatch_prevents_freeze(self):
        self.prepare_bundle_fixture('e2')
        write(self.root/'patch/execution/campaign.sbatch',b'# synthetic\r\n')
        with mock.patch.object(bundle,'ROOT',self.root),mock.patch.object(bundle,'datetime',FixtureClock),self.assertRaises(ValueError):bundle.build('e2',self.root/'ledger.json')
        self.assertFalse((self.root/'publication-staging'/bundle.PREFIX/'stages/e2/freeze.json').exists())
    def test_actual_source_reviews_and_protocol_plan_metadata(self):
        for name in ['stage-execution-independent-review.json','calibration-predictor-independent-review.json',
                     'single-pd-clock-v102-independent-review.json','traffic-inputs-independent-review.json',
                     'pool-processor-defaults-independent-review.json']:
            bundle.verify_review(ROOT/'validator'/name)
        e2=json.loads((ROOT/'e2/protocol.json').read_bytes());e3=json.loads((ROOT/'e3/protocol.json').read_bytes())
        p2=json.loads((ROOT/'plan/e2-run.json').read_bytes());p3=json.loads((ROOT/'plan/e3-run.json').read_bytes())
        self.assertEqual(e2['authorization']['E2_allocation_seconds'],p2['requested_job_seconds'])
        self.assertEqual(e2['cost_schedule_seconds']['total'],6000)
        self.assertEqual(e3['budget_caps']['total_seconds'],p3['requested_job_seconds'])
        self.assertEqual(e3['settings'],p3['settings'])
        self.assertEqual(p2['settings']['max_model_len'],e2['runtime_proposal_requires_central_freeze']['max_model_len'])
        self.assertEqual(p2['settings']['mm_processor_kwargs'],e2['runtime_proposal_requires_central_freeze']['mm_processor_kwargs'])
        self.assertEqual(p2['settings']['kv_bytes'],e2['runtime_proposal_requires_central_freeze']['PD_KV_bytes_each'])
        for stage,plan,protocol in [('e2',p2,e2),('e3',p3,e3)]:
            self.assertEqual(plan['prior_allocations'],[])
            self.assertIn('DRAFT',plan['prior_ledger_state'])
            self.assertEqual(plan['max_cumulative_reserved_gpu_hours'],20)
            self.assertEqual(plan['hard_stop_utc'],'2026-12-12T22:00:00+00:00')
            calibration=sum(d['cap_seconds'] for d in plan['calibration_deployments'])
            heldout=sum(d['cap_seconds'] for d in plan['heldout_deployments'])
            self.assertLess(calibration+heldout,plan['requested_job_seconds'])
            self.assertEqual(plan['remaining_heldout_minimum_seconds'],heldout+180)
        self.assertEqual(sha(ROOT/'e2/history/protocol-pre-execution-integration.json'),e2['integration_revision']['previous_protocol_sha256'])
        self.assertEqual(sha(ROOT/'e3/history/protocol-pre-execution-integration.json'),e3['previous_draft_sha256'])
        for dep in p2['heldout_deployments']:
            for wave in dep['waves']:
                manifest=json.loads((ROOT/'e2/prepared'/wave['service_manifest']).read_bytes())
                self.assertEqual(tuple(manifest[k] for k in ('duration_s','primary_start_s','primary_end_s','max_inflight')),(90,15,75,64))
        for dep in p3['heldout_deployments']:
            self.assertEqual([w['load'] for w in dep['waves']],['low','high','low','high'])
            for wave in dep['waves']:
                template=ROOT/f"e3/prepared-v2/heldout/templates/o{wave['output_tokens']}/{wave['load']}/manifest.template.json"
                manifest=json.loads(template.read_bytes())
                self.assertEqual(tuple(manifest[k] for k in ('duration_s','primary_start_s','primary_end_s','max_inflight')),(120,20,100,128))
                self.assertFalse(manifest['execution_ready'])


if __name__=='__main__':unittest.main()
