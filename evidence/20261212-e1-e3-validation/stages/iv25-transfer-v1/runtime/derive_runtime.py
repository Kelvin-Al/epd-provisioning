"""Local-only derivation from the frozen probe; never imports a model/runtime."""
import argparse
import ast
import hashlib
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
PROBE_FREEZE='a4a4579fe1579fb3ed458b1b7a96dab550838b7b6685d14babb2b8a1bd990648'
E3_FREEZE='adc276c6ddc27f2afb0001b8ce3884c4b31008e193ec0844285f68f136ac2fb7'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def require(ok,message):
    if not ok:raise ValueError(message)
def put(path,raw):
    path.parent.mkdir(parents=True,exist_ok=True)
    raw=raw.encode() if isinstance(raw,str) else raw
    if path.exists():require(not path.is_symlink() and path.read_bytes()==raw,'Changed derived source already exists:'+path.name);return
    with path.open('xb') as f:f.write(raw)
def replace(s,before,after):
    require(s.count(before)==1,'Source context differs:'+repr(before));return s.replace(before,after,1)

def derive(probe,e3):
    require(sha(probe/'freeze.json')==PROBE_FREEZE and sha(e3/'freeze.json')==E3_FREEZE,'Wrong immutable parents')
    for folder in (probe,e3):
        index={r['path']:r for r in json.loads((folder/'freeze.json').read_bytes())['files']}
        required=list(index) if folder==probe else ['patch/harness/client_v2.py','patch/harness/wire_v2.py']
        for rel in required:
            p=folder/rel;row=index[rel]
            require(p.is_file() and not p.is_symlink() and p.stat().st_size==row['bytes'] and sha(p)==row['sha256'],'Immutable source differs:'+rel)
    p=probe/'probe'
    for f in (p/'source').rglob('*'):
        if f.is_file():put(HERE/'source'/f.relative_to(p/'source'),f.read_bytes())
    for name in ('pool.py','runtime_adapter.py','runtime_hook.py'):
        put(HERE/'vendor'/name,(p/'vendor'/name).read_bytes())
    for name in ('ownership.py','exec_affinity.py','cache_cleanup.py','proxy_observer.py','internvl_epd_contract.py'):
        put(HERE/'harness'/name,(p/'harness'/name).read_bytes())
    for name in ('client_v2.py','wire_v2.py'):
        put(HERE/'harness'/name,(e3/'patch/harness'/name).read_bytes())
    put(HERE/'harness/legacy_runtime_adapter.py',(p/'vendor/runtime_adapter.py').read_bytes())
    put(HERE/'harness/native_internvl.py',(p/'harness/native_internvl_stage0.py').read_bytes())
    hook=(p/'vendor/runtime_hook.py').read_bytes().decode()
    hook=replace(hook,'        key = canonical(raw_id)\n        gate = clone_gate(config)\n',
        '        key = canonical(raw_id)\n        if config["role"] == "pd":\n            internvl_PD_request(request, key)\n        gate = clone_gate(config)\n')
    hook=replace(hook,'            if encoder and config["mode"] == "on" and config.get("calibration_only"):\n','            if encoder and config["mode"] == "on":\n')
    hook=replace(hook,'        if state() is None:\n            return function(*args, **kwargs)\n        work_id = f"{os.getpid()}-{next(_work_ids)}"\n',
        '        if state() is None:\n            return function(*args, **kwargs)\n        internvl_resolved_scheduler(args[0])\n        work_id = f"{os.getpid()}-{next(_work_ids)}"\n')
    hook+='\n\n'+(HERE/'hook_extension.py').read_text()
    compile(hook,'main-hook','exec');put(HERE/'harness/runtime_hook.py',hook)
    pool=(p/'vendor/pool.py').read_bytes().decode()
    pool=replace(pool,'CONFIGS = {"e1m1": (1, 3, 1), "e1m4": (1, 3, 4), "e2m1": (2, 2, 1), "e2m4": (2, 2, 4), "e3m4": (3, 1, 4)}','CONFIGS = {"e1m4": (1, 3, 4), "e2m4": (2, 2, 4), "e3m4": (3, 1, 4)}')
    pool=replace(pool,'        self.settings, self.cpu_policy = settings, cpu_policy\n','        from iv_contracts import validate_settings\n        validate_settings(settings)\n        self.settings, self.cpu_policy = settings, cpu_policy\n')
    pool=replace(pool,'encoder_max_seqs not in (1, 4)','encoder_max_seqs != 1')
    pool=replace(pool,"model_default_mm = model == 'Qwen/Qwen3.5-9B' and mm == {}","model_default_mm = model == 'OpenGVLab/InternVL2_5-8B' and mm == {}")
    pool=replace(pool,'["vllm", "serve", self.settings["model"]','[sys.executable, "-m", "vllm.entrypoints.cli.main", "serve", os.environ["IV_TRANSFER_MODEL_DIR"]')
    pool=replace(pool,'"--mm-processor-kwargs", json.dumps(self.settings["mm_processor_kwargs"])]','"--mm-processor-kwargs", json.dumps(self.settings["mm_processor_kwargs"]), "--trust-remote-code", "--dtype", "bfloat16", "--served-model-name", self.settings["model"]]')
    pool=replace(pool,'"media_pool_per_encoder": self.media, "encoder_max_seqs": self.encoder_max_seqs, "mode": mode,','"media_pool_per_encoder": self.media, "encoder_max_seqs": self.encoder_max_seqs, "pd_max_num_seqs": 128, "mode": mode,')
    pool=replace(pool,'"mode": config["mode"], "native_profile_enabled": config["native_profile_enabled"],','"mode": config["mode"], "native_profile_enabled": config["native_profile_enabled"], "resolved_max_num_seqs": self.encoder_max_seqs if encoder else 128,')
    pool=replace(pool,'stdout=log, stderr=subprocess.STDOUT, start_new_session=True)','stdout=log, stderr=subprocess.STDOUT, start_new_session=True, cwd=self.root)')
    pool=replace(pool,'            ready = []\n            api_pids, worker_pids = set(), set()\n','            ready = []\n            scheduler_rows = []\n            api_pids, worker_pids = set(), set()\n')
    pool=replace(pool,'                        ready.append(row)\n','                        ready.append(row)\n                    if row.get("event") == "internvl_scheduler_config":\n                        scheduler_rows.append(row)\n')
    pool=replace(pool,'            role_rows.append({**role, "observed_pids":',
        '            expected_max = self.encoder_max_seqs if role["role"] == "encoder" else 128\n            if not scheduler_rows or any(row.get("resolved_max_num_seqs") != expected_max or row.get("pid") not in {r["pid"] for r in ready} for row in scheduler_rows):\n                raise ValueError("Actual worker scheduler max_num_seqs missing or mismatched")\n            role_rows.append({**role, "observed_pids":')
    compile(pool,'main-pool','exec');put(HERE/'harness/pool.py',pool)
    put(HERE/'check_modules.py',(p/'check_modules.py').read_bytes())
    original=(p/'iv_probe.py').read_text();tree=ast.parse(original)
    functions=[ast.get_source_segment(original,n) for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('hash_file','load','epoch','verify_model')]
    require(len(functions)==4,'Frozen probe model verifier API changed')
    model='"""Exact inert model verifier extracted from frozen probe; no model imports."""\nimport hashlib,json,time\nfrom pathlib import Path\nfrom datetime import datetime\nfrom iv_contracts import MODEL,REV,require,label\n\n'+'\n\n'.join(functions)+'\n'
    put(HERE/'model_verify.py',model)
    manifest={'kind':'four_GPU_InternVL_runtime_derivation','probe_freeze_sha256':PROBE_FREEZE,'probe_package_manifest_sha256':sha(p/'package-manifest.json'),'E3_freeze_sha256':E3_FREEZE,'native_model_source_sha256':sha(HERE/'harness/native_internvl.py'),'hook_source_sha256':sha(HERE/'harness/runtime_hook.py'),'pool_source_sha256':sha(HERE/'harness/pool.py'),'old_client_source_sha256':sha(HERE/'harness/client_v2.py'),'scientific_verdict':'INCONCLUSIVE'}
    put(HERE/'derivation.json',json.dumps(manifest,indent=2)+'\n');print(json.dumps(manifest))

if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('--probe-stage',type=Path,required=True);p.add_argument('--legacy-e3-code',type=Path,required=True);a=p.parse_args();derive(a.probe_stage,a.legacy_e3_code)
