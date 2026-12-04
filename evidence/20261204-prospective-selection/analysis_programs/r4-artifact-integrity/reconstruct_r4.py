"""Exact closed-R4 reconstruction; no execution of captured scientific programs."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tarfile
import capture_r4 as c

ORIGINAL_PREPARED='0ecad04c6130f161c026116e327b20bfb00026ef3a9509c40f5e8a352bde9f48'


def sha(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(c.BLOCK),b''):digest.update(block)
    return digest.hexdigest()


def load(path):return json.loads(Path(path).read_bytes())


def safe(root,label):
    path=Path(root).joinpath(*c.parts(label))
    c.require(path.absolute().is_relative_to(Path(root).absolute()),'Escaping reconstruction path')
    c.require(not any(p.is_symlink() for p in (path,*path.parents)),'Symlink in reconstruction/source path')
    return path


def tree(root):
    root=Path(root);rows={}
    c.require(root.is_dir() and not root.is_symlink(),'Regular source directory required')
    for path in root.rglob('*'):
        c.require(not path.is_symlink(),'Source tree symlink forbidden')
        if path.is_file():rows[path.relative_to(root).as_posix()]=sha(path)
        else:c.require(path.is_dir(),'Nonregular source leaf forbidden')
    return rows


def inventory(root,manifest,expected,exact=False,exclusions=()):
    c.require(sha(manifest)==expected,'Manifest identity differs')
    rows=load(manifest)['files'];names=[row['path'] for row in rows]
    c.require(rows and len(names)==len(set(names)),'Missing/duplicate inventory leaf')
    for row in rows:
        path=safe(root,row['path'])
        c.require(path.is_file() and path.stat().st_size==row['bytes'] and sha(path)==row['sha256'],'Inventory leaf differs')
    if exact:c.require(set(tree(root))==set(names)|set(exclusions),'Exact source leaf set differs')
    return rows


def controls(code,aux_sha,control_sha,approval_sha):
    c.require(sha(code/'aux-frozen-identities.json')==control_sha,'External auxiliary control differs')
    c.control_graph(load(code/'aux-frozen-identities.json'),aux_sha,approval_sha)
    rows=inventory(code,code/'aux-code-manifest.json',aux_sha,True,('aux-code-manifest.json','aux-frozen-identities.json'))
    inventory(code,code/'freeze-manifest.json',c.CORE_MANIFEST)
    c.require(sha(code/'execution/frozen-identities.json')==c.CORE_CONTROL,'Original core control differs')
    return rows


def disjoint_output(output,*inputs):
    destination=Path(output).resolve()
    for source in inputs:
        original=Path(source).resolve(strict=True)
        c.require(not destination.is_relative_to(original) and not original.is_relative_to(destination),
                  'Reconstruction output overlaps a read-only input tree')


def extract(archive,output):
    seen=set()
    with tarfile.open(archive,mode='r:gz') as source:
        for member in source:
            names=c.parts(member.name)
            c.require(member.name not in seen and member.isfile(),'Duplicate/nonregular archive member')
            seen.add(member.name)
            c.require(names[0] in c.DIRECTORIES or member.name in (*c.CODE_FILES,'r4-approval.json'),'Unexpected capture namespace')
            c.require(not (names[0]=='prepared-decoder-r4' and 'images' in names),'Image bytes must be independently restored')
            target=safe(output,member.name);target.parent.mkdir(parents=True,exist_ok=True)
            with source.extractfile(member) as data,target.open('xb') as destination:shutil.copyfileobj(data,destination,c.BLOCK)
            c.require(target.stat().st_size==member.size,'Archive member size differs')
    return seen


def reconstruct(args):
    archive=Path(args.archive);receipt_path=Path(args.receipt);receipt=load(receipt_path)
    c.require(sha(receipt_path)==args.receipt_sha256,'External capture receipt differs')
    c.require(receipt.get('kind')=='R4_closed_byte_capture' and receipt.get('complete') is True and receipt.get('stage') in ('finished','stopped'),'Closed complete R4 byte receipt required')
    c.require(all(receipt.get(k)==v for k,v in {'aux_manifest_sha256':args.aux_manifest_sha256,'control_sha256':args.control_sha256,'approval_sha256':args.approval_sha256}.items()),'Receipt/source pins differ')
    c.require(sha(archive)==receipt['sha256'] and archive.stat().st_size==receipt['bytes'],'Archive transport differs')
    frozen=Path(args.frozen_code);rows=controls(frozen,args.aux_manifest_sha256,args.control_sha256,args.approval_sha256)
    output=Path(args.output).absolute();c.require(not output.exists() and not output.is_symlink(),'Fresh reconstruction output required')
    disjoint_output(output,frozen,Path(args.image_source));safe(output.parent,output.name);output.mkdir(parents=True,exist_ok=False)
    captured=extract(archive,output)
    c.require(len(captured)==receipt['regular_members'],'Capture member count differs')
    for label in c.CODE_FILES:
        c.require(sha(safe(output,label))==sha(safe(frozen,label.removeprefix('code/'))),'Captured/frozen source controls differ')
    for row in rows:
        destination=safe(output/'code',row['path']);source=safe(frozen,row['path'])
        if destination.exists():c.require(sha(destination)==row['sha256'],'Captured source file differs')
        else:destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,destination)
    controls(output/'code',args.aux_manifest_sha256,args.control_sha256,args.approval_sha256)
    c.require(sha(output/'r4-approval.json')==args.approval_sha256,'Captured approval differs')
    c.require(sha(output/'forecasts/candidate-freeze.json')==c.CANDIDATE and sha(output/'forecasts/all-methods-freeze.json')==c.ALL_METHODS,'Original forecast bytes differ')
    stage=c.closed_stage(load(output/'results-decoder-r4/status.json'),load(output/'execution/container-finished.json'),load(output/'execution/host-finished.json'),args.control_sha256)
    c.require(stage==receipt['stage'],'Closed status/receipt stage differs')
    for label,value in receipt['closure_sha256'].items():c.require(sha(safe(output,label))==value,'Closed source receipt leaf differs')
    prepared=output/'prepared-decoder-r4';manifest=prepared/'prepared-manifest.json';c.require(sha(manifest)==c.PREPARED,'R4 prepared manifest differs')
    image_source=Path(args.image_source);original_manifest=image_source/'prepared-manifest.json'
    c.require(sha(original_manifest)==ORIGINAL_PREPARED,'Original image-source manifest differs')
    original={row['path']:row for row in load(original_manifest)['files']};images=[row for row in load(manifest)['files'] if row['path'].startswith('images/')]
    c.require(len(images)==96 and len({row['path'] for row in images})==96 and receipt['excluded_image_leaves']==96,'Exact96 original image leaves required')
    for row in images:
        c.require(original.get(row['path'])==row,'R4 image identity differs from original prepared source')
        source=safe(image_source,row['path']);destination=safe(prepared,row['path'])
        c.require(not destination.exists() and source.is_file() and source.stat().st_size==row['bytes'] and sha(source)==row['sha256'],'Original image bytes differ')
        destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,destination)
    inventory(prepared,manifest,c.PREPARED,True,('prepared-manifest.json',))
    record={'kind':'R4_exact_closed_reconstruction','checkpoint_complete':True,'checkpoint_complete_scope':'Byte capture only','checkpoint_sha256':receipt['sha256'],'capture_receipt_sha256':args.receipt_sha256,'aux_manifest_sha256':args.aux_manifest_sha256,'control_sha256':args.control_sha256,'approval_sha256':args.approval_sha256,'prepared_manifest_sha256':c.PREPARED,'original_image_source_manifest_sha256':ORIGINAL_PREPARED,'restored_images':len(images),'input_identities_verified':True,'closure_stage':stage,'scientific_campaign_verdict':'INCONCLUSIVE','source_program_sha256':sha(__file__)}
    folder=output/'independent-replay';folder.mkdir(exist_ok=False)
    with (folder/'r4-reconstruction.json').open('x',encoding='utf-8') as stream:json.dump(record,stream,indent=2);stream.write('\n')
    return record


def main(argv=None):
    parser=argparse.ArgumentParser(__doc__)
    for name in ('archive','receipt','frozen-code','image-source','output'):parser.add_argument('--'+name,type=Path,required=True)
    for name in ('receipt-sha256','aux-manifest-sha256','control-sha256','approval-sha256'):parser.add_argument('--'+name,required=True)
    print(json.dumps(reconstruct(parser.parse_args(argv))))


if __name__=='__main__':main()
