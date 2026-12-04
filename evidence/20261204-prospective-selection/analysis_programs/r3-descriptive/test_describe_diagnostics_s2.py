"""Synthetic CPU only; no new heldout capture, config or remote reads."""
import copy
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

sp=importlib.util.spec_from_file_location('descriptive',Path(__file__).with_name('describe_diagnostics_s2.py'));a=importlib.util.module_from_spec(sp);sp.loader.exec_module(a)
def put(path,obj):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(obj),encoding='utf-8')


def stream(rid,done_s,ttft_ms=1000,tpot_ms=10,tokens=8):
    done=round(done_s*1e9);last=done-1;first=last-round(tpot_ms*(tokens-1)*1e6);planned=first-round(ttft_ms*1e6)
    es=[{'event':'sse_first_content','request_id':rid,'time_ns':first},{'event':'sse_usage','request_id':rid,'input_tokens':30,'output_tokens':tokens},{'event':'sse_finish','request_id':rid,'finish_reason':'length'}]
    seal={'event':'final_last_content','request_id':rid,'record_seq':3,'time_ns':done,'last_content_mono_ns':last,'sealed_at_ns':done};es.append(seal);es.append({'event':'sse_done','request_id':rid,'time_ns':done})
    digest=hashlib.sha256(json.dumps(seal,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    es.append({'event':'result','request_id':rid,'entity_id':'heldout-fixture','status':'success','done_mono_ns':done,'planned_dispatch_mono_ns':planned,'actual_dispatch_mono_ns':planned+1,'last_content_milestone':{'record_seq':3,'sha256':digest}})
    return es


class SSETests(unittest.TestCase):
    def setUp(self):
        self.entities={'heldout-fixture':{'generation':{'max_tokens':8}}};self.run={'start_mono_ns':0,'admission_cutoff_mono_ns':300*10**9,'planned_count':5,'offered_count':5,'dispatch_count':4,'terminal_count':5}
        self.events=stream('same-id-000001',70,1000,50)+stream('same-id-000002',80,2100,50)+stream('same-id-000003',250)+stream('same-id-000004',310)+[{'event':'result','request_id':'drop','status':'rejected_overflow'}]
    def test_fixed_DONE_window_goodput_offerTTFT_TPOT_and_drain(self):
        s=a.sse_summary(self.run,self.events,self.entities);p=s['windows']['primary'];f=s['windows']['full']
        self.assertEqual((p['SSE_success_count'],p['SSE_goodput_count']),(2,1));self.assertEqual((f['SSE_success_count'],f['SSE_goodput_count']),(3,2));self.assertEqual(s['successful_DONE_after_admission_cutoff'],1)
        self.assertEqual(p['offered_TTFT_ms']['mean'],1550);self.assertEqual(p['TPOT_ms']['mean'],50);self.assertEqual(s['outcomes']['rejected_overflow'],1)
    def test_boundary60included240and300excluded(self):
        es=stream('a',60)+stream('b',240)+stream('c',300);s=a.sse_summary(self.run,es,self.entities)
        self.assertEqual(s['windows']['primary']['SSE_goodput_count'],1);self.assertEqual(s['windows']['full']['SSE_goodput_count'],2)
    def test_strict_output_deviation_or_unknown_usage_never_zero_latency(self):
        for output in (7,None):
            es=stream('a',70);next(x for x in es if x['event']=='sse_usage')['output_tokens']=output;s=a.sse_summary(self.run,es,self.entities)
            self.assertEqual(s['successful_generation_unknown_or_deviation'],1);self.assertIsNone(s['windows']['primary']['TPOT_ms']['mean']);self.assertEqual(s['windows']['primary']['SSE_goodput_count'],0)
    def test_bad_lastcontent_seal_rejected(self):
        es=stream('a',70);es[-1]['last_content_milestone']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'seal'):a.sse_summary(self.run,es,self.entities)
    def test_missing_terminal_keeps_inconclusive_not_success(self):
        with self.assertRaisesRegex(ValueError,'terminal'):a.sse_summary(self.run,self.events[:-1]+[{'event':'offered','request_id':'missing'}],self.entities)
    def test_identical_S2_request_IDs_are_never_pooled_with_primary(self):
        primary=a.sse_summary(self.run,stream('reused-000001',70),self.entities);secondary=a.sse_summary(self.run,stream('reused-000001',250,2500),self.entities)
        self.assertEqual(primary['windows']['primary']['SSE_goodput_count'],1);self.assertEqual(secondary['windows']['primary']['SSE_goodput_count'],0);self.assertEqual(secondary['windows']['full']['SSE_success_count'],1)


class AggregationTests(unittest.TestCase):
    def windows(self,low,high):
        return {level:{'qualified':True,'observed':{'windows':{'primary':{'SSE_goodput_rps':v,'offered_TTFT_ms':{'mean':10*v},'TPOT_ms':{'mean':v}}}}} for level,v in [('low',low),('high',high)]}
    def test_equal_loads_and_paired_blocks_not_requests(self):
        on=a.deployment_value(self.windows(1,3));off=a.deployment_value(self.windows(2,4));p=a.paired(on,off)
        self.assertEqual(on['utility_rps'],2);self.assertEqual(p['on_minus_off_utility_rps'],-1);self.assertEqual(p['on_over_off_utility_ratio'],2/3)
        d=a.descriptive([-1,0,2]);self.assertEqual(d,{'n':3,'mean':1/3,'min':-1,'max':2});self.assertNotIn('CI',d)
    def test_partial_window_nulls_deployment_and_pair_but_preserves_raw(self):
        ws=self.windows(1,3);ws['high']['qualified']=False;v=a.deployment_value(ws);self.assertIsNone(v['utility_rps']);self.assertFalse(a.paired(v,a.deployment_value(self.windows(2,4)))['qualified']);self.assertEqual(ws['high']['observed']['windows']['primary']['SSE_goodput_rps'],3)
    def test_zero_denominator_is_undefined(self):
        p=a.paired(a.deployment_value(self.windows(1,1)),a.deployment_value(self.windows(0,0)));self.assertEqual(p['on_minus_off_utility_rps'],1);self.assertIsNone(p['on_over_off_utility_ratio'])


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.dep=self.root/'diag';self.roles=[];ready=[]
        self.sources={'client':'c'*64,'hook':'h'*64}
        for role in ('encoder','pd'):
            for instance in (1,2):
                file=f'configs/{role}-{instance}.json';cfg={'mode':'on','config_id':'e2m4','workload_id':'frontend_png_o8','deployment_id':'diag','role':role,'instance':instance,'pool_workers':4 if role=='encoder' else 1,'calibration_only':False};put(self.dep/file,cfg);digest=a.sha(self.dep/file)
                self.roles.append({'role':role,'instance':instance,'mode':'on','config_file':file,'config_sha256':digest});ready.append({'event':'runtime_ready','role':role,'instance':instance,'config_sha256':digest,'deployment_id':'diag','mode':'on','timing_heavy':True,'auxiliary_work_calls':0,'hook_source_sha256':self.sources['hook']})
        path=self.dep/'traces/ready.jsonl';path.parent.mkdir();path.write_text(''.join(json.dumps(x)+'\n' for x in ready))
        self.status={'workload_id':'frontend_png_o8','config_id':'e2m4','deployment_id':'diag','encoders':2,'pd':2,'media_pool_per_encoder':4,'mode':'on','role_modes':{'encoder':'on','pd':'on'},'calibration_only':False}
        self.q={'audit_verdict':'PASS','runtime_qualification_sha256':'r'*64,'mode':'on','config_id':'e2m4','source_sha256':{'client':self.sources['client'],'lightweight_hook':self.sources['hook']},'roles':self.roles}
    def test_actual_all_on_four_roles_accept_and_calibration_mixed_reject(self):
        self.assertEqual(len(a.role_mode_checks(self.dep,self.status,self.q,'on','frontend_png_o8','e2m4','r'*64,self.sources)),4)
        self.status['role_modes']['pd']='off'
        with self.assertRaisesRegex(ValueError,'mode'):a.role_mode_checks(self.dep,self.status,self.q,'on','frontend_png_o8','e2m4','r'*64,self.sources)
    def test_runtime_or_hook_source_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError,'qualification'):a.role_mode_checks(self.dep,self.status,self.q,'on','frontend_png_o8','e2m4','wrong',self.sources)
        self.q['source_sha256']['lightweight_hook']='wrong'
        with self.assertRaisesRegex(ValueError,'hook'):a.role_mode_checks(self.dep,self.status,self.q,'on','frontend_png_o8','e2m4','r'*64,self.sources)
    def test_wrong_frozen_code_pin_rejected_before_reading_outcomes(self):
        put(self.root/'code/freeze-manifest.json',{'files':[]})
        with self.assertRaisesRegex(ValueError,'exact frozenR3'):a.context(self.root)
    def test_S2_NOT_RUN_requires_terminal_admission_proof(self):
        ctx={'source_sha256':{}};x=a.s2(self.root,ctx);self.assertEqual(x['status'],'INCONCLUSIVE');put(self.root/'execution/secondary-S2-admission.json',{'status':'NOT_RUN','condition':'whole budget does not fit'});x=a.s2(self.root,ctx);self.assertEqual(x['status'],'NOT_RUN');self.assertNotIn('deployments',x)
    def test_attempted_missing_S2_cannot_be_relabelled_NOT_RUN(self):
        (self.root/'results-s2').mkdir();put(self.root/'execution/secondary-S2-admission.json',{'status':'NOT_RUN'})
        result=a.s2(self.root,{'source_sha256':{}});self.assertEqual(result['status'],'INCONCLUSIVE');self.assertEqual(result['deployments'],[])
    def test_wrong_global_capture_emits_INCONCLUSIVE_without_imputation(self):
        capture=self.root/'capture';put(capture/'code/freeze-manifest.json',{'files':[]});out=self.root/'analysis.json'
        with contextlib.redirect_stdout(io.StringIO()):a.main(['--capture-root',str(capture),'--output',str(out)])
        d=a.load(out);self.assertEqual(d['diagnostic_source_arithmetic_qualification'],'INCONCLUSIVE');self.assertTrue(d['no_observations_imputed']);self.assertNotIn('diagnostic_pairs',d)


