"""Generate the R4 operator only. Import/build never connects or submits jobs."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re

LEDGER_SOURCES = {
    'execution/accounting.py': '148bd7510d978a01cbc79c416f2d24c4490775d51b2b9acbb875d66f2de6b0d6',
    'execution/resource_guard.py': '892a281a65c8126095f383beec99d0a94c947be9b801c5027f4d69400946a1ca',
}
HASH_FIELDS = ('aux_manifest_sha256', 'core_manifest_sha256', 'core_control_sha256', 'prepared_manifest_sha256',
               'plan_sha256', 'policy_sha256', 'candidate_sha256', 'all_methods_sha256', 'approval_sha256',
               'frozen_identities_sha256', 'bundle_sha256', 'decoder_inputs_bundle_sha256')

REMOTE_TEMPLATE = r'''source /etc/profile >/dev/null 2>&1
module load slurm
set -euo pipefail
export TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
python3 -B - <<'PY'
import fcntl,hashlib,importlib.util,json,math,os,re,shutil,stat,subprocess,sys,tarfile,tempfile,time
from datetime import datetime,timezone
from pathlib import Path,PurePosixPath

def require(value,message):
    if not value:raise ValueError(message)

def sha(path):
    value=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(8*1024*1024),b''):value.update(block)
    return value.hexdigest()

def relative_parts(label):
    require(isinstance(label,str) and label and '\\' not in label and ':' not in label,'Unsafe relative label')
    path=PurePosixPath(label)
    require(not path.is_absolute() and all(p and p not in ('.','..') for p in label.split('/')),'Unsafe relative path')
    return path.parts

def owned_path(root,label):
    require(not Path(root).is_symlink(),'Aliased source root')
    root=Path(root).resolve();cursor=root
    for part in relative_parts(label):
        cursor=cursor/part
        require(not cursor.is_symlink(),'Symlink in owned path')
    require(cursor.resolve().is_relative_to(root),'Artifact escaped task root')
    return cursor

def regular(root,label,row=None):
    path=owned_path(root,label)
    require(path.exists() and stat.S_ISREG(path.lstat().st_mode),'Expected regular owned source')
    if row is not None:require(path.stat().st_size==row['bytes'] and sha(path)==row['sha256'],'Source bytes differ: '+label)
    return path

def inventory(root):
    root=Path(root);require(not root.is_symlink(),'Tree root symlink')
    result={}
    for path in sorted(root.rglob('*')):
        mode=path.lstat().st_mode
        require(not stat.S_ISLNK(mode) and (stat.S_ISREG(mode) or stat.S_ISDIR(mode)),'Nonregular tree member')
        if stat.S_ISREG(mode):result[path.relative_to(root).as_posix()]={'bytes':path.stat().st_size,'sha256':sha(path)}
    return result

def write_new(path,body):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as target:target.write(body)

def write_json_new(path,value):
    write_new(path,(json.dumps(value,indent=2,allow_nan=False)+'\n').encode())

def fsync_directory(path):
    descriptor=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(descriptor)
    finally:os.close(descriptor)

def tar_files(path):
    bodies={}
    with tarfile.open(path,'r:gz') as source:
        for member in source.getmembers():
            relative_parts(member.name)
            require(member.isfile() and member.name not in bodies,'Nonregular/duplicate source tar member')
            body=source.extractfile(member).read()
            require(len(body)==member.size,'Truncated tar member')
            bodies[member.name]=body
    return bodies

def manifest_rows(body):
    entries=json.loads(body)['files'];rows={}
    require(isinstance(entries,list) and entries,'Nonempty source/input inventory required')
    for row in entries:
        label=row['path'];relative_parts(label)
        require(label not in rows and type(row['bytes']) is int and row['bytes']>=0 and re.fullmatch('[0-9a-f]{64}',row['sha256']),'Malformed/duplicate inventory leaf')
        rows[label]={'bytes':row['bytes'],'sha256':row['sha256']}
    return rows

def check_registry(registry):
    ids=[849300,849407,850989]
    require(registry.get('active_attempt')=='attempts/r3' and registry.get('job_ids')==ids,'Only exact current R3 grant registry may precede R4')
    attempts=registry.get('attempts')
    require(isinstance(attempts,list) and [r.get('job_id') for r in attempts]==ids and attempts[-1].get('relative_root')=='attempts/r3','Prior attempt registry is incomplete')

def epoch(value):
    date=datetime.fromisoformat(value.replace('Z','+00:00'))
    return (date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date).timestamp()

def check_ledger(ledger,now):
    require(ledger.get('authority')=='sacct' and ledger.get('grant_reserved_gpu_hours_cap')==40 and ledger.get('all_known_allocations_terminal') is True,'Whole forty-hour terminal accounting required')
    rows=ledger.get('jobs');ids={849300,849407,850989}
    require(isinstance(rows,list) and len(rows)==3 and {r.get('job_id') for r in rows}==ids,'Exact three prior allocations required')
    costs=[];events=[]
    terminal={'COMPLETED','CANCELLED','FAILED','TIMEOUT','OUT_OF_MEMORY','NODE_FAIL','PREEMPTED','BOOT_FAIL','DEADLINE','REVOKED'}
    for row in rows:
        require(row.get('state') in terminal and row.get('gpu_count')==4 and type(row.get('elapsed_seconds')) is int and row['elapsed_seconds']>=0,'Prior job active or resource count unknown')
        start,end=epoch(row['start_utc']),epoch(row['end_utc'])
        require(start<=end<=now,'Prior allocation interval not closed')
        seconds=max(row['elapsed_seconds'],end-start,1)
        require(type(row.get('charged_seconds')) in (int,float) and math.isfinite(row['charged_seconds']) and abs(row['charged_seconds']-seconds)<1e-6,'Prior elapsed cost reset')
        require(type(row.get('reserved_gpu_hours')) in (int,float) and math.isfinite(row['reserved_gpu_hours']) and abs(row['reserved_gpu_hours']-seconds*4/3600)<1e-9,'Prior GPU cost reset')
        if row['job_id'] in (849300,849407):require(seconds>={849300:231,849407:2004}[row['job_id']],'Known failed attempt charge lost')
        costs.append(seconds*4/3600);events.extend(((start,4),(end,-4)))
    used=math.fsum(costs);remaining=40-used;active=peak=0
    for _,delta in sorted(events,key=lambda x:(x[0],x[1])):active+=delta;peak=max(peak,active)
    require(peak<=4 and ledger.get('maximum_simultaneous_allocated_gpus')==4,'Overlapping prior allocated GPUs')
    require(all(type(ledger.get(k)) in (int,float) and math.isfinite(ledger[k]) for k in ('reserved_gpu_hours_total','remaining_reserved_gpu_hours')),'Unknown cumulative accounting')
    require(used<=40 and abs(ledger['reserved_gpu_hours_total']-used)<1e-9 and abs(ledger['remaining_reserved_gpu_hours']-remaining)<1e-9,'Whole grant summary was reset')
    require(remaining>=7.05,'NOT_RUN: remaining budget below7.05GPUh')
    require(now<=epoch('2026-12-05T01:45:00Z') and now+6300<=epoch('2026-12-05T03:30:00Z'),'NOT_RUN: complete fixed6300s calendar unavailable')
    return used,remaining

def check_closed_r3(parent,expected):
    root=owned_path(parent,'attempts/r3')
    state=json.loads(regular(root,'results/status.json').read_bytes())
    ended=json.loads(regular(root,'execution/container-finished.json').read_bytes())
    require(state.get('phase') in ('finished','stopped') and state.get('execution') in ('completed','failed'),'R3 scientific controller not closed')
    require(ended.get('postflight_audit_verdict')=='PASS' and ended.get('environment_unchanged') is True,'R3 final source/model health not verified')
    stage=expected['stage'];require(stage==state['phase'],'External final checkpoint is not this closed stage')
    receipt=json.loads(regular(parent,'attempts/r3/checkpoints/'+stage+'.json').read_bytes())
    for field in ('sha256','bytes','stage','path','complete','attempt_relative_root'):
        require(receipt.get(field)==expected[field],'Actual final checkpoint receipt differs: '+field)
    require(receipt.get('complete') is True and receipt.get('closure',{}).get('container_finished') is True,'Final checkpoint predates container/S2 closure')
    final_archive=regular(parent,receipt['path'])
    require(sha(final_archive)==expected['sha256'] and final_archive.stat().st_size==expected['bytes'],'Externally pinned R3 final archive differs')
    require(sha(regular(root,'code/freeze-manifest.json'))=='0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c'
            and sha(regular(root,'code/execution/frozen-identities.json'))=='1a9966eaf720373d33df299df7ddb3bbc1844a52b4d11b23ac7d5e86c2dad836','Prior C1 controls changed')
    return root,receipt

def verify_code_bundle(path,expected):
    require(sha(path)==expected['bundle_sha256'] and Path(path).stat().st_size==expected['archive_bytes'],'R4 source bundle transfer differs')
    members=tar_files(path)
    require(hashlib.sha256(members['aux-code-manifest.json']).hexdigest()==expected['aux_manifest_sha256']
            and hashlib.sha256(members['aux-frozen-identities.json']).hexdigest()==expected['frozen_identities_sha256'],'Auxiliary source/control identity differs')
    rows=manifest_rows(members['aux-code-manifest.json'])
    require(len(rows)==expected['source_leaves'] and set(members)==set(rows)|{'aux-code-manifest.json','aux-frozen-identities.json'},'Exact R4 source member set differs')
    for label,row in rows.items():require(len(members[label])==row['bytes'] and hashlib.sha256(members[label]).hexdigest()==row['sha256'],'R4 source leaf changed')
    require(hashlib.sha256(members['freeze-manifest.json']).hexdigest()==expected['core_manifest_sha256']
            and hashlib.sha256(members['execution/frozen-identities.json']).hexdigest()==expected['core_control_sha256'],'Protected C1 controls differ')
    for label,row in manifest_rows(members['freeze-manifest.json']).items():
        require(label in members and len(members[label])==row['bytes'] and hashlib.sha256(members[label]).hexdigest()==row['sha256'],'Protected C1 source changed')
    control=json.loads(members['aux-frozen-identities.json'])
    require(control.get('kind')=='decoder_r4_frozen_execution_control','Wrong R4 control kind')
    for key in ('aux_manifest_sha256','core_manifest_sha256','core_control_sha256','prepared_manifest_sha256','plan_sha256',
                'approval_sha256','policy_sha256','candidate_sha256','all_methods_sha256'):
        require(control.get(key)==expected[key],'R4 external/control binding differs: '+key)
    require(hashlib.sha256(members['supplement-decoder-r4/plan.json']).hexdigest()==control['plan_sha256'],'R4 plan bytes changed')
    return members,control

def hydrate_inputs(old,destination,delta,expected):
    require(sha(regular(old,'prepared-manifest.json'))=='0ecad04c6130f161c026116e327b20bfb00026ef3a9509c40f5e8a352bde9f48','Original prepared source identity differs')
    require(sha(delta)==expected['decoder_inputs_bundle_sha256'] and Path(delta).stat().st_size==expected['decoder_inputs_bundle_bytes'],'R4 delta transfer differs')
    bodies=tar_files(delta);body=bodies.get('prepared-manifest.json')
    require(body is not None and hashlib.sha256(body).hexdigest()==expected['prepared_manifest_sha256'],'R4 prepared inventory differs')
    rows=manifest_rows(body);require('prepared-manifest.json' not in rows,'Self-inventoried input manifest')
    require(set(bodies)==set(expected['input_delta_paths']),'Unexpected/omitted input delta member')
    require(not Path(destination).exists(),'Fresh independent R4 inputs required')
    Path(destination).mkdir(parents=True);reused=changed=0;needed={'prepared-manifest.json'}
    for label,row in rows.items():
        candidate=owned_path(old,label);target=owned_path(destination,label)
        if candidate.exists():regular(old,label)
        same=candidate.is_file() and candidate.stat().st_size==row['bytes'] and sha(candidate)==row['sha256']
        if same:
            require(label not in bodies,'Delta includes an unchanged original member')
            target.parent.mkdir(parents=True,exist_ok=True)
            with candidate.open('rb') as source,target.open('xb') as output:shutil.copyfileobj(source,output)
            reused+=1
        else:
            needed.add(label);value=bodies.get(label)
            require(value is not None and len(value)==row['bytes'] and hashlib.sha256(value).hexdigest()==row['sha256'],'New input delta absent/changed: '+label)
            write_new(target,value);changed+=1
        regular(destination,label,row)
    require(set(bodies)==needed and reused==116 and changed==6,'R4 exact116reuse/6delta split differs')
    write_new(Path(destination)/'prepared-manifest.json',body)
    exact={**rows,'prepared-manifest.json':{'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()}}
    require(inventory(destination)==exact and sha(Path(destination)/'plan.json')==expected['plan_sha256'],'Hydrated input leaf set/plan differs')
    return {'reused_original_files':reused,'delta_files':changed,'total_files':len(exact),'prepared_manifest_sha256':expected['prepared_manifest_sha256']}

def durable_intent(path,value):
    path=Path(path)
    with path.open('x',encoding='utf-8') as stream:
        json.dump(value,stream,indent=2,allow_nan=False);stream.write('\n');stream.flush();os.fsync(stream.fileno())
    fsync_directory(path.parent)

parent=Path(os.environ['EPD_CAMPAIGN_ROOT']).resolve();expected=EXPECTED_IDENTITY;checkpoint=EXPECTED_CHECKPOINT
publication=EXPECTED_PUBLICATION;publication_raw=EXPECTED_PUBLICATION_RAW;ledger_sources=EXPECTED_LEDGER_SOURCES
lockpath=owned_path(parent,'execution/submission.lock')
if lockpath.exists():regular(parent,'execution/submission.lock')
lock=lockpath.open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
registry_path=regular(parent,'execution/task-jobs.json');registry=json.loads(registry_path.read_bytes());check_registry(registry)
intent_path=owned_path(parent,'execution/submission-intent-r4.json')
require(not intent_path.exists(),'R4 durable intent already exists; no automatic resubmission')
root=owned_path(parent,'attempts/r4');require(not root.exists(),'Partial/final R4 root already exists; preserve it')
old,receipt=check_closed_r3(parent,checkpoint)
for label,value in ledger_sources.items():require(sha(regular(parent,'code/'+label))==value,'Approved accounting source changed')
sys.path.insert(0,str(parent/'code/execution'))
from accounting import collect
ledger=collect(parent);used,remaining=check_ledger(ledger,time.time())
members,control=verify_code_bundle(regular(parent,'staging/code-frozen-r4.tar.gz'),expected)
approval_source=regular(parent,'staging/r4-approval.json')
require(sha(approval_source)==control['approval_sha256'],'R4 source/input approval transfer changed')
root.mkdir(parents=True);code=root/'code';code.mkdir()
for label,body in members.items():write_new(owned_path(code,label),body)
execution=root/'execution';execution.mkdir()
write_json_new(execution/'prior-resource-ledger.json',ledger)
write_json_new(execution/'source-R3-final-checkpoint.json',receipt)
inputs=hydrate_inputs(old/'prepared-v2',root/'prepared-decoder-r4',regular(parent,'staging/decoder-inputs-r4.tar.gz'),expected)
write_json_new(execution/'input-reconstruction.json',inputs)
write_new(root/'r4-approval.json',approval_source.read_bytes())
for name,value in (('candidate-freeze.json',control['candidate_sha256']),('all-methods-freeze.json',control['all_methods_sha256'])):
    source=regular(old,'results/'+name);require(sha(source)==value,'Original published forecast changed')
    write_new(root/'forecasts'/name,source.read_bytes())
write_new(root/'source-publication.json',publication_raw)
write_json_new(root/'code-identity.json',{'revision':'r4','public_commit':publication['published_commit'],'branch':publication['branch'],
    'source_publication_receipt_sha256':hashlib.sha256(publication_raw).hexdigest(),'source_R3_final_checkpoint_sha256':checkpoint['sha256'],
    'prior_job_ids':[849300,849407,850989],**expected})
# Every new module's bytes are checked before importing it. No old17:30/full-
# campaign resource admission is invoked for this independent short phase.
module_path=regular(code,'supplement-decoder-r4/execution/admission.py')
spec=importlib.util.spec_from_file_location('verified_R4_operator_guard',module_path)
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
controls,plan,approval=guard.source_contract(root,code,expected['frozen_identities_sha256'])
guard.prior_ledger(ledger,plan['allocation']['required_prior_job_ids'])
used,remaining=check_ledger(ledger,time.time())
require(guard.epoch(approval['approved_utc'])<time.time(),'Source/input approval must precede submission')
jobname='epd-decoder-r4-'+expected['aux_manifest_sha256'][:8]
existing=subprocess.run(['squeue','--me','--noheader','--format=%j'],capture_output=True,text=True,check=True,timeout=20)
require(jobname not in existing.stdout.splitlines(),'Possible unrecorded R4 job; reconcile before continuing')
check_ledger(ledger,time.time())
submission_time=time.time()
intent={'status':'SUBMITTING_ACCEPTANCE_UNKNOWN','revision':'r4','prior_job_ids':[849300,849407,850989],
    'charged_prior_reserved_gpu_hours':used,'remaining_reserved_gpu_hours':remaining,'requested_seconds':6300,
    'job_name':jobname,'attempt_relative_root':'attempts/r4','source_commit':publication['published_commit'],
    'aux_manifest_sha256':control['aux_manifest_sha256'],'source_control_sha256':expected['frozen_identities_sha256'],
    'source_approval_sha256':control['approval_sha256'],'source_R3_final_checkpoint_sha256':checkpoint['sha256'],
    'recorded_utc_epoch':submission_time,'automatic_retry_allowed':False}
durable_intent(intent_path,intent)
check_ledger(ledger,time.time())
args=['sbatch','--parsable','--account='+os.environ['EPD_ACCOUNT'],'--partition=normal','--nodes=1','--ntasks=1',
    '--cpus-per-task=32','--mem=96G','--gpus-per-node=4','--time=01:45:00','--deadline=2026-12-05T03:30:00',
    '--signal=B:TERM@30','--job-name='+jobname,'--output='+str(root/'job-%j.out'),
    str(code/'supplement-decoder-r4/execution/campaign.sbatch')]
environment={**os.environ,'EPD_CAMPAIGN_ROOT':str(root),'EPD_R4_CONTROL_SHA':expected['frozen_identities_sha256']}
try:result=subprocess.run(args,capture_output=True,text=True,env=environment,timeout=30)
except subprocess.TimeoutExpired:
    write_json_new(execution/'submission-ambiguous.json',{'status':'AMBIGUOUS_ACCEPTANCE','automatic_retry_allowed':False})
    raise SystemExit('R4 acceptance unknown; intent retained; owner must reconcile squeue+sacct, never auto-resubmit')
if result.returncode:
    write_json_new(execution/'submission-error.json',{'returncode':result.returncode,'stderr':result.stderr,'automatic_retry_allowed':False})
    raise SystemExit('R4 not confirmed; private error and durable intent retained; no automatic retry')
receipt_text=result.stdout.strip()
require(re.fullmatch('[0-9]+(?:;[A-Za-z0-9_.-]+)?',receipt_text) is not None,'Ambiguous R4 receipt; retain intent and reconcile')
job=int(receipt_text.split(';')[0]);require(job>0 and job not in registry['job_ids'],'Repeated/invalid task receipt; retain intent')
registry['job_ids'].append(job);registry['active_attempt']='attempts/r4'
registry['attempts'].append({'job_id':job,'relative_root':'attempts/r4','source_commit':publication['published_commit'],
                            'requested_seconds':6300,'aux_manifest_sha256':control['aux_manifest_sha256']})
with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=registry_path.parent,delete=False) as stream:
    json.dump(registry,stream,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno());temporary=stream.name
os.replace(temporary,registry_path);fsync_directory(registry_path.parent)
write_json_new(execution/'task-jobs.json',{'job_ids':[job],'global_job_registry_relative_to_attempt':'../../execution/task-jobs.json','requested_seconds':6300})
print(json.dumps({'submitted_job_id':job,'revision':'r4','source_commit':publication['published_commit'],
    'prior_reserved_gpu_hours':used,'maximum_new_requested_GPUh':7,'unrequested_margin_GPUh':remaining-7,
    'whole_grant_cap_GPUh':40,'input_reconstruction':inputs,'source_R3_checkpoint_sha256':checkpoint['sha256']}))
PY
'''


def load(path):
    return json.loads(Path(path).read_bytes())


def validate_identity(value):
    for key in HASH_FIELDS:
        if not isinstance(value.get(key), str) or re.fullmatch('[0-9a-f]{64}', value[key]) is None:
            raise ValueError('Explicit SHA256 identity required: ' + key)
    for key in ('archive_bytes', 'source_leaves', 'decoder_inputs_bundle_bytes'):
        if type(value.get(key)) is not int or value[key] <= 0:
            raise ValueError('Positive source/input count required: ' + key)
    if value['core_manifest_sha256'] != '0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c' or value['core_control_sha256'] != '1a9966eaf720373d33df299df7ddb3bbc1844a52b4d11b23ac7d5e86c2dad836':
        raise ValueError('Original C1 controls must remain exact')
    paths = value.get('input_delta_paths')
    if not isinstance(paths, list) or len(paths) != 7 or len(set(paths)) != 7 or 'prepared-manifest.json' not in paths:
        raise ValueError('Exact six changed inputs plus manifest required')
    for label in paths:
        if not isinstance(label, str) or not label or '\\' in label or ':' in label or label.startswith('/') or any(p in ('', '.', '..') for p in label.split('/')):
            raise ValueError('Unsafe delta label')
    return {k: value[k] for k in (*HASH_FIELDS, 'archive_bytes', 'source_leaves', 'decoder_inputs_bundle_bytes', 'input_delta_paths')}


def validate_checkpoint(value):
    stage = value.get('stage')
    if stage not in ('finished', 'stopped') or value.get('complete') is not True or value.get('attempt_relative_root') != 'attempts/r3':
        raise ValueError('Externally pinned complete final R3 receipt required')
    if value.get('path') != 'attempts/r3/checkpoints/' + stage + '.tar.gz' or value.get('closure', {}).get('container_finished') is not True:
        raise ValueError('Final R3 receipt path/closure differs from checkpoint producer')
    if re.fullmatch('[0-9a-f]{64}', value.get('sha256', '')) is None or type(value.get('bytes')) is not int or value['bytes'] <= 0:
        raise ValueError('Exact external final archive SHA/bytes required')
    return {key: value[key] for key in ('stage', 'complete', 'attempt_relative_root', 'path', 'sha256', 'bytes')}


def validate_publication(value, expected):
    required = {'published_commit', 'branch', 'source_bundle_sha256', 'aux_control_sha256'}
    optional = {'aux_manifest_sha256', 'approval_sha256', 'verified_by', 'recorded_utc'}
    if not required <= set(value) or set(value) - required - optional:
        raise ValueError('Explicit public source receipt schema required')
    if re.fullmatch('[0-9a-f]{40}', value.get('published_commit', '')) is None or value.get('branch') != 'evidence/prospective-selection-20261204':
        raise ValueError('Exact published source commit/branch required')
    if value.get('source_bundle_sha256') != expected['bundle_sha256'] or value.get('aux_control_sha256') != expected['frozen_identities_sha256']:
        raise ValueError('Published source receipt does not bind this approved bundle/control')
    for key in ('aux_manifest_sha256', 'approval_sha256'):
        if key in value and value[key] != expected[key]:
            raise ValueError('Optional published source binding differs: ' + key)
    if 'verified_by' in value and not isinstance(value['verified_by'], str):
        raise ValueError('Malformed publisher verification note')
    if 'recorded_utc' in value:
        from datetime import datetime
        stamp = datetime.fromisoformat(value['recorded_utc'].replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            raise ValueError('Publication timestamp requires timezone')
    return value


def build(identity_path, source_commit_path, checkpoint_path, output):
    expected = validate_identity(load(identity_path))
    publication_raw = Path(source_commit_path).read_bytes()
    publication = validate_publication(json.loads(publication_raw), expected)
    checkpoint = validate_checkpoint(load(checkpoint_path))
    substitutions = {'EXPECTED_IDENTITY': expected, 'EXPECTED_CHECKPOINT': checkpoint, 'EXPECTED_PUBLICATION': publication,
                     'EXPECTED_PUBLICATION_RAW': publication_raw, 'EXPECTED_LEDGER_SOURCES': LEDGER_SOURCES}
    script = re.sub(r'\bEXPECTED_[A-Z_]+\b', lambda match: repr(substitutions[match.group(0)]), REMOTE_TEMPLATE)
    ast.parse(script.split("python3 -B - <<'PY'\n", 1)[1].rsplit('\nPY', 1)[0])
    target = Path(output)
    with target.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(script)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--identity-json', type=Path, required=True)
    parser.add_argument('--source-commit-json', type=Path, required=True)
    parser.add_argument('--final-checkpoint-identity', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    arguments = parser.parse_args()
    print(build(arguments.identity_json, arguments.source_commit_json, arguments.final_checkpoint_identity, arguments.output).name)
