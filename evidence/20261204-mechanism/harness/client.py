"""Bounded closed-loop diagnostic client; SSE parser provenance retained."""
import argparse, asyncio, base64, hashlib, io, json, math, os, random, signal, time
from datetime import datetime, timezone
from pathlib import Path
import aiohttp
from PIL import Image
def encoded(v): return json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sha(v): return hashlib.sha256(v).hexdigest()
def write(p,v): p.write_bytes(encoded(v)+b"\n")
class Journal:
    def __init__(self, path):
        self.stream = path.open("x", encoding="utf-8", newline="\n")
        self.terminals = {}

    def write(self, event):
        if event["event"] in ("result", "not_dispatched"):
            if event["request_id"] in self.terminals:
                raise ValueError("duplicate_terminal_event")
            self.terminals[event["request_id"]] = event
        self.stream.write(encoded(event).decode() + "\n")

    def flush(self):
        self.stream.flush()
        os.fsync(self.stream.fileno())

    async def flush_loop(self):
        while True:
            await asyncio.sleep(.5)
            self.flush()


def terminal(request, status, error=None, **fields):
    return {"event": "not_dispatched" if status == "not_dispatched" else "result", **request,
            "status": status, "error": error, "planned_dispatch_mono_ns": None,
            "actual_dispatch_mono_ns": None, "first_token_mono_ns": None, "last_token_mono_ns": None,
            "done_mono_ns": None, "ttft_ms": None, "tpot_ms": None, "e2e_ms": None,
            "input_tokens": None, "output_tokens": None, "finish_reason": None, "http_status": None,
            "text_sha256": None, **fields}


async def send_one(session, endpoint, request, payload, journal, start_ns, timeout_s, retain_text, cutoff_ns):
    planned_ns = start_ns + round(request["planned_offset_s"] * 1e9)
    actual_payload_hash = sha(payload)
    actual = time.monotonic_ns()
    if actual >= cutoff_ns:
        journal.write(terminal(request, "not_dispatched", "dispatch_cutoff_reached",
                               planned_dispatch_mono_ns=planned_ns, done_mono_ns=time.monotonic_ns()))
        return
    state = {"planned_dispatch_mono_ns": planned_ns, "actual_dispatch_mono_ns": actual,
             "first_token_mono_ns": None, "last_token_mono_ns": None, "finish_reason": None,
             "input_tokens": None, "output_tokens": None, "http_status": None}
    journal.write({"event": "dispatch", **request, **state, "executed_payload_sha256": actual_payload_hash})
    text = []
    done_marker = False

    def consume(data):
        nonlocal done_marker
        if data == "[DONE]":
            done_marker = True
            return
        value = json.loads(data)
        usage = value.get("usage")
        if usage:
            state["input_tokens"] = usage.get("prompt_tokens")
            state["output_tokens"] = usage.get("completion_tokens")
        for choice in value.get("choices", []):
            if choice.get("finish_reason") is not None:
                state["finish_reason"] = choice["finish_reason"]
            delta = choice.get("delta", {}).get("content")
            if isinstance(delta, str) and delta:
                now = time.monotonic_ns()
                if state["first_token_mono_ns"] is None:
                    state["first_token_mono_ns"] = now
                    journal.write({"event": "first_token", "request_id": request["request_id"], "first_token_mono_ns": now})
                state["last_token_mono_ns"] = now
                text.append(delta)

    status, error = "failed", None
    try:
        async with session.post(endpoint, data=payload, headers={"Content-Type": "application/json", "X-Request-Id": request["request_id"]},
                                timeout=aiohttp.ClientTimeout(total=timeout_s)) as response:
            state["http_status"] = response.status
            if response.status != 200:
                error = "http_non_200"
            else:
                data_lines = []
                async for line in response.content:
                    line = line.decode("utf-8").rstrip("\r\n")
                    if not line:
                        if data_lines:
                            consume("\n".join(data_lines))
                            data_lines = []
                        continue
                    if line.startswith("data:"):
                        data_lines.append(line[5:].lstrip(" "))
                if data_lines:
                    consume("\n".join(data_lines))
                if done_marker and state["finish_reason"] in ("stop", "length"):
                    status = "success"
                elif done_marker and state["finish_reason"] is not None:
                    error = "invalid_finish_reason"
                else:
                    error = "incomplete_sse_protocol"
    except asyncio.CancelledError:
        status, error = "unfinished", "drain_or_authorization_deadline"
    except asyncio.TimeoutError:
        status, error = "timeout", "request_timeout"
    except (ValueError, UnicodeError):
        error = "invalid_sse_data"
    except aiohttp.ClientError:
        error = "transport_failure"
    except Exception:
        error = "unexpected_client_error"
    completed = time.monotonic_ns()
    generated = "".join(text)
    first = state["first_token_mono_ns"]
    count = state["output_tokens"]
    record = terminal(request, status, error, **state, done_mono_ns=completed,
                      ttft_ms=(first - actual) / 1e6 if first else None,
                      tpot_ms=(completed - first) / 1e6 / (count - 1) if first and isinstance(count, int) and count > 1 else None,
                      e2e_ms=(completed - actual) / 1e6, text_sha256=sha(generated.encode()),
                      sse_done_marker=done_marker, usage_known=type(count) is int and count >= 0 and type(state["input_tokens"]) is int and state["input_tokens"] >= 0)
    if retain_text:
        record["generated_text"] = generated
    journal.write(record)