class S2PrerequisiteTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        rows=[]
        for w in a.DIAGNOSTIC_CONFIGS:
            for block in (1,2,3):
                for config in ('e1m1','e1m4','e2m1','e2m4'):rows.append({'deployment':f'results/validation/b{block}/{w}/{config}','workload_id':w,'config_id':config,'mode':'off','status':'completed'})
                config=a.DIAGNOSTIC_CONFIGS[w];rows.append({'deployment':f'results/diagnostics/b{block}/{w}/{config}','workload_id':w,'config_id':config,'mode':'on','status':'completed'})
        self.primary={'execution':'completed','phase':'finished','attempts':rows,'finished_mono_ns':100};put(self.root/'results/status.json',self.primary)
        self.state={'primary_status_sha256':a.sha(self.root/'results/status.json'),'execution':'completed','phase':'finished','attempts':[]}
        for i,(block,config) in enumerate([(1,'e2m1'),(1,'e2m4'),(2,'e2m4'),(2,'e2m1')]):
            label=f'results-s2/validation/b{block}/frontend_png_o8/{config}';start=1000+i*1000;end=start+900
            self.state['attempts'].append({'deployment':label,'workload_id':'frontend_png_o8','config_id':config,'mode':'off','status':'completed','cap_seconds':900,'started_mono_ns':start,'finished_mono_ns':end});put(self.root/label/'status.json',{'started_mono_ns':start+1,'finished_mono_ns':end-1})
    def test_actual_primary_currentSHA_four_reverse_attempts_and_times(self):
        self.assertTrue(a.primary_complete(self.primary));self.assertEqual(a.s2_prerequisites(self.root,self.state,{'source_sha256':{}}),[])
        for mutation in ('primary_missing_one','staleSHA','duplicateS2','wrong_time'):
            with self.subTest(mutation=mutation):
                state=copy.deepcopy(self.state);put(self.root/'results/status.json',self.primary)
                if mutation=='primary_missing_one':
                    d=copy.deepcopy(self.primary);d['attempts'].pop();put(self.root/'results/status.json',d);state['primary_status_sha256']=a.sha(self.root/'results/status.json')
                elif mutation=='staleSHA':state['primary_status_sha256']='0'*64
                elif mutation=='duplicateS2':state['attempts'][1]=copy.deepcopy(state['attempts'][0])
                else:state['attempts'][2]['started_mono_ns']=1
                self.assertTrue(a.s2_prerequisites(self.root,state,{'source_sha256':{}}))
    def test_missing_primary_and_empty_S2_attempts_are_not_complete(self):
        (self.root/'results/status.json').unlink();state=copy.deepcopy(self.state);state['attempts']=[];issues=a.s2_prerequisites(self.root,state,{'source_sha256':{}})
        self.assertIn('current_primary_status_missing_or_unparseable',issues);self.assertIn('S2_requires_exact_four_actual_attempts',issues)
    def test_counterexample_keeps_raw_observations_but_nulls_S2_pair(self):
        output=self.root/'results-s2';prepared=self.root/'secondary-prepared';put(output/'status.json',{'execution':'completed','phase':'finished','attempts':[]});put(self.root/'execution/secondary-S2-admission.json',{'status':'completed'})
        heldout='entities/frontend_png_o8/heldout.jsonl';put(prepared/'prepared-manifest.json',{'fixture':'source inventory'});put(prepared/heldout,{'fixture':'same images/generation'});put(self.root/'prepared-v2'/heldout,{'fixture':'same images/generation'});put(prepared/'s2-plan.json',{'heldout_entities_sha256':a.sha(prepared/heldout),'windows':[{'load_id':'low','rate_rps':26.693333333333335},{'load_id':'high','rate_rps':36.70333333333334}]})
        window={'qualified':True,'input_identity':{'same':'pairedschedule'},'observed':{'windows':{'primary':{'SSE_goodput_rps':5,'offered_TTFT_ms':{'mean':10},'TPOT_ms':{'mean':1}}}}}
        with patch.object(a,'check_prepared'),patch.object(a,'S2_PLAN_SHA',a.sha(prepared/'s2-plan.json')),patch.object(a,'qualified_window',return_value=copy.deepcopy(window)):
            result=a.s2(self.root,{'source_sha256':{}})
        self.assertEqual(result['status'],'INCONCLUSIVE');self.assertEqual(len(result['deployments']),4);self.assertEqual(result['deployments'][0]['utility_rps'],5);self.assertTrue(all(x['e2m4_minus_e2m1_utility_rps'] is None for x in result['paired_blocks']))


if __name__=='__main__':unittest.main()
