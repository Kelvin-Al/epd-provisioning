"""Independent known-answer stage clocks/gates. No process/network/GPU calls."""
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]


def module(name,file):
    spec=importlib.util.spec_from_file_location(name,ROOT/'patch/execution'/file)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value


host=module('review_host','host.py')
controller=module('review_controller','controller.py')
stage=module('review_stage','stage_runner.py')


def common(**kwargs):
    return types.SimpleNamespace(require=controller.require,dump=controller.dump,progress=lambda *a,**k:None,**kwargs)


class HostLedger(unittest.TestCase):
    def plan(self):
        return {'module':'E2','prior_ledger_state':'RECONCILED_TERMINAL','prior_allocations':[],
                'requested_job_seconds':6000,'hard_stop_utc':'2026-12-12T22:00:00+00:00',
                'latest_full_job_start_utc':'2026-12-12T20:20:00+00:00','max_cumulative_reserved_gpu_hours':20}
    def test_draft_missing_inconsistent_or_active_ledger_rejected(self):
        for change in ({'prior_ledger_state':'DRAFT_REQUIRES_ALL_EARLIER_TERMINAL_SACCT_BEFORE_FREEZE'},
                       {'prior_allocations':[{'job_id':1,'state':'RUNNING','elapsed_seconds':60,'gpu_count':4,'reserved_gpu_hours':4/60}]},
                       {'prior_allocations':[{'job_id':1,'state':'COMPLETED','elapsed_seconds':60,'gpu_count':4,'reserved_gpu_hours':0}]}):
            with self.assertRaises(ValueError):host.prior_charge({**self.plan(),**change})
        plan=self.plan();del plan['prior_allocations']
        with self.assertRaises(ValueError):host.prior_charge(plan)
    def test_authoritative_rounding_never_extends_effective_end(self):
        query='JobId=999001 JobState=RUNNING NumNodes=1 NumCPUs=32 AllocTRES=cpu=32,gres/gpu=4 StartTime=2026-12-12T18:00:00+00:00 EndTime=2026-12-12T19:40:01+00:00 TimeLimit=01:40:00'
        record=host.allocation_record(query,999001,self.plan(),datetime.fromisoformat('2026-12-12T18:00:10+00:00').timestamp())
        self.assertEqual(record['allocation_ends_utc'],'2026-12-12T19:40:00+00:00')
        self.assertAlmostEqual(record['maximum_reserved_gpu_hours'],6000*4/3600)
        plan=self.plan();plan['prior_allocations']=[{'job_id':1,'state':'COMPLETED','elapsed_seconds':12600,'gpu_count':4,'reserved_gpu_hours':14}]
        with self.assertRaises(ValueError):host.allocation_record(query,999001,plan,datetime.fromisoformat('2026-12-12T18:00:10+00:00').timestamp())


class StageFixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='stage-review-',dir=ROOT/'validator')
        self.root=Path(self.temp.name);self.code=self.root/'code';self.code.mkdir();self.inputs=self.code/'inputs';self.inputs.mkdir()
        self.pool=types.SimpleNamespace(root=self.root/'deployment',deployment_id='synthetic')
        self.pool.root.mkdir();self.drains=[];self.pool.drain=lambda end,label:self.drains.append((end,label));self.pool.healthy=lambda:None
    def tearDown(self):self.temp.cleanup()
    def manifest(self,duration=120,policy='absolute_open_loop',count=16):
        (self.inputs/'schedule.jsonl').write_text('{}\n'*count)
        path=self.inputs/'manifest.json';path.write_text(json.dumps({'duration_s':duration,'arrival_policy':policy,'schedule_file':'schedule.jsonl'}));return path
    def test_complete_open_clock_uses_original30_second_shared_drain(self):
        path=self.manifest();calls=[]
        def run(*args):
            calls.append(args);return {'start_mono_ns':100_000_000_000,'end_mono_ns':222_000_000_000,'offered_count':16,'dispatch_count':16}
        with mock.patch.object(stage.time,'monotonic',return_value=100),mock.patch.object(stage.time,'time',return_value=1000):
            stage.profile(common(run_client=run),self.root,self.code,self.inputs,self.pool,{},path,self.pool.root/'wave/service',10000,500,action='run')
        self.assertEqual(self.drains[0][0],250) # start100+120+30, not client end222+30.
        self.assertEqual(calls[0][-1],'run')
        self.assertTrue((self.pool.root/'wave/service-attempt.json').exists())
    def test_truncated_clock_rejected_and_attempt_retained(self):
        path=self.manifest()
        run=lambda *a:{'start_mono_ns':100_000_000_000,'end_mono_ns':219_000_000_000}
        with mock.patch.object(stage.time,'monotonic',return_value=100),mock.patch.object(stage.time,'time',return_value=1000),self.assertRaises(ValueError):
            stage.profile(common(run_client=run),self.root,self.code,self.inputs,self.pool,{},path,self.pool.root/'wave/service',10000,500)
        self.assertFalse(self.drains);self.assertTrue((self.pool.root/'wave/service-attempt.json').exists())
    def test_insufficient_full_window_fails_before_client(self):
        path=self.manifest();run=mock.Mock()
        with mock.patch.object(stage.time,'monotonic',return_value=100),self.assertRaises(ValueError):
            stage.profile(common(run_client=run),self.root,self.code,self.inputs,self.pool,{},path,self.pool.root/'wave/service',10000,290)
        run.assert_not_called()
    def test_E3_warm16_and_not_default12(self):
        path=self.manifest(duration=240,policy='serial',count=16);calls=[]
        def run(*args):calls.append(args);return {'offered_count':16,'dispatch_count':16,'start_mono_ns':100_000_000_000,'end_mono_ns':110_000_000_000}
        with mock.patch.object(stage.time,'monotonic',return_value=100),mock.patch.object(stage.time,'time',return_value=1000):
            stage.profile(common(run_client=run),self.root,self.code,self.inputs,self.pool,{},path,self.pool.root/'wave/warm',10000,1000,warm=True,warm_count=16,warm_timeout=120)
        self.assertEqual(calls[0][-2],120)
        with mock.patch.object(stage.time,'monotonic',return_value=100),mock.patch.object(stage.time,'time',return_value=1000),self.assertRaises(ValueError):
            stage.profile(common(run_client=run),self.root,self.code,self.inputs,self.pool,{},path,self.pool.root/'wrong/warm',10000,1000,warm=True,warm_count=12,warm_timeout=120)


