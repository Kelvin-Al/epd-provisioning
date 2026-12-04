"""Exact safe R4 result projection. CLI alone reads private canaries at execution.

Import is inert. No Git, scheduler, auth-install, SSH or GPU action is performed.
"""
import argparse
import gzip
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

AUX='d3430cb931321582b71e73584dd5258400f5c60951ee10d724f31d03b13aedfb'
CONTROL='8082f8023e624cbe85ecc1d174b5ee7b950dec34455e59f94d4233e5cfad85b0'
APPROVAL='521e53ba2ddb01e3c09c81a7b0587412ecd31b3251ba76711be2b7b40ea37473'
CORE='0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c'
CORE_CONTROL='1a9966eaf720373d33df299df7ddb3bbc1844a52b4d11b23ac7d5e86c2dad836'
PREPARED='8e46f4cce48763b224c749ab53c7ee37f5d066af90b1d2893dd64f6f9e2f9497'
PLAN='e7b5451ce1724d9b1f45fa686ff21d40a2fd260087f119f7c5b5d604f99420e3'
POLICY='a07570b84f39297c097e04565331084121ea39e737bc8dc439ccea6360d5d13e'
CANDIDATE='7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a'
METHODS='b41438775c4a7073dca8a76e69530764af78fe2e13d9667a9c178b4ad8df8991'
PUBLICATION='73d02e77a3f48f753c165baa5f0123814e26a2ab49d3cb4f5d7fb6a8fe14d9ca'
PUBLIC_COMMIT='1c77c023e3a114ed6fcad1c9bd3178dd81230af0'
SOURCE_BUNDLE='76ea798f50385a6f2bbe0a6a075ea8d7ed67d58fd1ead7f5b46e714dbf79fea3'
PRIOR={849300,849407,850989}
TERMINAL={'COMPLETED','FAILED','CANCELLED','TIMEOUT','OUT_OF_MEMORY','NODE_FAIL','PREEMPTED','BOOT_FAIL','DEADLINE','REVOKED'}
GZIP_THRESHOLD=32*1024*1024
MAX_STORED_GZIP=90*1024*1024
BLOCK=8*1024*1024
PINS={'code/aux-code-manifest.json':AUX,'code/aux-frozen-identities.json':CONTROL,'code/freeze-manifest.json':CORE,
      'code/execution/frozen-identities.json':CORE_CONTROL,'r4-approval.json':APPROVAL,
      'forecasts/candidate-freeze.json':CANDIDATE,'forecasts/all-methods-freeze.json':METHODS,
      'prepared-decoder-r4/prepared-manifest.json':PREPARED,'prepared-decoder-r4/plan.json':PLAN}
REQUIRED_SAFE={'forecasts/candidate-freeze.json','forecasts/all-methods-freeze.json'}
FIXED=set(PINS)|{'results-decoder-r4/status.json','code-identity.json','source-publication.json',
 'qualification/preflight/runtime.json','qualification/preflight/environment.json','qualification/preflight/module-resolution.json','qualification/preflight/cpu-policy.json',
 'execution/allocation.json','execution/allocation-admission.json','execution/prior-resource-ledger.json','execution/qualification-deadline.json',
 'execution/postflight-environment.json','execution/container-finished.json','execution/host-finished.json','execution/not-run.json','execution/input-reconstruction.json',
 'execution/source-R3-final-checkpoint.json','prepared-decoder-r4/input-manifest.json','prepared-decoder-r4/input-plan.json',
 'prepared-decoder-r4/input-provenance.json','prepared-decoder-r4/public-image-identities.jsonl','prepared-decoder-r4/profile-schedules-manifest.json',
 'independent-replay/r4-reconstruction.json','independent-replay/r4-replay-summary.json'}
