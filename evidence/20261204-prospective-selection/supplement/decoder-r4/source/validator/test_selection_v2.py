"""CPU fixtures and loopback-only open-arrival tests; no real service/GPU."""
import argparse
import asyncio
from datetime import datetime,timezone,timedelta
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import base64
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'harness'))
import client_v2 as client
spec=importlib.util.spec_from_file_location('selection_audit',Path(__file__).with_name('selection_audit_v2.py'))
auditor=importlib.util.module_from_spec(spec);spec.loader.exec_module(auditor)


def write(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(client.encoded(value)+b'\n')
def jl(path,rows):path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b''.join(client.encoded(r)+b'\n' for r in rows))
def packet(data):return b'data: '+client.encoded(data)+b'\n\n'


class ParserTests(unittest.TestCase):
    def test_declared_PNG_bytes_and_MIME_preserved(self):
        data=b'\x89PNG\r\n\x1a\nexact-opaque-image-fixture';e={'prompt':'p','image_mime_type':'image/png','image_sha256':client.sha(data),'generation':{'model':'fixture','stream':True}}
        body=json.loads(client.payload_bytes(e,data));url=body['messages'][0]['content'][1]['image_url']['url']
        self.assertTrue(url.startswith('data:image/png;base64,'));self.assertEqual(base64.b64decode(url.split(',',1)[1]),data)
    def test_MIME_signature_mismatch_rejected(self):
        data=b'\x89PNG\r\n\x1a\nfixture';e={'prompt':'p','image_mime_type':'image/jpeg','image_sha256':client.sha(data),'generation':{'stream':True}}
        with self.assertRaises(ValueError):client.payload_bytes(e,data)
    def test_fragmented_unicode_finish_usage_done(self):
        s=client.SSE();raw=packet({'choices':[{'index':0,'delta':{'content':'ä¸­'}}]})
        for byte in raw:s.feed(bytes([byte]),100)
        s.feed(packet({'choices':[{'index':0,'delta':{},'finish_reason':'length'}]}),200)
        s.feed(packet({'choices':[],'usage':{'prompt_tokens':10,'completion_tokens':8}}),250)
        s.feed(b'data: [DONE]\r\n\r\n',300);s.finish_stream(350)
        self.assertTrue(s.done);self.assertEqual(s.done_ns,300);self.assertEqual(''.join(s.text),'ä¸­');self.assertEqual(s.last,100)
    def test_multiline_json(self):
        s=client.SSE();s.feed(b'data: {"choices":\ndata: [{"delta":{"content":"a"},"index":0}]}\n\n',10)
        self.assertEqual(s.first,10)
    def test_multiple_choices_rejected(self):
        with self.assertRaises(ValueError):client.SSE().feed(packet({'choices':[{'index':0},{'index':1}]}),10)
    def test_malformed_rejected(self):
        with self.assertRaises(ValueError):client.SSE().feed(b'data: {garbage}\n\n',10)
    def test_missing_done_not_success(self):
        s=client.SSE();s.feed(packet({'choices':[{'delta':{'content':'a'},'finish_reason':'length'}],'usage':{'prompt_tokens':1,'completion_tokens':8}}),10)
        s.finish_stream(20);self.assertFalse(s.done)
    def test_after_done_rejected(self):
        s=client.SSE();s.feed(b'data: [DONE]\n\n',1)
        with self.assertRaises(ValueError):s.feed(packet({'choices':[]}),2)
    def test_usage_change_rejected(self):
        s=client.SSE();s.feed(packet({'usage':{'prompt_tokens':3,'completion_tokens':8}}),1)
        with self.assertRaises(ValueError):s.feed(packet({'usage':{'prompt_tokens':3,'completion_tokens':7}}),2)
    def test_content_after_finish_rejected(self):
        s=client.SSE();s.feed(packet({'choices':[{'finish_reason':'length','delta':{}}]}),1)
        with self.assertRaises(ValueError):s.feed(packet({'choices':[{'delta':{'content':'late'}}]}),2)
    def test_one_token_TPOT_unknown_ineligible(self):
        s=client.SSE();s.first=s.last=100;s.output_tokens=1;s.input_tokens=3;s.done=True;s.finish='length'
        m=client.metrics(s,0,0,100,{'ttft_ms':2000,'tpot_ms':50});self.assertIsNone(m['tpot_ms']);self.assertFalse(m['SLO_goodput_eligible'])
    def test_offer_clock_includes_dispatch_lag(self):
        s=client.SSE();s.first=2_100_000_000;s.last=2_110_000_000;s.output_tokens=8;s.input_tokens=3;s.done=True;s.finish='length'
        m=client.metrics(s,0,2_000_000_000,2_120_000_000,{'ttft_ms':2000,'tpot_ms':50})
        self.assertEqual(m['ttft_ms'],100);self.assertFalse(m['SLO_goodput_eligible'])


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.inputs=self.root/'inputs';self.dep=self.root/'deployment';self.run=self.dep/'window';self.run.mkdir(parents=True);self.inputs.mkdir()
        self.entity={'entity_id':'e1','workload_id':'test','prompt':'describe','image_relative_path':'test.jpg','image_sha256':client.sha(b'\xff\xd8\xfffixture-JPEG-bytes'),'image_mime_type':'image/jpeg','requested_visual_tokens':1600,'runtime_max_pixels':1254400,
                     'generation':{'model':'fixture','max_tokens':8,'stream':True,'stream_options':{'include_usage':True},'temperature':0,'ignore_eos':True,'seed':0}}
        (self.inputs/'test.jpg').write_bytes(b'\xff\xd8\xfffixture-JPEG-bytes');jl(self.inputs/'entities.jsonl',[self.entity])
        self.q={'index':0,'entity_id':'e1','request_id':'sel4-service-test-b1-low-000000','offset_ns':60_000_000_000,'payload_sha256':client.sha(client.payload_bytes(self.entity,b'\xff\xd8\xfffixture-JPEG-bytes'))}
        jl(self.inputs/'schedule.jsonl',[self.q])
        self.m={'schema_version':1,'workload_id':'test','block':1,'load_id':'low','phase':'service','duration_s':300,'primary_start_s':60,'primary_end_s':240,'arrival_policy':'absolute_open_loop','max_inflight':256,
                'slo':{'ttft_ms':2000,'tpot_ms':50,'e2e_ms':None},'entities_file':'entities.jsonl','entities_sha256':auditor.sha(self.inputs/'entities.jsonl'),'schedule_file':'schedule.jsonl','schedule_sha256':auditor.sha(self.inputs/'schedule.jsonl')}
        write(self.inputs/'manifest.json',self.m);self.start=1_000_000_000_000;self.planned=self.start+self.q['offset_ns'];self.done=self.planned+500_000_000;self.tokens=8
        self.qual={'audit_verdict':'PASS','source_sha256':{'client':auditor.sha(ROOT/'harness/client_v2.py'),'lightweight_hook':'a'*64},'config_sha256':'fixture-deployment','cpu_policy':{'client_logical_ids':[0,1]},'mode':'off','roles':[{'role':'encoder','instance':0,'config_sha256':'fixture-config','mode':'off'},{'role':'pd','instance':1,'config_sha256':'fixture-config','mode':'off'}],
                   'capture_contract':{'schema':'epd-selection-v1','actual_tokens':True,'physical_forward':True,'cache_decisions':True,'one_image_per_request':True,'canonical_request_ids':True}}
        write(self.dep/'source-qualification.json',self.qual)
        common={'schema':'epd-selection-v1','config_sha256':'fixture-config','mode':'off','role':'encoder','instance':0,'pid':1,'tid':1,'time_ns':self.planned,'request_id':self.q['request_id']}
        self.light=[{**common,'event':'runtime_ready','hook_source_sha256':'a'*64},{**common,'event':'runtime_ready','role':'pd','instance':1,'hook_source_sha256':'a'*64},{**common,'event':'actual_tokens','visual_tokens':1600},
                    {**common,'event':'physical_forward','items':1,'request_ids':[self.q['request_id']],'status':'completed'},{**common,'event':'ec_miss'}]
        self.rebuild()
    def tearDown(self):self.temp.cleanup()
    def rebuild(self):
        path=self.run/'events.jsonl'
        if path.exists():path.unlink()
        j=client.Journal(path);req={**self.q,'workload_id':'test','block':self.m['block'],'load_id':'low','image_sha256':self.entity['image_sha256'],'image_mime_type':'image/jpeg','requested_visual_tokens':1600,'expected_output_tokens':8,'generation_sha256':client.sha(client.encoded(self.entity['generation']))}
        actual=self.planned+10_000_000;first=self.planned+100_000_000;last=self.planned+400_000_000
        j.write({'event':'offered',**req,'planned_dispatch_mono_ns':self.planned,'observed_offer_mono_ns':self.planned,'inflight_at_offer':0})
        j.write({'event':'dispatch',**req,'planned_dispatch_mono_ns':self.planned,'actual_dispatch_mono_ns':actual,'executed_payload_sha256':self.q['payload_sha256']})
        j.write({'event':'sse_first_content','request_id':req['request_id'],'time_ns':first})
        j.write({'event':'sse_finish','request_id':req['request_id'],'time_ns':last,'finish_reason':'length'})
        j.write({'event':'sse_usage','request_id':req['request_id'],'time_ns':last,'input_tokens':1630,'output_tokens':self.tokens})
        ref=j.write({'event':'final_last_content','request_id':req['request_id'],'time_ns':self.done,'sealed_at_ns':self.done,'last_content_mono_ns':last,'text_sha256':'fixture-text','text_utf8_bytes':8,'content_chunk_count':8})
        j.write({'event':'sse_done','request_id':req['request_id'],'time_ns':self.done})
        state=client.SSE();state.done=True;state.first=first;state.last=last;state.output_tokens=self.tokens;state.input_tokens=1630;state.finish='length'
        metric=client.metrics(state,self.planned,actual,self.done,self.m['slo'],8)
        j.write({'event':'result',**req,'status':'success','http_status':200,'planned_dispatch_mono_ns':self.planned,'actual_dispatch_mono_ns':actual,'done_mono_ns':self.done,'stream_end_mono_ns':self.done+1,
                 'first_token_mono_ns':first,'last_token_mono_ns':last,'sse_done_mono_ns':self.done,'sse_done_marker':True,'finish_reason':'length','input_tokens':1630,'output_tokens':self.tokens,
                 'transport_success':True,'usage_known':True,'generation_contract_deviation':self.tokens!=8,'generation_usage_unknown':False,
                 'last_content_milestone':ref,'text_sha256':'fixture-text','content_chunk_count':8,**metric});j.close()
        run={**{k:self.m[k] for k in ('workload_id','block','load_id','phase','duration_s','primary_start_s','primary_end_s','arrival_policy','max_inflight','slo')},
             'source_sha256':{'manifest':auditor.sha(self.inputs/'manifest.json'),'entities':auditor.sha(self.inputs/'entities.jsonl'),'schedule':auditor.sha(self.inputs/'schedule.jsonl'),'client':auditor.sha(ROOT/'harness/client_v2.py'),'wire':auditor.sha(ROOT/'harness/wire_v2.py')},
             'deployment_id':'fixture','cpu_affinity':{'requested_logical_ids':[0,1],'inherited_logical_ids':[0,1],'effective_logical_ids':[0,1]},'start_mono_ns':self.start,'admission_cutoff_mono_ns':self.start+round(self.m['duration_s']*1e9),'drain_deadline_mono_ns':self.start+round((self.m['duration_s']+30)*1e9),
             'end_mono_ns':self.start+round(self.m['duration_s']*1e9),'status':'completed','planned_count':1,'offered_count':1,'dispatch_count':1,'terminal_count':1,'events_sha256':auditor.sha(path)}
        write(self.run/'run.json',run);jl(self.dep/'light.jsonl',self.light)
    def audit(self):return auditor.audit(self.run,self.inputs,self.inputs/'manifest.json',ROOT/'harness/client_v2.py',[self.dep/'light.jsonl'],[],self.dep/'source-qualification.json')
    def rewrite(self,rows):
        jl(self.run/'events.jsonl',rows);r=client.load(self.run/'run.json');r['events_sha256']=auditor.sha(self.run/'events.jsonl');write(self.run/'run.json',r)
    def test_complete_qualified_goodput(self):
        d=self.audit();self.assertEqual(d['audit_verdict'],'PASS',d['failures']);self.assertEqual(d['windows']['primary']['SSE_goodput_count'],1)
    def test_DONE_boundary_excluded_primary(self):
        self.done=self.start+240_000_000_000;self.rebuild();d=self.audit();self.assertEqual(d['audit_verdict'],'PASS');self.assertEqual(d['windows']['primary']['SSE_goodput_count'],0);self.assertEqual(d['windows']['full']['SSE_goodput_count'],1)
    def test_forged_terminal_metric_rejected(self):
        rows=auditor.readrows(self.run/'events.jsonl');rows[-1]['ttft_ms']=0;self.rewrite(rows);self.assertEqual(self.audit()['audit_verdict'],'FAIL')
    def test_missing_DONE_capture_inconclusive(self):
        rows=[r for r in auditor.readrows(self.run/'events.jsonl') if r['event']!='sse_done']
        for i,r in enumerate(rows):r['record_seq']=i
        self.rewrite(rows);self.assertEqual(self.audit()['audit_verdict'],'INCONCLUSIVE')
    def test_missing_physical_capture_inconclusive(self):
        self.light=[x for x in self.light if x['event']!='physical_forward'];self.rebuild();d=self.audit();self.assertEqual(d['audit_verdict'],'INCONCLUSIVE');self.assertIsNone(d['windows']['primary']['qualified_SSE_goodput_rps'])
    def test_cache_hit_rejected(self):
        self.light[-1]['event']='ec_hit';self.rebuild();self.assertEqual(self.audit()['audit_verdict'],'FAIL')
    def test_bad_wire_rejected(self):
        rows=auditor.readrows(self.run/'events.jsonl');rows[1]['executed_payload_sha256']='0'*64;self.rewrite(rows);self.assertEqual(self.audit()['audit_verdict'],'FAIL')
    def test_short_generation_transport_retained_ranking_inconclusive(self):
        self.tokens=7;self.rebuild();d=self.audit();self.assertEqual(d['audit_verdict'],'INCONCLUSIVE');self.assertEqual(d['windows']['primary']['SSE_success_count'],1);self.assertEqual(d['windows']['primary']['SSE_goodput_count'],0)
    def test_artifact_root_separates_external_sources(self):
        d=auditor.audit(self.run,self.inputs,self.inputs/'manifest.json',ROOT/'harness/client_v2.py',[self.dep/'light.jsonl'],[],self.dep/'source-qualification.json',self.dep)
        self.assertIn('window/run.json',d['source_sha256']);self.assertIn('client_source',d['external_labels']);self.assertNotIn('client_source',d['source_sha256'])
    def test_unknown_usage_transport_retained_inconclusive(self):
        rows=[r for r in auditor.readrows(self.run/'events.jsonl') if r['event']!='sse_usage']
        for i,r in enumerate(rows):r['record_seq']=i
        result=rows[-1];result.update(status='failed',SLO_goodput_eligible=False,usage_known=False,input_tokens=None,output_tokens=None,generation_usage_unknown=True,generation_contract_deviation=False)
        self.rewrite(rows);d=self.audit();self.assertEqual(d['audit_verdict'],'INCONCLUSIVE',d['failures'])
    def test_guard_failure_without_request_id_rejected(self):
        self.light.append({**self.light[0],'event':'guard_failure','request_id':None});self.rebuild();self.assertEqual(self.audit()['audit_verdict'],'FAIL')
    def test_actual_visual_tokens_above_cap_rejected(self):
        next(e for e in self.light if e['event']=='actual_tokens')['visual_tokens']=1601;self.rebuild();self.assertEqual(self.audit()['audit_verdict'],'FAIL')
    def test_actual_visual_tokens_do_not_require_equality_to_1600(self):
        next(e for e in self.light if e['event']=='actual_tokens')['visual_tokens']=784;self.rebuild();self.assertEqual(self.audit()['audit_verdict'],'PASS')
    def test_same_entity_actual_tokens_must_be_consistent(self):
        import copy
        base=auditor.readrows(self.run/'events.jsonl');second=copy.deepcopy(base);old=self.q['request_id'];new=old[:-6]+'000001'
        for row in second:
            row['record_seq']+=len(base);row['request_id']=new
            if 'index' in row:row['index']=1;row['offset_ns']=61_000_000_000
            for key in ('planned_dispatch_mono_ns','actual_dispatch_mono_ns','observed_offer_mono_ns','done_mono_ns','stream_end_mono_ns','first_token_mono_ns','last_token_mono_ns','sse_done_mono_ns','time_ns','sealed_at_ns','last_content_mono_ns'):
                if row.get(key) is not None:row[key]+=1_000_000_000
        last=next(row for row in second if row['event']=='final_last_content');second[-1]['last_content_milestone']={'record_seq':last['record_seq'],'sha256':client.sha(client.encoded(last))}
        q2={**self.q,'request_id':new,'index':1,'offset_ns':61_000_000_000};jl(self.inputs/'schedule.jsonl',[self.q,q2]);self.m['schedule_sha256']=auditor.sha(self.inputs/'schedule.jsonl');write(self.inputs/'manifest.json',self.m)
        jl(self.run/'events.jsonl',base+second);run=load_run=client.load(self.run/'run.json');run['source_sha256'].update(manifest=auditor.sha(self.inputs/'manifest.json'),schedule=auditor.sha(self.inputs/'schedule.jsonl'));run.update(planned_count=2,offered_count=2,dispatch_count=2,terminal_count=2,events_sha256=auditor.sha(self.run/'events.jsonl'));write(self.run/'run.json',run)
        added=[]
        for event in self.light:
            if event['event']=='runtime_ready':continue
            event=copy.deepcopy(event);event['request_id']=new
            if 'request_ids' in event:event['request_ids']=[new]
            if event['event']=='actual_tokens':event['visual_tokens']=1599
            added.append(event)
        jl(self.dep/'light.jsonl',self.light+added);self.assertEqual(self.audit()['audit_verdict'],'FAIL')
    def set_open_phase(self,phase,duration,start,end):
        old=self.q['request_id'];block=0 if phase=='calibration_open' else 1
        self.m.update(phase=phase,block=block,duration_s=duration,primary_start_s=start,primary_end_s=end)
        self.q.update(request_id=f'sel4-{phase}-test-b{block}-low-000000',offset_ns=0)
        for row in self.light:
            if row.get('request_id')==old:row['request_id']=self.q['request_id']
            if row.get('request_ids')==[old]:row['request_ids']=[self.q['request_id']]
        jl(self.inputs/'schedule.jsonl',[self.q]);self.m['schedule_sha256']=auditor.sha(self.inputs/'schedule.jsonl');write(self.inputs/'manifest.json',self.m)
        self.planned=self.start;self.done=self.start+500_000_000;self.rebuild()
    def test_calibration_open30_is_explicitly_supported(self):
        self.set_open_phase('calibration_open',30,0,30);d=self.audit();self.assertEqual(d['audit_verdict'],'PASS',d['failures']);self.assertEqual(d['windows']['primary']['seconds'],30)
    def test_service30_cannot_masquerade(self):
        self.set_open_phase('service',30,0,30);self.assertEqual(self.audit()['audit_verdict'],'FAIL')
    def test_calibration300_cannot_masquerade(self):
        self.set_open_phase('calibration_open',300,60,240);self.assertEqual(self.audit()['audit_verdict'],'FAIL')


