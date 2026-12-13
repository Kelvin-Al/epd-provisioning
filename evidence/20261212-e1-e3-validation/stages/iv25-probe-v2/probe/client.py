"""Six fixed serial stage0 requests; no retry, arrival-rate or service claim."""
import argparse
import asyncio
import codecs
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import time
from contracts import requests,require,encoded

def chunks(buffer):
    parts=buffer.replace('\r\n','\n').split('\n\n')
    return parts[:-1],parts[-1]

def consume(frame,state):
    values=[x[5:].strip() for x in frame.splitlines() if x.startswith('data:')]
    if not values:return
    data='\n'.join(values)
    if data=='[DONE]':state['DONE']=True;return
    row=json.loads(data)
    if row.get('usage') is not None:state['usage']=row['usage']
    for choice in row.get('choices',[]):
        if choice.get('finish_reason') is not None:state['finish_reason']=choice['finish_reason']
        text=choice.get('delta',{}).get('content')
        if isinstance(text,str) and text:
            now=time.monotonic_ns();state.setdefault('first_content_ns',now);state['last_content_ns']=now
            state['text_sha_input']+=text

async def run(a):
    import aiohttp
    out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
    stop=min(datetime.fromisoformat(a.deadline_utc.replace('Z','+00:00')).timestamp(),time.time()+a.phase_seconds)
    journal=out/'events.jsonl';start=time.monotonic_ns();rows=[]
    def event(row):
        with journal.open('ab') as f:f.write(encoded(row)+b'\n')
    async with aiohttp.ClientSession() as session:
        for req in requests(a.package):
            row={k:v for k,v in req.items() if k!='payload'}
            row.update(event='result',status='not_dispatched_deadline',start_ns=None,end_ns=None)
            if time.time()<stop:
                row['start_ns']=time.monotonic_ns();event({'event':'dispatch','request_id':req['request_id'],'payload_sha256':req['payload_sha256'],'start_ns':row['start_ns']})
                state={'DONE':False,'text_sha_input':''}
                try:
                    timeout=aiohttp.ClientTimeout(total=min(45,max(.001,stop-time.time())))
                    async with session.post(a.endpoint,data=req['payload'],headers={'Content-Type':'application/json','X-Request-Id':req['request_id']},timeout=timeout) as response:
                        row['HTTP_status']=response.status;require(response.status==200,'Non200 stage0 response')
                        buffer='';decoder=codecs.getincrementaldecoder('utf-8')()
                        async for block in response.content.iter_any():
                            buffer+=decoder.decode(block)
                            frames,buffer=chunks(buffer)
                            for frame in frames:consume(frame,state)
                            if state['DONE']:break
                        if not state['DONE']:
                            buffer+=decoder.decode(b'',final=True)
                            if buffer.strip():consume(buffer,state)
                    usage=state.get('usage',{})
                    ok=state['DONE'] and state.get('finish_reason') in ('stop','length') and type(usage.get('completion_tokens')) is int and usage['completion_tokens']==req['output_tokens'] and type(usage.get('prompt_tokens')) is int and usage['prompt_tokens']>=req['expected_V'] and bool(state.get('first_content_ns'))
                    row.update(status='success' if ok else 'failed',DONE=state['DONE'],finish_reason=state.get('finish_reason'),usage=usage,text_sha256=hashlib.sha256(state['text_sha_input'].encode()).hexdigest())
                except BaseException as error:
                    row.update(status='timeout' if isinstance(error,asyncio.TimeoutError) else 'failed',error_category=type(error).__name__)
                row['end_ns']=time.monotonic_ns()
            rows.append(row);event(row)
    record={'schema_version':1,'kind':'fixed_serial_stage0_probe','started_mono_ns':start,'finished_mono_ns':time.monotonic_ns(),'planned':6,'results':len(rows),'events_sha256':hashlib.sha256(journal.read_bytes()).hexdigest(),'source_sha256':{'client':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'input_manifest':hashlib.sha256((a.package/'inputs/manifest.json').read_bytes()).hexdigest()},'scientific_verdict':'INCONCLUSIVE'}
    (out/'run.json').write_bytes(encoded(record)+b'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('--package',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--endpoint',required=True);p.add_argument('--deadline-utc',required=True);p.add_argument('--phase-seconds',type=float,default=150)
    asyncio.run(run(p.parse_args()))
