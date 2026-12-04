"""Sanitized public projection of the local R4 packaging replay.

Only generic identifier patterns are embedded. The privately executed original
and this separately executed projection have distinct source/report identities.
No scheduler, network or outcome access.
"""
from pathlib import Path, PurePosixPath
import datetime, hashlib, importlib.util, json, re, shutil, stat, tarfile, tempfile
ROOT=Path(__file__).resolve().parents[1]
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load(p): return json.loads(Path(p).read_bytes())
def safe(label):
    p=PurePosixPath(label)
    assert label and not p.is_absolute() and ':' not in label and '\\' not in label
    assert label==p.as_posix() and all(x not in ('','..','.') for x in p.parts)
    return label

def tree(root):
    out={}
    assert not root.is_symlink()
    for p in root.rglob('*'):
        assert not p.is_symlink()
        if p.is_dir(): continue
        assert stat.S_ISREG(p.stat().st_mode)
        label=safe(p.relative_to(root).as_posix())
        out[label]={'sha256':sha(p),'bytes':p.stat().st_size}
    return out

def rows(manifest):
    out={}
    for row in load(manifest)['files']:
        label=safe(row['path']); assert label not in out
        assert type(row['bytes']) is int and row['bytes']>=0 and re.fullmatch('[0-9a-f]{64}',row['sha256'])
        out[label]={'sha256':row['sha256'],'bytes':row['bytes']}
    return out

