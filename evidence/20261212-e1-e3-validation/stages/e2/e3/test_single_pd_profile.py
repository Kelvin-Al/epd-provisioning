"""Synthetic PD source/cache/count fixtures; no network, subprocess or GPU."""
import copy
import asyncio
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('single_pd_test_module',HERE/'single_pd_profile.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
import client_v2 as client
from wire_v2 import payload_bytes
from runtime_hook import pd_request_spec
import runtime_hook


def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,sort_keys=True))


def lines(path,rows):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(''.join(json.dumps(row,sort_keys=True)+'\n' for row in rows))


def tensor(path,V=4096):
    data=b'\0'*(V*2*2)
    header=json.dumps({'ec_cache':{'dtype':'BF16','shape':[V,2],'data_offsets':[0,len(data)]}}).encode()
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(struct.pack('<Q',len(header))+header+data)


def sse(key,entity,input_tokens,output_tokens,begin=100,done=200):
    first,last=begin+10,done-10
    return [
        {'event':'sse_first_content','request_id':key,'time_ns':first},
        {'event':'sse_usage','request_id':key,'input_tokens':input_tokens,'output_tokens':output_tokens},
        {'event':'sse_finish','request_id':key,'finish_reason':'length'},
        {'event':'final_last_content','request_id':key,'last_content_mono_ns':last,'sealed_at_ns':done},
        {'event':'sse_done','request_id':key,'time_ns':done},
        {'event':'result','request_id':key,'entity_id':entity,'status':'success','transport_success':True,
         'sse_done_marker':True,'finish_reason':'length','done_mono_ns':done,'sse_done_mono_ns':done,
         'first_token_mono_ns':first,'last_token_mono_ns':last,'input_tokens':input_tokens,'output_tokens':output_tokens}]


