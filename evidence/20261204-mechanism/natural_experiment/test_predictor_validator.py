"""Synthetic CPU contract tests for the separately frozen natural experiment."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import inputs
import predictor
import validator


def encoded(value):return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


class NaturalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared=tempfile.TemporaryDirectory(prefix='natural-recipe-tests-')
        cls.input_dir=Path(cls.shared.name)/'inputs';cls.manifest=inputs.prepare(cls.input_dir)
        cls.manifest_path=cls.input_dir/'manifest.json'
        cls.client=Path(__file__).parents[1]/'harness/client.py'
        assert validator.digest(cls.client)==validator.FROZEN_CLIENT_SHA256
        cls.payloads={}
        for entry in cls.manifest['entries']:
            raw=(cls.input_dir/entry['path']).read_bytes()
            body={**cls.manifest['generation'],'messages':[{'role':'user','content':[{'type':'text','text':cls.manifest['prompt']},
                {'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+base64.b64encode(raw).decode()}}]}]}
            cls.payloads[entry['index']]=hashlib.sha256(encoded(body)).hexdigest()

    @classmethod
    def tearDownClass(cls):cls.shared.cleanup()

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='natural-capture-tests-');self.root=Path(self.temp.name)
        self.cell=self.root/'calibration/N1';self.cell.mkdir(parents=True)
        self.hook={'case':'N','pool_workers':1,'repeats':3,'fixture_sha256':'a'*64,'fixture_rgb_sha256':'b'*64}
        (self.cell/'hook-config.json').write_bytes(encoded(self.hook))
        self.config_sha=validator.digest(self.cell/'hook-config.json')
        commands=[{'label':label,'changed_flag_only':'--mm-processor-kwargs','before':{'min_pixels':784,'max_pixels':4064256},
            'after':{'min_pixels':1806336,'max_pixels':1806336},'frozen_main_pool_sha256':'3d320f62152d5bba952b36131b2d075f597a3f77c3810ec21febaad96a416f02',
            'before_command_sha256':'c'*64,'after_command_sha256':'d'*64} for label in ['encoder','pd-1','pd-2','pd-3']]
        self.write_lines(self.cell/'command-contract.jsonl',commands)
        self.hooks=[];self.native=[];self.cache=[]
        for phase,offset in [('serial2304',0),('backlog2304',200)]:self.make_run(phase,offset)
        self.flush()

    def tearDown(self):self.temp.cleanup()
    def write_lines(self,path,rows):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b''.join(encoded(row)+b'\n' for row in rows))
    def flush(self):
        self.write_lines(self.cell/'traces/hooks.jsonl',self.hooks);self.write_lines(self.cell/'epd-profile/native.jsonl',self.native);self.write_lines(self.cell/'ec-audit.jsonl',self.cache)

    def make_run(self,phase,offset):
        serial=phase=='serial2304';duration=120 if serial else 20;start=10**12+offset*10**9;prefix=f'mech3-{phase}-N1-10120401-'
        folder=self.cell/('profile-serial-2304' if serial else 'profile-backlog-2304');folder.mkdir()
        run={'phase':phase,'cell':'N1','seed':10120401,'request_id_prefix':prefix,'index_start':0,'concurrency':1 if serial else 32,
            'request_limit':24 if serial else 0,'duration_s':duration,'primary_start_s':0,'primary_end_s':duration,'drain_s':30,
            'start_mono_ns':start,'admission_cutoff_mono_ns':start+duration*10**9,'drain_deadline_mono_ns':start+(duration+30)*10**9,
            'end_mono_ns':start+(duration+1)*10**9,'admissions_closed_mono_ns':start+duration*10**9,'drain_stop_mono_ns':start+(duration+1)*10**9,
            'generation':self.manifest['generation'],'requested_visual_tokens':2304,'admitted_count':24,'terminal_count':24,'status':'completed',
            'worker_exception_types':[],'input_manifest_sha256':validator.digest(self.manifest_path),'source_sha256':validator.digest(self.client)}
        events=[]
        for i in range(24):
            at=start+i*100_000_000;key=prefix+f'{i:06d}';actual='chatcmpl-'+key+':0:abcdef-1234abcd';entry=self.manifest['entries'][i%4]
            req={'request_id':key,'index':i,'entity_id':entry['path'],'payload_sha256':self.payloads[i%4],'image_sha256':[entry['sha256']],'admitted_mono_ns':at}
            events.extend([{'event':'admit',**req},{'event':'dispatch',**req,'actual_dispatch_mono_ns':at+1_000_000,'executed_payload_sha256':self.payloads[i%4]},
                {'event':'result',**req,'status':'success','actual_dispatch_mono_ns':at+1_000_000,'first_token_mono_ns':at+20_000_000,'done_mono_ns':at+50_000_000,
                 'input_tokens':2310,'output_tokens':8,'finish_reason':'length','sse_done_marker':True,'usage_known':True,'ttft_ms':19.,'e2e_ms':49.,'tpot_ms':30/7}])
            common={'schema':'epd-mechanism-v1','time_ns':at,'pid':1,'tid':1,'case':'N','pool_workers':1,'fixture_sha256':'a'*64,'config_sha256':self.config_sha,'scientific':True}
            self.hooks.extend([{**common,'event':'native_media_queued','request':actual,'submitted_ns':at,'actual_pool_workers':1},
                {**common,'event':'native_media','request':actual,'pid':1,'tid':10,'start_ns':at,'end_ns':at+1_000_000,'thread_cpu_ns':900000,'status':'completed'},
                {**common,'event':'api_span','request':actual,'start_ns':at,'end_ns':at+19_000_000,'status':'returned'},
                {**common,'event':'api_observed','request':actual,'engine_input_count':1},
                {**common,'event':'physical_forward','request_ids':[actual],'pid':2,'tid':20,'items':1,'status':'completed','start_ns':at+5_000_000,'end_ns':at+10_000_000},
                {**common,'event':'worker_span','request_ids':[actual],'pid':2,'tid':20,'start_ns':at+4_000_000,'end_ns':at+18_000_000,
                 'successful_forward_items':1,'successful_forward_calls':1,'failed_forward_calls':0,'auxiliary_work_calls':0,'status':'completed'}])
            self.native.extend([{'stage':'tokens','request_id':actual,'visual_tokens':2304},
                {'stage':'worker','request_ids':[actual],'gpu_ms':2.,'pid':2,'thread':20,'start_ns':at+4_000_000,'end_ns':at+18_000_000},
                {'stage':'processor','pid':1,'thread':11,'start_ns':at+1_000_000,'end_ns':at+4_000_000},
                {'stage':'output_ready','pid':1,'thread':1,'start_ns':at+18_500_000,'end_ns':at+18_500_000}])
            self.cache.append({'stage':'ec_miss','request':actual,'image':0,'time_ns':at})
        (folder/'run.json').write_bytes(encoded(run));self.write_lines(folder/'events.jsonl',events)

    def audit(self):
        return validator.audit(self.cell/'profile-serial-2304',self.manifest_path,[self.cell/'traces/hooks.jsonl'],[self.cell/'epd-profile/native.jsonl'],self.hook,self.client,[self.cell/'ec-audit.jsonl'])
    def verdict(self,report,name):return next(row['verdict'] for row in report['checks'] if row['id']==name)

    def test_new_phase_URL_only_and_fixedpoint_complete(self):
        report=self.audit();self.assertEqual(report['audit_verdict'],'PASS',report['checks'])
        profile=predictor.check_profile(self.cell,self.manifest_path,self.client)
        self.assertEqual(profile['audit_verdict'],'PASS',profile)
        self.assertEqual(profile['resource_mean_ms'],{'media_pool':1,'processor_slot':3,'worker_slot':14,'gpu':2})
        self.assertEqual(profile['backlog']['SSE_success_completion_rps'],1.2)

    def test_wrong_actual_V_fails_even_when_request_says2304(self):
        self.native[0]['visual_tokens']=1600;self.flush()
        self.assertEqual(self.verdict(self.audit(),'actual_visual_tokens'),'FAIL')

    def test_N_rejects_any_auxiliary_work(self):
        row=next(row for row in self.hooks if row['event']=='api_observed')
        self.hooks.append({**row,'event':'cpu_work','placement':'front_pool'});self.flush()
        self.assertEqual(self.verdict(self.audit(),'natural_zero_auxiliary_work_all_admitted'),'FAIL')

    def test_zero_aux_is_deployment_wide_not_only_successfully_mapped_ids(self):
        self.hooks.append({'schema':'epd-mechanism-v1','event':'cpu_work','request':'unmapped-diagnostic','status':'completed'})
        self.flush()
        self.assertEqual(self.verdict(self.audit(),'natural_zero_auxiliary_work_all_admitted'),'FAIL')

    def test_explicit_natural180_window_and_rejection_of_main300(self):
        path=self.cell/'profile-serial-2304/run.json';run=json.loads(path.read_bytes())
        run.update(phase='service',concurrency=32,request_limit=0,duration_s=180,primary_start_s=30,primary_end_s=150)
        path.write_bytes(encoded(run))
        self.assertEqual(self.verdict(self.audit(),'phase_and_load_contract'),'PASS')
        run.update(duration_s=300,primary_start_s=60,primary_end_s=240);path.write_bytes(encoded(run))
        self.assertEqual(self.verdict(self.audit(),'phase_and_load_contract'),'FAIL')

    def test_missing_processor_is_not_fitted(self):
        self.native=[row for row in self.native if row['stage']!='processor'];self.flush()
        self.assertEqual(predictor.check_profile(self.cell,self.manifest_path,self.client)['profile_qualification'],'INCONCLUSIVE')

    def test_missing_capture_retained(self):
        (self.cell/'profile-serial-2304/events.jsonl').unlink()
        self.assertNotEqual(predictor.check_profile(self.cell,self.manifest_path,self.client)['audit_verdict'],'PASS')

    def test_missing_point_freeze_is_INCONCLUSIVE(self):
        result=predictor.freeze(self.root)
        self.assertEqual(result['audit_verdict'],'INCONCLUSIVE');self.assertEqual(result['predictions'],[])

    def test_legacy_phase_is_not_remapped(self):
        p=self.cell/'profile-serial-2304/run.json';run=json.loads(p.read_bytes());run['phase']='serial1600';p.write_bytes(encoded(run))
        self.assertEqual(self.verdict(self.audit(),'phase_and_load_contract'),'FAIL')

    def test_same_trace_classic_equivalence_and_partial_X(self):
        profile={'placement':'N','actual_visual_tokens':2304,'pool_workers':4,'samples':[{'resource_ms':{'media_pool':100,'processor_slot':30,'worker_slot':10,'gpu':8}} for _ in range(24)],
                 'serial_native_ready_mean_ms':140,'backlog':{'SSE_success_completion_rps':20}}
        methods=predictor.point_methods(profile)
        self.assertAlmostEqual(methods['fixed_point_components']['rate_bound_rps'],1000/30)
        self.assertEqual(methods['classic_same_information_trace']['rate_bound_rps'],methods['fixed_point_components']['rate_bound_rps'])
        self.assertFalse(methods['simple_X_partial']['is_point_forecast'])
        self.assertEqual(methods['direct_saturation_SSE']['target'],'SSE successful completion clock')

    def test_zero_short_completion_is_preserved_not_an_abort_rule(self):
        profile={'placement':'N','actual_visual_tokens':2304,'pool_workers':1,'samples':[{'resource_ms':{'media_pool':100,'processor_slot':30,'worker_slot':10,'gpu':8}} for _ in range(24)],
                 'serial_native_ready_mean_ms':140,'backlog':{'SSE_success_completion_rps':0}}
        self.assertEqual(predictor.point_methods(profile)['direct_saturation_SSE']['rate_forecast_rps'],0)


if __name__=='__main__':unittest.main(verbosity=2)
