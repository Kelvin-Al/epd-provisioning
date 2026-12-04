"""One task-owned 1E+3PD diagnostic deployment, with bounded startup and cleanup."""
import hashlib,json,os,signal,subprocess,sys,time,threading
from pathlib import Path
from urllib.request import urlopen
from urllib.error import URLError
from ownership import process_identity,collect_groups,kill_groups

def write(p,v): p.write_text(json.dumps(v,indent=2)+'\n')

class Pool:
    def __init__(self,root,source,cell,config):
        self.root,self.source,self.cell,self.config=Path(root),Path(source),cell,config
        self.processes=[]; self.port=23700
        self.known_pids={}; self.groups=set()
    def start(self,label,command,env=None):
        with (self.root/(label+'.log')).open('wb') as log:
            p=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,env=env,start_new_session=True)
        self.processes.append(p)
        try: self.known_pids[p.pid]=process_identity(p.pid)['starttime']
        except (FileNotFoundError,ProcessLookupError): pass
        self.collect_owned(); return p
    def collect_owned(self): self.groups.update(collect_groups(os.getpid(),self.known_pids))
    def healthy(self):
        self.collect_owned()
        if any(p.poll() is not None for p in self.processes): raise RuntimeError('deployment_child_exited')
    def __enter__(self):
        self.root.mkdir(parents=True,exist_ok=False)
        self.startup_deadline=time.monotonic()+120
        hook_config={k:self.config[k] for k in ('schema_version','case','pool_workers','request_prefix','repeats','fixture_sha256','fixture_rgb_sha256')}
        write(self.root/'hook-config.json',hook_config)
        self.status={'cell':self.cell,'started_ns':time.monotonic_ns(),'execution':'starting','config':self.config}
        write(self.root/'status.json',self.status)
        try:
            self.cache=self.root/'ec-cache'; self.cache.mkdir(); (self.root/'traces').mkdir(); (self.root/'epd-profile').mkdir()
            visible=os.environ['CUDA_VISIBLE_DEVICES'].split(',')
            if len(visible)!=4: raise ValueError('Exactly four allocated GPUs required')
            waiting={}
            for index in range(4):
                encoder=index==0; port=self.port+1+index
                env={**os.environ,'CUDA_VISIBLE_DEVICES':visible[index],'VLLM_MEDIA_LOADING_THREAD_COUNT':'1'}
                for name in list(env):
                    if name.startswith('EPD_MECHANISM_'): env.pop(name)
                for name in ('VLLM_EPD_PROFILE_DIR','VLLM_EPD_PD_DIAGNOSTICS','EPD_EC_AUDIT_FILE'):
                    env.pop(name,None)
                if encoder:
                    env.update(VLLM_MEDIA_LOADING_THREAD_COUNT=str(self.config['pool_workers']),
                        VLLM_EPD_PROFILE_DIR=str(self.root/'epd-profile'),EPD_EC_AUDIT_FILE=str(self.root/'ec-audit.jsonl'),
                        EPD_MECHANISM_CONFIG=str(self.root/'hook-config.json'),
                        EPD_MECHANISM_ROLE='encoder',EPD_MECHANISM_CONFIG_SHA256=hashlib.sha256((self.root/'hook-config.json').read_bytes()).hexdigest(),
                        EPD_MECHANISM_FIXTURE=self.config['fixture_path'],EPD_MECHANISM_TRACE_DIR=str(self.root/'traces'),
                        EPD_MECHANISM_PHASE=self.config['phase'])
                connector={'ec_connector':'ECExampleConnector','ec_role':'ec_producer' if encoder else 'ec_consumer',
                    'ec_connector_extra_config':{'shared_storage_path':str(self.cache)}}
                cmd=['vllm','serve','Qwen/Qwen2.5-VL-3B-Instruct','--revision','66285546d2b821cf421d4f5eb2576359d3770cd3',
                    '--host','127.0.0.1','--port',str(port),'--enforce-eager','--disable-prefix-caching',
                    '--max-model-len','8192','--max-num-seqs','1' if encoder else '128','--enable-request-id-headers',
                    '--ec-transfer-config',json.dumps(connector),'--mm-processor-kwargs',json.dumps({'min_pixels':784,'max_pixels':4064256})]
                if encoder: cmd+=['--mm-encoder-only','--max-num-batched-tokens','114688','--renderer-num-workers','1']
                else: cmd+=['--gpu-memory-utilization','.80','--kv-cache-memory-bytes','1073741824','--max-num-batched-tokens','512','--no-async-scheduling']
                waiting[port]=self.start('encoder' if encoder else 'pd-'+str(index),cmd,env)
            self.status['worker_roles']={str(self.port+1+i):('encoder' if i==0 else 'pd') for i in range(4)}
            self.ready(waiting)
            original=Path(__file__).resolve().parents[1]/'source/proxy/disagg_epd_proxy.py'
            source=original.read_text(); anchor='    mm_items = extract_mm_items(orig_request)\n'
            if source.count(anchor)!=1: raise ValueError('Proxy context mismatch')
            source=source.replace(anchor,anchor+'    for _idx, _item in enumerate(mm_items):\n        _item["uuid"] = hashlib.sha256(f"mechanism:{req_id}:{_idx}".encode()).hexdigest()\n',1)
            compile(source,str(original),'exec')
            proxy=self.root/'proxy.py'
            proxy.write_text(f'import sys\nsys.path.insert(0,{str(original.parent)!r})\n__file__={str(original)!r}\nexec(compile({source!r},__file__,"exec"))\n')
            self.status['proxy_source_sha256']=hashlib.sha256(original.read_bytes()).hexdigest()
            self.status['proxy_adapted_source_sha256']=hashlib.sha256(source.encode()).hexdigest()
            p=self.start('proxy',[sys.executable,str(proxy),'--host','127.0.0.1','--port',str(self.port),
                '--encode-servers-urls',f'http://127.0.0.1:{self.port+1}',
                '--decode-servers-urls',','.join(f'http://127.0.0.1:{self.port+i}' for i in (2,3,4))])
            self.ready({self.port:p}); self.status.update(execution='ready',ready_ns=time.monotonic_ns()); write(self.root/'status.json',self.status)
            self.metric_stop=threading.Event(); self.metric_thread=threading.Thread(target=self.metrics,daemon=True); self.metric_thread.start()
            return self
        except BaseException:
            self.__exit__(*sys.exc_info()); raise
    def ready(self,pending):
        pending=dict(pending); end=self.startup_deadline
        while pending and time.monotonic()<end:
            self.collect_owned()
            for port,p in list(pending.items()):
                if p.poll() is not None: raise RuntimeError('worker_exited_during_startup')
                try:
                    with urlopen(f'http://127.0.0.1:{port}/health',timeout=2): pending.pop(port)
                except (URLError,TimeoutError): pass
            if pending: time.sleep(.5)
        if pending: raise TimeoutError('startup_limit')
    def metrics(self):
        prefixes=('vllm:num_requests_running','vllm:num_requests_waiting','vllm:request_success_total','vllm:mm_cache_queries_total','vllm:mm_cache_hits_total','vllm:kv_cache_usage_perc','vllm:num_preemptions')
        with (self.root/'metrics.jsonl').open('x') as stream:
            while not self.metric_stop.is_set():
                for index in range(1,5):
                    begin=time.monotonic_ns()
                    try:
                        with urlopen(f'http://127.0.0.1:{self.port+index}/metrics',timeout=.5) as response:
                            values=[line for line in response.read().decode().splitlines() if line.startswith(prefixes)]
                        row={'role':'encoder' if index==1 else 'pd','instance':index,'start_ns':begin,'end_ns':time.monotonic_ns(),'metrics':values}
                    except Exception as error: row={'role':'encoder' if index==1 else 'pd','instance':index,'start_ns':begin,'end_ns':time.monotonic_ns(),'error_category':type(error).__name__}
                    stream.write(json.dumps(row)+'\n')
                stream.write(json.dumps({'kind':'host_load','time_ns':time.monotonic_ns(),'load_average':os.getloadavg()})+'\n'); stream.flush()
                self.metric_stop.wait(1)
    def __exit__(self,kind,value,tb):
        if hasattr(self,'metric_stop'): self.metric_stop.set(); self.metric_thread.join(timeout=4)
        self.collect_owned(); kill_groups(self.groups,signal.SIGTERM,self.known_pids)
        end=time.monotonic()+15
        for p in reversed(self.processes):
            try: p.wait(timeout=max(.01,end-time.monotonic()))
            except subprocess.TimeoutExpired: pass
        self.collect_owned(); kill_groups(self.groups,signal.SIGKILL,self.known_pids)
        for p in reversed(self.processes):
            try: p.wait(timeout=3)
            except subprocess.TimeoutExpired: pass
        import shutil
        if hasattr(self,'cache') and self.cache.exists() and not self.cache.is_symlink() and self.cache.resolve().parent==self.root.resolve(): shutil.rmtree(self.cache)
        self.status.update(execution='failed' if kind else 'completed',error_category=kind.__name__ if kind else None,
            children_reaped=all(p.poll() is not None for p in self.processes),finished_ns=time.monotonic_ns())
        idle_end=time.monotonic()+15; idle=False; gpu_observations=[]
        while time.monotonic()<idle_end:
            try:
                probe=subprocess.run(['nvidia-smi','--id='+os.environ['CUDA_VISIBLE_DEVICES'],'--query-compute-apps=pid,used_gpu_memory','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=3)
                gpu_observations.append({'time_ns':time.monotonic_ns(),'returncode':probe.returncode,'process_count':len([x for x in probe.stdout.splitlines() if x.strip()]) if probe.returncode==0 else None})
                if probe.returncode==0 and not probe.stdout.strip(): idle=True; break
            except (OSError,subprocess.TimeoutExpired): gpu_observations.append({'time_ns':time.monotonic_ns(),'status':'probe_unavailable'})
            time.sleep(.5)
        self.status.update(allocated_gpus_idle=idle,gpu_idle_observations=gpu_observations)
        write(self.root/'status.json',self.status)
        if kind is None and (not idle or not self.status['children_reaped']): raise RuntimeError('Task cleanup not verified')