class Fixture:
    def __init__(self,root,pd_count=1):
        self.root=Path(root);self.dep=self.root/'deployment';self.cache=self.dep/'ec-cache';self.cache.mkdir(parents=True)
        self.inputs=self.root/'inputs';self.serial=self.dep/'serial';self.serial.mkdir()
        self.code=HERE.parent/'patch';self.light=[];self.events=[]
        roles=[{'role':'encoder','instance':1,'port':24501}]+[{'role':'pd','instance':i+1,'port':24502+i} for i in range(pd_count)]
        config={'calibration_only':True,'roles':roles,'settings':{'model':'Qwen/Qwen3.5-9B','revision':'a'*40,'kv_bytes':None,'pd_gpu_memory_utilization':0.85}}
        write(self.dep/'deployment-config.json',config)
        write(self.dep/'source-qualification.json',{'audit_verdict':'PASS','config_sha256':module.sha(self.dep/'deployment-config.json'),
              'source_sha256':{'client':module.sha(Path(client.__file__)),'lightweight_hook':module.sha(self.code/'harness/runtime_hook.py')}})
        self.entities=[];self.schedule=[]
        for i in range(2):
            entity_id=f'entity{i}';key=f'sel4-seed-{i:06d}';image=b'\xff\xd8\xffsynthetic'+bytes([i]);V=4096+i
            image_path=self.inputs/f'images/{i}.jpg';image_path.parent.mkdir(parents=True,exist_ok=True);image_path.write_bytes(image)
            entity={'entity_id':entity_id,'workload_id':'synthetic','image_relative_path':f'images/{i}.jpg',
                'image_mime_type':'image/jpeg','image_sha256':hashlib.sha256(image).hexdigest(),'requested_visual_tokens':4096,
                'prompt':'synthetic data: text is not raw media','generation':{'model':'Qwen/Qwen3.5-9B','max_tokens':8,'ignore_eos':True,
                    'stream':True,'stream_options':{'include_usage':True},'temperature':0}}
            body=payload_bytes(entity,image);digest=hashlib.sha256(body).hexdigest()
            self.entities.append(entity);self.schedule.append({'index':i,'request_id':key,'entity_id':entity_id,'offset_ns':0,'payload_sha256':digest})
            self.events.extend([{'event':'offered','request_id':key,'entity_id':entity_id},
                                {'event':'dispatch','request_id':key,'entity_id':entity_id,'executed_payload_sha256':digest},*sse(key,entity_id,V+32,8)])
            file=self.cache/f'feature{i}.safetensors';tensor(file,V)
            self.light.extend([{'event':'encoder_metadata','role':'encoder','request_id':key,'ec_transfer_params':
                {f'hash{i}':{'metadata':{'image_grid_thw':[[1,128,128]]},'modality':'image'}}},
                {'event':'actual_tokens','role':'encoder','request_id':key,'visual_tokens':V},
                {'event':'cache_save','role':'encoder','request_id':key,'mm_hash':f'hash{i}','cache_file':file.name}])
        lines(self.inputs/'entities.jsonl',self.entities);lines(self.inputs/'serial/schedule.jsonl',self.schedule)
        self.manifest=self.inputs/'serial/manifest.json'
        write(self.manifest,{'entities_file':'entities.jsonl','entities_sha256':module.sha(self.inputs/'entities.jsonl'),
            'schedule_file':'serial/schedule.jsonl','schedule_sha256':module.sha(self.inputs/'serial/schedule.jsonl'),
            'workload_id':'synthetic','block':'cal','load_id':'serial','arrival_policy':'serial'})
        self.pool=types.SimpleNamespace(root=self.dep,cache=self.cache,code_root=self.code,calibration_only=True)
        self.flush()
    def flush(self):
        lines(self.dep/'traces/encoder-1/selection-1.jsonl',self.light)
        lines(self.serial/'events.jsonl',self.events)
        _,_,_,identities=client.prepare_inputs(self.inputs,self.manifest)
        write(self.serial/'run.json',{'status':'completed','source_sha256':identities,'events_sha256':module.sha(self.serial/'events.jsonl')})
    def export(self,output=64):
        return module.export_seeds(self.pool,self.inputs,self.manifest,self.serial,output)
    def level(self,output=64,level=64):
        path=self.export(output);directory=module.prepare_level(self.pool,path,level,1)
        return path,directory
    def captured_level(self,done_offset=15_000_000_000):
        path,directory=self.level();seed=module.read(path);gate=module.read(directory/'gate.json')
        key=gate['request_prefixes']['1']+'000000';entity,payload,digest=module.request_body(gate,key);source=seed['seeds'][entity]
        start=1_000_000_000;done=start+done_offset;cutoff=start+30_000_000_000
        event=sse(key,entity,source['expected_input_tokens'],64,start,done)
        result=event[-1];result['actual_dispatch_mono_ns']=start+1_000_000
        event=[{'event':'offered','request_id':key,'index':0,'entity_id':entity,'payload_sha256':digest,'expected_output_tokens':64},
               {'event':'dispatch','request_id':key,'index':0,'entity_id':entity,'payload_sha256':digest,'executed_payload_sha256':digest,
                'expected_output_tokens':64,'actual_dispatch_mono_ns':result['actual_dispatch_mono_ns']},*event]
        lines(directory/'events.jsonl',event)
        self.light.extend([{'event':'pd_rendered_hash_binding','role':'pd','instance':1,'request_id':key,'mm_hash':'fresh',
                           'payload_sha256':digest,'time_ns':start+1},
                          {'event':'cache_query','role':'pd','instance':1,'mm_hash':'fresh','found':True,'time_ns':start+2},
                          {'event':'cache_load','role':'pd','instance':1,'mm_hash':'fresh','time_ns':start+3},
                          {'event':'pd_embedding_clone','role':'pd','instance':1,'request_id':key,'mm_hash':'fresh','same_verified_inode':True,'time_ns':start+2}])
        lines(self.dep/'traces/pd-1/selection-2.jsonl',self.light[-4:])
        metrics=[]
        for offset,preempt in [(-1,0),(2_000_000_000,0),(31_000_000_000,0)]:
            metrics.append({'role':'pd','instance':1,'start_ns':start+offset,'end_ns':start+offset,
                'metrics':['vllm:num_requests_running 1','vllm:num_requests_waiting 0',
                           f'vllm:num_preemptions_total {preempt}','vllm:kv_cache_usage_perc 0.01']})
        lines(self.dep/'metrics.jsonl',metrics)
        write(directory/'run.json',{'level':64,'duration_s':30,'primary_interval_s':[10,30],'start_mono_ns':start,
            'duration_seconds':30,'primary_interval_seconds':[10,30],'primary_duration_seconds':20,
            'cutoff_mono_ns':cutoff,'drain_deadline_mono_ns':cutoff+30_000_000_000,'end_mono_ns':cutoff+1_000_000_000,
            'PD_instance':1,'PD_port':24502,'output_tokens':64,'offered_count':1,'dispatch_count':1,'terminal_count':1,
            'configured_closed_loop_lanes':64,'errors':[],'status':'completed',
            'source_sha256':{'gate':module.sha(directory/'gate.json'),'events':module.sha(directory/'events.jsonl'),
                            'deployment_config':module.sha(self.dep/'deployment-config.json'),
                            'helper':module.sha(module.__file__),'client':module.sha(client.__file__)}})
        drain=self.dep/'drains/pd.json';write(drain,{'complete':True,'observations':[{'time_ns':cutoff+2_000_000_000}]})
        module.deactivate(self.pool,directory,drain)
        return path,directory,seed


