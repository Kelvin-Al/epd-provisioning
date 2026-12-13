"""Exact inert model verifier extracted from frozen probe; no model imports."""
import hashlib,json,time
from pathlib import Path
from datetime import datetime
from iv_contracts import MODEL,REV,require,label

def hash_file(path,deadline=None):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(8388608),b''):
            require(deadline is None or time.monotonic()<deadline,'Hash qualification deadline')
            h.update(chunk)
    return h.hexdigest()

def load(path):return json.loads(Path(path).read_bytes())

def epoch(value):
    d=datetime.fromisoformat(value.replace('Z','+00:00'));require(d.tzinfo is not None,'Timezone required');return d.timestamp()

def verify_model(directory,manifest,review,deadline):
    require(manifest.get('model')==MODEL and manifest.get('rev')==REV and manifest.get('verified') is True,'Wrong model manifest')
    require(review.get('model')==MODEL and review.get('rev')==REV and review.get('audit_verdict')=='PASS' and review.get('allow_trust_remote_code') is True and review.get('unresolved_blockers')==[],'Unreviewed custom model code')
    reviewed={r['file']:r for r in review['reviewed_files']};seen=set()
    for row in manifest['rows']:
        rel=label(row['file']);require(str(rel) not in seen,'Duplicate model member');seen.add(str(rel));p=directory/rel
        require(p.is_file(),'Missing model member')
        if p.is_symlink():
            # HF's standard snapshot->same-repository blob indirection only.
            blob=(directory.parent.parent/'blobs').resolve()
            require(p.resolve().is_relative_to(blob) and not p.resolve().is_symlink(),'Model symlink escaped dedicated HF repository')
        require(p.stat().st_size==row['bytes'] and hash_file(p,deadline)==row['sha256'],'Model bytes differ')
        if p.suffix in ('.py','.json'):
            require(row['file'] in reviewed and reviewed[row['file']]['sha256']==row['sha256'] and reviewed[row['file']]['bytes']==row['bytes'],'Custom/config source not reviewed')
    actual={p.relative_to(directory).as_posix() for p in directory.rglob('*') if p.is_file()}
    require(actual==seen,'Unlisted model snapshot member')
    require(sum(name.endswith('.safetensors') for name in seen)==4 and 'tokenizer.model' in seen,'Complete four-shard/tokenizer snapshot required')
    from internvl_epd_contract import validate_model_config
    config=validate_model_config(load(directory/'config.json'),MODEL,REV)
    return {'file_count':len(seen),'config':config,'reviewed_custom_source_count':len(reviewed)}
