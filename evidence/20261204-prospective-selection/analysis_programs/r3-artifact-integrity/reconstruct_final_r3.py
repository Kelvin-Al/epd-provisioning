"""Reconstruct exact closed R3 capture with its separately frozen code/images."""
import hashlib,json,os,shutil,tarfile
from pathlib import Path,PurePosixPath
r=Path(__file__).resolve().parents[1];archive=r/'private/captures/r3-final.tar.gz';identity=json.loads((r/'private/captures/r3-final-identity.json').read_bytes())
if identity.get('complete') is not True or identity.get('stage') not in ('finished','stopped','qualification_stopped'):raise ValueError('Require a complete closed final checkpoint, never a partial archive')
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for block in iter(lambda:f.read(8*1024*1024),b''):h.update(block)
 return h.hexdigest()
if sha(archive)!=identity['sha256'] or archive.stat().st_size!=identity['bytes']:raise ValueError('Final archive transfer differs')
root=r/'private/captures/r3/final/root';root.mkdir(parents=True,exist_ok=False)
def safe(label):
 p=PurePosixPath(label)
 if not label or p.is_absolute() or any(x in ('','..','.') for x in label.split('/')) or '\\' in label or ':' in label:raise ValueError('Unsafe capture member')
 return root.joinpath(*p.parts)
with tarfile.open(archive) as source:
 links=[];seen=set()
 for member in source.getmembers():
  target=safe(member.name)
  if member.name in seen:raise ValueError('Duplicate capture member')
  seen.add(member.name);target.parent.mkdir(parents=True,exist_ok=True)
  if member.islnk():links.append((target,safe(member.linkname)));continue
  if not member.isfile():raise ValueError('Require regular or internal-hardlink members')
  with target.open('xb') as out:out.write(source.extractfile(member).read())
 while links:
  rest=[]
  for target,original in links:
   if original.is_file() and not original.is_symlink():os.link(original,target)
   else:rest.append((target,original))
  if len(rest)==len(links):raise ValueError('Cyclic/missing internal hardlink')
  links=rest
shutil.copytree(r/'private/frozen-code-r3',root/'code')
frozen=json.loads((r/'private/frozen-bundle-identity-r3.json').read_bytes())
if not (root/'execution/container-finished.json').is_file() or not (root/'results/status.json').is_file():raise ValueError('Actual closed container and controller records required')
state=json.loads((root/'results/status.json').read_bytes())
if state.get('phase') not in ('finished','stopped'):raise ValueError('Final controller is not closed')
if not (root/'prepared-v2').is_dir() or frozen.get('secondary_S2_enabled') is True and not (root/'secondary-prepared').is_dir():raise ValueError('Required original/secondary prepared input namespace absent')
if sha(root/'code/freeze-manifest.json')!=frozen['code_manifest_sha256'] or sha(root/'code/execution/frozen-identities.json')!=frozen['frozen_identities_sha256']:raise ValueError('Frozen source controls differ')
for row in json.loads((root/'code/freeze-manifest.json').read_bytes())['files']:
 if sha(root/'code'/row['path'])!=row['sha256'] or (root/'code'/row['path']).stat().st_size!=row['bytes']:raise ValueError('Frozen code leaf differs')
for folder in ('prepared-v2','secondary-prepared'):
 if not (root/folder).exists():continue
 for image in (r/'prepared-v2/images').rglob('*'):
  if image.is_file():
   target=root/folder/image.relative_to(r/'prepared-v2');target.parent.mkdir(parents=True,exist_ok=True)
   if target.exists():raise ValueError('Archive unexpectedly includes reconstructed image leaf')
   os.link(image,target)
 manifest=root/folder/'prepared-manifest.json'
 expected='0ecad04c6130f161c026116e327b20bfb00026ef3a9509c40f5e8a352bde9f48' if folder=='prepared-v2' else frozen['secondary_S2_input_manifest_sha256']
 if sha(manifest)!=expected:raise ValueError('Complete prepared manifest differs')
 for row in json.loads(manifest.read_bytes())['files']:
  leaf=root/folder/row['path']
  if sha(leaf)!=row['sha256'] or leaf.stat().st_size!=row['bytes']:raise ValueError('Reconstructed prepared leaf differs')
record={'scope':'Closed transport integrity plus exact separate original images/frozen source reconstruction; not a new scientific or runtime PASS',
 'checkpoint_complete':True,'checkpoint_sha256':identity['sha256'],'code_manifest_sha256':frozen['code_manifest_sha256'],'input_identities_verified':True,'scientific_campaign_verdict':'INCONCLUSIVE'}
out=root/'independent-replay';out.mkdir(exist_ok=False);(out/'final-reconstruction.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record))
