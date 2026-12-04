from pathlib import Path
import argparse,hashlib,json,subprocess,tarfile

parser=argparse.ArgumentParser()
parser.add_argument('--repository',type=Path,required=True)
parser.add_argument('--capsule',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
if args.output.exists(): raise FileExistsError(args.output)
revision='3af3f4b2f4cb0418f85304ac9254491be8b8c847'
prefix='evidence/20261204-icml/'
manifest=json.loads(subprocess.check_output(['git','-C',str(args.repository),'show',revision+':'+prefix+'code-manifest.json']))
def sha(data): return hashlib.sha256(data).hexdigest()
def keys_changed(a,b,p=''):
    if isinstance(a,dict) and isinstance(b,dict):
        out=[]
        for k in sorted(a.keys()|b.keys()):
            q=p+'/'+k
            out.extend([q] if k not in a or k not in b else keys_changed(a[k],b[k],q))
        return out
    if isinstance(a,list) and isinstance(b,list) and len(a)==len(b):
        return [q for i,(x,y) in enumerate(zip(a,b)) for q in keys_changed(x,y,p+'/'+str(i))]
    return [] if a==b else [p]
report=[]
with tarfile.open(args.capsule) as package:
    for entry in manifest['files']:
        name=prefix+entry['path']
        original=package.extractfile(name).read()
        public=subprocess.check_output(['git','-C',str(args.repository),'show',revision+':'+name])
        record={'path':entry['path'],'manifest_sha256':entry['sha256'],
                'capsule_sha256':sha(original),'git_sha256':sha(public),
                'capsule_matches_inventory':sha(original)==entry['sha256'],
                'git_matches_inventory':sha(public)==entry['sha256']}
        if not record['git_matches_inventory']:
            record['lf_normalized_equal']=original.replace(b'\r\n',b'\n')==public.replace(b'\r\n',b'\n')
            try:
                record['changed_json_paths']=keys_changed(json.loads(original),json.loads(public))
            except (ValueError,UnicodeDecodeError): pass
            report.append(record)
        if not record['capsule_matches_inventory']:
            raise ValueError('Original capsule does not match inventory: '+entry['path'])
result={'capsule_all_entries_match_inventory':True,'entry_count':len(manifest['files']),
        'capsule_archive_sha256':sha(args.capsule.read_bytes()),
        'git_revision':revision,'git_differences':report}
args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_bytes((json.dumps(result,indent=2)+'\n').encode())
print(json.dumps(result,indent=2))
