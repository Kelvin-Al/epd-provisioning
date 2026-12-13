"""One allocation, calibration, two synthetic holdouts, six service deployments and a local seal."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as out:
        json.dump(data, out, indent=2, allow_nan=False)
        out.write('\n')
        out.flush()
        os.fsync(out.fileno())


def load(path):
    return json.loads(Path(path).read_bytes())


def epoch(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def deployment_base_port(job_id, deployment_index):
    if type(job_id) is not int or job_id <= 0 or type(deployment_index) is not int or not 0 <= deployment_index < 32:
        raise ValueError('Invalid job or deployment port namespace')
    base = 20000 + (job_id % 80)*128 + deployment_index*8
    require(base + 4 < 32768, 'Deployment ports enter the ephemeral range')
    return base


def probe_deployment_ports(base_port, socket_factory=None):
    require(type(base_port) is int and 1024 <= base_port and base_port + 4 < 32768,
            'Invalid loopback deployment port block')
    factory = socket.socket if socket_factory is None else socket_factory
    probes = []
    try:
        for port in range(base_port, base_port + 5):
            sock = factory(socket.AF_INET, socket.SOCK_STREAM)
            probes.append(sock)  # Also close the socket whose bind fails.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', port))
    finally:
        for sock in probes:
            sock.close()


def progress(root, stage, **fields):
    record = {'stage': stage, 'utc': datetime.now(timezone.utc).isoformat(), **fields}
    target = root / 'progress.json'
    temporary = root / 'progress.next.json'
    temporary.write_text(json.dumps(record, indent=2) + '\n')
    os.replace(temporary, target)
    print(json.dumps(record), flush=True)


def invoke(command, log, timeout, env=None):
    require(timeout > 0, 'No execution time remains')
    with log.open('xb') as stream:
        subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=timeout, check=True, env=env)


def inventory(root, document):
    seen = set()
    for row in document['files']:
        label = row['path']
        path = root / label
        require(label not in seen and not Path(label).is_absolute() and '..' not in Path(label).parts,
                'Unsafe or duplicate frozen path')
        seen.add(label)
        require(path.is_file() and path.resolve().is_relative_to(root.resolve()) and not path.is_symlink(), 'Missing or aliased frozen input')
        require(path.stat().st_size == row['bytes'] and sha(path) == row['sha256'], 'Frozen input changed: ' + label)


def prepare_runtime(root,code,plan,stop_epoch):
    sys.path[:0]=[str(code/'runtime'),str(code/'runtime/harness'),str(code/'cal')]
    from runtime_api import install_and_qualify
    inventory(code,load(code/'freeze.json'))
    evidence=load(code/'plan/probe-audit.json')
    require(evidence['probe_verdict']=='PASS' and len(evidence['requests'])==6 and
            all(row['probe_verdict']=='PASS' for row in evidence['requests']) and
            sha(code/'plan/probe-audit.json')==plan['probe_audit_sha256'],'Probe missing')
    return install_and_qualify(root,code,plan,stop_epoch)


def run_client(root, code, inputs, pool, cpus, manifest, output, stop_epoch, timeout, client_action='run-profile'):
    from pool import affinity_command
    require(client_action in ('run','run-profile'),'Unknown frozen client action')
    drain = load(manifest).get('recommended_drain_s',30)
    command = [sys.executable, '-B', str(code / 'runtime/harness/client_v2.py'), client_action,
               '--inputs', str(inputs), '--manifest', str(manifest),
               '--endpoint', f'http://127.0.0.1:{pool.port}/v1/chat/completions',
               '--output', str(output), '--deployment-id', pool.deployment_id,
               '--drain', str(drain), '--deadline-utc', datetime.fromtimestamp(stop_epoch, timezone.utc).isoformat(),
               '--last-dispatch-utc', datetime.fromtimestamp(stop_epoch-drain, timezone.utc).isoformat(),
               '--cpu-affinity', ','.join(map(str, cpus['client_logical_ids']))]
    invoke(affinity_command(code / 'runtime', command, cpus['client_logical_ids']), output.parent / (output.name+'-client.log'), timeout)
    run=load(output/'run.json')
    require(run.get('status')=='completed' and not run.get('worker_exception_types'), 'Client did not complete its declared clock')
    expected=load(manifest)
    for key in ('duration_s','primary_start_s','primary_end_s','arrival_policy','max_inflight'):
        require(run.get(key)==expected.get(key), 'Actual client protocol differs: '+key)
    return run


def main():
    parser=argparse.ArgumentParser(__doc__);parser.add_argument('--root',type=Path,required=True);parser.add_argument('--code',type=Path,required=True)
    args=parser.parse_args();root=args.root.resolve();code=args.code.resolve()
    plan=load(code/'plan/protocol.json');allocation=load(root/'allocation.json')
    require(plan['module'] == 'IV25','Unknown frozen module')
    stop=min(epoch(plan['hard_stop_utc']),epoch(allocation['allocation_ends_utc']))-90
    require(not (root/'progress.json').exists(),'Fresh attempts only; do not overwrite an old run')
    def interrupted(*_):raise KeyboardInterrupt('task_stop_signal')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    completed=[]
    try:
        progress(root,'preflight')
        qualification=prepare_runtime(root,code,plan,min(stop,time.time()+360))
        os.sched_setaffinity(0,qualification['cpu_policy']['server_logical_ids'])
        from stage_runner import run_stage
        completed=run_stage(root,code,plan,qualification,stop,completed,sys.modules[__name__])
        dump(root/'controller-final.json',{'execution':'completed','completed':completed,'scientific_verdict':'INCONCLUSIVE',
             'scope':plan['module']+' execution closure; not a performance verdict'})
        progress(root,'completed',completed=completed)
    except BaseException as error:
        dump(root/'controller-final.json',{'execution':'failed_or_incomplete','completed':completed,'error_category':type(error).__name__,
             'message':str(error),'scientific_verdict':'INCONCLUSIVE','retain_all_failures_and_costs':True})
        progress(root,'failed_or_incomplete',completed=completed,error_category=type(error).__name__)
        raise


if __name__=='__main__':main()