def prepare(args):
    import numpy as np
    args.output.mkdir(parents=True,exist_ok=False)
    entries=[]
    for tokens in (1600,2304,3136,5184):
        side=28*math.isqrt(tokens)
        for index in range(8):
            seed=912040000+tokens*10+index
            array=np.random.default_rng(seed).integers(0,256,(side,side,3),dtype=np.uint8)
            buf=io.BytesIO(); Image.fromarray(array,"RGB").save(buf,format="JPEG",quality=85)
            data=buf.getvalue(); name=f"image-{tokens}-{index}.jpg"
            (args.output/name).write_bytes(data)
            entries.append({"visual_tokens":tokens,"index":index,"path":name,"sha256":sha(data),"pixels":[side,side],"seed":seed,"bytes":len(data)})
    write(args.output/"manifest.json",{"schema_version":1,"generator":"numpy default_rng PCG64 RGB uint8; Pillow JPEG quality85","entries":entries,
      "generation":{"model":"Qwen/Qwen2.5-VL-3B-Instruct","max_tokens":8,"ignore_eos":True,"temperature":0,"seed":91204,"stream":True,"stream_options":{"include_usage":True}},
      "prompt":"Describe this image briefly.","generator_order":"Random(seed xor 0x5EED) reshuffles four entities each cycle; admitted prefix only; heldout indices4..7, calibration0..3"})

