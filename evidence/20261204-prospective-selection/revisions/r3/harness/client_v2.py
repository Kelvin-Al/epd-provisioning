"""Absolute open-arrival SSE client and explicitly labelled diagnostic profiles.

New selection campaign implementation. No native-ready timestamps are inferred.
"""
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import time
from wire_v2 import encoded,sha,payload_bytes

VERSION = 'selection-client-2.0.1'


def load(path):return json.loads(Path(path).read_bytes())
def dump(path,value):Path(path).write_bytes(encoded(value)+b'\n')


def relative(root, name):
    if not isinstance(name,str) or '\\' in name or ':' in name:raise ValueError('unsafe relative input path')
    p=Path(name)
    if p.is_absolute() or '..' in p.parts:raise ValueError('unsafe relative input path')
    target=(root/p).resolve()
    if not target.is_relative_to(root.resolve()):raise ValueError('input path escapes root')
    return target


def epoch(value):
    t=datetime.fromisoformat(value.replace('Z','+00:00'))
    if t.tzinfo is None:raise ValueError('explicit timezone required')
    return t.timestamp()


def prepare_inputs(root,manifest_path):
    root=Path(root).resolve();manifest_path=Path(manifest_path).resolve();manifest=load(manifest_path)
    if not manifest_path.is_relative_to(root):raise ValueError('manifest outside inputs root')
    entities_path=relative(root,manifest['entities_file']);schedule_path=relative(root,manifest['schedule_file'])
    if sha(entities_path.read_bytes())!=manifest['entities_sha256'] or sha(schedule_path.read_bytes())!=manifest['schedule_sha256']:
        raise ValueError('prepared source identity differs')
    entities={}
    for line in entities_path.read_bytes().splitlines():
        row=json.loads(line);key=row['entity_id']
        if key in entities:raise ValueError('duplicate entity ID')
        entities[key]=row
    schedule=[json.loads(line) for line in schedule_path.read_bytes().splitlines() if line.strip()]
    requests=[];payloads={};payload_digests={};ids=set();last=-1
    for index,row in enumerate(schedule):
        if row['index']!=index or not isinstance(row['request_id'],str) or not row['request_id'].startswith('sel4-') or row['request_id'] in ids:
            raise ValueError('invalid contiguous schedule identity')
        ids.add(row['request_id']);offset=row.get('offset_ns',0)
        if type(offset) is not int or offset<0 or offset<last:raise ValueError('nonmonotonic schedule')
        last=offset;entity=entities[row['entity_id']]
        if entity['workload_id']!=manifest['workload_id']:raise ValueError('wrong workload entity')
        if row['entity_id'] not in payloads:
            jpeg=relative(root,entity['image_relative_path']).read_bytes()
            if sha(jpeg)!=entity['image_sha256']:raise ValueError('image identity differs')
            payloads[row['entity_id']]=payload_bytes(entity,jpeg)
            payload_digests[row['entity_id']]=sha(payloads[row['entity_id']])
        digest=payload_digests[row['entity_id']]
        if digest!=row['payload_sha256']:raise ValueError('frozen wire identity differs')
        requests.append({**row,'image_sha256':entity['image_sha256'],'workload_id':manifest['workload_id'],
                         'block':manifest['block'],'load_id':manifest['load_id'],
                         'image_mime_type':entity['image_mime_type'],'requested_visual_tokens':entity['requested_visual_tokens'],'expected_output_tokens':entity['generation']['max_tokens'],
                         'generation_sha256':sha(encoded(entity['generation']))})
    return manifest,requests,payloads,{'manifest':sha(manifest_path.read_bytes()),'entities':sha(entities_path.read_bytes()),'schedule':sha(schedule_path.read_bytes()),'client':sha(Path(__file__).read_bytes()),'wire':sha(Path(__file__).with_name('wire_v2.py').read_bytes())}


