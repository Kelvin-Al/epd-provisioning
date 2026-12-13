"""Reconstruct the public structured capture. Python 3 standard library only."""
from pathlib import Path,PurePosixPath
import argparse,gzip,hashlib,json
def safe(root,name):
    p=PurePosixPath(name)
    if not name or p.as_posix()!=name or p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name:
        raise ValueError('Unsafe manifest label')
    file=root.joinpath(*p.parts)
    if not file.resolve().is_relative_to(root.resolve()) or any(q.is_symlink() for q in (file,*file.parents)):
        raise ValueError('Path alias')
    return file
def verify(base,dest=None):
    base=Path(base).resolve()
    manifest=json.loads((base/'manifest.json').read_bytes())
    if dest is not None:
        dest=Path(dest).resolve()
        if dest.exists() or dest.is_relative_to(base) or base.is_relative_to(dest):
            raise ValueError('Choose a new folder outside this release')
        dest.mkdir(parents=True)
    seen=set();parts=set();count=0
    for row in manifest['files']:
        label=row['path']
        if label in seen:raise ValueError('Repeated label')
        seen.add(label)
        if row['disposition']=='withheld':continue
        if not row['parts']:raise ValueError('Missing part list')
        stream=None
        if dest:
            output=safe(dest,label);output.parent.mkdir(exist_ok=True,parents=True)
            stream=output.open('xb')
        try:
            h=hashlib.sha256();n=0
            for spec in row['parts']:
                if spec['name'] in parts:raise ValueError('Repeated part')
                parts.add(spec['name'])
                block=safe(base,spec['name']).read_bytes()
                if len(block)!=spec['bytes'] or hashlib.sha256(block).hexdigest()!=spec['sha256']:
                    raise ValueError('Stored part mismatch')
                if spec['codec']=='gzip':block=gzip.decompress(block)
                elif spec['codec']!='identity':raise ValueError('Unknown codec')
                h.update(block);n+=len(block)
                if stream:stream.write(block)
            if h.hexdigest()!=row['public_sha256'] or n!=row['public_bytes']:
                raise ValueError('Reconstructed file mismatch')
            if row['disposition']=='exact' and (h.hexdigest()!=row['raw_sha256'] or n!=row['raw_bytes']):
                raise ValueError('Original digest mismatch')
            count+=1
        finally:
            if stream:stream.close()
    actual={p.relative_to(base).as_posix() for p in (base/'files').rglob('*') if p.is_file()}
    if parts!=actual:raise ValueError('Unexpected or missing part')
    return {'verified_files':count,'parts':len(parts),'withheld_files':len(seen)-count}
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,help='Optional new destination outside this release')
    args=parser.parse_args()
    print(json.dumps(verify(Path(__file__).parent,args.out)))