class OpenLoopTest(unittest.IsolatedAsyncioTestCase):
    async def test_DONE_before_drain_does_not_wait_for_HTTP_EOF(self):
        from aiohttp import web,ClientSession
        done_sent=asyncio.Event()
        async def respond(request):
            response=web.StreamResponse(headers={'Content-Type':'text/event-stream'});await response.prepare(request)
            await response.write(packet({'choices':[{'index':0,'delta':{'content':'ok'},'finish_reason':'length'}],'usage':{'prompt_tokens':1,'completion_tokens':8}})+b'data: [DONE]\n\n')
            done_sent.set();await asyncio.sleep(.8)
            try:await response.write_eof()
            except ConnectionResetError:pass
            return response
        app=web.Application();app.router.add_post('/',respond);runner=web.AppRunner(app);await runner.setup();site=web.TCPSite(runner,'127.0.0.1',0);await site.start();port=site._server.sockets[0].getsockname()[1]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                journal=client.Journal(Path(tmp)/'events.jsonl');start=time.monotonic_ns();deadline=start+300_000_000
                request={'request_id':'sel4-service-test-b1-low-000000','expected_output_tokens':8}
                async with ClientSession() as session:
                    await client.send(session,f'http://127.0.0.1:{port}/',request,b'{}',journal,start,start+200_000_000,deadline,{'ttft_ms':2000,'tpot_ms':50})
                journal.close();rows=auditor.readrows(Path(tmp)/'events.jsonl');result=rows[-1]
                self.assertTrue(done_sent.is_set());self.assertEqual(result['status'],'success');self.assertLess(result['done_mono_ns'],deadline)
                self.assertEqual(result['done_mono_ns'],result['sse_done_mono_ns'])
        finally:await runner.cleanup()
    async def test_delayed_send_coroutine_after_cutoff_never_calls_HTTP(self):
        class NeverSession:
            def post(self,*args,**kwargs):raise AssertionError('HTTP sent after cutoff')
        with tempfile.TemporaryDirectory() as tmp:
            journal=client.Journal(Path(tmp)/'events.jsonl');start=time.monotonic_ns();gate=asyncio.Event()
            async def delayed():
                await gate.wait()
                await client.send(NeverSession(),'http://unused/',{'request_id':'sel4-service-test-b1-low-000000','expected_output_tokens':8},b'{}',journal,start,start+10_000_000,start+1_000_000_000,{'ttft_ms':2000,'tpot_ms':50})
            task=asyncio.create_task(delayed());await asyncio.sleep(.03);gate.set();await task;journal.close()
            rows=auditor.readrows(Path(tmp)/'events.jsonl');self.assertEqual(len(rows),1);self.assertEqual(rows[0]['status'],'not_dispatched_deadline');self.assertIsNone(rows[0]['actual_dispatch_mono_ns'])
    async def test_payload_hash_work_is_before_dispatch_guard(self):
        class NeverSession:
            def post(self,*args,**kwargs):raise AssertionError('HTTP sent after hash crossed cutoff')
        with tempfile.TemporaryDirectory() as tmp:
            journal=client.Journal(Path(tmp)/'events.jsonl');start=time.monotonic_ns();original=client.sha
            def slow_hash(data):
                if data==b'body':time.sleep(.03)
                return original(data)
            with patch.object(client,'sha',side_effect=slow_hash):
                await client.send(NeverSession(),'http://unused/',{'request_id':'sel4-service-test-b1-low-000000','expected_output_tokens':8},b'body',journal,start,start+10_000_000,start+1_000_000_000,{'ttft_ms':2000,'tpot_ms':50})
            journal.close();rows=auditor.readrows(Path(tmp)/'events.jsonl');self.assertEqual(rows[-1]['status'],'not_dispatched_deadline')
    async def test_burst_overflow_is_rejected_not_queued(self):
        from aiohttp import web
        async def respond(request):
            await asyncio.sleep(.03)
            raw=packet({'choices':[{'index':0,'delta':{'content':'ab'},'finish_reason':'length'}],'usage':{'prompt_tokens':1,'completion_tokens':8}})+b'data: [DONE]\n\n'
            return web.Response(body=raw,content_type='text/event-stream')
        app=web.Application();app.router.add_post('/',respond);runner=web.AppRunner(app);await runner.setup();site=web.TCPSite(runner,'127.0.0.1',0);await site.start();port=site._server.sockets[0].getsockname()[1]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);(root/'im.jpg').write_bytes(b'\xff\xd8\xfffixture')
                entity={'entity_id':'e','workload_id':'test','prompt':'p','image_relative_path':'im.jpg','image_sha256':client.sha(b'\xff\xd8\xfffixture'),'image_mime_type':'image/jpeg','requested_visual_tokens':1,'generation':{'model':'fixture','max_tokens':8,'stream':True}}
                jl(root/'entities.jsonl',[entity]);payload=client.payload_bytes(entity,b'\xff\xd8\xfffixture')
                q=[{'index':i,'offset_ns':0,'entity_id':'e','request_id':f'sel4-service-test-b1-low-{i:06d}','payload_sha256':client.sha(payload)} for i in range(8)];jl(root/'schedule.jsonl',q)
                manifest={'entities_file':'entities.jsonl','entities_sha256':auditor.sha(root/'entities.jsonl'),'schedule_file':'schedule.jsonl','schedule_sha256':auditor.sha(root/'schedule.jsonl'),
                          'workload_id':'test','block':1,'load_id':'low','phase':'service','duration_s':.1,'primary_start_s':0,'primary_end_s':.1,'arrival_policy':'absolute_open_loop','max_inflight':2,'slo':{'ttft_ms':2000,'tpot_ms':50}}
                write(root/'manifest.json',manifest);deadline=(datetime.now(timezone.utc)+timedelta(seconds=30)).isoformat()
                args=argparse.Namespace(command='run',inputs=root,manifest=root/'manifest.json',endpoint=f'http://127.0.0.1:{port}/',output=root/'out',deployment_id='loopback',drain=.2,deadline_utc=deadline,last_dispatch_utc=deadline,cpu_affinity=None)
                result=await client.run(args);rows=auditor.readrows(root/'out/events.jsonl');term=[r for r in rows if r['event']=='result']
                self.assertEqual((result['offered_count'],result['dispatch_count'],result['terminal_count']),(8,2,8));self.assertEqual(sum(r['status']=='rejected_overflow' for r in term),6)
                self.assertEqual(sum(r['status']=='success' for r in term),2)
        finally:await runner.cleanup()


if __name__=='__main__':unittest.main()
