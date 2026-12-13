"""Synthetic/inspected-source CPU fixtures; never start a model/process/GPU."""
import ast
import codecs
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import hashlib

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE));sys.path.insert(0,str(HERE/'harness'))
from contracts import MODEL,REV,SIF,encoded,digest,requests
from prepare_package import apply_diff
from client import consume,chunks
from audit import audit

@contextmanager
def temporary():
    base=HERE/'cpu-test-work';base.mkdir(exist_ok=True)
    target=Path(tempfile.mkdtemp(prefix='owned-',dir=base))
    try:yield target
    finally:
        absolute=target.resolve()
        if not absolute.is_relative_to(base.resolve()) or not target.name.startswith('owned-'):raise ValueError('Unsafe test cleanup')
        shutil.rmtree(absolute)

def put(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(encoded(value)+b'\n')

def fixture(root):
    expected=requests(HERE);configs={};roles=[]
    for role,pid in [('encoder',10),('pd',20)]:
        c={'role':role,'instance':1};name='configs/'+role+'-1.json';put(root/'deployment'/name,c)
        h=digest((root/'deployment'/name).read_bytes());configs[role]=h
        roles.append({'role':role,'instance':1,'config_file':name,'config_sha256':h,'observed_pids':[pid]})
    policy={'allocated_logical_ids':list(range(16)),'client_logical_ids':[14,15],'server_logical_ids':list(range(14))}
    config={'encoders':1,'pd':1,'encoder_max_seqs':1,'settings':{'mm_processor_kwargs':{},'max_model_len':8192,'kv_bytes':None,'pd_gpu_memory_utilization':.85}}
    put(root/'deployment/deployment-config.json',config)
    review={'reviewed_files':[{'file':'tokenizer.py','sha256':digest(b'reviewed'),'bytes':8}]};put(root/'model-review.json',review);put(root/'model-manifest.json',{'synthetic_fixture':True})
    put(root/'module-resolution.json',{'all_verified':True})
    q={'audit_verdict':'PASS','model':MODEL,'revision':REV,'SIF_sha256':SIF,'GPU_count':2,'GPU_class':'H800','qualified_model':{'file_count':21},'expected_native_model_source_sha256':digest((HERE/'harness/native_internvl_stage0.py').read_bytes()),'model_review_sha256':digest((root/'model-review.json').read_bytes()),'model_manifest_sha256':digest((root/'model-manifest.json').read_bytes()),'module_resolution_sha256':digest((root/'module-resolution.json').read_bytes())}
    put(root/'qualification.json',q)
    put(root/'deployment/source-qualification.json',{'runtime_qualification_sha256':digest((root/'qualification.json').read_bytes()),'config_sha256':digest((root/'deployment/deployment-config.json').read_bytes()),'source_sha256':{'client':digest((HERE/'client.py').read_bytes())},'cpu_policy':policy,'roles':roles})
    put(root/'deployment/status.json',{'execution':'completed','children_reaped':True,'allocated_gpus_idle':True,'ec_directory_removed':True,'metrics_collector_stopped':True,'cleanup_deadline_reached':False,'started_mono_ns':0,'ready_mono_ns':80,'finished_mono_ns':1100})
    put(root/'deployment/drains/stage0.json',{'complete':True,'observations':[{'time_ns':1040},{'time_ns':1050}]})
    tr=[];ev=[]
    def trace(role,event,t=100,**extra):
        tr.append({'schema':'epd-selection-batching-v1','event':event,'time_ns':t,'role':role,'instance':1,'pid':10 if role=='encoder' else 20,'mode':'on' if role=='encoder' else 'off','deployment_id':'deployment','config_sha256':configs[role],**extra})
    for role in ('encoder','pd'):
        trace(role,'runtime_ready',10,hook_source_sha256=digest((HERE/'harness/runtime_hook.py').read_bytes()),native_profile_enabled=role=='encoder')
        trace(role,'internvl_module_resolution',10,modules=[{'module':'vllm.model_executor.models.internvl','sha256':q['expected_native_model_source_sha256'],'in_task_runtime':True}],custom_sources=[{'module':'transformers_modules.synthetic.tokenizer','sha256':digest(b'reviewed'),'in_owned_modules_cache':True}])
    # Startup dummy is not a scientific request/forward and is deliberately kept.
    trace('pd','physical_forward',50,members=None,status='completed',items=1)
    trace('pd','internvl_unattributed_vision',50,tile_rows=13,output_shape=[13,256,4096])
    for index,req in enumerate(expected):
        rid=req['request_id'];t=100+index*100;mm='hash'+str(index);fid='forward'+str(index)
        ev += [{'event':'dispatch','request_id':rid,'payload_sha256':req['payload_sha256'],'start_ns':t},{'event':'result','request_id':rid,'payload_sha256':req['payload_sha256'],'start_ns':t,'end_ns':t+90,'status':'success','HTTP_status':200,'DONE':True,'usage':{'completion_tokens':req['output_tokens'],'prompt_tokens':req['expected_V']+12}}]
        trace('encoder','actual_tokens',t+5,request_id=rid,visual_tokens=req['expected_V'])
        trace('pd','pd_prompt_metadata',t+40,request_id=rid,visual_tokens=req['expected_V'])
        trace('pd','internvl_PD_received_metadata',t+40,request_id=rid,media_types=['image_embeds'],metadata_tile_count=req['expected_T'])
        member={'request_id':rid,'image_index':0,'mm_hash':mm,'actual_visual_tokens':req['expected_V']}
        trace('encoder','physical_forward',t+20,members=[member],forward_id=fid,status='completed',items=1,start_ns=t+10,end_ns=t+20)
        trace('encoder','internvl_tensor_observed',t+19,forward_id=fid,actual_tile_counts=[req['expected_T']],pixel_values_rows=req['expected_T'],raw_embedding_shape=[req['expected_T'],256,4096],logical_image_count=1,native_model_source_sha256=q['expected_native_model_source_sha256'])
        trace('encoder','encoder_metadata',t+30,request_id=rid,ec_transfer_params={mm:{'metadata':{'image_num_patches':[req['expected_T']]}}})
        for role,operation,stamp in [('encoder','cache_save',t+25),('pd','cache_load',t+45)]:trace(role,'internvl_cache_tensor',stamp,mm_hash=mm,operation=operation,file_sha256=digest(mm.encode()),file_bytes=100,fields={'ec_cache':{'dtype':'BF16','shape':[req['expected_V'],4096]}})
        trace('encoder','cache_decision',t+3,request_id=rid,stage='ec_miss')
        trace('pd','cache_allocation',t+40,request_id=rid,mm_hash=mm,num_encoder_token=req['expected_V'])
    eventfile=root/'client/events.jsonl';eventfile.parent.mkdir(parents=True,exist_ok=True);eventfile.write_bytes(b''.join(encoded(x)+b'\n' for x in ev))
    put(root/'client/run.json',{'started_mono_ns':100,'finished_mono_ns':1000,'events_sha256':digest(eventfile.read_bytes()),'source_sha256':{'client':digest((HERE/'client.py').read_bytes()),'input_manifest':digest((HERE/'inputs/manifest.json').read_bytes())}})
    path=root/'deployment/traces/all.jsonl';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b''.join(encoded(x)+b'\n' for x in tr))
    (root/'deployment/pd-1.log').write_text('Available KV cache memory: 12.34 GiB\nGPU KV cache size: 100,000 tokens\n')
    return path

