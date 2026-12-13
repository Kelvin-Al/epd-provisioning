"""Local source/input inventory. The central operator externally pins its SHA."""
import hashlib
import json
from pathlib import Path

if __name__=='__main__':
    root=Path(__file__).resolve().parent;rows=[]
    for p in sorted(root.rglob('*')):
        if '__pycache__' in p.parts or p.name=='package-manifest.json':continue
        if p.is_symlink():raise ValueError('Package alias forbidden')
        if p.is_file():rows.append({'path':p.relative_to(root).as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    value={'schema_version':1,'kind':'InternVL2_5_isolated_stage0_source_input_freeze','files':rows,'scientific_verdict':'INCONCLUSIVE'}
    target=root/'package-manifest.json'
    with target.open('x',encoding='utf-8',newline='\n') as f:json.dump(value,f,indent=2);f.write('\n')
    print(hashlib.sha256(target.read_bytes()).hexdigest())