BODY_KEYS={'prompt','messages','image_url','content','completion','response','request_body','response_body','input_text','raw_payload','payload','body','image_base64','image_data'}
SECRET_KEYS={'password','passphrase','authorization','access_token','refresh_token','bearer','api_key','secret','private_key'}
IDENTITY_KEYS={'host','hostname','hostnames','nodename','nodenames','nodelist','loginhost','username','user','userid','sshuser','sshhost','home','personalhome','homedirectory','cwd','workingdirectory','account'}
FORBIDDEN_NORMALIZED={re.sub('[^a-z0-9]','',key) for key in BODY_KEYS|SECRET_KEYS}


def require(value,message):
    if not value:raise ValueError(message)


def parts(label):
    require(isinstance(label,str) and label and not label.startswith('/') and ':' not in label and '\\' not in label,'Unsafe relative label')
    names=label.split('/');require(all(x not in ('','..','.') for x in names),'Unsafe relative component');return names


def aliased(path):return path.is_symlink() or getattr(path,'is_junction',lambda:False)()


def regular(path):
    path=Path(path).absolute();require(not any(aliased(p) for p in (path,*path.parents)),'Symlink/junction input/output path forbidden')
    require(stat.S_ISREG(path.lstat().st_mode),'Regular file required');return path


def stable(a,b):return all(getattr(a,key)==getattr(b,key) for key in ('st_dev','st_ino','st_mode','st_size','st_mtime_ns','st_ctime_ns'))


def opening_matches(path_stat,handle_stat):
    # Windows path-stat and fstat expose different ctime semantics on some Python
    # builds. Retain complete before/after checks separately for each API below.
    keys=('st_dev','st_ino','st_mode','st_size','st_mtime_ns') if os.name=='nt' else ('st_dev','st_ino','st_mode','st_size','st_mtime_ns','st_ctime_ns')
    return all(getattr(path_stat,key)==getattr(handle_stat,key) for key in keys)


def sha(path):
    h=hashlib.sha256()
    with regular(path).open('rb') as stream:
        for block in iter(lambda:stream.read(BLOCK),b''):h.update(block)
    return h.hexdigest()


def parse_json(data):
    def pairs(items):
        result={}
        for key,value in items:
            require(key not in result,'Ambiguous duplicate JSON key');result[key]=value
        return result
    def constant(value):raise ValueError('Nonfinite structured value')
    def floating(value):
        result=float(value);require(math.isfinite(result),'Nonfinite structured value');return result
    return json.loads(data,object_pairs_hook=pairs,parse_constant=constant,parse_float=floating)


def read(path):return parse_json(regular(path).read_bytes())


def safe_identity(value):
    return isinstance(value,str) and (value.lower() in ('localhost','127.0.0.1','::1') or re.fullmatch(r'<[^<>]+>',value) is not None)