class SinglePDTests(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def test_generic_two_entities_V_above1600_outputs8_64_192(self):
        f=Fixture(self.root)
        for output in (8,64,192):
            path=f.export(output);seed=module.read(path)
            self.assertEqual(len(seed['seeds']),2)
            self.assertTrue(all(row['actual_visual_tokens']>1600 and row['expected_output_tokens']==output for row in seed['seeds'].values()))
            self.assertEqual(seed['seeds']['entity0']['body_template']['max_tokens'],output)
    def test_one_target_not_hardcoded_three_replicas(self):
        for count in (1,3):
            f=Fixture(self.root/str(count),count)
            path=f.export();directory=module.prepare_level(f.pool,path,64,1);gate=module.read(directory/'gate.json')
            self.assertEqual(set(gate['request_prefixes']),{'1'})
            self.assertEqual(gate['PD_port'],24502)
    def test_hook_and_independent_request_bodies_match(self):
        f=Fixture(self.root);_,directory=f.level();gate=module.read(directory/'gate.json')
        key=gate['request_prefixes']['1']+'000001'
        entity,payload,digest=module.request_body(gate,key);spec=pd_request_spec(key,gate,{'instance':1})
        self.assertEqual(entity,spec['entity_id']);self.assertEqual(digest,spec['payload_sha256'])
        self.assertNotIn(b'data:image',payload)
        with self.assertRaises(ValueError):module.request_body(gate,key+'-foreign')
    def test_actual_API_wrapper_emits_opaque_metadata_only_for_calibration(self):
        opaque={'hash':{'metadata':{'image_grid_thw':[[1,128,128]]},'modality':'image'}}
        async def API(_self,_request,_raw=None):return {'ec_transfer_params':opaque}
        API=runtime_hook.api_scope(API)
        model=types.SimpleNamespace(model_config=types.SimpleNamespace(multimodal_config=types.SimpleNamespace(mm_encoder_only=True)))
        raw=types.SimpleNamespace(headers={'x-request-id':'sel4-api-000000'})
        for calibration in (True,False):
            rows=[];config={'role':'encoder','mode':'on','calibration_only':calibration}
            with mock.patch.object(runtime_hook,'state',return_value=config), \
                 mock.patch.object(runtime_hook,'emit',side_effect=lambda event,**fields:rows.append({'event':event,**fields})):
                result=asyncio.run(API(model,types.SimpleNamespace(stream=False),raw))
            self.assertEqual(result['ec_transfer_params'],opaque)
            emitted=[row for row in rows if row['event']=='encoder_metadata']
            self.assertEqual(len(emitted),int(calibration))
            if calibration:
                self.assertEqual(emitted[0]['request_id'],'sel4-api-000000')
                self.assertEqual(emitted[0]['ec_transfer_params'],opaque)
    def test_first_failed_occurrence_not_replaced_by_later_success(self):
        f=Fixture(self.root);first=next(row for row in f.events if row.get('event')=='result');first['status']='failed';f.flush()
        with self.assertRaises(ValueError):f.export()
    def test_save_wrong_hash_and_tensor_truncation_rejected(self):
        f=Fixture(self.root);f.light[2]['mm_hash']='wrong';f.flush()
        with self.assertRaises(ValueError):f.export()
        file=f.cache/'feature0.safetensors';file.write_bytes(file.read_bytes()[:-1])
        with self.assertRaises(ValueError):module.embedding_header(file)
    def test_gate_not_silently_overwritten_or_level_retried(self):
        f=Fixture(self.root);path,directory=f.level(level=32)
        with self.assertRaises(ValueError):module.prepare_level(f.pool,path,64,1)
        self.assertFalse((path.parent/'level64').exists())
        self.assertTrue((directory/'gate.json').exists())
    def test_valid_finite_count_not_capacity_or_SLO(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        result=module.summarize_level(f.dep,directory,seed)
        self.assertEqual(result['qualification'],'PASS')
        self.assertEqual(result['qualified_reference_rps'],0.05)
        self.assertEqual(result['capacity_attainment'],'INCONCLUSIVE');self.assertIsNone(result['SLO_safe_rate'])
        self.assertFalse(result['PD_backlog_observed'])
    def test_no_PD_vision_and_no_E_overlap(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        for extra,flag in [({'event':'physical_forward','role':'pd','instance':1,'time_ns':2_000_000_000},'no_PD_physical_forward'),
                           ({'event':'api_started','role':'encoder','time_ns':1,'pid':9,'raw_request_id':'old'},'no_E_calls')]:
            file=f.dep/'traces/extra/selection-9.jsonl';lines(file,[extra])
            result=module.summarize_level(f.dep,directory,seed)
            self.assertFalse(result['checks'][flag]);self.assertIsNone(result['qualified_reference_rps'])
    def test_wrong_usage_and_wrong_payload_not_qualified(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        rows=module.records(directory/'events.jsonl');next(row for row in rows if row.get('event')=='sse_usage')['output_tokens']=63
        lines(directory/'events.jsonl',rows)
        result=module.summarize_level(f.dep,directory,seed)
        self.assertFalse(result['checks']['fixed_usage']);self.assertIsNone(result['qualified_reference_rps'])
    def test_source_count_or_late_drain_missing_not_qualified(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        run=module.read(directory/'run.json');run['offered_count']=2;write(directory/'run.json',run)
        result=module.summarize_level(f.dep,directory,seed)
        self.assertFalse(result['checks']['complete_capture'])
        receipt=module.read(directory/'drain.json');receipt['receipt']['observations'][0]['time_ns']=run['drain_deadline_mono_ns']+1
        write(directory/'drain.json',receipt)
        self.assertFalse(module.summarize_level(f.dep,directory,seed)['checks']['combined_drain'])
    def test_stale_drain_before_client_end_not_qualified(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        run=module.read(directory/'run.json');drain=f.dep/'drains/pd.json'
        receipt={'complete':True,'observations':[{'time_ns':run['end_mono_ns']-1}]};write(drain,receipt)
        write(directory/'drain.json',{'receipt':receipt,'receipt_file':'drains/pd.json','receipt_sha256':module.sha(drain)})
        self.assertFalse(module.summarize_level(f.dep,directory,seed)['checks']['combined_drain'])
    def test_mislabelled_C32_cannot_qualify_C64_directory(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        run=module.read(directory/'run.json');run['level']=32;run['configured_closed_loop_lanes']=32;write(directory/'run.json',run)
        self.assertFalse(module.summarize_level(f.dep,directory,seed)['checks']['window'])
    def test_primary_completion_clock_excludes_warmup_and_cutoff(self):
        for index,(offset,expected,warm,drain) in enumerate([
                (9_999_999_999,0,1,0),(10_000_000_000,1,0,0),
                (29_999_999_999,1,0,0),(30_000_000_000,0,0,1)]):
            with self.subTest(offset=offset):
                f=Fixture(self.root/str(index));_,directory,seed=f.captured_level(offset)
                result=module.summarize_level(f.dep,directory,seed)
                self.assertEqual(result['qualification'],'PASS')
                self.assertEqual(result['primary_completion_count'],expected)
                self.assertEqual(result['qualified_reference_rps'],expected/20)
                self.assertEqual(result['warmup_completion_count'],warm)
                self.assertEqual(result['drain_completion_count'],drain)
                self.assertEqual((result['offered'],result['terminals'],result['strict_success_full_capture']),(1,1,1))
    def test_legacy_twenty_second_clock_not_relabelled_current(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        run=module.read(directory/'run.json')
        run.update(duration_s=20,primary_interval_s=[0,20],duration_seconds=20,primary_interval_seconds=[0,20])
        run['cutoff_mono_ns']=run['start_mono_ns']+20_000_000_000
        run['drain_deadline_mono_ns']=run['start_mono_ns']+50_000_000_000
        write(directory/'run.json',run)
        result=module.summarize_level(f.dep,directory,seed)
        self.assertFalse(result['checks']['window']);self.assertIsNone(result['qualified_reference_rps'])
    def test_warmup_failure_remains_in_full_capture_and_status_counts(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level(5_000_000_000)
        events=module.records(directory/'events.jsonl')
        terminal=next(row for row in events if row.get('event')=='result')
        terminal.update(status='failed',transport_success=False,sse_done_marker=False)
        lines(directory/'events.jsonl',events)
        run=module.read(directory/'run.json');run['source_sha256']['events']=module.sha(directory/'events.jsonl')
        write(directory/'run.json',run)
        result=module.summarize_level(f.dep,directory,seed)
        self.assertEqual((result['offered'],result['dispatched'],result['terminals']),(1,1,1))
        self.assertEqual(result['terminal_statuses'],{'failed':1})
        self.assertEqual(result['primary_completion_count'],0)
        self.assertEqual(result['strict_success_full_capture'],0)
    def test_C32_and_C64_gate_declare_same_warmup_window(self):
        for level in (32,64):
            f=Fixture(self.root/str(level));_,directory=f.level(level=level)
            gate=module.read(directory/'gate.json')
            self.assertEqual((gate['duration_seconds'],gate['primary_interval_seconds'],gate['primary_duration_seconds']),
                             (30,[10,30],20))
    def test_missing_C64_never_uses_C32(self):
        f=Fixture(self.root);path=f.export();directory=module.prepare_level(f.pool,path,32,1)
        (f.dep/'pd-clone-gate.json').unlink()
        write(f.dep/'status.json',{'execution':'completed','children_reaped':True,'allocated_gpus_idle':True,
             'ec_directory_removed':True,'metrics_collector_stopped':True,'cleanup_deadline_reached':False})
        lines(f.dep/'metrics.jsonl',[])
        with mock.patch.object(module,'summarize_level',side_effect=[
                {'level':32,'qualification':'PASS','qualified_reference_rps':99.9},
                {'level':64,'qualification':'INCONCLUSIVE','qualified_reference_rps':None}]):
            result=module.summarize(f.dep,path)
        self.assertIsNone(result['primary_reference_rps']);self.assertFalse(result['C32_replaces_primary'])
        self.assertEqual(result['levels'][0]['qualified_reference_rps'],99.9)
    def test_changed_helper_identity_not_qualified(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        run=module.read(directory/'run.json');run['source_sha256']['helper']='f'*64;write(directory/'run.json',run)
        self.assertFalse(module.summarize_level(f.dep,directory,seed)['checks']['source_identity'])
    def test_original_serial_tamper_invalidates_reference(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        rows=module.records(f.serial/'events.jsonl');next(row for row in rows if row.get('event')=='result')['status']='failed'
        lines(f.serial/'events.jsonl',rows)
        result=module.summarize_level(f.dep,directory,seed)
        self.assertFalse(result['checks']['producer_source']);self.assertIsNone(result['qualified_reference_rps'])
        self.assertFalse(result['producer_source_checks']['serial_file_identities'])
    def test_deleted_or_duplicated_producer_event_invalidates_reference(self):
        f=Fixture(self.root);_,directory,seed=f.captured_level()
        source=f.dep/'traces/encoder-1/selection-1.jsonl'
        original=module.records(source)
        for mutated in ([],original+[original[0]]):
            lines(source,mutated)
            result=module.summarize_level(f.dep,directory,seed)
            self.assertFalse(result['checks']['producer_source']);self.assertIsNone(result['qualified_reference_rps'])
            self.assertFalse(result['producer_source_checks']['unique_source_events'])
    def test_closed_summary_rechecks_producer_and_indexes_original_serial(self):
        f=Fixture(self.root);path,_,_=f.captured_level()
        write(f.dep/'status.json',{'execution':'completed','children_reaped':True,'allocated_gpus_idle':True,
            'ec_directory_removed':True,'metrics_collector_stopped':True,'cleanup_deadline_reached':False})
        self.assertTrue(f.cache.resolve().is_relative_to(self.root.resolve()))
        for child in sorted(f.cache.rglob('*'),key=lambda value:len(value.parts),reverse=True):
            child.rmdir() if child.is_dir() else child.unlink()
        f.cache.rmdir()
        result=module.summarize(f.dep,path)
        self.assertTrue(result['producer_source_verified']);self.assertEqual(result['primary_reference_rps'],0.05)
        self.assertIn('serial/run.json',result['source_sha256']);self.assertIn('serial/events.jsonl',result['source_sha256'])
    def test_summary_requires_closed_pool(self):
        f=Fixture(self.root);path=f.export();write(f.dep/'status.json',{'execution':'ready'})
        with self.assertRaises(ValueError):module.summarize(f.dep,path)
    def test_async_measure_routes_only_selected_PD_and_retains_all_terminals(self):
        f=Fixture(self.root,pd_count=3);_,directory=f.level()
        clock={'now':1_000_000_000};urls=[]
        class Session:
            def __init__(self,**kwargs):
                self.kwargs=kwargs
            async def __aenter__(self):return self
            async def __aexit__(self,*_):pass
        async def send(_session,url,request,payload,journal,_planned,_cutoff,_drain,_slo):
            urls.append(url)
            journal.write({'event':'dispatch',**request,'actual_dispatch_mono_ns':clock['now'],
                           'executed_payload_sha256':hashlib.sha256(payload).hexdigest()})
            clock['now']+=100_000_000
            await asyncio.sleep(0)
            journal.write({'event':'result',**request,'status':'success','done_mono_ns':clock['now']})
        fake=types.SimpleNamespace(TCPConnector=lambda **_:None,ClientSession=Session)
        with mock.patch.dict(sys.modules,{'aiohttp':fake}),mock.patch.object(client,'send',side_effect=send), \
             mock.patch.object(module.time,'monotonic_ns',side_effect=lambda:clock['now']), \
             mock.patch.object(module.time,'time',return_value=1_000_000_000), \
             mock.patch.object(module.os,'sched_getaffinity',side_effect=[set(range(32)),{30,31}],create=True), \
             mock.patch.object(module.os,'sched_setaffinity',create=True):
            run=asyncio.run(module.measure(f.dep,directory,'30,31','2001-09-09T02:46:40+00:00'))
        self.assertEqual(run['status'],'completed');self.assertEqual(run['duration_s'],30)
        self.assertEqual(run['primary_interval_s'],[10,30])
        self.assertEqual(run['cutoff_mono_ns']-run['start_mono_ns'],30_000_000_000)
        self.assertEqual(run['drain_deadline_mono_ns']-run['start_mono_ns'],60_000_000_000)
        self.assertEqual(run['offered_count'],run['dispatch_count']);self.assertEqual(run['offered_count'],run['terminal_count'])
        self.assertEqual(set(urls),{'http://127.0.0.1:24502/v1/chat/completions'})
        self.assertGreater(run['maximum_inflight'],0);self.assertLessEqual(run['maximum_inflight'],64)
    def test_KV_metadata_does_not_guess_bytes_from_GiB(self):
        path=self.root/'pd.log';path.write_text('Available KV cache memory: 43.69 GiB\nGPU KV cache size: 1,168,869 tokens\n')
        result=module.kv_metadata(path)
        self.assertEqual(result['available_KV_GiB_rounded'],[43.69]);self.assertEqual(result['GPU_cache_tokens_native'],[1168869])
        self.assertEqual(result['available_KV_exact_bytes_reported'],[]);self.assertEqual(result['num_gpu_blocks_reported'],[])


if __name__=='__main__':unittest.main()
