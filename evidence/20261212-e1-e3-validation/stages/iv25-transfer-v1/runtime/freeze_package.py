"""Local inventory only; central source freeze externally pins this SHA."""
import hashlib
import json
from pathlib import Path
if __name__=='__main__':
    root=Path(__file__).resolve().parent;rows=[]
    for p in sorted(root.rglob('*')):
        if '__pycache__' in p.parts or p.name=='package-manifest.json':continue
        if p.is_symlink():raise ValueError('Source alias forbidden')
        if p.is_file():rows.append({'path':p.relative_to(root).as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    with (root/'package-manifest.json').open('x',encoding='utf-8',newline='\n') as f:json.dump({'schema_version':1,'kind':'InternVL_conditional_fourGPU_runtime_source_freeze','files':rows,'scientific_verdict':'INCONCLUSIVE'},f,indent=2);f.write('\n')
    print(hashlib.sha256((root/'package-manifest.json').read_bytes()).hexdigest())
