"""One task-owned container, with an independent calendar and allocation stop."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from allocation import parse_allocation,stop_reason
from resource_guard import epoch


def main():
    root=Path(os.environ['EPD_CAMPAIGN_ROOT']);code=root/'code';out=root/'execution';out.mkdir(exist_ok=True)
    authority=json.loads((code/'plan/authority.json').read_bytes())
    prior=json.loads((out/'prior-ledger.json').read_bytes())
    query=subprocess.run(['scontrol','show','job','-o',os.environ['SLURM_JOB_ID']],capture_output=True,text=True,check=True)
    allocation=parse_allocation(query.stdout,os.environ['SLURM_JOB_ID'],prior,authority,time.time())
    (out/'allocation.json').write_text(json.dumps(allocation,indent=2)+'\n')
    # Hashing and container prepare share one600-second preflight budget.
    qualification_deadline=min(time.time()+600,epoch(allocation['end_utc'])-60)
    (out/'qualification-deadline.json').write_text(json.dumps({'epoch':qualification_deadline})+'\n')
    h=hashlib.sha256();stop=qualification_deadline
    with Path(os.environ['EPD_SIF']).open('rb') as stream:
        for block in iter(lambda:stream.read(8*1024*1024),b''):
            if time.time()>=stop:raise TimeoutError('Container qualification hash deadline')
            h.update(block)
    if h.hexdigest()!=json.loads((code/'plan/campaign-policy.json').read_bytes())['resources']['container_sha256']:
        raise ValueError('Actual SIF identity differs')
    (out/'container.sha256').write_text(h.hexdigest()+'\n')
    args=['apptainer','exec','--nv','--bind',str(root)+':'+str(root)]
    for name in ('EPD_SOURCE','EPD_PRIOR_ROOT','EPD_MECHANISM_ROOT','EPD_HF_CACHE'):
        path=os.environ[name];args+=['--bind',path+':'+path+':ro']
    env={**os.environ,'HF_HOME':os.environ['EPD_HF_CACHE'],'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1',
         'PYTHONDONTWRITEBYTECODE':'1','APPTAINER_TMPDIR':str(root/'tmp'),
         'PYTHONPATH':str(code/'execution')+os.pathsep+str(code/'harness')}
    (root/'tmp').mkdir(exist_ok=True)
    args+=['--env','PYTHONPATH='+env['PYTHONPATH'],'--env','HF_HOME='+env['HF_HOME'],
           '--env','HF_HUB_OFFLINE=1','--env','TRANSFORMERS_OFFLINE=1','--env','PYTHONDONTWRITEBYTECODE=1',
           os.environ['EPD_SIF'],'python3','-B',str(code/'execution/run_container.py')]
    sys.path.insert(0,str(code/'harness'))
    from ownership import process_identity,collect_groups,kill_groups
    known={};groups=set();interrupted=False
    def requested_stop(number,frame):
        nonlocal interrupted
        interrupted=True
    signal.signal(signal.SIGTERM,requested_stop);signal.signal(signal.SIGINT,requested_stop)
    with (out/'container.log').open('xb') as log:
        process=subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT,env=env,start_new_session=True)
    known[process.pid]=process_identity(process.pid)['starttime']
    reason='container_exit';host_partitioned=False
    try:
        while process.poll() is None:
            groups.update(collect_groups(os.getpid(),known))
            current=json.loads((out/'allocation.json').read_bytes())
            if current.get('source_qualification_passed') is True and not host_partitioned:
                runtime=json.loads((root/'qualification/preflight/runtime.json').read_bytes())
                os.sched_setaffinity(0,runtime['cpu_policy']['server_logical_ids']);host_partitioned=True
            decision=stop_reason(time.time(),epoch(allocation['end_utc']),qualification_deadline,
                                 current.get('source_qualification_passed'),(out/'container-finished.json').exists(),interrupted)
            if decision:reason=decision;break
            time.sleep(.25)
    finally:
        groups.update(collect_groups(os.getpid(),known));kill_groups(groups,signal.SIGTERM,known)
        if process.poll() is None:
            try:process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                groups.update(collect_groups(os.getpid(),known));kill_groups(groups,signal.SIGKILL,known)
                process.wait(timeout=3)
        (out/'host-finished.json').write_text(json.dumps({'stop_reason':reason,'container_returncode':process.returncode,
             'known_owned_process_identities':len(known),'scientific_verdict':'INCONCLUSIVE'},indent=2)+'\n')
    return 0 if process.returncode==0 or reason=='finished_record' else 1


if __name__=='__main__':raise SystemExit(main())
