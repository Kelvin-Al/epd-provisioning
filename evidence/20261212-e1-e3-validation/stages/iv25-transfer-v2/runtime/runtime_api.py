"""Callable source/runtime prerequisite for the central four-GPU controller.

No Slurm, SSH, download, install, forecasts, arrivals or stage sequencing here.
"""
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.insert(0,str(HERE/'harness'))
from iv_contracts import MODEL,REV,SIF,require,label,encoded,validate_settings

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(8388608),b''):h.update(b)
    return h.hexdigest()
def load(path):return json.loads(Path(path).read_bytes())
def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(encoded(value)+b'\n')
def epoch(s):
    value=datetime.fromisoformat(s.replace('Z','+00:00'));require(value.tzinfo is not None,'Timezone required');return value.timestamp()
def verify_inventory(root,manifest,expected):
    require(sha(root/'package-manifest.json')==expected,'External runtime package pin mismatch')
    seen=set()
    for row in manifest['files']:
        name=label(row['path']);require(str(name) not in seen,'Duplicate runtime file');seen.add(str(name));p=root/name
        require(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root),'Unsafe runtime file')
        require(p.stat().st_size==row['bytes'] and sha(p)==row['sha256'],'Frozen runtime file changed')
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.name!='package-manifest.json'}
    require(actual==seen,'Unlisted/missing runtime source')

