"""Pure CPU/source fixtures. No model, process, CUDA or live result is run/read."""
import ast
from contextlib import contextmanager
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
import shutil
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE));sys.path.insert(0,str(HERE/'harness'))
from iv_contracts import MODEL,REV,encoded,validate_settings
from probe_attestation import generate,verify

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def put(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(encoded(v)+b'\n')
@contextmanager
def temporary():
    base=HERE/'cpu-test-work';base.mkdir(exist_ok=True);target=Path(tempfile.mkdtemp(prefix='owned-',dir=base))
    try:yield target
    finally:
        absolute=target.resolve()
        if not absolute.is_relative_to(base.resolve()) or not target.name.startswith('owned-'):raise ValueError('Unsafe test cleanup')
        shutil.rmtree(absolute)
def settings():return {'model':MODEL,'revision':REV,'kv_bytes':None,'chunk_tokens':4096,'max_model_len':8192,'mm_processor_kwargs':{},'pd_gpu_memory_utilization':.85}
def functions(names,extra):
    tree=ast.parse((HERE/'hook_extension.py').read_bytes());nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
    ns=dict(extra);exec(compile(ast.Module(body=nodes,type_ignores=[]),'inspected-main-hook','exec'),ns);return ns
def probe_fixture(code):
    audit={'kind':'InternVL2_5_stage0_mechanical_runtime_probe','probe_verdict':'PASS','issues':[],
           'requests':[{'expected_T':t,'actual_T':t,'actual_V':256*t,'output_tokens':o,'probe_verdict':'PASS'} for t in (1,6,13) for o in (8,64)]}
    put(code/'plan/probe-audit.json',audit)
    put(code/'plan/probe-controller-final.json',{'execution':'completed','probe_verdict':'PASS','audit_sha256':sha(code/'plan/probe-audit.json')})
    put(code/'plan/probe-deployment-status.json',{'execution':'completed','encoders':1,'pd':1,'allocated_gpus_idle':True,'children_reaped':True,'ec_directory_removed':True,'metrics_collector_stopped':True,'cleanup_deadline_reached':False})
class PoisonCounts:
    def __len__(self):return 1
    def __iter__(self):raise AssertionError('GPU values must not be read')
    def __getattr__(self,name):raise AssertionError('No '+name+' copy/synchronization permitted')

class RuntimeTests(unittest.TestCase):
    def test_all_sources_compile_including_actual_native_patch(self):
        for p in HERE.rglob('*.py'):
            if 'cpu-test-work' not in p.parts:compile(p.read_bytes(),str(p),'exec')
    def test_guarded_actual_source_adapter_emits_light_shape_at_save_and_load(self):
        import runtime_adapter
        sources,verified=runtime_adapter.patches(HERE/'source/capture',HERE/'harness/runtime_hook.py')
        self.assertGreater(len(verified),30)
        text=sources['distributed/ec_transfer/ec_connector/example_connector.py']
        self.assertEqual(text.count('selection.internvl_cache_shape('),2)
        self.assertIn('selection.internvl_cache_shape("cache_save", mm_hash, ec_cache)',text)
        self.assertIn('selection.internvl_cache_shape("cache_load", mm_data.mm_hash, ec_cache)',text)
        self.assertEqual(hashlib.sha256(sources['model_executor/models/internvl.py'].encode()).hexdigest(),sha(HERE/'harness/native_internvl.py'))
    def test_fourGPU_layouts_B1_and_native_settings(self):
        from pool import Pool,cpu_partition
        policy=cpu_partition(range(32));self.assertEqual(len(policy['server_logical_ids']),30);self.assertEqual(len(policy['client_logical_ids']),2)
        with temporary() as r:
            for name,expected in [('e1m4',(1,3)),('e2m4',(2,2)),('e3m4',(3,1))]:
                p=Pool(r/name,r,HERE,name,'test',settings(),policy,100,200,encoder_max_seqs=1)
                self.assertEqual((p.encoders,p.pd),expected);self.assertEqual(p.status['pd_max_num_seqs'],128)
            with self.assertRaises(ValueError):Pool(r/'B4',r,HERE,'e1m4','test',settings(),policy,100,200,encoder_max_seqs=4)
        for bad in [{'kv_bytes':8589934592},{'max_model_len':32768},{'mm_processor_kwargs':{'min_pixels':784,'max_pixels':1254400}},{'model':'other/model'},{'revision':'0'*40}]:
            with self.assertRaises(ValueError):validate_settings({**settings(),**bad})
        with self.assertRaises(ValueError):cpu_partition(range(16))
    def test_T13_native_proof_uses_only_host_shapes(self):
        logs=[];member={'request_id':'sel4-iv-000000','image_index':0,'mm_hash':'h','actual_visual_tokens':3328}
        ns=functions({'internvl_tensor_observed'},{'state':lambda:{'role':'encoder'},'forward_identity':lambda:{'forward_id':'f','members':[member]},'emit':lambda e,**v:logs.append((e,v)),'fail':lambda e:(_ for _ in ()).throw(ValueError(e)),'_iv_native_source_sha':lambda:'fixed-source'})
        ns['internvl_tensor_observed'](SimpleNamespace(shape=(13,3,448,448)),PoisonCounts(),SimpleNamespace(shape=(13,256,4096)))
        row=logs[0][1];self.assertEqual(row['actual_tile_counts'],[13]);self.assertEqual(row['logical_image_count'],1);self.assertEqual(row['normalized']['members'][0]['embedding_shape'],[3328,4096])
        member['actual_visual_tokens']=3072
        with self.assertRaises(ValueError):ns['internvl_tensor_observed'](SimpleNamespace(shape=(13,3,448,448)),PoisonCounts(),SimpleNamespace(shape=(13,256,4096)))
    def test_cache_shape_does_not_open_read_hash_or_copy_tensor(self):
        logs=[]
        ns=functions({'internvl_cache_shape'},{'state':lambda:{'role':'pd'},'_batch':SimpleNamespace(get=lambda:None),'emit':lambda e,**v:logs.append((e,v)),'fail':lambda e:(_ for _ in ()).throw(ValueError(e))})
        tensor=SimpleNamespace(shape=(3328,4096),dtype='torch.bfloat16',device=SimpleNamespace(type='cuda'))
        ns['internvl_cache_shape']('cache_load','h',tensor);self.assertEqual(logs[0][1]['tensor_shape'],[3328,4096]);self.assertNotIn('file_sha256',logs[0][1])
        with self.assertRaises(ValueError):ns['internvl_cache_shape']('cache_load','h',SimpleNamespace(shape=(3328,3584),dtype='torch.bfloat16'))
        tree=ast.parse((HERE/'hook_extension.py').read_bytes())
        for fn in (n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('internvl_tensor_observed','internvl_cache_shape')):
            attrs={n.attr for n in ast.walk(fn) if isinstance(n,ast.Attribute)}
            self.assertFalse(attrs & {'cpu','tolist','item','detach','clone','read_bytes','open','sha256'})
        generated=ast.parse((HERE/'harness/runtime_hook.py').read_bytes())
        cache=next(n for n in generated.body if isinstance(n,ast.FunctionDef) and n.name=='cache_event')
        self.assertFalse({n.attr for n in ast.walk(cache) if isinstance(n,ast.Attribute)} & {'open','read_bytes','sha256'})
    def test_startup_dummy_allowed_but_ready_PD_vision_stops_before_compute(self):
        with temporary() as r:
            put(r/'status.json',{'execution':'starting'});logs=[]
            ns=functions({'internvl_vision_started'},{'state':lambda:{'role':'pd','deployment_root':str(r)},'Path':Path,'json':json,'forward_identity':lambda:{},'emit':lambda e,**v:logs.append(e),'fail':lambda e:(_ for _ in ()).throw(ValueError(e))})
            ns['internvl_vision_started'](SimpleNamespace(shape=(13,3,448,448)));self.assertEqual(logs,['internvl_vision_started'])
            put(r/'status.json',{'execution':'ready'})
            with self.assertRaises(ValueError):ns['internvl_vision_started'](SimpleNamespace(shape=(13,3,448,448)))
    def test_every_PD_API_inspects_metadata_only_even_without_scientific_ID(self):
        logs=[];ns=functions({'internvl_PD_request'},{'emit':lambda e,**v:logs.append(v),'fail':lambda e,**v:(_ for _ in ()).throw(ValueError(e))})
        correct={'messages':[{'content':[{'type':'image_embeds','image_embeds':{'image_num_patches':[13]}}]}]}
        ns['internvl_PD_request'](correct,None);self.assertEqual(logs[0]['metadata_tile_count'],13)
        raw={'messages':[{'content':[{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,opaque'}}]}]}
        with self.assertRaises(ValueError):ns['internvl_PD_request'](raw,None)
    def test_actual_worker_resolved_scheduler_limits(self):
        for role,n in [('encoder',1),('pd',128)]:
            logs=[];ns=functions({'internvl_resolved_scheduler'},{'state':lambda:{'role':role},'_iv_scheduler_seen':set(),'os':SimpleNamespace(getpid=lambda:42),'emit':lambda e,**v:logs.append(v),'fail':lambda e:(_ for _ in ()).throw(ValueError(e))})
            ns['internvl_resolved_scheduler'](SimpleNamespace(scheduler_config=SimpleNamespace(max_num_seqs=n)));self.assertEqual(logs[0]['resolved_max_num_seqs'],n)
            ns['_iv_scheduler_seen'].clear()
            with self.assertRaises(ValueError):ns['internvl_resolved_scheduler'](SimpleNamespace(scheduler_config=SimpleNamespace(max_num_seqs=n+1)))
    def test_probe_attestation_requires_actual6_closure_and_source_graph(self):
        with temporary() as r:
            probe_fixture(r);record=generate(r,123456,'a'*40);self.assertEqual(verify(r,record)['probe_verdict'],'PASS')
            altered={**record,'package_manifest_sha256':'0'*64}
            with self.assertRaises(ValueError):verify(r,altered)
            status=r/'plan/probe-deployment-status.json';d=json.loads(status.read_bytes());d['allocated_gpus_idle']=False;put(status,d)
            with self.assertRaises(ValueError):verify(r,record)
        with temporary() as r:
            probe_fixture(r);p=r/'plan/probe-audit.json';d=json.loads(p.read_bytes());d['requests']=d['requests'][:-1];put(p,d)
            with self.assertRaises(ValueError):generate(r,123456,'a'*40)
    def test_runtime_inventory_mutation_and_unlisted_file_fail_closed(self):
        from runtime_api import verify_inventory
        with temporary() as r:
            (r/'module.py').write_bytes(b'pass\n');manifest={'files':[{'path':'module.py','bytes':5,'sha256':sha(r/'module.py')}]};put(r/'package-manifest.json',manifest);pin=sha(r/'package-manifest.json')
            verify_inventory(r,manifest,pin);(r/'extra.py').write_bytes(b'pass\n')
            with self.assertRaises(ValueError):verify_inventory(r,manifest,pin)
            (r/'extra.py').unlink();(r/'module.py').write_bytes(b'evil\n')
            with self.assertRaises(ValueError):verify_inventory(r,manifest,pin)
    def test_old_client_exact_and_source_policy_not_Qwen(self):
        self.assertEqual(sha(HERE/'harness/client_v2.py'),'d1538ea1427e013c46b7c93abcae5a7e38ee4005b8ecb98cae68f21a6f91d6c4')
        source=(HERE/'harness/runtime_hook.py').read_text();self.assertNotIn('config.get("calibration_only"):\n                parameters',source)
        self.assertIn('if config["role"] == "pd":\n            internvl_PD_request',source)
        self.assertNotIn('internvl_cache_tensor',source)
    def test_input_wire_couples_real_old_client_and_rejects_Qwen_semantics(self):
        from PIL import Image
        from wire_v2 import payload_bytes
        from input_validation import validate_manifest
        with temporary() as r:
            image=io.BytesIO();Image.new('RGB',(448,448),(20,40,80)).save(image,format='JPEG');raw=image.getvalue();(r/'image.jpg').write_bytes(raw)
            entity={'entity_id':'one','workload_id':'fixture','image_relative_path':'image.jpg','image_sha256':hashlib.sha256(raw).hexdigest(),'image_mime_type':'image/jpeg','requested_visual_tokens':256,'prompt':'Describe briefly.','generation':{'model':MODEL,'max_tokens':8,'temperature':0,'ignore_eos':True,'stream':True,'stream_options':{'include_usage':True}}}
            def prepare():
                (r/'entities.jsonl').write_bytes(encoded(entity)+b'\n')
                schedule={'index':0,'entity_id':'one','request_id':'sel4-fixture-000000','offset_ns':0,'payload_sha256':hashlib.sha256(payload_bytes(entity,raw)).hexdigest()};(r/'schedule.jsonl').write_bytes(encoded(schedule)+b'\n')
                put(r/'manifest.json',{'workload_id':'fixture','block':0,'load_id':'serial','entities_file':'entities.jsonl','entities_sha256':sha(r/'entities.jsonl'),'schedule_file':'schedule.jsonl','schedule_sha256':sha(r/'schedule.jsonl'),'max_inflight':1})
            prepare();self.assertEqual(validate_manifest(r,r/'manifest.json')['audit_verdict'],'PASS')
            entity['generation']['chat_template_kwargs']={'enable_thinking':False};prepare()
            with self.assertRaises(ValueError):validate_manifest(r,r/'manifest.json')
            entity['generation'].pop('chat_template_kwargs');entity['requested_visual_tokens']=512;prepare()
            with self.assertRaises(ValueError):validate_manifest(r,r/'manifest.json')

if __name__=='__main__':unittest.main(verbosity=2)