async def run(args):
    raw=(args.inputs/"manifest.json").read_bytes(); manifest=json.loads(raw)
    heldout=args.phase in ("service","isolated")
    entries=[e for e in manifest["entries"] if e["visual_tokens"]==args.tokens and (e["index"]>=4)==heldout]
    payloads=[]
    for entry in entries:
        data=(args.inputs/entry["path"]).read_bytes()
        if sha(data)!=entry["sha256"]: raise ValueError("Input changed")
        body={**manifest["generation"],"messages":[{"role":"user","content":[{"type":"text","text":manifest["prompt"]},{"type":"image_url","image_url":{"url":"data:image/jpeg;base64,"+base64.b64encode(data).decode()}}]}]}
        payload=encoded(body); payloads.append((entry,payload,sha(payload)))
    if not payloads: raise ValueError("No inputs")
    args.output.mkdir(parents=True,exist_ok=False); journal=Journal(args.output/"events.jsonl")
    start=time.monotonic_ns(); cutoff=start+round(args.duration*1e9); drain=cutoff+round(args.drain*1e9)
    prefix=f"{'warm3' if args.phase=='warm' else 'mech3'}-{args.phase}-{args.cell}-{args.seed}-"
    info={"schema_version":1,"phase":args.phase,"cell":args.cell,"seed":args.seed,"request_id_prefix":prefix,"index_start":0,"concurrency":args.concurrency,
      "duration_s":args.duration,"primary_start_s":args.trim,"primary_end_s":args.duration-args.trim,"drain_s":args.drain,"start_mono_ns":start,
      "admission_cutoff_mono_ns":cutoff,"drain_deadline_mono_ns":drain,"input_manifest_sha256":sha(raw),"source_sha256":sha(Path(__file__).read_bytes()),
      "generation":manifest["generation"],"requested_visual_tokens":args.tokens,"request_limit":args.requests,"admission_policy":"bounded closed loop contiguous admitted IDs, unused generator tail is not admitted","endpoint_kind":"E+PD SSE"}
    write(args.output/"run.json",info)
    order=random.Random(args.seed^0x5EED); indices=[]; next_index=0; stop=asyncio.Event(); loop=asyncio.get_running_loop()
    for sig in (signal.SIGTERM,signal.SIGINT):
        try: loop.add_signal_handler(sig,stop.set)
        except NotImplementedError: pass
    if time.time()+args.duration+args.drain>=datetime(2026,12,4,9,58,tzinfo=timezone.utc).timestamp(): raise ValueError("Insufficient authorization for complete window")
    if time.time()+args.duration>=datetime(2026,12,4,9,45,tzinfo=timezone.utc).timestamp(): raise ValueError("Complete admission window exceeds last-dispatch boundary")
    async def worker(session):
        nonlocal next_index,indices
        while not stop.is_set() and time.monotonic_ns()<cutoff and (args.requests==0 or next_index<args.requests):
            index=next_index
            if index>=len(indices):
                cycle=list(range(len(payloads))); order.shuffle(cycle); indices.extend(cycle)
            entry,payload,payload_hash=payloads[indices[index]]
            admitted=time.monotonic_ns()
            if admitted>=cutoff: break
            next_index+=1
            req={"request_id":prefix+f"{index:06d}","index":index,"entity_id":entry["path"],"phase":args.phase,"cell":args.cell,"seed":args.seed,
              "requested_visual_tokens":args.tokens,"payload_sha256":payload_hash,"image_sha256":[entry["sha256"]],"planned_offset_s":(admitted-start)/1e9,"admitted_mono_ns":admitted}
            journal.write({"event":"admit",**req})
            await send_one(session,args.endpoint,req,payload,journal,start,args.duration+args.drain,False,cutoff)
    flush=asyncio.create_task(journal.flush_loop())
    try:
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=args.concurrency)) as session:
            tasks=[asyncio.create_task(worker(session)) for _ in range(args.concurrency)]
            gathered=asyncio.gather(*tasks,return_exceptions=True)
            while not gathered.done() and time.monotonic_ns()<drain and not stop.is_set():
                if time.monotonic_ns()>=cutoff and 'admissions_closed_mono_ns' not in info: info['admissions_closed_mono_ns']=time.monotonic_ns()
                await asyncio.sleep(.05)
            info.setdefault('admissions_closed_mono_ns',time.monotonic_ns())
            info['drain_stop_mono_ns']=time.monotonic_ns()
            if not gathered.done():
                for task in tasks: task.cancel()
            outcomes=await asyncio.gather(*tasks,return_exceptions=True)
        errors=[type(v).__name__ for v in outcomes if isinstance(v,BaseException)]
        info.update(end_mono_ns=time.monotonic_ns(),admitted_count=next_index,terminal_count=len(journal.terminals),worker_exception_types=errors,status="interrupted" if stop.is_set() else ("failed" if errors else "completed"))
        write(args.output/"run.json",info)
    finally:
        flush.cancel(); await asyncio.gather(flush,return_exceptions=True); journal.flush(); journal.stream.close()
    print(json.dumps({"phase":args.phase,"cell":args.cell,"admitted":next_index,"terminals":len(journal.terminals)}),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="command",required=True)
    q=sub.add_parser("prepare"); q.add_argument("--output",type=Path,required=True)
    q=sub.add_parser("run")
    for n in ("inputs","output"): q.add_argument("--"+n,type=Path,required=True)
    for n in ("endpoint","phase","cell"): q.add_argument("--"+n,required=True)
    for n,d in (("seed",9120401),("tokens",2304),("concurrency",32),("requests",0)): q.add_argument("--"+n,type=int,default=d)
    for n,d in (("duration",300),("trim",60),("drain",30)): q.add_argument("--"+n,type=float,default=d)
    a=p.parse_args()
    if a.command=="prepare": prepare(a)
    else: asyncio.run(run(a))