def install_and_qualify(root,code,plan,stop_epoch):
    root,code=Path(root).resolve(),Path(code).resolve();runtime_code=code/'runtime'
    require(HERE==runtime_code.resolve(),'Import runtime API from actual CODE/runtime')
    require(type(stop_epoch) in (int,float) and math.isfinite(stop_epoch) and stop_epoch>time.time(),'Invalid explicit execution stop')
    spec=plan['runtime'];validate_settings(plan['settings'])
    verify_inventory(runtime_code,load(runtime_code/'package-manifest.json'),spec['package_manifest_sha256'])
    attestation=code/label(spec.get('probe_attestation_file','plan/iv25-probe-pass.json'))
    require(sha(attestation)==spec['probe_attestation_sha256'],'Probe approval pin differs')
    from probe_attestation import verify as verify_probe
    probe=verify_probe(code,load(attestation))
    allocation=load(root/'allocation.json')
    require(allocation.get('gpu_count')==4 and allocation.get('CPU_count')==32 and str(allocation['job_id'])==os.environ.get('SLURM_JOB_ID'),'Actual fourGPU/32logical owned allocation required')
    begin,end=epoch(allocation['allocation_started_utc']),epoch(allocation['allocation_ends_utc'])
    require(begin<=time.time()<stop_epoch<=end,'Execution deadline outside actual allocation')
    if plan.get('hard_stop_utc'):require(stop_epoch<=epoch(plan['hard_stop_utc']),'Execution stop exceeds owner deadline')
    require((root/'container.sha256').read_text().strip()==SIF,'Central fresh SIF hash record differs')
    seconds=spec.get('preflight_seconds',300)
    require(type(seconds) in (int,float) and math.isfinite(seconds) and seconds>0,'Invalid finite preflight cap')
    deadline=min(time.monotonic()+seconds,time.monotonic()+stop_epoch-time.time())
    qdir=root/'qualification';qdir.mkdir(parents=True,exist_ok=True)
    require(not (qdir/'runtime.json').exists(),'No qualification overwrite')
    import pool as active_pool
    require(Path(active_pool.__file__).resolve()==(runtime_code/'harness/pool.py').resolve(),'Stale/foreign Pool module imported')
    cpus=active_pool.cpu_partition(os.sched_getaffinity(0))
    visible=os.environ.get('CUDA_VISIBLE_DEVICES','').split(',');require(len(visible)==4 and all(visible),'Exactly four visible allocated GPUs')
    hardware=subprocess.run(['nvidia-smi','--id='+','.join(visible),'--query-gpu=name','--format=csv,noheader'],capture_output=True,text=True,timeout=min(5,max(.01,deadline-time.monotonic())))
    names=hardware.stdout.strip().splitlines();require(hardware.returncode==0 and len(names)==4 and all('H800' in n for n in names),'Actual fourH800 verification failed')
    manifest_file=code/'plan/iv25-model-manifest.json';review_file=code/'plan/iv25-static-review.json'
    require(sha(manifest_file)==spec['model_manifest_sha256'] and sha(review_file)==spec['model_review_sha256'],'External model/review pin differs')
    model_dir=Path(os.environ.get('IV_TRANSFER_MODEL_DIR',str(Path(os.environ['EPD_HF_CACHE'])/'hub/models--OpenGVLab--InternVL2_5-8B/snapshots'/REV))).resolve()
    from model_verify import verify_model
    qualified_model=verify_model(model_dir,load(manifest_file),load(review_file),deadline)
    require(hasattr(os,'ST_RDONLY') and bool(os.statvfs(model_dir).f_flag & os.ST_RDONLY),'Model snapshot must remain read-only mounted')
    import runtime_adapter as active_adapter
    require(Path(active_adapter.__file__).resolve()==(runtime_code/'harness/runtime_adapter.py').resolve(),'Stale/foreign runtime adapter imported')
    package=root/'runtime/selection/vllm'
    manifest=active_adapter.install(runtime_code/'source/capture',Path(os.environ['EPD_BASE_PACKAGE']),package,runtime_code/'harness/runtime_hook.py')
    from sp_launch_verified import verified_path
    os.environ.update(PYTHONPATH=os.pathsep.join([verified_path(),str(package.parent),str(runtime_code/'harness')]),IV_TRANSFER_MODEL_DIR=str(model_dir),IV_TRANSFER_RUNTIME_VLLM=str(package),HF_HOME=str(root/'hf-owned'),HF_MODULES_CACHE=str(root/'hf-modules'),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1')
    resolved=subprocess.run([sys.executable,'-B',str(runtime_code/'check_modules.py'),'--runtime',str(package),'--manifest',str(package.parent/'selection-patch-manifest.json'),'--output',str(qdir/'module-resolution.json')],capture_output=True,cwd=root,timeout=max(.01,deadline-time.monotonic()))
    with (qdir/'module-resolution.log').open('xb') as f:f.write(resolved.stdout+resolved.stderr)
    require(resolved.returncode==0 and time.monotonic()<deadline,'Runtime preflight/module resolution failed or timed out')
    environment={'SIF_sha256':SIF,'model':MODEL,'revision':REV,'model_manifest_sha256':sha(manifest_file),'model_review_sha256':sha(review_file),'GPU_count':4,'GPU_class':'H800','cpu_policy':cpus,'actual_versions':load(qdir/'module-resolution.json').get('runtime_versions'),'base_leaf_count':manifest['base_leaf_count'],'source_verification_scope':'Host fresh wholeSIF hash; independently full merged native leaf/source pins; exact local model bytes/staticreview; actual packages/module origins. No request/gain/quality qualification.'}
    dump(qdir/'environment.json',environment)
    result={'audit_verdict':'PASS','scope':'Fresh source/runtime capability only; every actual native/request/cache chain remains independently audited','cpu_policy':cpus,'model_revision':REV,'model':MODEL,'environment_sha256':sha(qdir/'environment.json'),'runtime_manifest_sha256':sha(package.parent/'selection-patch-manifest.json'),'runtime_manifest_relative':(package.parent/'selection-patch-manifest.json').relative_to(root).as_posix(),'hook_sha256':manifest['runtime_hook_sha256'],'module_resolution_sha256':sha(qdir/'module-resolution.json'),'expected_native_model_source_sha256':sha(package/'model_executor/models/internvl.py'),'runtime_package_manifest_sha256':spec['package_manifest_sha256'],'probe_attestation_sha256':spec['probe_attestation_sha256'],'probe_prerequisite':{'job_id':probe['job_id'],'source_freeze_sha256':probe['source_freeze_sha256'],'probe_verdict':'PASS'},'qualified_model':qualified_model,'scientific_verdict':'INCONCLUSIVE'}
    dump(qdir/'runtime.json',result);result['record_sha256']=sha(qdir/'runtime.json')
    os.sched_setaffinity(0,cpus['server_logical_ids'])
    return result