def text_issue(text,canaries):
    if any(value and value in text for value in canaries):return 'private_identity_or_path'
    # Mask only explicit published placeholders; real user/path components remain detectable.
    masked=re.sub(r'(?i)(?:[a-z]:[\\/]+Users[\\/]+|/(?:home|Users|scratch|lustre|gpfs|work|tmp|mnt)/)<[^<>/\\]+>','<PRIVATE_PATH_PLACEHOLDER>',text)
    if re.search(r'(?i)(?<![A-Za-z0-9])[a-z]:[\\/]+|\\\\[A-Za-z0-9_.-]+[\\/]|(?<![A-Za-z0-9:/])/(?:home|Users|scratch|lustre|gpfs|work|tmp|mnt)/|(?:^|[\s\"\'=])~[\\/]',masked):return 'private_identity_or_path'
    if re.search(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',text):return 'private_identity_or_path'
    for match in re.finditer(r'(?<![0-9])(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9])',text):
        if match.group()!='127.0.0.1':return 'private_identity_or_path'
    if re.search(r'(?i)data:image/|\"(?:prompt|messages|image_url|request_body|response_body)\"\s*:',text):return 'underlying_body_or_credential'
    return None


def value_issue(value,canaries):
    if isinstance(value,dict):
        for key,item in value.items():
            normalized=re.sub('[^a-z0-9]','',str(key).lower())
            if normalized in FORBIDDEN_NORMALIZED:return 'underlying_body_or_credential'
            if normalized in IDENTITY_KEYS:
                if item is not None and not (safe_identity(item) or isinstance(item,list) and all(safe_identity(v) for v in item)):
                    return 'explicit_private_identity_field'
            found=text_issue(str(key),canaries) or value_issue(item,canaries)
            if found:return found
    elif isinstance(value,list):
        for item in value:
            found=value_issue(item,canaries)
            if found:return found
    elif isinstance(value,str):return text_issue(value,canaries)
    elif isinstance(value,float) and not math.isfinite(value):return 'malformed_structured_or_partial_capture'
    return None


def inspect(path,suffix,canaries):
    try:
        with path.open('r',encoding='utf-8',errors='strict') as stream:
            if suffix=='.jsonl':
                for line in stream:
                    if line.strip():
                        found=text_issue(line,canaries) or value_issue(parse_json(line),canaries)
                        if found:return found
            else:
                text=stream.read();value=parse_json(text) if suffix=='.json' else None
                return text_issue(text,canaries) or value_issue(value,canaries)
    except (UnicodeError,ValueError):return 'malformed_structured_or_partial_capture'
    return None


def selected(label):
    names=parts(label)
    if label in FIXED:return True
    if re.fullmatch(r'prepared-decoder-r4/windows/decoder_jpeg_o64/b1/(?:low|high)/(?:manifest\.json|requests\.jsonl)',label):return True
    if re.fullmatch(r'prepared-decoder-r4/arrival-freeze-[A-Za-z0-9_-]+\.json',label):return True
    match=re.fullmatch(r'results-decoder-r4/(off|on)/b1/decoder_jpeg_o64/(e1m1|e1m4|e2m1|e2m4)/(.+)',label)
    if not match:return False
    mode,config,tail=match.groups()
    if mode=='on' and config!='e2m1':return False
    pieces=tail.split('/')
    if any(x in {'configs','source_captures','serverlogs','logs','models','images','entities'} for x in pieces):return False
    if tail in {'status.json','source-qualification.json','metrics.jsonl','proxy-observer.jsonl','low-audit.json','high-audit.json','warm-audit.json'}:return True
    if re.fullmatch(r'ec-audit-[A-Za-z0-9_.-]+\.jsonl',tail):return True
    if re.fullmatch(r'(?:low|high|warm)/(?:run\.json|events\.jsonl)',tail):return True
    if re.fullmatch(r'drains/[A-Za-z0-9_.-]+\.json',tail):return True
    if re.fullmatch(r'(?:traces|epd-profile)/(?:encoder-[12]|pd-[123])/[A-Za-z0-9_.-]+\.jsonl',tail):return True
    return False


def input_files(root):
    root=Path(root).absolute();require(root.is_dir() and not any(aliased(p) for p in (root,*root.parents)),'Regular capture directory required')
    result=[]
    for path in root.rglob('*'):
        require(not aliased(path),'Capture symlink/junction forbidden')
        if path.is_file():regular(path);parts(path.relative_to(root).as_posix());result.append(path)
        else:require(path.is_dir(),'Nonregular capture leaf forbidden')
    return sorted(result)


def snapshot(source,target):
    source=regular(source);before=source.lstat();flags=os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_BINARY',0)
    descriptor=os.open(source,flags);digest=hashlib.sha256();count=0
    with os.fdopen(descriptor,'rb') as stream,target.open('xb') as out:
        opened=os.fstat(stream.fileno());require(opening_matches(before,opened),'Input changed while opening')
        while True:
            block=stream.read(BLOCK)
            if not block:break
            digest.update(block);count+=len(block);out.write(block)
        require(stable(opened,os.fstat(stream.fileno())) and stable(before,source.lstat()) and count==before.st_size,'Input changed during snapshot')
    return {'bytes':count,'sha256':digest.hexdigest()}


def save_exact(snapshot_path,target,row):
    target.parent.mkdir(parents=True,exist_ok=True)
    if row['bytes']>GZIP_THRESHOLD:
        target=target.with_name(target.name+'.gz')
        with target.open('xb') as raw:
            with gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as encoded:
                with snapshot_path.open('rb') as source:shutil.copyfileobj(source,encoded,BLOCK)
        require(target.stat().st_size<=MAX_STORED_GZIP,'Compressed artifact requires explicit chunking before publication')
        representation='gzip exact original bytes'
    else:
        with snapshot_path.open('rb') as source,target.open('xb') as out:shutil.copyfileobj(source,out,BLOCK)
        representation='exact original bytes'
    return target,representation


def validate_source(root,receipt,ledger):
    for label,expected in PINS.items():require(sha(root/label)==expected,'Frozen R4 source/input/forecast pin differs')
    control=read(root/'code/aux-frozen-identities.json')
    expected={'kind':'decoder_r4_frozen_execution_control','aux_manifest_sha256':AUX,'approval_sha256':APPROVAL,'core_manifest_sha256':CORE,'core_control_sha256':CORE_CONTROL,'plan_sha256':PLAN,'prepared_manifest_sha256':PREPARED,'policy_sha256':POLICY,'candidate_sha256':CANDIDATE,'all_methods_sha256':METHODS}
    require(all(control.get(k)==v for k,v in expected.items()),'R4 source graph differs')
    require(receipt.get('kind')=='R4_closed_byte_capture' and receipt.get('complete') is True and receipt.get('stage') in ('finished','stopped')
            and receipt.get('aux_manifest_sha256')==AUX and receipt.get('control_sha256')==CONTROL and receipt.get('approval_sha256')==APPROVAL
            and re.fullmatch('[0-9a-f]{64}',receipt.get('sha256','')) and type(receipt.get('bytes')) is int and receipt['bytes']>0,'Complete R4 byte capture receipt required')
    closure_labels={'results-decoder-r4/status.json','execution/container-finished.json','execution/host-finished.json','r4-approval.json','forecasts/candidate-freeze.json','forecasts/all-methods-freeze.json','code/aux-code-manifest.json','code/aux-frozen-identities.json','code/freeze-manifest.json','code/execution/frozen-identities.json'}
    require(set(receipt.get('closure_sha256',{}))==closure_labels,'Complete fixed capture closure bindings required')
    for label,expected_hash in receipt['closure_sha256'].items():require(sha(root/label)==expected_hash,'Capture receipt closure bytes differ')
    state=read(root/'results-decoder-r4/status.json');container=read(root/'execution/container-finished.json');host=read(root/'execution/host-finished.json');allocation=read(root/'execution/allocation.json')
    require(state.get('logical_block')==4 and state.get('native_block')==1 and type(state.get('finished_mono_ns')) is int and state.get('execution') in ('completed','failed'),'Closed R4 status required')
    stage='finished' if state.get('execution')=='completed' and state.get('phase')=='finished' else 'stopped'
    require(stage==receipt['stage'] and (stage=='finished' or state['execution']=='failed'),'R4 transport/controller closure differs')
    require(container.get('kind')=='independent_decoder_R4_container_closure' and container.get('source_control_sha256')==CONTROL and type(host.get('container_returncode')) is int,'Closed source-bound R4 host/container required')
    current=allocation.get('job_id');require((type(current) is int or isinstance(current,str) and current.isdigit()) and int(current) not in PRIOR,'Actual new R4 allocation ID required')
    current=int(current);require(str(state.get('allocation_id'))==str(current),'R4 allocation/status differs')
    jobs=ledger.get('jobs');require(ledger.get('authority')=='sacct' and ledger.get('grant_reserved_gpu_hours_cap')==40 and ledger.get('all_known_allocations_terminal') is True and isinstance(jobs,list) and len(jobs)==4,'Final four-job authoritative terminal ledger required')
    ids=[]
    for row in jobs:
        ident=row.get('job_id');require((type(ident) is int or isinstance(ident,str) and ident.isdigit()) and row.get('state') in TERMINAL,'Final ledger has unknown/nonterminal allocation');ids.append(int(ident))
    require(len(set(ids))==4 and set(ids)==PRIOR|{current},'Final ledger does not bind prior three plus actual R4')
    return state,container,host,current


def metadata_check(label,path):
    value=read(path)
    if label=='source-publication.json':
        require(sha(path)==PUBLICATION and value.get('published_commit')==PUBLIC_COMMIT and value.get('aux_manifest_sha256')==AUX and value.get('aux_control_sha256')==CONTROL and value.get('approval_sha256')==APPROVAL and value.get('source_bundle_sha256')==SOURCE_BUNDLE,'Source-publication identity differs')
    else:
        require(value.get('revision')=='r4' and value.get('public_commit')==PUBLIC_COMMIT and value.get('aux_manifest_sha256')==AUX and value.get('frozen_identities_sha256')==CONTROL and value.get('approval_sha256')==APPROVAL and value.get('source_publication_receipt_sha256')==PUBLICATION,'Code identity source/publication differs')


def public_label(label,canaries):
    return label if not text_issue(label,canaries) else '[withheld-path-'+hashlib.sha256(label.encode()).hexdigest()+']'


def deployment_statuses(root):
    reports=[]
    for mode,configs in (('off',('e1m1','e1m4','e2m1','e2m4')),('on',('e2m1',))):
        for config in configs:
            for level in ('low','high'):
                label=f'results-decoder-r4/{mode}/b1/decoder_jpeg_o64/{config}/{level}-audit.json';path=root/label;row={'path':label,'mode':mode,'config_id':config,'load_id':level,'status':'MISSING','original_audit_verdict':None,'qualified':False,'capture_complete':False}
                if path.is_file():
                    row['sha256']=sha(path)
                    try:
                        report=read(path);require(isinstance(report,dict),'Audit object required');verdict=report.get('audit_verdict');row.update(status='PRESENT',original_audit_verdict=verdict if verdict in ('PASS','FAIL','INCONCLUSIVE') else 'UNKNOWN',qualified=report.get('qualified') is True,capture_complete=report.get('capture_complete') is True)
                    except (OSError,ValueError,TypeError):row['status']='UNPARSEABLE'
                reports.append(row)
    return reports


def disjoint_output(output,inputs):
    require(not output.exists() and not aliased(output) and not any(aliased(p) for p in output.parents),'Fresh nonaliased public output required')
    resolved=output.resolve()
    for original in inputs:
        source=Path(original).resolve(strict=True)
        if source.is_file():source=source.parent
        require(not resolved.is_relative_to(source) and not source.is_relative_to(resolved),'Output overlaps an input directory')


def project(args,canaries):
    root=Path(args.capture_root).absolute();files=input_files(root);receipt_path=regular(args.receipt);ledger_path=regular(args.ledger);reviews=[regular(x) for x in args.review]
    receipt=read(receipt_path);ledger=read(ledger_path);state,container,host,current=validate_source(root,receipt,ledger)
    metadata=[];metadata_inputs=[]
    for label,key in (('code-identity.json','code_identity'),('source-publication.json','source_publication')):
        external=getattr(args,key,None);captured=root/label
        if captured.is_file():metadata_check(label,captured)
        if external is not None:
            path=regular(external);metadata_inputs.append(path);metadata_check(label,path)
            if captured.is_file():require(sha(captured)==sha(path),'External/captured source metadata differ')
            else:metadata.append((path,label,'attempts/r4/'+label))
    output=Path(args.output).absolute();inputs=[root,receipt_path,ledger_path,*reviews,*metadata_inputs];disjoint_output(output,inputs)
    chosen=[(path,path.relative_to(root).as_posix(),'local_reconstruction_or_replay' if path.relative_to(root).as_posix().startswith('independent-replay/') else 'closed_input_tree') for path in files if selected(path.relative_to(root).as_posix())]
    chosen_from_root=len(chosen)
    chosen += [(path,label,'external_creation_metadata') for path,label,_ in metadata]
    chosen += [(receipt_path,'byte-capture-receipt.json','external_capture_receipt'),(ledger_path,'global-resource-ledger.json','external_final_ledger')]
    chosen += [(path,f'reviews/{i:03d}'+(path.suffix if path.suffix.lower() in ('.json','.jsonl','.md','.txt') else '.txt'),'external_review') for i,path in enumerate(reviews,1)]
    require(len({label for _,label,_ in chosen})==len(chosen),'Duplicate projection destination')
    validated_hashes=PINS|receipt['closure_sha256']|{'byte-capture-receipt.json':sha(receipt_path),'global-resource-ledger.json':sha(ledger_path),'execution/allocation.json':sha(root/'execution/allocation.json')}
    validated_hashes.update({label:sha(path) for path,label,_ in chosen if label in ('code-identity.json','source-publication.json')})
    published=[];withheld=[]
    with tempfile.TemporaryDirectory(prefix='r4-safe-projection-') as temporary:
        spool=Path(temporary)
        # Mandatory forecasts are privacy-vetted before any public output is created.
        for path,label,origin in chosen:
            if label in REQUIRED_SAFE:
                temp=spool/(hashlib.sha256(label.encode()).hexdigest()+'.preflight');info=snapshot(path,temp);require(info['sha256']==PINS[label],'Required forecast changed before privacy preflight');require(inspect(temp,path.suffix.lower(),canaries) is None,'Required exact forecast is unsafe; no public output created')
        output.mkdir(parents=True,exist_ok=False)
        for index,(path,label,origin) in enumerate(chosen):
            temp=spool/(str(index)+'.raw');row={'path':public_label(label,canaries),'origin':origin,**snapshot(path,temp)}
            row['present_in_capture_archive']=True if origin=='closed_input_tree' and label in receipt['closure_sha256'] else None if origin=='closed_input_tree' else False
            if label in validated_hashes:require(row['sha256']==validated_hashes[label],'Pinned artifact changed before safe snapshot publication')
            if label=='source-publication.json':require(row['sha256']==PUBLICATION,'Publication receipt changed before safe snapshot publication')
            if origin=='external_creation_metadata':row['remote_relative_origin']='attempts/r4/'+label;row['present_in_capture_archive']=False
            issue=text_issue(label,canaries) or inspect(temp,path.suffix.lower(),canaries)
            if issue:withheld.append(row|{'reason':issue,'original_retained_privately':True});temp.unlink();continue
            target,representation=save_exact(temp,output.joinpath(*parts(label)),row);row.update(stored_path=target.relative_to(output).as_posix(),representation=representation,stored_bytes=target.stat().st_size,stored_sha256=sha(target));published.append(row);temp.unlink()
    require(REQUIRED_SAFE<={x['path'] for x in published},'Required safe forecasts unavailable')
    reports=deployment_statuses(root);off=[x for x in reports if x['mode']=='off'];on=[x for x in reports if x['mode']=='on'];all_ok=lambda rows:bool(rows) and all(x['status']=='PRESENT' and x['original_audit_verdict']=='PASS' and x['qualified'] and x['capture_complete'] for x in rows)
    record={'kind':'exact_safe_R4_result_projection','projection_complete':True,'projection_complete_scope':'All selected candidates privacy-scanned and either preserved exactly or withheld with original hash; not scientific completeness or PASS.',
      'scientific_campaign_verdict':'INCONCLUSIVE','logical_block':4,'native_block':1,'private_complete_checkpoint_sha256':receipt['sha256'],'private_archive_bytes':receipt['bytes'],'byte_capture_receipt_sha256':sha(receipt_path),'byte_capture_complete_reported':receipt['complete'],
      'frozen_source_identity':{'aux_manifest_sha256':AUX,'aux_control_sha256':CONTROL,'approval_sha256':APPROVAL,'core_manifest_sha256':CORE,'core_control_sha256':CORE_CONTROL,'candidate_sha256':CANDIDATE,'all_methods_sha256':METHODS,'source_publication_commit':PUBLIC_COMMIT},
      'closed_controller':{'execution':state['execution'],'phase':state.get('phase') if state.get('phase') in ('finished','supplement_validation','offline_audit','stopped') else 'UNKNOWN','allocation_id':current},
      'original_closure_verdicts':{'container_postflight':container.get('postflight_audit_verdict') if container.get('postflight_audit_verdict') in ('PASS','FAIL','INCONCLUSIVE') else 'UNKNOWN','host_container_returncode':host['container_returncode']},
      'required_window_audits':reports,'off_eight_original_audits_qualified':len(off)==8 and all_ok(off),'diagnostic_two_original_audits_qualified':len(on)==2 and all_ok(on),'all10_original_window_audits_qualified':len(reports)==10 and all_ok(reports),
      'final_ledger_binding':{'ledger_sha256':sha(ledger_path),'current_job_id':current,'known_job_ids':sorted(PRIOR|{current}),'all_four_terminal_reported':True,'resource_arithmetic_recomputed':False},
      'public_files':published,'withheld_selected_files':withheld,'unselected_capture_file_count':len(files)-chosen_from_root,
      'missing_optional_creation_metadata':[label for label in ('code-identity.json','source-publication.json') if not (root/label).is_file() and not any(x[1]==label for x in metadata)],
      'publisher_source_sha256':sha(Path(__file__)),
      'limits':['No original C1/R3 b1 outcome is selected or pooled; this is only the postplanned isolated R4 replicate.','Images, models, entities/prompts, configs, source captures and server/command logs are not selected. Unsafe selected files are withheld whole; raw originals are never redacted or rewritten.','The receipt complete:true means byte capture only. Original failed/partial/missing qualifications and closure verdicts remain explicit; source/score replay and resource arithmetic are separate root-reviewed reports.','External creation metadata retains exact bytes/hash and remote-relative origin; it is never claimed to have been in the archive.','Exact safe bytes may be gzip-compressed with mtime0 and both raw/stored hashes. This selective projection is not complete standalone runtime reproduction or a second network observer.']}
    target=output/'public-artifact-manifest.json'
    with target.open('x',encoding='utf-8') as out:json.dump(record,out,indent=2,allow_nan=False);out.write('\n')
    return record


def runtime_canaries(taskroot,capture_root):
    """Called only by the actual operator CLI, never on module import/tests."""
    spec=importlib.util.spec_from_file_location('R4_projection_private_profile',taskroot/'remote.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);profile,_=module.connection()
    state=read(taskroot/'private/remote-state.json');values=[profile.user,profile.host]+[x for x in state.values() if isinstance(x,str) and len(x)>12 and ('/' in x or '\\' in x)]
    def collect(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if re.sub('[^a-z0-9]','',str(key).lower()) in IDENTITY_KEYS:
                    for candidate in item if isinstance(item,list) else [item]:
                        if isinstance(candidate,str) and not safe_identity(candidate):values.append(candidate)
                collect(item)
        elif isinstance(value,list):
            for item in value:collect(item)
    for label in ('qualification/preflight/environment.json','execution/postflight-environment.json'):
        path=capture_root/label
        if path.is_file():collect(read(path))
    return tuple(sorted(set(value for value in values if value and not safe_identity(value))))


def main(argv=None):
    parser=argparse.ArgumentParser(__doc__)
    for name in ('capture-root','receipt','ledger','output'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--review',action='append',type=Path,default=[])
    parser.add_argument('--code-identity',type=Path);parser.add_argument('--source-publication',type=Path)
    args=parser.parse_args(argv);taskroot=Path(__file__).resolve().parents[1];record=project(args,runtime_canaries(taskroot,args.capture_root))
    print(json.dumps({'projection_complete':True,'scientific_campaign_verdict':'INCONCLUSIVE','public_safe_files':len(record['public_files']),'withheld_selected_files':len(record['withheld_selected_files']),'manifest_sha256':sha(args.output/'public-artifact-manifest.json')}))


if __name__=='__main__':main()