def mutate(path,fn):
    rows=[json.loads(x) for x in path.read_bytes().splitlines()];fn(rows);path.write_bytes(b''.join(encoded(x)+b'\n' for x in rows))

class Stage0(unittest.TestCase):
    def test_sources_compile_without_imports(self):
        for p in HERE.rglob('*.py'):
            if 'cpu-test-work' not in p.parts:compile(p.read_bytes(),str(p),'exec')
    def test_strict_mixed_line_ending_patch(self):
        self.assertEqual(apply_diff('a\r\nb\r\n','--- x\n+++ y\n@@ -1,2 +1,2 @@\n a\r\n-b\r\n+c\n'),'a\r\nc\n')
        with self.assertRaises(ValueError):apply_diff('wrong\n','--- x\n+++ y\n@@ -1 +1 @@\n-a\n+b\n')
    def test_six_frozen_inputs_one_image_not_tiles(self):
        req=requests(HERE);self.assertEqual([(r['expected_T'],r['output_tokens']) for r in req],[(1,8),(1,64),(6,8),(6,64),(13,8),(13,64)])
        self.assertEqual(len({r['request_id'] for r in req}),6)
        for r in req:self.assertEqual(len([x for x in json.loads(r['payload'])['messages'][0]['content'] if x['type']=='image_url']),1)
    def test_fragmented_nonASCII_SSE_and_usage(self):
        source=('data: '+json.dumps({'choices':[{'delta':{'content':'图像'},'finish_reason':None}]},ensure_ascii=False)+'\n\ndata: '+json.dumps({'choices':[{'delta':{},'finish_reason':'length'}],'usage':{'completion_tokens':8,'prompt_tokens':300}})+'\n\ndata: [DONE]\n\n').encode()
        decoder=codecs.getincrementaldecoder('utf-8')();buffer='';state={'DONE':False,'text_sha_input':''}
        for byte in source:
            buffer+=decoder.decode(bytes([byte]));frames,buffer=chunks(buffer)
            for frame in frames:consume(frame,state)
        self.assertTrue(state['DONE']);self.assertEqual(state['text_sha_input'],'图像');self.assertEqual(state['usage']['completion_tokens'],8)
    def test_two_GPU_16CPU_pool_contract_without_launch(self):
        from pool import Pool,cpu_partition
        policy=cpu_partition(range(16));self.assertEqual(len(policy['server_logical_ids']),14);self.assertFalse(set(policy['server_logical_ids'])&set(policy['client_logical_ids']))
        with temporary() as r:
            settings={'model':MODEL,'revision':REV,'kv_bytes':None,'chunk_tokens':4096,'max_model_len':8192,'mm_processor_kwargs':{},'pd_gpu_memory_utilization':.85}
            p=Pool(r/'deployment',r,HERE,'iv1e1pd','test',settings,policy,100,200,encoder_max_seqs=1)
            self.assertEqual((p.encoders,p.pd,p.media),(1,1,4))
            bad={**settings,'model':'other/model'}
            with self.assertRaises(ValueError):Pool(r/'bad',r,HERE,'iv1e1pd','test',bad,policy,100,200)
        with self.assertRaises(ValueError):cpu_partition(range(32))
    def test_fresh_module_resolution_rejects_wrong_origin_or_bytes(self):
        from check_modules import verify
        with temporary() as r:
            runtime=r/'vllm';runtime.mkdir();p=runtime/'observed.py';p.write_bytes(b'pass\n')
            manifest={'files':[{'path':'vllm/observed.py','sha256':digest(p.read_bytes())}]}
            self.assertTrue(verify(runtime,manifest,lambda _:SimpleNamespace(origin=str(p)))['all_verified'])
            wrong=r/'outside.py';wrong.write_bytes(p.read_bytes())
            with self.assertRaises(ValueError):verify(runtime,manifest,lambda _:SimpleNamespace(origin=str(wrong)))
            p.write_bytes(b'changed\n')
            with self.assertRaises(ValueError):verify(runtime,manifest,lambda _:SimpleNamespace(origin=str(p)))
    def test_model_source_review_coverage_and_hash_fail_closed(self):
        from iv_probe import verify_model
        with temporary() as r:
            config={'architectures':['InternVLChatModel'],'force_image_size':448,'downsample_ratio':.5,'min_dynamic_patch':1,'max_dynamic_patch':12,'dynamic_image_size':True,'use_thumbnail':True,'vision_config':{'patch_size':14,'image_size':448},'llm_config':{'architectures':['InternLM2ForCausalLM'],'hidden_size':4096}}
            put(r/'config.json',config)
            for k in range(15):(r/f'reviewed-{k}.py').write_bytes(b'# inert synthetic source\n')
            for k in range(4):(r/f'model-{k}.safetensors').write_bytes(b'opaque synthetic fixture; not real weights')
            (r/'tokenizer.model').write_bytes(b'opaque synthetic tokenizer fixture')
            manifest={'model':MODEL,'rev':REV,'verified':True,'rows':[{'file':p.name,'sha256':digest(p.read_bytes()),'bytes':p.stat().st_size} for p in r.iterdir()]}
            review={'model':MODEL,'rev':REV,'audit_verdict':'PASS','allow_trust_remote_code':True,'unresolved_blockers':[],'reviewed_files':[x for x in manifest['rows'] if x['file'].endswith(('.py','.json'))]}
            self.assertEqual(verify_model(r,manifest,review,time.monotonic()+5)['file_count'],21)
            with self.assertRaises(ValueError):verify_model(r,manifest,{**review,'rev':'0'*40},time.monotonic()+5)
            with self.assertRaises(ValueError):verify_model(r,manifest,{**review,'reviewed_files':review['reviewed_files'][:-1]},time.monotonic()+5)
            (r/'reviewed-0.py').write_bytes(b'changed')
            with self.assertRaises(ValueError):verify_model(r,manifest,review,time.monotonic()+5)
    def test_actual_T13_is_one_logical_member(self):
        s=(HERE/'hook_extension.py').read_text();tree=ast.parse(s);node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='internvl_tensor_observed')
        logs=[];member={'request_id':'sel4-test-000000','image_index':0,'mm_hash':'hash','actual_visual_tokens':3328}
        env={'state':lambda:{'role':'encoder'},'forward_identity':lambda:{'forward_id':'FID','members':[member]},'emit':lambda event,**v:logs.append((event,v)),'fail':lambda msg:(_ for _ in ()).throw(ValueError(msg)),'hashlib':hashlib,'Path':Path}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'observer-fixture','exec'),env)
        env['internvl_tensor_observed'](SimpleNamespace(shape=(13,3,448,448)),[13],SimpleNamespace(shape=(13,256,4096)))
        self.assertEqual(logs[0][1]['logical_image_count'],1);self.assertEqual(logs[0][1]['normalized']['pixel_values_flat_rows'],13)
        with self.assertRaises(ValueError):env['internvl_tensor_observed'](SimpleNamespace(shape=(13,3,448,448)),[13],SimpleNamespace(shape=(13,256,3584)))
    def test_startup_dummy_unbound_observer_does_not_fail(self):
        s=(HERE/'hook_extension.py').read_text();node=next(n for n in ast.parse(s).body if isinstance(n,ast.FunctionDef) and n.name=='internvl_tensor_observed');logs=[]
        env={'state':lambda:{'role':'pd'},'forward_identity':lambda:{},'emit':lambda event,**v:logs.append(event)}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'dummy-fixture','exec'),env)
        env['internvl_tensor_observed'](SimpleNamespace(shape=(13,3,448,448)),None,SimpleNamespace(shape=(13,256,4096)))
        self.assertEqual(logs,['internvl_unattributed_vision'])
    def test_audit_positive_all6_with_pre_ready_PD_dummy(self):
        with temporary() as r:
            fixture(r);d=audit(r,HERE);self.assertEqual(d['probe_verdict'],'PASS',d['issues']);self.assertEqual(d['scientific_verdict'],'INCONCLUSIVE');self.assertEqual(len(d['requests']),6)
    def test_audit_rejects_serving_PD_dummy_even_without_members(self):
        with temporary() as r:
            p=fixture(r);mutate(p,lambda rows:next(x for x in rows if x['event']=='physical_forward' and x['role']=='pd').update(time_ns=90))
            self.assertEqual(audit(r,HERE)['probe_verdict'],'INCONCLUSIVE')
    def test_audit_rejects_wrong_tile_and_missing_PD_metadata(self):
        for mode in ('tile','PD'):
            with temporary() as r:
                p=fixture(r)
                def change(rows):
                    if mode=='tile':next(x for x in rows if x['event']=='internvl_tensor_observed').update(pixel_values_rows=13)
                    else:rows[:]=[x for x in rows if x['event']!='internvl_PD_received_metadata']
                mutate(p,change);self.assertEqual(audit(r,HERE)['probe_verdict'],'INCONCLUSIVE')
    def test_audit_rejects_cross_model_embedding_or_file_bytes(self):
        for field in ('shape','file_sha256'):
            with temporary() as r:
                p=fixture(r)
                def change(rows):
                    row=next(x for x in rows if x['event']=='internvl_cache_tensor' and x['role']=='pd')
                    if field=='shape':row['fields']['ec_cache']['shape'][1]=3584
                    else:row['file_sha256']='0'*64
                mutate(p,change);self.assertEqual(audit(r,HERE)['probe_verdict'],'INCONCLUSIVE')
    def test_audit_rejects_foreign_PID_and_missing_cleanup(self):
        with temporary() as r:
            p=fixture(r);mutate(p,lambda rows:next(x for x in rows if x['event']=='actual_tokens').update(pid=99999));self.assertEqual(audit(r,HERE)['probe_verdict'],'INCONCLUSIVE')
        with temporary() as r:
            fixture(r);p=r/'deployment/status.json';d=json.loads(p.read_bytes());d['allocated_gpus_idle']=False;put(p,d);self.assertEqual(audit(r,HERE)['probe_verdict'],'INCONCLUSIVE')

if __name__=='__main__':unittest.main(verbosity=2)
