"""Qualify actual bytes, clone an immutable runtime and freeze generated diagnostic inputs."""
import argparse,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,required=True); a=p.parse_args()
    root=a.root; code=root/'code'; prior=Path(os.environ['EPD_PRIOR_ROOT']); source=Path(os.environ['EPD_SOURCE'])
    result=root/'qualification'; result.mkdir(exist_ok=False)
    subprocess.run([sys.executable,str(code/'harness/qualify_environment.py'),'--output',str(result/'environment.json'),'--source',str(source)],check=True)
    actual=json.loads((result/'environment.json').read_text()); expected=json.loads((code/'qualification/expected-environment.json').read_text())
    for field in ('model_revision','model_manifest','source_manifest','torch','vllm','cuda_runtime'):
        if actual[field]!=expected[field]: raise ValueError('Qualification identity mismatch: '+field)
    if actual['gpu_count']!=4 or any('H800' not in g['name'] for g in actual['gpus']) or actual['cpu_affinity_count']!=32: raise ValueError('Allocation hardware mismatch')
    if (root/'container.sha256').read_text().strip()!='9f6352cf8220b8caafa06c48dd88e649d9fb11112dcf7e1837e0f16dc22e4cb0': raise ValueError('SIF mismatch')
    runtime=root/'runtime'; runtime.mkdir(exist_ok=False)
    subprocess.run(['cp','-a',str(prior/'runtime/serving'),str(runtime/'native')],check=True)
    # Preserve regular override bytes and symlink target semantics separately.
    manifest=[]
    for path in sorted((runtime/'native/vllm').rglob('*')):
        if '__pycache__' in path.parts or path.suffix=='.pyc': continue
        if path.is_symlink(): manifest.append({'path':path.relative_to(runtime/'native').as_posix(),'kind':'symlink','link_target_sha256':hashlib.sha256(os.readlink(path).encode()).hexdigest()})
        elif path.is_file() and '__pycache__' not in path.parts: manifest.append({'path':path.relative_to(runtime/'native').as_posix(),'kind':'regular','sha256':sha(path),'bytes':path.stat().st_size})
    (result/'native-overlay-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    expected_manifest=json.loads((code/'qualification/serving-overlay-manifest.json').read_text())
    observed={}
    for row in manifest:
        name=Path(row['path']).relative_to('vllm').as_posix()
        observed[name]=({'kind':'container_symlink','link_target_sha256':row['link_target_sha256']} if row['kind']=='symlink' else {'kind':'overlay_file','sha256':row['sha256'],'bytes':row['bytes']})
    expected={row['path']:{k:v for k,v in row.items() if k!='path'} for row in expected_manifest['files']}
    if observed!=expected: raise ValueError('Full native package leaf manifest differs from frozen actual runtime')
    # Manifest layout is versioned upstream. Match each copied regular override to captured actual bytes.
    captured=code/'source/runtime-overlay'
    for path in captured.rglob('*.py'):
        if sha(path)!=sha(runtime/'native/vllm'/path.relative_to(captured)): raise ValueError('Copied override mismatch')
    subprocess.run([sys.executable,str(code/'hook_implementation/install.py'),'--source',str(runtime/'native/vllm'),'--output',str(runtime/'mechanism/vllm')],check=True)
    subprocess.run([sys.executable,str(code/'harness/client.py'),'prepare','--output',str(root/'inputs')],check=True)
    (result/'input-manifest.sha256').write_text(sha(root/'inputs/manifest.json')+'\n')
    versions=subprocess.run([sys.executable,'-c','import importlib.metadata,json;print(json.dumps({x:importlib.metadata.version(x) for x in ("numpy","Pillow","aiohttp","vllm","torch")}))'],capture_output=True,text=True,check=True)
    (result/'dependencies.json').write_text(versions.stdout)
    print('Runtime and inputs freshly qualified; no candidate service run started.',flush=True)
if __name__=='__main__': main()
