"""Inside-container only. Central operator owns Slurm, timeout and accounting."""
import argparse
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from contracts import MODEL,REV,SIF,require,label,encoded,digest

HERE=Path(__file__).resolve().parent

def hash_file(path,deadline=None):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(8388608),b''):
            require(deadline is None or time.monotonic()<deadline,'Hash qualification deadline')
            h.update(chunk)
    return h.hexdigest()

def dump(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(encoded(value)+b'\n')

def load(path):return json.loads(Path(path).read_bytes())
def epoch(value):
    d=datetime.fromisoformat(value.replace('Z','+00:00'));require(d.tzinfo is not None,'Timezone required');return d.timestamp()

def verify_package(expected):
    path=HERE/'package-manifest.json';require(hash_file(path)==expected,'External package pin mismatch')
    inv=load(path);seen=set()
    for row in inv['files']:
        rel=label(row['path']);require(str(rel) not in seen,'Duplicate package path');seen.add(str(rel))
        p=HERE/rel;require(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(HERE),'Unsafe package leaf')
        require(p.stat().st_size==row['bytes'] and hash_file(p)==row['sha256'],'Frozen package leaf mismatch')
    # No importable extra file can be introduced outside the frozen inventory.
    actual={p.relative_to(HERE).as_posix() for p in HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.name!='package-manifest.json'}
    require(actual==seen,'Extra/missing package file')
    return inv

def verify_model(directory,manifest,review,deadline):
    require(manifest.get('model')==MODEL and manifest.get('rev')==REV and manifest.get('verified') is True,'Wrong model manifest')
    require(review.get('model')==MODEL and review.get('rev')==REV and review.get('audit_verdict')=='PASS' and review.get('allow_trust_remote_code') is True and review.get('unresolved_blockers')==[],'Unreviewed custom model code')
    reviewed={r['file']:r for r in review['reviewed_files']};seen=set()
    for row in manifest['rows']:
        rel=label(row['file']);require(str(rel) not in seen,'Duplicate model member');seen.add(str(rel));p=directory/rel
        require(p.is_file(),'Missing model member')
        if p.is_symlink():
            # HF's standard snapshot->same-repository blob indirection only.
            blob=(directory.parent.parent/'blobs').resolve()
            require(p.resolve().is_relative_to(blob) and not p.resolve().is_symlink(),'Model symlink escaped dedicated HF repository')
        require(p.stat().st_size==row['bytes'] and hash_file(p,deadline)==row['sha256'],'Model bytes differ')
        if p.suffix in ('.py','.json'):
            require(row['file'] in reviewed and reviewed[row['file']]['sha256']==row['sha256'] and reviewed[row['file']]['bytes']==row['bytes'],'Custom/config source not reviewed')
    actual={p.relative_to(directory).as_posix() for p in directory.rglob('*') if p.is_file()}
    require(actual==seen,'Unlisted model snapshot member')
    require(sum(name.endswith('.safetensors') for name in seen)==4 and 'tokenizer.model' in seen,'Complete four-shard/tokenizer snapshot required')
    from internvl_epd_contract import validate_model_config
    config=validate_model_config(load(directory/'config.json'),MODEL,REV)
    return {'file_count':len(seen),'config':config,'reviewed_custom_source_count':len(reviewed)}

def run(a):
    require(not a.output.exists() and not a.output.is_symlink(),'Fresh output only')
    output=a.output.resolve();require(not output.is_relative_to(HERE) and not HERE.is_relative_to(output),'Output must be disjoint from frozen package')
    output.mkdir(parents=True,exist_ok=False)
    final={'execution':'failed_or_incomplete','scientific_verdict':'INCONCLUSIVE','retain_all_failures_and_costs':True}
    def stop(*_):raise KeyboardInterrupt('central_or_deadline_stop')
    signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
    try:
        verify_package(a.package_manifest_sha256)
        allocation=load(a.allocation_record)
        require(type(allocation.get('job_id')) is int and str(allocation['job_id'])==os.environ.get('SLURM_JOB_ID'),'Actual owned Slurm allocation ID required')
        require(allocation.get('gpu_count')==2 and allocation.get('CPU_count')==16 and allocation.get('time_limit_seconds')==900,'Require central2GPU/16logical/900s allocation')
        start,end=epoch(allocation['allocation_started_utc']),epoch(allocation['allocation_ends_utc'])
        require(0<end-start<=900 and start<=time.time()<end,'Invalid actual allocation interval')
        declared=epoch(a.deadline_utc);require(declared<=end,'Explicit deadline beyond actual allocation')
        deadline=min(declared,end);science_end=time.monotonic()+deadline-time.time()-90
        require(science_end>time.monotonic(),'No bounded science/cleanup interval remains')
        preflight_end=min(time.monotonic()+150,science_end)
        require(a.container_sha256_record.read_text().strip()==SIF,'Central fresh whole-SIF hash record differs')
        require(hash_file(a.model_manifest)==a.model_manifest_sha256 and hash_file(a.model_review)==a.model_review_sha256,'External model/review pin mismatch')
        sys.path.insert(0,str(HERE/'harness'))
        manifest,review=load(a.model_manifest),load(a.model_review)
        qualified_model=verify_model(a.model_dir.resolve(),manifest,review,preflight_end)
        require(hasattr(os,'ST_RDONLY') and bool(os.statvfs(a.model_dir).f_flag & os.ST_RDONLY),'Model snapshot must be read-only bind-mounted')
        from pool import Pool,cpu_partition
        from ownership import process_identity
        import runtime_adapter
        cpus=cpu_partition(os.sched_getaffinity(0))
        visible=os.environ.get('CUDA_VISIBLE_DEVICES','').split(',');require(len(visible)==2 and all(visible),'Exactly2allocated visible devices')
        hardware=subprocess.run(['nvidia-smi','--id='+','.join(visible),'--query-gpu=name','--format=csv,noheader'],capture_output=True,text=True,timeout=min(5,max(.01,preflight_end-time.monotonic())))
        names=hardware.stdout.strip().splitlines();require(hardware.returncode==0 and len(names)==2 and all('H800' in n for n in names),'Actual2H800 qualification failed')
        runtime=output/'runtime/vllm';runtime.parent.mkdir()
        patch=runtime_adapter.install(HERE/'source/capture',a.runtime_base,runtime,HERE/'harness/runtime_hook.py')
        native=runtime/'model_executor/models/internvl.py'
        require(hash_file(native)=='32aca0116ece9f898fbaec139872b5ea469e8099f7d6d215f6ac7d269ad63631','Actual base InternVL source differs')
        native.unlink();native.write_bytes((HERE/'harness/native_internvl_stage0.py').read_bytes())
        patch['files'].append({'path':'vllm/model_executor/models/internvl.py','sha256':hash_file(native),'bytes':native.stat().st_size})
        dump(output/'runtime/stage0-patch-manifest.json',patch)
        require(time.monotonic()<preflight_end,'Preflight cap exceeded')
        q={'audit_verdict':'PASS','scope':'Fresh source/bytes/topology prerequisite; real request gates audited afterclosure','SIF_sha256':SIF,'SIF_identity_source':'Central host pre-exec whole-file hash record; this controller separately verifies all native base leaves','host_SIF_record_sha256':hash_file(a.container_sha256_record),'model':MODEL,'revision':REV,'model_manifest_sha256':a.model_manifest_sha256,'model_review_sha256':a.model_review_sha256,'qualified_model':qualified_model,'cpu_policy':cpus,'GPU_count':2,'GPU_class':'H800','allocation_sha256':hash_file(a.allocation_record),'package_manifest_sha256':a.package_manifest_sha256,'runtime_patch_manifest_sha256':hash_file(output/'runtime/stage0-patch-manifest.json'),'expected_native_model_source_sha256':hash_file(native),'scientific_verdict':'INCONCLUSIVE'}
        for name,path in [('model-manifest.json',a.model_manifest),('model-review.json',a.model_review),('allocation-record.json',a.allocation_record)]:
            with (output/name).open('xb') as f:f.write(path.read_bytes())
        with (output/'container.sha256').open('xb') as f:f.write(a.container_sha256_record.read_bytes())
        from sp_launch_verified import verified_path
        os.environ.update(PYTHONPATH=os.pathsep.join([verified_path(),str(runtime.parent),str(HERE/'harness')]),IV_STAGE0_MODEL_DIR=str(a.model_dir.resolve()),HF_HOME=str(output/'hf-owned'),HF_MODULES_CACHE=str(output/'hf-modules'),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',PYTHONUNBUFFERED='1')
        os.chdir(output)
        resolution=subprocess.run([sys.executable,'-B',str(HERE/'check_modules.py'),'--runtime',str(runtime),'--manifest',str(output/'runtime/stage0-patch-manifest.json'),'--output',str(output/'module-resolution.json')],capture_output=True,timeout=max(.01,preflight_end-time.monotonic()))
        with (output/'module-resolution.log').open('xb') as f:f.write(resolution.stdout+resolution.stderr)
        require(resolution.returncode==0 and time.monotonic()<preflight_end,'Fresh runtime module resolution failed or preflight clock exceeded')
        q['module_resolution_sha256']=hash_file(output/'module-resolution.json')
        dump(output/'qualification.json',q);q['record_sha256']=hash_file(output/'qualification.json')
        os.sched_setaffinity(0,cpus['server_logical_ids'])
        settings={'model':MODEL,'revision':REV,'kv_bytes':None,'chunk_tokens':4096,'max_model_len':8192,'mm_processor_kwargs':{},'pd_gpu_memory_utilization':.85}
        setup_end=min(time.monotonic()+480,science_end-150)
        require(setup_end>time.monotonic(),'Full probe interval no longer fits afterqualification')
        arm_end=time.monotonic()+deadline-time.time()-30
        with Pool(output/'deployment',output,HERE,'iv1e1pd','InternVL-stage0',settings,cpus,setup_end,arm_end,mode='on',role_modes={'encoder':'on','pd':'off'},native_profile_roles={'encoder':'on','pd':'off'},calibration_only=True,base_port=a.port,encoder_max_seqs=1) as pool:
            cmd=[sys.executable,'-B',str(HERE/'harness/exec_affinity.py'),'--cpus',','.join(map(str,cpus['client_logical_ids'])),'--',sys.executable,'-B',str(HERE/'client.py'),'--package',str(HERE),'--output',str(output/'client'),'--endpoint',f'http://127.0.0.1:{a.port}/v1/chat/completions','--deadline-utc',datetime.fromtimestamp(deadline-120,timezone.utc).isoformat(),'--phase-seconds','120']
            with (output/'client.log').open('xb') as log:
                child=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            pool.known[child.pid]=process_identity(child.pid)['starttime'];pool.collect_owned()
            until=min(time.monotonic()+125,science_end-30)
            while child.poll() is None:
                pool.healthy();require(time.monotonic()<until,'Fixed probe process timeout');time.sleep(.1)
            require(child.returncode==0,'Probe client failure')
            pool.drain(min(time.monotonic()+30,science_end),'stage0')
            pool.source_qualification(HERE/'client.py',q)
        from audit import audit
        result=audit(output,HERE)
        dump(output/'audit.json',result)
        final.update(execution='completed',probe_verdict=result['probe_verdict'],audit_sha256=hash_file(output/'audit.json'))
    except BaseException as error:
        final.update(error_category=type(error).__name__,error=str(error))
        raise
    finally:
        dump(output/'controller-final.json',final)

if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__)
    for name in ('runtime-base','model-dir','model-manifest','model-review','allocation-record','container-sha256-record','output'):p.add_argument('--'+name,type=Path,required=True)
    for name in ('package-manifest-sha256','model-manifest-sha256','model-review-sha256','deadline-utc'):p.add_argument('--'+name,required=True)
    p.add_argument('--port',type=int,default=24900)
    run(p.parse_args())
