"""Resolve actual patched module files in the launched interpreter before inference."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--package',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
manifest=json.loads(a.manifest.read_text()); rows=[]
for row in manifest['files']:
    rel=Path(row['path']).relative_to('vllm'); module='vllm.'+'.'.join(rel.with_suffix('').parts)
    spec=importlib.util.find_spec(module)
    path=Path(spec.origin)
    actual=hashlib.sha256(path.read_bytes()).hexdigest()
    if path.resolve()!=(a.package/rel).resolve() or actual!=row['sha256']: raise ValueError('Patched module resolution mismatch: '+module)
    rows.append({'module':module,'package_relative_path':rel.as_posix(),'sha256':actual,'expected_sha256':row['sha256'],'resolved_in_task_package':True})
a.output.write_text(json.dumps({'modules':rows,'all_patched_modules_verified':True},indent=2)+'\n')