class Journal:
    def __init__(self,path):
        self.stream=Path(path).open('x',encoding='utf-8',newline='\n');self.results={};self.counts={};self.sequence=0
    def write(self,event):
        event={'record_seq':self.sequence,**event};self.sequence+=1
        name=event['event'];self.counts[name]=self.counts.get(name,0)+1
        if name=='result':
            if event['request_id'] in self.results:raise ValueError('duplicate terminal')
            self.results[event['request_id']]=event
        self.stream.write(encoded(event).decode()+'\n')
        return {'record_seq':event['record_seq'],'sha256':sha(encoded(event))}
    def flush(self):self.stream.flush();os.fsync(self.stream.fileno())
    def close(self):self.flush();self.stream.close()


class SSE:
    """Incremental UTF8 line/event parser; content chunks are not token counts."""
    def __init__(self,observe=None):
        self.buffer=bytearray();self.lines=[];self.done=False;self.first=None;self.last=None
        self.finish=None;self.input_tokens=None;self.output_tokens=None;self.text=[];self.chunk_count=0;self.done_ns=None;self.observe=observe or (lambda *args:None);self.last_ref=None
    def event(self,data,now):
        if self.done:raise ValueError('SSE event after DONE')
        if data=='[DONE]':
            self.done=True;self.done_ns=now
            self.last_ref=self.observe('final_last_content',{'sealed_at_ns':now,'last_content_mono_ns':self.last,'content_chunk_count':self.chunk_count,'text_sha256':sha(''.join(self.text).encode()),'text_utf8_bytes':len(''.join(self.text).encode())},now)
            self.observe('sse_done',{},now);return
        value=json.loads(data)
        if not isinstance(value,dict):raise ValueError('SSE JSON must be object')
        if value.get('error') is not None:raise ValueError('SSE server error')
        usage=value.get('usage')
        if usage is not None:
            if not isinstance(usage,dict):raise ValueError('invalid usage')
            for name,field in [('input_tokens','prompt_tokens'),('output_tokens','completion_tokens')]:
                v=usage.get(field)
                if type(v) is not int or v<0:raise ValueError('invalid usage count')
                old=getattr(self,name)
                if old is not None and old!=v:raise ValueError('inconsistent usage')
                setattr(self,name,v)
            self.observe('sse_usage',{'input_tokens':self.input_tokens,'output_tokens':self.output_tokens},now)
        choices=value.get('choices',[])
        if not isinstance(choices,list) or len(choices)>1:raise ValueError('multiple choices unsupported')
        for choice in choices:
            if choice.get('index',0)!=0:raise ValueError('multiple choices unsupported')
            previous_finish=self.finish
            finish=choice.get('finish_reason')
            if finish is not None:
                if self.finish is not None and self.finish!=finish:raise ValueError('inconsistent finish reason')
                self.finish=finish
                self.observe('sse_finish',{'finish_reason':finish},now)
            content=choice.get('delta',{}).get('content')
            if isinstance(content,str) and content:
                if previous_finish is not None:raise ValueError('content after finish reason')
                if self.first is None:self.first=now;self.observe('sse_first_content',{},now)
                self.last=now
                self.text.append(content);self.chunk_count+=1
    def line(self,raw,now):
        line=raw.decode('utf-8').rstrip('\r')
        if not line:
            if self.lines:self.event('\n'.join(self.lines),now);self.lines=[]
        elif line.startswith('data:'):self.lines.append(line[5:].lstrip(' '))
    def feed(self,chunk,now,stop_at_done=False):
        self.buffer.extend(chunk)
        while b'\n' in self.buffer:
            line,_,tail=self.buffer.partition(b'\n');self.buffer=bytearray(tail);self.line(line,now)
            if stop_at_done and self.done:break
    def finish_stream(self,now):
        if self.buffer:self.line(bytes(self.buffer),now);self.buffer.clear()
        if self.lines:self.event('\n'.join(self.lines),now);self.lines=[]


