"""One allocation, six prespecified deployments, and a public prediction freeze fence."""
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


def prepare_runtime(root, code, plan, stop_epoch):
    from runtime_adapter import install, SIF_SHA256
    from pool import cpu_partition
    q = root / 'qualification'
    q.mkdir()
    inventory(code, load(code / 'freeze.json'))
    require((root / 'container.sha256').read_text().strip() == SIF_SHA256, 'SIF identity changed')
    cpus = cpu_partition(os.sched_getaffinity(0))
    invoke([sys.executable, '-B', str(code / 'patch/harness/collect_environment.py'), '--source', os.environ['EPD_SOURCE'],
            '--model-repository', plan['settings']['model'], '--model-revision', plan['settings']['revision'],
            '--output', str(q / 'environment.json')], q / 'environment.log', min(300, stop_epoch-time.time()))
    actual, expected = load(q / 'environment.json'), load(code / 'plan/expected-environment.json')
    for key in ('model_revision', 'model_manifest', 'source_manifest', 'torch', 'vllm', 'cuda_runtime'):
        require(actual[key] == expected[key], 'Actual runtime differs: ' + key)
    require(actual['gpu_count'] == 4 and actual['cpu_affinity_count'] == 32
            and all('H800' in x['name'] for x in actual['gpus']), 'GPU/CPU allocation differs')
    package = root / 'runtime/selection/vllm'
    manifest = install(Path(os.environ['EPD_CAPTURE_ROOT']), Path(os.environ['EPD_BASE_PACKAGE']),
                       package, code / 'patch/harness/runtime_hook.py')
    os.environ['PYTHONPATH'] = os.pathsep.join((str(package.parent), str(code / 'patch/harness'), str(code / 'validator')))
    # Resolve every patched module in a fresh process, before any server launch.
    check = """import hashlib,importlib.util,json,sys
from pathlib import Path
package=Path(sys.argv[1]);manifest=json.loads(Path(sys.argv[2]).read_bytes())
rows=[]
for row in manifest['files']:
 rel=Path(row['path']).relative_to('vllm');name='vllm.'+'.'.join(rel.with_suffix('').parts)
 spec=importlib.util.find_spec(name)
 if spec is None or spec.origin is None:raise ValueError('Patched module unresolved')
 actual=Path(spec.origin)
 if actual.resolve()!=(package/rel).resolve() or hashlib.sha256(actual.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('Wrong patched module resolution')
 rows.append({'module':name,'sha256':row['sha256'],'resolved_in_task_package':True})
Path(sys.argv[3]).write_text(json.dumps({'modules':rows,'all_verified':True},indent=2)+'\\n')
"""
    invoke([sys.executable, '-B', '-c', check, str(package), str(package.parent / 'selection-patch-manifest.json'),
            str(q / 'module-resolution.json')], q / 'module-resolution.log', min(120, stop_epoch-time.time()))
    result = {'audit_verdict': 'PASS', 'scope': 'Source/runtime capability only', 'cpu_policy': cpus,
              'model_revision': actual['model_revision'], 'environment_sha256': sha(q / 'environment.json'),
              'runtime_manifest_sha256': sha(package.parent / 'selection-patch-manifest.json'),
              'hook_sha256': manifest['runtime_hook_sha256'], 'module_resolution_sha256': sha(q / 'module-resolution.json')}
    dump(q / 'runtime.json', result)
    result['record_sha256'] = sha(q / 'runtime.json')
    return result


def run_client(root, code, inputs, pool, cpus, manifest, output, stop_epoch, timeout, client_action='run-profile'):
    from pool import affinity_command
    require(client_action in ('run','run-profile'),'Unknown frozen client action')
    command = [sys.executable, '-B', str(code / 'patch/harness/client_v2.py'), client_action,
               '--inputs', str(inputs), '--manifest', str(manifest),
               '--endpoint', f'http://127.0.0.1:{pool.port}/v1/chat/completions',
               '--output', str(output), '--deployment-id', pool.deployment_id,
               '--drain', '30', '--deadline-utc', datetime.fromtimestamp(stop_epoch, timezone.utc).isoformat(),
               '--last-dispatch-utc', datetime.fromtimestamp(stop_epoch-30, timezone.utc).isoformat(),
               '--cpu-affinity', ','.join(map(str, cpus['client_logical_ids']))]
    invoke(affinity_command(code / 'patch', command, cpus['client_logical_ids']), output.parent / (output.name+'-client.log'), timeout)
    run=load(output/'run.json')
    require(run.get('status')=='completed' and not run.get('worker_exception_types'), 'Client did not complete its declared clock')
    expected=load(manifest)
    for key in ('duration_s','primary_start_s','primary_end_s','arrival_policy','max_inflight'):
        require(run.get(key)==expected.get(key), 'Actual client protocol differs: '+key)
    return run


