"""Synthetic offline utility/source tests; no experiment observations."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('selection_eval',Path(__file__).with_name('evaluate_selection.py'));ev=importlib.util.module_from_spec(spec);spec.loader.exec_module(ev)
def enc(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def put(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(enc(v)+b'\n')
def jl(p,rows):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b''.join(enc(x)+b'\n' for x in rows))


class Fixture:
    def __init__(self,root,zero=False):
        self.root=root;self.code=root/'code';self.prepared=root/'prepared';self.results=root/'results';self.policy=root/'policy.json'
        put(self.policy,ev.load(ROOT/'plan/campaign-policy.json'));policy=ev.load(self.policy)
        required=['validator/selection_audit_v2.py','harness/client_v2.py','harness/wire_v2.py','harness/runtime_hook.py','harness/driver.py','predictor/predict.py','predictor/rules-v1.json']
        for name in required:
            dest=self.code/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,dest)
        self.code_manifest=root/'code-manifest.json';put(self.code_manifest,{'files':[{'path':n,'sha256':ev.sha(self.code/n)} for n in required]})
        self.entities={}
        for w in ev.WORKLOADS:
            count=8 if w=='frontend_png_o8' else 64
            entity={'entity_id':w+'-heldout-000','split':'heldout','workload_id':w,'generation':{'max_tokens':count}}
            self.entities[w]=entity;ep=self.prepared/f'entities/{w}/heldout.jsonl';jl(ep,[entity])
            for b in ev.BLOCKS:
                for l in ev.LOADS:
                    put(self.prepared/f'windows/{w}/b{b}/{l}/manifest.json',{'entities_file':ep.relative_to(self.prepared).as_posix(),'entities_sha256':ev.sha(ep),'slo':{'ttft_ms':2000,'tpot_ms':50,'e2e_ms':None}})
        put(self.prepared/'input-manifest.json',{'fixture':'static input identities'})
        put(self.prepared/'prepared-manifest.json',{'files':[{'path':p.relative_to(self.prepared).as_posix(),'sha256':ev.sha(p)} for p in self.prepared.rglob('*') if p.is_file()]})
        self.candidate=self.results/'candidate-freeze.json';self.all_methods=self.results/'all-methods-freeze.json'
        rows=[];emp=[]
        for w in ev.WORKLOADS:
            methods={m:{'status':'conditional_recommendation','recommended_config':'e1m1' if m=='X_only_joint' else 'e2m4','reasons':[]} for m in ev.METHODS[:-1]}
            rows.append({'workload_id':w,'methods':methods,'diagnostic_config':'e1m1'})
            emp.append({'workload_id':w,'method_id':'empirical_short_goodput','status':'frozen_calibration_recommendation','recommended_config':'e2m1','reasons':[]})
        put(self.candidate,{'kind':'common_only_candidate_freeze','validation_outcome_access':False,'empirical_candidate_probe_access':False,'source_program_sha256':ev.sha(self.code/'predictor/predict.py'),'rule_sha256':ev.sha(self.code/'predictor/rules-v1.json'),
                            'complete_prepared_manifest_sha256':ev.sha(self.prepared/'prepared-manifest.json'),'static_input_manifest_sha256':ev.sha(self.prepared/'input-manifest.json'),'workloads':rows})
        put(self.all_methods,{'kind':'all_methods_pre_validation_freeze','validation_outcome_access':False,'candidate_freeze_sha256':ev.sha(self.candidate),'workloads':emp})
        resources=policy['resources'];self.settings={'model':resources['model'],'revision':resources['model_revision'],'kv_bytes':resources['PD_KV_cache_bytes_each'],'chunk_tokens':resources['PD_chunk_tokens'],'max_model_len':resources['max_model_len'],'mm_processor_kwargs':{'min_pixels':784,'max_pixels':1254400}}
        for wi,w in enumerate(ev.WORKLOADS):
            for b in ev.BLOCKS:
                for ci,c in enumerate(ev.CONFIGS):self.deployment(w,b,c,0 if zero else (ci+1)*2,(wi*20+b*4+ci)*1_000_000_000_000)
        self.index=root/'index.json';self.refresh_index();self.approve()
    def dep(self,w=ev.WORKLOADS[0],b=1,c='e1m1'):return self.results/'validation'/f'b{b}'/w/c
    def deployment(self,w,b,c,count,base):
        dep=self.dep(w,b,c);ne,np,m=ev.CONFIGS[c];roles=[]
        for role,n in [('encoder',ne),('pd',np)]:
            for i in range(1,n+1):
                name=f'configs/{role}-{i}.json';put(dep/name,{'config_id':c,'workload_id':w,'role':role,'instance':i,'mode':'off','pool_workers':m if role=='encoder' else 1,'calibration_only':False})
                roles.append({'role':role,'instance':i,'mode':'off','config_file':name,'config_sha256':ev.sha(dep/name)})
        put(dep/'deployment-config.json',{'settings':self.settings,'mode':'off','role_modes':{'encoder':'off','pd':'off'}});meta_sha=ev.sha(dep/'deployment-config.json')
        qual={'audit_verdict':'PASS','config_id':c,'mode':'off','config_sha256':meta_sha,'roles':roles,'source_sha256':{'client':ev.sha(self.code/'harness/client_v2.py'),'lightweight_hook':ev.sha(self.code/'harness/runtime_hook.py')}};put(dep/'source-qualification.json',qual)
        status={'execution':'completed','config_id':c,'workload_id':w,'encoders':ne,'pd':np,'media_pool_per_encoder':m,'mode':'off','calibration_only':False,'children_reaped':True,'allocated_gpus_idle':True,'ec_directory_removed':True,'metrics_collector_stopped':True,'cleanup_deadline_reached':False,'deployment_config_sha256':meta_sha,'started_mono_ns':base,'finished_mono_ns':base+650_000_000_000};put(dep/'status.json',status)
        metric_rows=[{'role':x['role'],'instance':x['instance'],'metrics':['vllm:num_requests_running 0','vllm:num_requests_waiting 0']} for x in roles]
        def drain(name,when):
            put(dep/f'drains/{name}.json',{'complete':True,'observations':[{'time_ns':when+i,'queues_zero':True,'light':{'complete':True},'proxy':{'complete':True},'metrics':metric_rows} for i in (0,1)]})
        drain('warm',base+1_000_000_000);drain('low',base+303_000_000_000);drain('high',base+605_000_000_000)
        for l,offset in [('low',2),('high',304)]:
            phase=dep/l;start=base+offset*1_000_000_000;mf=self.prepared/f'windows/{w}/b{b}/{l}/manifest.json';rows=[]
            def add(event):event={'record_seq':len(rows),**event};rows.append(event);return event
            for i in range(count):
                rid=f'sel4-service-{w}-b{b}-{l}-{i:06d}';planned=start+60_000_000_000+i*1_000_000;actual=planned+1;first=planned+10_000_000;last=planned+20_000_000;done=planned+30_000_000
                add({'event':'sse_first_content','request_id':rid,'time_ns':first});add({'event':'sse_finish','request_id':rid,'time_ns':last,'finish_reason':'length'});add({'event':'sse_usage','request_id':rid,'time_ns':last,'input_tokens':10,'output_tokens':self.entities[w]['generation']['max_tokens']})
                seal=add({'event':'final_last_content','request_id':rid,'time_ns':done,'sealed_at_ns':done,'last_content_mono_ns':last});add({'event':'sse_done','request_id':rid,'time_ns':done})
                add({'event':'result','request_id':rid,'entity_id':self.entities[w]['entity_id'],'status':'success','planned_dispatch_mono_ns':planned,'actual_dispatch_mono_ns':actual,'done_mono_ns':done,'last_content_milestone':{'record_seq':seal['record_seq'],'sha256':hashlib.sha256(enc(seal)).hexdigest()}})
            jl(phase/'events.jsonl',rows);run={'workload_id':w,'block':b,'load_id':l,'phase':'service','duration_s':300,'primary_start_s':60,'primary_end_s':240,'arrival_policy':'absolute_open_loop','max_inflight':256,'status':'completed','start_mono_ns':start,'admission_cutoff_mono_ns':start+300_000_000_000,'end_mono_ns':start+300_001_000_000,'drain_deadline_mono_ns':start+330_000_000_000,'source_sha256':{'manifest':ev.sha(mf)}};put(phase/'run.json',run)
            sources={name:ev.sha(dep/name) for name in (l+'/run.json',l+'/events.jsonl','source-qualification.json')};windows={}
            for name,interval,seconds in [('primary',[60,240],180),('full',[0,300],300)]:windows[name]={'interval_s':interval,'seconds':seconds,'SSE_goodput_count':count,'qualified_SSE_goodput_rps':count/seconds}
            ep=self.prepared/f'entities/{w}/heldout.jsonl';put(dep/(l+'-audit.json'),{'audit_version':'selection-audit-2.0.1','audit_verdict':'PASS','qualified':True,'capture_complete':True,'qualification_checks':{x:True for x in ('actual_tokens','physical_forward','cold_cache','input_identity','source_runtime_identity','complete_capture')},
               'logical_source_sha256':{'audit_source':ev.sha(self.code/'validator/selection_audit_v2.py')},'source_sha256':sources,'external_source_sha256':{'manifest':ev.sha(mf),'entities':ev.sha(ep),'client_source':ev.sha(self.code/'harness/client_v2.py'),'wire_source':ev.sha(self.code/'harness/wire_v2.py')},'identity':{k:run[k] for k in ('workload_id','block','load_id','phase','arrival_policy')},'windows':windows,'outcomes':{'success':count}})
    def refresh_index(self):put(self.index,ev.make_index(self.root,self.results))
    def approve(self):
        self.args=SimpleNamespace(campaign_root=self.root,index=self.index,prepared=self.prepared,candidate=self.candidate,all_methods=self.all_methods,policy=self.policy,code_root=self.code,code_manifest=self.code_manifest,
                                  code_manifest_sha256=ev.sha(self.code_manifest),policy_sha256=ev.sha(self.policy),candidate_sha256=ev.sha(self.candidate),all_methods_sha256=ev.sha(self.all_methods))
        records=[]
        for name,path in [('candidate',self.candidate),('all-methods',self.all_methods)]:
            ready=self.results/f'freezes/{name}-ready.json';reviewed=self.results/f'freezes/{name}-reviewed.json';digest=ev.sha(path)
            put(ready,{'stage':name,'artifact':path.relative_to(self.root).as_posix(),'artifact_sha256':digest,'policy_sha256':ev.sha(self.policy),'driver_sha256':ev.sha(self.code/'harness/driver.py'),'validation_started':False})
            put(reviewed,{'audit_verdict':'PASS','ready_sha256':ev.sha(ready),'artifact_sha256':digest})
            setattr(self.args,name.replace('-','_')+'_ready_sha256',ev.sha(ready));setattr(self.args,name.replace('-','_')+'_reviewed_sha256',ev.sha(reviewed));records.append({'stage':name,'ready_sha256':ev.sha(ready),'token_sha256':ev.sha(reviewed),'artifact_sha256':digest})
        put(self.results/'status.json',{'approved_freezes':records})
    def evaluate(self):return ev.evaluate(self.args)


class EvaluationTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory(prefix='selection-eval-');self.addCleanup(self.temp.cleanup);self.f=Fixture(Path(self.temp.name))
    def test_complete24_deployments48_windows_and_oracle(self):
        d=self.f.evaluate();self.assertTrue(d['complete_qualified_main_comparison']);self.assertEqual(d['qualified_windows'],48)
        row=d['blocks'][0]['methods']['components_joint'];self.assertEqual(row['baseline_ratio'],4);self.assertEqual(row['relative_oracle_regret'],0);self.assertTrue(row['top1_correct'])
    def test_missing_one_window_invalidates_all_oracle_metrics_in_block(self):
        (self.f.dep(c='e2m4')/'high-audit.json').unlink();self.f.refresh_index();d=self.f.evaluate();block=d['blocks'][0];self.assertFalse(block['oracle_complete'])
        missing=next(x for x in d['arms'] if x['workload_id']==ev.WORKLOADS[0] and x['block']==1 and x['config_id']=='e2m4' and x['load_id']=='high');self.assertEqual(missing['status'],'INCONCLUSIVE')
        for method in block['methods'].values():
            self.assertFalse(method['eligible_for_oracle_relative_metrics']);self.assertIsNone(method['per_load']['low']['relative_oracle_regret']);self.assertIsNone(method['per_load']['high']['relative_oracle_regret'])
    def test_ABSTAIN_is_not_diagnostic_fallback_or_zero(self):
        c=ev.load(self.f.candidate);c['workloads'][0]['methods']['components_joint'].update(status='ABSTAIN',recommended_config=None,reasons=['missing_PD']);put(self.f.candidate,c)
        e=ev.load(self.f.all_methods);e['candidate_freeze_sha256']=ev.sha(self.f.candidate);put(self.f.all_methods,e);self.f.approve();d=self.f.evaluate();row=d['blocks'][0]['methods']['components_joint']
        self.assertIsNone(row['recommended_config']);self.assertIsNone(row['observed_selected_utility_rps']);self.assertFalse(row['recommendation_coverage'])
        self.assertIsNone(row['relative_oracle_regret']);self.assertIsNone(row['top1_correct'])
    def test_duplicate_workload_and_unknown_prediction_status_rejected(self):
        c=ev.load(self.f.candidate);e=ev.load(self.f.all_methods);c['workloads'].append(copy.deepcopy(c['workloads'][0]))
        with self.assertRaises(ValueError):ev.frozen_recommendations(c,e)
        c=ev.load(self.f.candidate);c['workloads'][0]['methods']['components_joint']['status']='UNKNOWN'
        with self.assertRaises(ValueError):ev.frozen_recommendations(c,e)
    def test_raw_extra_leaf_not_hidden_by_subset_hashes(self):
        (self.f.dep()/'extra.txt').write_bytes(b'unindexed');d=self.f.evaluate();self.assertEqual(d['qualified_windows'],46)
    def test_rehashed_false_PASS_count_cannot_override_raw_milestones(self):
        p=self.f.dep()/'low-audit.json';d=ev.load(p);d['windows']['primary'].update(SSE_goodput_count=99,qualified_SSE_goodput_rps=99/180);put(p,d);self.f.refresh_index();out=self.f.evaluate();row=next(x for x in out['arms'] if x['workload_id']==ev.WORKLOADS[0] and x['block']==1 and x['config_id']=='e1m1' and x['load_id']=='low')
        self.assertFalse(row['qualified']);self.assertIn('raw SSE',row['reason'])
    def test_on_mode_and_failed_cleanup_do_not_qualify(self):
        p=self.f.dep()/'status.json';d=ev.load(p);d['mode']='on';d['children_reaped']=False;put(p,d);self.f.refresh_index();self.assertEqual(self.f.evaluate()['qualified_windows'],46)
    def test_backend_drain_after_deadline_does_not_qualify(self):
        p=self.f.dep()/'drains/high.json';d=ev.load(p);run=ev.load(self.f.dep()/'high/run.json')
        for i,row in enumerate(d['observations']):row['time_ns']=run['drain_deadline_mono_ns']+i+1
        put(p,d);self.f.refresh_index();self.assertEqual(self.f.evaluate()['qualified_windows'],46)
    def test_stale_drain_before_own_window_end_does_not_qualify(self):
        for level in ('low','high'):
            with self.subTest(level=level):
                p=self.f.dep()/f'drains/{level}.json';original=p.read_bytes();d=ev.load(p);run=ev.load(self.f.dep()/level/'run.json')
                for i,row in enumerate(d['observations']):row['time_ns']=run['start_mono_ns']-10+i
                put(p,d);self.f.refresh_index();self.assertEqual(self.f.evaluate()['qualified_windows'],46)
                p.write_bytes(original);self.f.refresh_index()
    def test_deployment_start_after_warm_drain_does_not_qualify(self):
        p=self.f.dep()/'status.json';d=ev.load(p);d['started_mono_ns']=ev.load(self.f.dep()/'drains/warm.json')['observations'][-1]['time_ns']+1;put(p,d)
        self.f.refresh_index();self.assertEqual(self.f.evaluate()['qualified_windows'],46)
    def test_wrong_auditor_source_rejected_even_when_index_rehashed(self):
        p=self.f.dep()/'low-audit.json';d=ev.load(p);d['logical_source_sha256']['audit_source']='0'*64;put(p,d);self.f.refresh_index();self.assertEqual(self.f.evaluate()['qualified_windows'],47)
    def test_wrong_prediction_source_and_stale_approval_reject(self):
        p=self.f.results/'freezes/candidate-reviewed.json';d=ev.load(p);d['artifact_sha256']='0'*64;put(p,d)
        with self.assertRaises(ValueError):self.f.evaluate()
    def test_zero_denominator_ratios_remain_undefined(self):
        root=Path(self.temp.name)/'zero';root.mkdir();f=Fixture(root,zero=True);d=f.evaluate();self.assertEqual(d['qualified_windows'],48)
        m=d['blocks'][0]['methods']['components_joint'];self.assertIsNone(m['relative_oracle_regret']);self.assertIsNone(m['baseline_ratio']);self.assertEqual(m['baseline_absolute_difference_rps'],0)


if __name__=='__main__':unittest.main()