def metrics(state,planned,dispatch,completed,slo,expected_tokens=None):
    first,last=state.first,state.last;count=state.output_tokens
    offered_ttft=(first-planned)/1e6 if first is not None else None
    ttft=(first-dispatch)/1e6 if first is not None else None
    # This is the declared client-observed inter-token estimate, not native
    # token timing. Coalesced content can make it zero and is retained explicitly.
    tpot=(last-first)/1e6/(count-1) if type(count) is int and count>1 and first is not None and last is not None else None
    tpot_applicable=type(count) is int and count>1
    e2e=(completed-dispatch)/1e6;offered_e2e=(completed-planned)/1e6
    endpoint_ok=state.done and state.finish in ('stop','length') and type(state.input_tokens) is int and type(count) is int and count>0 and first is not None
    # Arrival-to-first-token includes dispatch lag; the server-only clock is
    # recorded separately. A null TPOT for >1 tokens is unknown, not zero.
    generation_ok=type(expected_tokens) is int and expected_tokens>=2 and count==expected_tokens
    good=endpoint_ok and generation_ok and offered_ttft<=slo['ttft_ms'] and tpot is not None and tpot<=slo['tpot_ms']
    if slo.get('e2e_ms') is not None:good=good and offered_e2e<=slo['e2e_ms']
    return {'ttft_ms':ttft,'offered_ttft_ms':offered_ttft,'tpot_ms':tpot,'e2e_ms':e2e,'offered_e2e_ms':offered_e2e,
            'tpot_applicable':tpot_applicable,'tpot_observable':not tpot_applicable or tpot is not None,'SLO_goodput_eligible':bool(good),'protocol_success':bool(endpoint_ok),'generation_contract_met':generation_ok}


async def send(session,endpoint,request,payload,journal,planned,admission_cutoff,drain_end,slo):
    import aiohttp
    # Hashing large exact PNG bodies belongs to observed offer/dispatch lag.
    # A scheduler-side check cannot cover a coroutine delayed before it starts.
    digest=sha(payload)
    actual=time.monotonic_ns()
    if actual>=admission_cutoff:
        journal.write(nondispatch(request,'not_dispatched_deadline',planned));return
    def observe(event,fields,when):return journal.write({'event':event,'request_id':request['request_id'],'time_ns':when,**fields})
    state=SSE(observe);http=None;status='failed';error=None
    journal.write({'event':'dispatch',**request,'planned_dispatch_mono_ns':planned,'actual_dispatch_mono_ns':actual,'executed_payload_sha256':digest})
    try:
        timeout=max(.001,(drain_end-actual)/1e9)
        async with session.post(endpoint,data=payload,headers={'Content-Type':'application/json','X-Request-Id':request['request_id']},timeout=aiohttp.ClientTimeout(total=timeout)) as response:
            http=response.status
            if http!=200:error='http_non_200'
            else:
                async for chunk in response.content.iter_any():
                    state.feed(chunk,time.monotonic_ns(),stop_at_done=True)
                    if state.done:
                        response.close()  # DONE is the completion; never wait for EOF.
                        break
                if not state.done:state.finish_stream(time.monotonic_ns())
                status='success' if state.done and state.finish in ('stop','length') and type(state.input_tokens) is int and type(state.output_tokens) is int and state.output_tokens>0 and state.first is not None else 'failed'
                if status!='success':error='incomplete_or_invalid_SSE'
    except asyncio.CancelledError:status,error='unfinished','drain_or_authorization_stop'
    except asyncio.TimeoutError:status,error='timeout','request_timeout'
    except (ValueError,UnicodeError):status,error='failed','invalid_SSE'
    except aiohttp.ClientError:status,error='failed','transport_failure'
    except Exception as exc:status,error='failed','client_'+type(exc).__name__
    stream_end=time.monotonic_ns();completed=state.done_ns if status=='success' and state.done_ns is not None else stream_end
    m=metrics(state,planned,actual,completed,slo,request['expected_output_tokens'])
    transport_ok=http==200 and state.done and state.finish in ('stop','length')
    usage_known=type(state.input_tokens) is int and type(state.output_tokens) is int
    journal.write({'event':'result',**request,'status':status,'error':error,'http_status':http,
        'planned_dispatch_mono_ns':planned,'actual_dispatch_mono_ns':actual,'done_mono_ns':completed,'stream_end_mono_ns':stream_end,
        'first_token_mono_ns':state.first,'last_token_mono_ns':state.last,'sse_done_mono_ns':state.done_ns,
        'sse_done_marker':state.done,'finish_reason':state.finish,'input_tokens':state.input_tokens,'output_tokens':state.output_tokens,
        'transport_success':transport_ok,'usage_known':usage_known,'generation_contract_deviation':transport_ok and usage_known and state.output_tokens!=request['expected_output_tokens'],
        'generation_usage_unknown':transport_ok and not usage_known,
        'content_chunk_count':state.chunk_count,'text_sha256':sha(''.join(state.text).encode()),'last_content_milestone':state.last_ref,**m,
        'SLO_goodput_eligible':m['SLO_goodput_eligible'] and status=='success'})