def archive(path,expected):
    result={}
    with tarfile.open(path,'r:gz') as t:
        for m in t:
            label=safe(m.name)
            assert m.isfile() and not m.issym() and not m.islnk() and label not in result
            data=t.extractfile(m).read(); assert len(data)==m.size
            result[label]={'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
    assert result==expected
    return result

def main():
    identity_path=ROOT/'private/frozen-bundle-identity-r4.json'; identity=load(identity_path)
    code=ROOT/'private/frozen-code-r4'; core=ROOT/'private/frozen-code-r3'
    ctree,ptree=tree(code),tree(core)
    auxrows=rows(code/'aux-code-manifest.json'); corerows=rows(core/'freeze-manifest.json')
    assert len(ptree)==178 and len(corerows)==176
    assert set(ptree)==set(corerows)|{'freeze-manifest.json','execution/frozen-identities.json'}
    assert all(ptree[k]==v for k,v in corerows.items())
    assert all(ctree[k]==v for k,v in ptree.items())
    assert len(auxrows)==202 and len(ctree)==204
    assert set(ctree)==set(auxrows)|{'aux-code-manifest.json','aux-frozen-identities.json'}
    assert all(ctree[k]==v for k,v in auxrows.items())
    assert sha(code/'aux-code-manifest.json')==identity['aux_manifest_sha256']=='d3430cb931321582b71e73584dd5258400f5c60951ee10d724f31d03b13aedfb'
    assert sha(code/'aux-frozen-identities.json')==identity['frozen_identities_sha256']=='8082f8023e624cbe85ecc1d174b5ee7b950dec34455e59f94d4233e5cfad85b0'
    control=load(code/'aux-frozen-identities.json'); approval=load(ROOT/'private/r4-approval.json')
    assert sha(ROOT/'private/r4-approval.json')==identity['approval_sha256']==control['approval_sha256']=='521e53ba2ddb01e3c09c81a7b0587412ecd31b3251ba76711be2b7b40ea37473'
    shared=['aux_manifest_sha256','core_manifest_sha256','core_control_sha256','prepared_manifest_sha256','plan_sha256','policy_sha256','candidate_sha256','all_methods_sha256']
    assert all(identity[k]==control[k]==approval[k] for k in shared)
    assert approval['forecast_public_commit']=='51054e809fd19a7d06c03f91a0a4049ff99f1563'
    when=datetime.datetime.fromisoformat(approval['approved_utc']); assert when.tzinfo and when.utcoffset()==datetime.timedelta(0)
    assert when<datetime.datetime.fromisoformat('2026-12-05T01:45:00+00:00')
    assert approval['scientific_campaign_verdict']=='INCONCLUSIVE' and 'only' in approval['scope']
    reviews={}
    for row in approval['independent_reviews']:
        q=code/'local_design'/row['file']; assert sha(q)==row['sha256']; review=load(q)
        verdict=review.get('source_disposition',review.get('audit_verdict',review.get('static_review_verdict',review.get('review_verdict'))))
        assert verdict=='PASS'
        mapping=review.get('reviewed_source_sha256',review.get('source_sha256',{}))
        count=0
        for label,digest in mapping.items():
            if label.startswith('supplement-decoder-r4/'):
                assert sha(code/label)==digest; count+=1
        reviews[row['file']]={'sha256':row['sha256'],'matched_auxiliary_sources':count}
    public=ROOT.parent/'epd-icml-evidence-20261204/publication/evidence/20261204-prospective-selection/supplement/decoder-r4'
    assert tree(public/'source')==ctree
    assert (public/'r4-approval.json').read_bytes()==(ROOT/'private/r4-approval.json').read_bytes()
    assert (public/'bundle-identity.json').read_bytes()==identity_path.read_bytes()
    text_patterns=['(?i)C:[/\\\\]Users[/\\\\]', '(?i)/home/[^\\s/]+/', '(?i)\\b10\\.\\d{1,3}\\.\\d{1,3}\\.\\d{1,3}\\b', '-----BEGIN (?:OPENSSH|RSA|EC|DSA|ENCRYPTED )?PRIVATE KEY-----']
    scan_hits=[]; forbidden_payload_leaves=[]
    for label in ctree:
        p=code/label; data=p.read_bytes(); text=data.decode('utf-8',errors='replace')
        if any(re.search(pattern,text) for pattern in text_patterns): scan_hits.append(label)
        if p.suffix.lower() in {'.png','.jpg','.jpeg','.parquet','.safetensors','.pt','.pth','.bin'} or data.startswith(b'\x89PNG\r\n\x1a\n') or data.startswith(b'\xff\xd8\xff'): forbidden_payload_leaves.append(label)
    assert not scan_hits and not forbidden_payload_leaves
    bundle=ROOT/'private/code-frozen-r4.tar.gz'; delta=ROOT/'private/decoder-inputs-r4.tar.gz'
    assert sha(bundle)==identity['bundle_sha256'] and bundle.stat().st_size==identity['archive_bytes']
    archive(bundle,ctree)
    assert sha(delta)==identity['decoder_inputs_bundle_sha256'] and delta.stat().st_size==identity['decoder_inputs_bundle_bytes']
    prepared=ROOT/'supplement-decoder-r4/prepared'; prepared_tree=tree(prepared); input_rows=rows(prepared/'prepared-manifest.json')
    assert sha(prepared/'prepared-manifest.json')==identity['prepared_manifest_sha256']
    assert len(input_rows)==122 and len(prepared_tree)==123 and set(prepared_tree)==set(input_rows)|{'prepared-manifest.json'}
    assert all(prepared_tree[k]==v for k,v in input_rows.items())
    expected_delta={k:prepared_tree[k] for k in identity['input_delta_paths']}
    assert len(expected_delta)==7 and 'prepared-manifest.json' in expected_delta
    archive(delta,expected_delta)
    base=ROOT/'prepared-v2'; reused=[k for k,v in input_rows.items() if (base/k).is_file() and sha(base/k)==v['sha256'] and (base/k).stat().st_size==v['bytes']]
    assert len(reused)==116 and set(input_rows)-set(reused)==set(expected_delta)-{'prepared-manifest.json'}
    with tempfile.TemporaryDirectory(prefix='r4-source-only-') as temporary:
        t=Path(temporary); reconstructed=t/'prepared-decoder-r4'; reconstructed.mkdir()
        for label in reused:
            src=base/label; assert not src.is_symlink() and stat.S_ISREG(src.stat().st_mode)
            dst=reconstructed/label; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(src,dst)
        with tarfile.open(delta,'r:gz') as tar:
            for m in tar:
                label=safe(m.name);data=tar.extractfile(m).read();dst=reconstructed/label;dst.parent.mkdir(parents=True,exist_ok=True)
                assert not dst.exists();dst.write_bytes(data)
        assert tree(reconstructed)==prepared_tree
        shutil.copytree(code,t/'code');shutil.copyfile(ROOT/'private/r4-approval.json',t/'r4-approval.json');(t/'forecasts').mkdir()
        source=ROOT/'private/captures/r3/all-methods/root/results'
        for label,key in [('candidate-freeze.json','candidate_sha256'),('all-methods-freeze.json','all_methods_sha256')]:
            assert sha(source/label)==identity[key];shutil.copyfile(source/label,t/'forecasts'/label)
        guardfile=t/'code/supplement-decoder-r4/execution/admission.py'
        assert sha(guardfile)=='240dc7dfd78042afa20ad1d6d17c2da1ebde62b71b21ba5683e6013eb35dc3d6'
        spec=importlib.util.spec_from_file_location('independent_r4_frozen_source_contract',guardfile);guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
        got,plan,a=guard.source_contract(t,t/'code',identity['frozen_identities_sha256'])
        assert got==control and a==approval
        guard.inventory(reconstructed,reconstructed/'prepared-manifest.json',identity['prepared_manifest_sha256'],exact=True,exclusions=('prepared-manifest.json',))
    report={'schema_version':1,'kind':'independent_R4_source_input_packaging_review','audit_verdict':'PASS','source_disposition':'PASS','runtime_verdict':'INCONCLUSIVE','scientific_campaign_verdict':'INCONCLUSIVE','created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
      'reviewed_source_sha256':{'private/freeze_r4.py':sha(ROOT/'private/freeze_r4.py'),'local_design/check_r4_packaging_public.py':sha(__file__)},
      'bundle_identity_sha256':sha(identity_path),'identities':identity,
      'checks':{'C1_original_all178_leaves_byte_exact':True,'C1_original_manifest176_rows_rehashed':True,'aux_manifest202_rows_exact204_actual_leaves':True,'two_self_controls_excluded_with_external_hash_binding':True,'acyclic_manifest_then_approval_then_control_then_outer_identity':True,'independent_review_source_hash_maps_match_frozen_source':reviews,'public_source204_leaves_byte_exact':True,'public_approval_and_identity_exact':True,'source_tar204_safe_unique_regular_members_byte_exact':True,'input_delta7_safe_unique_regular_members_byte_exact':True,'prepared122_manifest_rows_123_leaves_complete':True,'original116_input_leaves_physically_reused':True,'delta_physical_reconstruction123_leaves_exact':True,'actual_frozen_source_contract_on_fresh_temporary_root_PASS':True,'approval_scope_and_UTC_aware_before_latest_checked':True,'finite_source_private_identifier_pattern_hits':scan_hits,'source_image_tensor_payload_leaves':forbidden_payload_leaves},
      'scope':['All checks are local source/input packaging checks; no remote, scheduler or GPU action.','Only already unsealed frozen forecast bytes were copied; no heldout outcome or new performance result was read.','Source/input approval is prospective only relative to R4; source freeze discloses original decoder outcome access and postplanned scope.','No ledger/allocation/runtime qualification, performance gain or scientific PASS is certified.','Pattern privacy scan is bounded; image/question prepared payloads remain private and are absent from the source package.']}
    out=ROOT/'local_design/independent-r4-packaging-sanitized-replay.json';assert not out.exists();out.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({'path':out.relative_to(ROOT).as_posix(),'sha256':sha(out),'checks_passed':True,'code_members':len(ctree),'input_members':len(prepared_tree),'delta_members':len(expected_delta)}))
if __name__=='__main__': main()