def run_e1(root,code,plan,qualification,scientific_stop,completed):
    from pool import Pool
    cpus=qualification['cpu_policy'];inputs=code/'e1/prepared'
    for index,spec in enumerate(plan['deployment_order']):
        remaining=len(plan['deployment_order'])-index
        require(time.time()+900*remaining<scientific_stop, 'Full remaining ABBA deployments no longer fit; no window shortening')
        progress(root,'deployment_start',deployment=spec['id'],native_mode=spec['native_mode'])
        start=time.monotonic();arm_end=min(start+900,start+scientific_stop-time.time())
        nonmeasurement=0.0
        base=deployment_base_port(int(load(root/'allocation.json')['job_id']),index)
        probe_deployment_ports(base)
        setup_started=time.monotonic()
        with Pool(root/spec['id'],root,code/'patch','e1m4','E1-N4-and-Cold-MMMU',plan['settings'],cpus,
                  min(start+240,arm_end-600),arm_end,mode='on',role_modes={'encoder':'on','pd':'off'},base_port=base,
                  encoder_max_seqs=1,native_profile_roles={'encoder':spec['native_mode'],'pd':'off'}) as pool:
            nonmeasurement+=time.monotonic()-setup_started
            for wi,workload in enumerate(('N4','cold_mmmu')):
                pair=inputs/'pairs'/('pair'+str(spec['pair']))/workload
                require(nonmeasurement<300, 'Shared nonmeasurement budget exhausted')
                output=pool.root/workload
                output.mkdir()
                before=time.monotonic()
                warm=run_client(root,code,inputs,pool,cpus,pair/'warm/manifest.json',output/'warm',
                                min(scientific_stop,time.time()+arm_end-time.monotonic()-60),min(30,300-nonmeasurement))
                require(warm['offered_count']==12 and warm['dispatch_count']==12,'Warm prefix incomplete')
                pool.drain(min(time.monotonic()+10,arm_end-600 if wi==0 else arm_end-300),'warm-'+workload)
                if wi==0:pool.source_qualification(code/'patch/harness/client_v2.py',qualification)
                nonmeasurement+=time.monotonic()-before
                reserve=30 if wi==0 else 0
                prep_left=300-nonmeasurement-reserve
                require(prep_left>0,'No client preparation budget remains')
                progress(root,'service_start',deployment=spec['id'],workload=workload,native_mode=spec['native_mode'])
                before=time.monotonic()
                run=run_client(root,code,inputs,pool,cpus,pair/'service/manifest.json',output/'service',
                               min(scientific_stop,time.time()+arm_end-time.monotonic()-60),
                               min(240+30+prep_left,arm_end-time.monotonic()-60))
                after=time.monotonic()
                require(run['end_mono_ns']>=run['start_mono_ns']+240*10**9,'Scientific clock was shortened')
                run_time=(run['end_mono_ns']-run['start_mono_ns'])/1e9
                nonmeasurement+=max(0,(after-before)-run_time)
                require(nonmeasurement<=300,'Shared preparation/warm/startup budget exceeded')
                drain_end=min(run['start_mono_ns']/1e9+270,arm_end-60)
                pool.drain(drain_end,'service-'+workload)
                require(all(p.poll() is None for p in pool.processes),'A server exited during the measured window')
                dump(output/'closed-window.json',{'client_run_sha256':sha(output/'service/run.json'),
                     'workload':workload,'pair':spec['pair'],'native_mode':spec['native_mode'],
                     'shared_nonmeasurement_seconds_so_far':nonmeasurement,'primary_seconds':180,
                     'scientific_verdict':'INCONCLUSIVE','scope':'Execution closure only; independent arithmetic/source/native validation follows off GPU'})
        status=load(pool.root/'status.json')
        require(status.get('allocated_gpus_idle') is True,
                'Inspect cleanup record; allocated GPUs must be observed idle')
        completed.append(spec['id'])
        progress(root,'deployment_complete',deployment=spec['id'],completed=completed)
    return completed


def main():
    parser=argparse.ArgumentParser(__doc__);parser.add_argument('--root',type=Path,required=True);parser.add_argument('--code',type=Path,required=True)
    args=parser.parse_args();root=args.root.resolve();code=args.code.resolve()
    plan=load(code/'plan/protocol.json');allocation=load(root/'allocation.json')
    require(plan['module'] in ('E1','E2','E3'),'Unknown frozen module')
    stop=min(epoch(plan['hard_stop_utc']),epoch(allocation['allocation_ends_utc']))-90
    require(not (root/'progress.json').exists(),'Fresh attempts only; do not overwrite an old run')
    def interrupted(*_):raise KeyboardInterrupt('task_stop_signal')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    completed=[]
    try:
        progress(root,'preflight')
        qualification=prepare_runtime(root,code,plan,min(stop,time.time()+300))
        os.sched_setaffinity(0,qualification['cpu_policy']['server_logical_ids'])
        if plan['module']=='E1':
            completed=run_e1(root,code,plan,qualification,stop,completed)
        else:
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