def nondispatch(request,status,planned):
    return {'event':'result',**request,'status':status,'error':status,'planned_dispatch_mono_ns':planned,
            'actual_dispatch_mono_ns':None,'done_mono_ns':time.monotonic_ns(),'SLO_goodput_eligible':False}


async def run(args):
    import aiohttp
    inherited_cpus=sorted(os.sched_getaffinity(0)) if hasattr(os,'sched_getaffinity') else None
    requested_cpus=sorted({int(x) for x in args.cpu_affinity.split(',')}) if getattr(args,'cpu_affinity',None) else None
    if requested_cpus is not None and (len(requested_cpus)!=2 or inherited_cpus!=requested_cpus):raise ValueError('client must inherit exactly the two assigned logical CPU IDs')
    manifest,requests,payloads,identities=prepare_inputs(args.inputs,args.manifest)
    policy=manifest['arrival_policy'];duration=manifest['duration_s'];drain=args.drain;maximum=manifest['max_inflight'];slo=manifest['slo']
    if args.command=='run' and policy!='absolute_open_loop':raise ValueError('headline requires absolute open loop')
    if args.command=='run-profile' and policy not in ('serial','closed_loop'):raise ValueError('profile policy must be explicit')
    if not duration>0 or not drain>=0 or type(maximum) is not int or maximum<1:raise ValueError('invalid operational limits')
    if any(q['offset_ns']>=duration*1e9 for q in requests) and policy=='absolute_open_loop':raise ValueError('arrival outside window')
    if time.time()+duration+drain>=epoch(args.deadline_utc) or time.time()+duration>=epoch(args.last_dispatch_utc):raise ValueError('insufficient complete-window authorization')
    args.output.mkdir(parents=True,exist_ok=False);journal=Journal(args.output/'events.jsonl')
    start=time.monotonic_ns();cutoff=start+round(duration*1e9);drain_end=min(cutoff+round(drain*1e9),start+round((epoch(args.deadline_utc)-time.time())*1e9))
    info={'schema_version':1,'client_version':VERSION,'source_sha256':identities,'deployment_id':args.deployment_id,
          'workload_id':manifest['workload_id'],'block':manifest['block'],'load_id':manifest['load_id'],'phase':manifest['phase'],
          'arrival_policy':policy,'duration_s':duration,'primary_start_s':manifest['primary_start_s'],'primary_end_s':manifest['primary_end_s'],
          'drain_s':drain,'max_inflight':maximum,'slo':slo,'planned_count':len(requests),'start_mono_ns':start,'admission_cutoff_mono_ns':cutoff,
          'drain_deadline_mono_ns':drain_end,'deadline_utc':args.deadline_utc,'last_dispatch_utc':args.last_dispatch_utc,'status':'running',
          'cpu_affinity':{'requested_logical_ids':requested_cpus,'inherited_logical_ids':inherited_cpus,'effective_logical_ids':inherited_cpus,'physical_exclusivity_claimed':False}}
    dump(args.output/'run.json',info);tasks=set();errors=[];stop=asyncio.Event();loop=asyncio.get_running_loop()
    def stopped():stop.set()
    for sig in (signal.SIGINT,signal.SIGTERM):
        try:loop.add_signal_handler(sig,stopped)
        except (NotImplementedError,RuntimeError):pass
    def finished(task):
        tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:errors.append(type(task.exception()).__name__)
    async def issue(request,planned):
        journal.write({'event':'offered',**request,'planned_dispatch_mono_ns':planned,'observed_offer_mono_ns':time.monotonic_ns(),'inflight_at_offer':len(tasks)})
        if len(tasks)>=maximum:
            journal.write(nondispatch(request,'rejected_overflow',planned));return
        task=asyncio.create_task(send(session,args.endpoint,request,payloads[request['entity_id']],journal,planned,cutoff,drain_end,slo));tasks.add(task);task.add_done_callback(finished)
    async def flusher():
        while True:await asyncio.sleep(.5);journal.flush()
    flush=asyncio.create_task(flusher());cursor=0
    try:
        connector=aiohttp.TCPConnector(limit=0)
        async with aiohttp.ClientSession(connector=connector,trust_env=False) as session:
            while cursor<len(requests):
                request=requests[cursor];planned=start+request['offset_ns'] if policy=='absolute_open_loop' else time.monotonic_ns()
                if policy=='absolute_open_loop':
                    delay=(planned-time.monotonic_ns())/1e9
                    if delay>0:
                        try:await asyncio.wait_for(stop.wait(),timeout=delay)
                        except asyncio.TimeoutError:pass
                else:
                    allowed=1 if policy=='serial' else maximum
                    while len(tasks)>=allowed and not stop.is_set() and time.monotonic_ns()<cutoff:await asyncio.sleep(.001)
                if stop.is_set() or time.monotonic_ns()>=cutoff:break
                cursor+=1;await issue(request,planned)
            if policy=='absolute_open_loop' and not stop.is_set():
                delay=(cutoff-time.monotonic_ns())/1e9
                if delay>0:
                    try:await asyncio.wait_for(stop.wait(),timeout=delay)
                    except asyncio.TimeoutError:pass
            while tasks and not stop.is_set() and time.monotonic_ns()<drain_end:await asyncio.sleep(.01)
            for task in list(tasks):task.cancel()
            if tasks:await asyncio.gather(*list(tasks),return_exceptions=True)
            for request in requests[cursor:]:journal.write(nondispatch(request,'not_dispatched_deadline',start+request['offset_ns']))
    except BaseException as exc:
        errors.append(type(exc).__name__)
        for task in list(tasks):task.cancel()
        if tasks:await asyncio.gather(*list(tasks),return_exceptions=True)
        raise
    finally:
        flush.cancel()
        try:await flush
        except asyncio.CancelledError:pass
        journal.close()
        info.update(end_mono_ns=time.monotonic_ns(),offered_count=journal.counts.get('offered',0),dispatch_count=journal.counts.get('dispatch',0),terminal_count=len(journal.results),
                    unoffered_tail_count=len(requests)-journal.counts.get('offered',0),offered_denominator='actual offered prefix; profile reserved unoffered tail is not offered failure' if policy!='absolute_open_loop' else 'entire frozen open-arrival schedule; missing offers remain explicit incomplete capture',
                    worker_exception_types=errors,status='interrupted' if stop.is_set() else ('failed' if errors else 'completed'),events_sha256=sha((args.output/'events.jsonl').read_bytes()))
        dump(args.output/'run.json',info)
    return info


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=('run','run-profile'))
    p.add_argument('--inputs',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True)
    p.add_argument('--endpoint',required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--deployment-id',required=True)
    p.add_argument('--drain',type=float,default=30);p.add_argument('--deadline-utc',required=True);p.add_argument('--last-dispatch-utc',required=True)
    p.add_argument('--cpu-affinity',help='Exactly two already-inherited logical CPU IDs, comma separated; no physical exclusivity claim')
    args=p.parse_args();print(json.dumps({k:v for k,v in asyncio.run(run(args)).items() if k in ('status','offered_count','dispatch_count','terminal_count')}))


if __name__=='__main__':main()
