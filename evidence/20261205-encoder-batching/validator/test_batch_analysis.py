"""Synthetic only; no runtime/model imports and no GPU or network operation."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('batch_independent_analysis',HERE/'batch_analysis.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
SECOND=1_000_000_000;MS=1_000_000


def fixture(maximum=4,batch=2,serial=False):
    N=24 if serial else 4;batch=1 if serial else batch
    ids=[f'sel4-batch-{i:06d}' for i in range(N)]
    run={'start_mono_ns':0,'end_mono_ns':61*SECOND,'admission_cutoff_mono_ns':60*SECOND,'drain_deadline_mono_ns':90*SECOND,
         'primary_start_s':0 if serial else 10,'primary_end_s':60 if serial else 50,'arrival_policy':'serial' if serial else 'closed_loop','max_inflight':1 if serial else 64}
    offered={rid:{} for rid in ids};terminal={};dispatch={};light=[];native=[]
    def event(name,tid=1,**kw):return {'schema':a.SCHEMA,'event':name,'role':'encoder','instance':1,'mode':'on','tid':tid,**kw}
    for i,rid in enumerate(ids):
        tick=12*SECOND+i*20*MS if serial else 12*SECOND+(i//batch)*20*MS
        dispatch[rid]={'actual_dispatch_mono_ns':tick-10*MS}
        terminal[rid]={'status':'success','input_tokens':4100,'output_tokens':8,'finish_reason':'length','sse_done_marker':True,
                       'http_status':200,'usage_known':True,'done_mono_ns':tick+10*MS,'sse_done_mono_ns':tick+10*MS}
        light.append(event('native_media',tid=10+i%4,request_id=rid,resource_id='media:1:100',capacity=4,start_ns=tick-8*MS,end_ns=tick-6*MS,status='completed'))
        light.append(event('native_processor',tid=20,request_id=rid,resource_id='processor:1:101',capacity=1,start_ns=tick-5*MS+(i%batch)*MS,end_ns=tick-4*MS+(i%batch)*MS,status='completed'))
        light.append(event('api_span',request_id=rid,start_ns=tick-10*MS,end_ns=tick+8*MS,status='returned'))
        light.append(event('cache_decision',request_id=rid,stage='ec_miss',image='hash-'+str(i)))
    for call,start in enumerate(range(0,N,batch)):
        members=[{'request_id':ids[i],'raw_request_id':'chatcmpl-'+ids[i]+':0:abcdef-12345678','image_index':0,
                  'mm_hash':'hash-'+str(i),'actual_visual_tokens':4096,'modality':'image'} for i in range(start,min(start+batch,N))]
        tick=12*SECOND+(start if serial else call)*20*MS;fid='forward-'+str(call);bid='worker-'+str(call)
        physical=event('physical_forward',forward_id=fid,call_id=fid,batch_id=bid,resource_id='encoder-worker:1:200',items=len(members),members=members,
                       start_ns=tick,end_ns=tick+2*MS,status='completed')
        light.append(physical)
        light.append(event('worker_span',batch_id=bid,resource_id='encoder-worker:1:200',capacity=1,start_ns=tick-MS,end_ns=tick+len(members)*4*MS-MS,
                           request_ids=[m['request_id'] for m in members],successful_forward_calls=1,successful_forward_items=len(members),failed_forward_calls=0,status='completed'))
        for m in members:light.append(event('cache_save',mm_hash=m['mm_hash'],members=[m],batch_id=bid))
        native.append({'stage':'worker','batch_id':bid,'gpu_forwards':[{'items':len(members),'gpu_ms':2.0,'batch_id':bid,'forward_id':fid,'call_id':fid,'members':copy.deepcopy(members)}]})
    metrics=[]
    for t in [0,20,30,60]:
        for role,instance in [('encoder',1),('pd',1),('pd',2),('pd',3)]:
            wait=2 if role=='encoder' else 0
            metrics.append({'role':role,'instance':instance,'end_ns':t*SECOND,'metrics':[f'vllm:num_requests_waiting{{model="synthetic"}} {wait}', 'vllm:num_requests_running{model="synthetic"} 1']})
    return offered,terminal,dispatch,light,native,run,maximum,metrics


class BatchTests(unittest.TestCase):
    def test_genuine_multi_request_batch_and_no_shared_X_multiplication(self):
        report=a.account(*fixture());self.assertEqual(report['qualification'],'PASS')
        self.assertEqual(report['counts']['encoded_images'],4);self.assertEqual(report['counts']['successful_physical_calls'],2)
        self.assertEqual(report['physical_batch_call_histogram'],{2:2});self.assertEqual(report['GPU_elapsed_ms_per_image'],1)
        x=next(r for r in report['resource_demands'] if r['lane']=='encoder_worker')
        self.assertEqual(x['slot_occupancy_ms'],16);self.assertEqual(x['normalized_demand_ms_per_image'],4)
        m=next(r for r in report['resource_demands'] if r['lane']=='media_pool')
        self.assertEqual(m['slot_occupancy_ms'],8);self.assertEqual(m['normalized_demand_ms_per_image'],.5)

    def test_B4_flag_without_actual_multi_item_forward_is_inconclusive(self):
        report=a.account(*fixture(batch=1));self.assertEqual(report['qualification'],'INCONCLUSIVE')
        self.assertFalse(report['checks']['physical_batch_demonstrated'])

    def test_B1_control_and_serial24_need_no_actual_multibatch(self):
        self.assertEqual(a.account(*fixture(maximum=1,batch=1))['qualification'],'PASS')
        serial=a.account(*fixture(maximum=4,serial=True));self.assertEqual(serial['qualification'],'PASS')
        self.assertEqual(serial['serial_encoder_API_elapsed_ms_per_image'],18)

    def test_startup_without_members_or_forward_ID_is_not_science(self):
        f=fixture();f[3].append({'schema':a.SCHEMA,'event':'physical_forward','role':'encoder','instance':1,'mode':'on','items':4,'status':'completed'})
        f[4].append({'stage':'worker','gpu_forwards':None})
        self.assertEqual(a.account(*f)['qualification'],'PASS')

    def test_duplicate_FID_and_duplicate_member_rejected(self):
        f=fixture();p=next(x for x in f[3] if x['event']=='physical_forward');f[3].append(copy.deepcopy(p))
        with self.assertRaisesRegex(ValueError,'duplicate'):a.account(*f)
        f=fixture();p=next(x for x in f[3] if x['event']=='physical_forward');p['members'][1]=copy.deepcopy(p['members'][0])
        with self.assertRaisesRegex(ValueError,'membership'):a.account(*f)

    def test_cuda_binding_missing_or_wrong_does_not_qualify(self):
        f=fixture();f[4].clear();self.assertEqual(a.account(*f)['qualification'],'INCONCLUSIVE')
        f=fixture();f[4][0]['gpu_forwards'][0]['members'][0]['mm_hash']='wrong'
        with self.assertRaisesRegex(ValueError,'membership'):a.account(*f)

    def test_actual_tokens_not_requested_geometry(self):
        f=fixture();next(x for x in f[3] if x['event']=='physical_forward')['members'][0]['actual_visual_tokens']=1600
        with self.assertRaisesRegex(ValueError,'token'):a.account(*f)

    def test_partial_cache_and_failed_request_remain_inconclusive(self):
        f=fixture();f[3][:]=[r for r in f[3] if r['event']!='cache_save'];self.assertEqual(a.account(*f)['qualification'],'INCONCLUSIVE')
        f=fixture();f[1][next(iter(f[0]))]['status']='timeout';r=a.account(*f)
        self.assertEqual(r['qualification'],'INCONCLUSIVE');self.assertEqual(r['counts']['selected_terminal_statuses']['timeout'],1)

    def test_batch_outside_primary_cannot_prove_heldout_batching(self):
        f=fixture()
        for r in f[3]:
            for key in ['start_ns','end_ns']:
                if key in r:r[key]-=10*SECOND
        self.assertFalse(a.account(*f)['checks']['physical_batch_demonstrated'])

    def test_PD_condition_root_frozen_not_numeric_gain_gate(self):
        f=fixture();next(r for r in f[7] if r['role']=='pd' and r['end_ns']==20*SECOND)['metrics'][0]='vllm:num_requests_waiting 1'
        r=a.account(*f);self.assertEqual(r['qualification'],'INCONCLUSIVE');self.assertTrue(r['checks']['physical_batch_demonstrated'])
        f=fixture();f[7][:]=[r for r in f[7] if r.get('instance')!=3]
        self.assertEqual(a.account(*f)['PD_nonbinding']['qualification'],'INCONCLUSIVE')

    def test_union_nested_overlap_and_physical_pool_capacity(self):
        self.assertEqual(a.union_ns([(0,10),(2,5),(8,12)]),12)
        self.assertEqual(a.overlap_peak([(0,10),(10,20)]),1)
        f=fixture();row=next(r for r in f[3] if r['event']=='native_media');row['capacity']=1
        with self.assertRaisesRegex(ValueError,'capacity|pool4'):a.account(*f)

    def test_strict_serial_actual_overlap_is_not_accepted(self):
        f=fixture(serial=True);f[2][list(f[0])[1]]['actual_dispatch_mono_ns']=0
        self.assertFalse(a.account(*f)['checks']['strict_serial_observed'])

    def test_forecast_uses_demand_not_observed_rate(self):
        with tempfile.TemporaryDirectory(prefix='synthetic-batch-forecast-') as directory:
            root=Path(directory);back={};serial={}
            for B,maximum in [('B1',1),('B4',4)]:
                p=a.account(*fixture(maximum=maximum,batch=maximum if maximum==1 else 2));s=a.account(*fixture(maximum=maximum,serial=True))
                for r in [p,s]:r.update(used_image_sha256=['synthetic-image'],client_source_sha256='c'*64,hook_source_sha256='d'*64,runtime_qualification_sha256='e'*64,analysis_source_sha256=a.sha(Path(a.__file__).read_bytes()))
                for name,r,target in [('backlog',p,back),('serial',s,serial)]:
                    path=root/B/(name+'.json');path.parent.mkdir(exist_ok=True);path.write_text(json.dumps(r));target[B]=path
            args=SimpleNamespace(b1_profile=back['B1'],b4_profile=back['B4'],b1_serial=serial['B1'],b4_serial=serial['B4'])
            result=a.freeze(args);self.assertEqual(result['qualification'],'PASS')
            self.assertEqual(result['predictions']['B4']['resource_lane_conditional_ceiling_rps'],250)
            old=result['predictions']['B4']['resource_lane_conditional_ceiling_rps']
            p=json.loads(back['B4'].read_text());p['completion_windows']['primary']['encoder_API_return_rps']=1e6;back['B4'].write_text(json.dumps(p))
            self.assertEqual(a.freeze(args)['predictions']['B4']['resource_lane_conditional_ceiling_rps'],old)
            result=a.freeze(args);self.assertFalse(any(':' in key for key in result['source_profiles_sha256']))


if __name__=='__main__':unittest.main()