class PublicationFences(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='stage-fence-review-',dir=ROOT/'validator');self.root=Path(self.temp.name);self.code=self.root/'code';self.code.mkdir()
        (self.root/'qualification').mkdir();(self.root/'qualification/runtime.json').write_text('{"synthetic":true}')
        (self.root/'source-identity.json').write_text(json.dumps({'public_commit':'a'*40}))
        self.plan={'module':'E3','inputs':'inputs','publication_idle_cap_seconds':10,'remaining_heldout_minimum_seconds':100}
        self.now=1000
    def tearDown(self):self.temp.cleanup()
    def invoke(self,command,*args):
        path=Path(command[command.index('--output')+1]);path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('{"synthetic":true}')
    def clock(self,ack_mode=None,marker='forecast-frozen.json',ack='forecast-publication-ack.json'):
        def sleep(seconds):
            self.now+=seconds
            if ack_mode and not (self.root/ack).exists():
                value=json.loads((self.root/marker).read_text());value['public_commit']='b'*40 if ack_mode=='valid' else 'x'*40
                if ack_mode=='wrong_binding':value['forecast_sha256']='c'*64
                (self.root/ack).write_text(json.dumps(value))
        return sleep
    def fence(self):return stage.publish_fence(common(invoke=self.invoke),self.root,self.code,self.plan,10000,[],[])
    def test_forecast_preexisting_ack_rejected_before_predictor(self):
        (self.root/'forecast-publication-ack.json').write_text('{}');invoke=mock.Mock()
        with self.assertRaises(ValueError):stage.publish_fence(common(invoke=invoke),self.root,self.code,self.plan,10000,[],[])
        invoke.assert_not_called()
    def test_new_bound_hex_ack_accepted(self):
        with mock.patch.object(stage.time,'time',side_effect=lambda:self.now),mock.patch.object(stage.time,'sleep',side_effect=self.clock('valid')):
            forecast=self.fence()
        self.assertTrue(forecast.is_file());self.assertEqual(json.loads((self.root/'forecast-frozen.json').read_text())['heldout_deployments_started'],0)
    def test_missing_or_nonhex_ack_rejected(self):
        with mock.patch.object(stage.time,'time',side_effect=lambda:self.now),mock.patch.object(stage.time,'sleep',side_effect=self.clock()),self.assertRaises(ValueError):self.fence()
        # Preserve the failed fixture; the separate test instance checks malformed ACK.
    def test_nonhex_commit_rejected(self):
        with mock.patch.object(stage.time,'time',side_effect=lambda:self.now),mock.patch.object(stage.time,'sleep',side_effect=self.clock('nonhex')),self.assertRaises(ValueError):self.fence()
    def test_forecast_changed_after_marker_is_not_approved(self):
        def sleep(seconds):
            self.now+=seconds
            value=json.loads((self.root/'forecast-frozen.json').read_text());value['public_commit']='b'*40
            (self.root/'forecast-publication-ack.json').write_text(json.dumps(value))
            (self.root/'forecast.json').write_text('{"mutated_after_marker":true}')
        with mock.patch.object(stage.time,'time',side_effect=lambda:self.now),mock.patch.object(stage.time,'sleep',side_effect=sleep),self.assertRaises(ValueError):self.fence()
    def test_late_existing_ack_is_rejected(self):
        def sleep(seconds):
            self.now=1011
            value=json.loads((self.root/'forecast-frozen.json').read_text());value['public_commit']='b'*40
            (self.root/'forecast-publication-ack.json').write_text(json.dumps(value))
        with mock.patch.object(stage.time,'time',side_effect=lambda:self.now),mock.patch.object(stage.time,'sleep',side_effect=sleep),self.assertRaises(ValueError):self.fence()
    def test_dynamic_ack_missing_prevents_all_heldout_and_keeps_plan(self):
        plan={**self.plan,'calibration_deployments':[],'heldout_deployments':[{'id':'E3/heldout/1e3pd','waves':[{'id':'o64-low'}]}]}
        inputs=self.code/'inputs';inputs.mkdir();(inputs/'prepared-manifest.json').write_text('{}')
        forecast=self.root/'forecast.json';forecast.write_text('{"synthetic":true}')
        def materialize(command,*args):
            output=Path(command[command.index('--output')+1]);output.mkdir();(output/'runtime-inputs-manifest.json').write_text('{}')
        heldout=mock.Mock()
        with mock.patch.object(stage,'publish_fence',return_value=forecast),mock.patch.object(stage,'run_heldout',heldout),mock.patch.object(stage.time,'time',side_effect=lambda:self.now),mock.patch.object(stage.time,'sleep',side_effect=self.clock()),self.assertRaises(ValueError):
            stage.run_stage(self.root,self.code,plan,{},10000,[],common(invoke=materialize))
        heldout.assert_not_called();self.assertTrue((self.root/'planned-execution.json').exists());self.assertTrue((self.root/'runtime-inputs-frozen.json').exists())
        self.assertFalse((self.root/'closed-index').exists())
    def test_dynamic_leaf_mutation_cannot_pass_matching_inventory_ACK(self):
        plan={**self.plan,'calibration_deployments':[],'heldout_deployments':[{'id':'E3/heldout/1e3pd','waves':[{'id':'o64-low'}]}]}
        inputs=self.code/'inputs';inputs.mkdir();(inputs/'prepared-manifest.json').write_text('{}')
        forecast=self.root/'forecast.json';forecast.write_text('{"synthetic":true}')
        def materialize(command,*args):
            output=Path(command[command.index('--output')+1]);output.mkdir();leaf=output/'data.json';leaf.write_bytes(b'{}')
            (output/'runtime-inputs-manifest.json').write_text(json.dumps({'files':[{'path':'data.json','bytes':2,'sha256':stage.sha(leaf)}]}))
        def sleep(seconds):
            self.now+=seconds;marker=json.loads((self.root/'runtime-inputs-frozen.json').read_text());marker['public_commit']='b'*40
            (self.root/'runtime-inputs-publication-ack.json').write_text(json.dumps(marker))
            (self.root/'runtime_inputs/data.json').write_bytes(b'{"mutated":true}')
        heldout=mock.Mock()
        with mock.patch.object(stage,'publish_fence',return_value=forecast),mock.patch.object(stage,'run_heldout',heldout),mock.patch.object(stage.time,'time',side_effect=lambda:self.now),mock.patch.object(stage.time,'sleep',side_effect=sleep),self.assertRaises(ValueError):
            stage.run_stage(self.root,self.code,plan,{},10000,[],common(invoke=materialize,inventory=controller.inventory))
        heldout.assert_not_called()


if __name__=='__main__':unittest.main()
