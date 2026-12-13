"""New isolated transfer overlay; unchanged native compute plus light IV proof."""
import hashlib
import json
import os
from pathlib import Path
import legacy_runtime_adapter as legacy

SIF_SHA256=legacy.SIF_SHA256
NATIVE_PARENT='32aca0116ece9f898fbaec139872b5ea469e8099f7d6d215f6ac7d269ad63631'
sha=legacy.sha
verify_base=legacy.verify_base
verify_captures=legacy.verify_captures

def patches(capture,hook):
    output,verified=legacy.patches(capture,hook)
    name='distributed/ec_transfer/ec_connector/example_connector.py'
    text=output[name]
    text=legacy.replace_once(text,'            selection.cache_event("cache_load", mm_data.mm_hash, filename)\n',
        '            selection.internvl_cache_shape("cache_load", mm_data.mm_hash, ec_cache)\n            selection.cache_event("cache_load", mm_data.mm_hash, filename)\n')
    text=legacy.replace_once(text,'        selection.cache_event("cache_save", mm_hash, filename)\n',
        '        selection.internvl_cache_shape("cache_save", mm_hash, ec_cache)\n        selection.cache_event("cache_save", mm_hash, filename)\n')
    output[name]=text
    output['model_executor/models/internvl.py']=Path(__file__).with_name('native_internvl.py').read_bytes().decode()
    for name,text in output.items():compile(text,name,'exec')
    return output,verified

def install(capture,base_package,output,hook=None):
    capture,base_package,output=map(lambda p:Path(p).resolve(),(capture,base_package,output))
    hook=Path(hook) if hook else Path(__file__).with_name('runtime_hook.py')
    if output.exists() or output.is_relative_to(base_package) or base_package.is_relative_to(output):raise ValueError('Fresh independent runtime required')
    count=verify_base(base_package,capture/'serving-overlay-manifest.json')
    if sha(base_package/'model_executor/models/internvl.py')!=NATIVE_PARENT:raise ValueError('Actual native InternVL parent differs')
    sources,verified=patches(capture,hook)
    verified.append({'path':'model_executor/models/internvl.py','sha256':NATIVE_PARENT,'origin':'exact_SIF_native_InternVL'})
    for row in verified:
        if sha(base_package/row['path'])!=row['sha256']:raise ValueError('Actual native source differs:'+row['path'])
    output.mkdir(parents=True)
    for p in base_package.rglob('*'):
        rel=p.relative_to(base_package)
        if '__pycache__' in rel.parts or p.suffix=='.pyc':continue
        target=output/rel
        if p.is_dir():
            if p.is_symlink():raise ValueError('Native directory alias forbidden')
            target.mkdir(exist_ok=True)
        else:
            target.parent.mkdir(parents=True,exist_ok=True);os.symlink(p,target)
    files=[]
    for name,text in sources.items():
        target=output/name
        if not target.parent.resolve().is_relative_to(output):raise ValueError('Overlay escaped task root')
        if target.exists() or target.is_symlink():target.unlink()
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(text.encode())
        files.append({'path':'vllm/'+name,'sha256':sha(target),'bytes':target.stat().st_size})
    manifest={'schema_version':1,'sif_sha256':SIF_SHA256,'base_leaf_count':count,'verified_sources':verified,'runtime_hook_sha256':sha(hook),'files':files,
        'scope':'Conditional fourGPU IV2.5B1 transfer; strictmetadata/tensor-shape proof. No extra embedding CPUcopy/header/hash on mainrequest path; original EC transfer cost remains.'}
    (output.parent/'selection-patch-manifest.json').write_bytes((json.dumps(manifest,indent=2)+'\n').encode())
    return manifest
