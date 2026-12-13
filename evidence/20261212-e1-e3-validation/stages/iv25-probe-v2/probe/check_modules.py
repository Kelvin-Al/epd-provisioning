"""Fresh CPU import-resolution check, inside the exact container before serving."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

def verify(package,manifest,resolver=importlib.util.find_spec):
    rows=[]
    for row in manifest['files']:
        rel=Path(row['path']).relative_to('vllm');name='vllm.'+'.'.join(rel.with_suffix('').parts)
        spec=resolver(name)
        if spec is None or spec.origin is None:raise ValueError('Patched module unresolved:'+name)
        actual=Path(spec.origin)
        if actual.resolve()!=(package/rel).resolve() or hashlib.sha256(actual.read_bytes()).hexdigest()!=row['sha256']:
            raise ValueError('Patched module origin/SHA differs:'+name)
        rows.append({'module':name,'sha256':row['sha256'],'resolved_in_new_task_package':True})
    return {'all_verified':True,'modules':rows,'scope':'Import resolution only, no model load/tokenizer/physical-forward qualification','scientific_verdict':'INCONCLUSIVE'}

if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('--runtime',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    result=verify(a.runtime,json.loads(a.manifest.read_bytes()))
    import torch
    import vllm
    import transformers
    from sp_launch_verified import confirm
    result['sentencepiece']=confirm()
    result['runtime_versions']={'torch':torch.__version__,'vllm':vllm.__version__,
                                'torch_CUDA_runtime':torch.version.cuda,'transformers':transformers.__version__,
                                'scope':'Actual imported container packages before server load; no CUDA work performed by this check'}
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2)
