source /etc/profile >/dev/null 2>&1
module load slurm
set -euo pipefail
export TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
python3 -B - <<'PY'
import fcntl,hashlib,json,math,os,shutil,stat,subprocess,sys,tarfile,tempfile,time
from pathlib import Path,PurePosixPath

def sha(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda:source.read(8*1024*1024),b''):result.update(block)
    return result.hexdigest()

def relative_parts(label):
    if not isinstance(label,str) or not label or '\\' in label or ':' in label:
        raise ValueError('Unsafe relative artifact label')
    path=PurePosixPath(label)
    if path.is_absolute() or any(part in ('','.','..') for part in label.split('/')):
        raise ValueError('Unsafe relative artifact path')
    return path.parts

def owned_path(root,label):
    root=Path(root).resolve();target=root.joinpath(*relative_parts(label))
    cursor=root
    for part in relative_parts(label):
        cursor=cursor/part
        if cursor.is_symlink():raise ValueError('Symlink in owned artifact path')
    if not target.resolve().is_relative_to(root):raise ValueError('Artifact escaped owned root')
    return target

def regular(root,label,row=None):
    path=owned_path(root,label)
    if not path.exists() or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError('Expected a regular owned source file')
    if row is not None and (path.stat().st_size!=row['bytes'] or sha(path)!=row['sha256']):
        raise ValueError('Regular source bytes differ: '+label)
    return path

def inventory(root):
    result={}
    for path in sorted(Path(root).rglob('*')):
        mode=path.lstat().st_mode
        if stat.S_ISLNK(mode) or not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            raise ValueError('Nonregular artifact tree member')
        if stat.S_ISREG(mode):
            result[path.relative_to(root).as_posix()]={'bytes':path.stat().st_size,'sha256':sha(path)}
    return result

def copy_rows(origin,destination,rows):
    if Path(destination).exists():raise ValueError('Physical copy destination must be fresh')
    Path(destination).mkdir(parents=True)
    for label,row in rows.items():
        source=regular(origin,label,row);target=owned_path(destination,label)
        target.parent.mkdir(parents=True,exist_ok=True)
        with source.open('rb') as original,target.open('xb') as output:shutil.copyfileobj(original,output)
        regular(destination,label,row)
    if inventory(destination)!=rows:raise ValueError('Physical copy leaf set differs')

def tar_files(path):
    result={}
    with tarfile.open(path,'r:gz') as archive:
        for member in archive.getmembers():
            relative_parts(member.name)
            if not member.isfile() or member.name in result:raise ValueError('Nonregular or duplicate tar member')
            body=archive.extractfile(member).read()
            if len(body)!=member.size:raise ValueError('Truncated tar member')
            result[member.name]=body
    return result

def write_new(path,body):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as stream:stream.write(body)

def write_json_new(path,value):
    write_new(path,(json.dumps(value,indent=2,allow_nan=False)+'\n').encode())

def fsync_directory(path):
    descriptor=os.open(path,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
    try:os.fsync(descriptor)
    finally:os.close(descriptor)

def hydrate_secondary(old_prepared,destination,tarpath,controls,expected):
    if sha(tarpath)!=expected['secondary_inputs_bundle_sha256'] or Path(tarpath).stat().st_size!=expected['secondary_inputs_bundle_bytes']:
        raise ValueError('S2 delta transfer identity differs')
    members=tar_files(tarpath)
    manifest=members.get('prepared-manifest.json')
    if manifest is None or hashlib.sha256(manifest).hexdigest()!=controls['secondary_S2_input_manifest_sha256']:
        raise ValueError('S2 exact prepared inventory identity differs')
    entries=json.loads(manifest)['files'];rows={row['path']:{'bytes':row['bytes'],'sha256':row['sha256']} for row in entries}
    if len(rows)!=len(entries) or 'prepared-manifest.json' in rows:raise ValueError('Duplicate or self-inventoried S2 leaf')
    if Path(destination).exists():raise ValueError('Require fresh independent S2 prepared root')
    Path(destination).mkdir(parents=True)
    needed={'prepared-manifest.json'}
    reused=delta=0
    for label,row in rows.items():
        candidate=owned_path(old_prepared,label);target=owned_path(destination,label)
        if candidate.exists():
            # Existing symlink/nonregular files never silently trigger a fallback.
            regular(old_prepared,label)
        same=candidate.is_file() and candidate.stat().st_size==row['bytes'] and sha(candidate)==row['sha256']
        if same:
            target.parent.mkdir(parents=True,exist_ok=True)
            with candidate.open('rb') as source,target.open('xb') as output:shutil.copyfileobj(source,output)
            reused+=1
        else:
            needed.add(label);body=members.get(label)
            if body is None or len(body)!=row['bytes'] or hashlib.sha256(body).hexdigest()!=row['sha256']:
                raise ValueError('S2 new leaf missing or changed in delta: '+label)
            write_new(target,body);delta+=1
        regular(destination,label,row)
    if set(members)!=needed:raise ValueError('S2 archive contains omitted or non-delta extra members')
    write_new(Path(destination)/'prepared-manifest.json',manifest)
    exact={**rows,'prepared-manifest.json':{'bytes':len(manifest),'sha256':hashlib.sha256(manifest).hexdigest()}}
    if inventory(destination)!=exact:raise ValueError('S2 hydrated exact leaf set differs')
    if sha(Path(destination)/'s2-plan.json')!=controls['secondary_S2_plan_sha256']:
        raise ValueError('S2 pre-validation plan identity differs')
    return {'reused_exact_original_files':reused,'delta_files':delta,'total_files':len(exact),'prepared_manifest_sha256':controls['secondary_S2_input_manifest_sha256']}

parent=Path(os.environ['EPD_CAMPAIGN_ROOT']).resolve();expected={'code_manifest_sha256': '0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c', 'policy_sha256': 'a07570b84f39297c097e04565331084121ea39e737bc8dc439ccea6360d5d13e', 'input_manifest_sha256': '6c47d913de11f4be827abe5cee48746ba03c68dc6d784da8e811b98ebdca61fc', 'resume_manifest_sha256': 'c0bcd2369c9b3c3205fbeaf8866ebbc47ca77d5d10a09e7932fcda4da7f19d88', 'resume_approval_sha256': 'cd900c7b77db05fe510697820437d070e1e369047e85ca7468d3cebf2726b59e', 'secondary_S2_enabled': True, 'secondary_S2_input_manifest_sha256': '2316b054e0e47de5e8d8fe9ef36ec54a4f9de9474145f82b177651eaa991e505', 'secondary_S2_plan_sha256': 'fd9a9741cd0cd3b236e76ad6ff7f35776ca67b9bd532eecba0a9bfd50348aba5', 'bundle_sha256': '31ad21b3ad40fa3a4d96a128c98fd39dda3586d53f5de081c198830259a4bc78', 'frozen_identities_sha256': '1a9966eaf720373d33df299df7ddb3bbc1844a52b4d11b23ac7d5e86c2dad836', 'source_leaves': 176, 'archive_bytes': 1422403, 'secondary_inputs_bundle_sha256': 'b2ca497f2eb26b68055866a277954f5980ccc7c0c3333c687e62c6d93b9ffde5', 'secondary_inputs_bundle_bytes': 661828};commit='c75a6968a2f59fdb836a8334f19be211659a05f5'
ledger_source_sha256={'execution/accounting.py': '148bd7510d978a01cbc79c416f2d24c4490775d51b2b9acbb875d66f2de6b0d6', 'execution/resource_guard.py': '892a281a65c8126095f383beec99d0a94c947be9b801c5027f4d69400946a1ca'}
lockpath=owned_path(parent,'execution/submission.lock')
if lockpath.exists():regular(parent,'execution/submission.lock')
lock=lockpath.open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
registry_path=regular(parent,'execution/task-jobs.json');registry=json.loads(registry_path.read_bytes())
if registry.get('job_ids')!=[849300,849407]:raise ValueError('Only the two reconciled prior jobs may precede R3')
if not isinstance(registry.get('attempts'),list) or [r.get('job_id') for r in registry['attempts']]!=[849300,849407]:
    raise ValueError('Prior explicit attempt registry is incomplete')
if owned_path(parent,'execution/submission-intent-r3.json').exists():raise ValueError('R3 intent already exists; never automatically resubmit')
root=owned_path(parent,'attempts/r3')
if root.exists():raise ValueError('R3 attempt root must be fresh; partial preparation is retained')
for label,digest in ledger_source_sha256.items():
    if sha(regular(parent,'code/'+label))!=digest:raise ValueError('Approved cumulative ledger implementation changed')
sys.path.insert(0,str(parent/'code/execution'))
from accounting import collect,driver_prior
from resource_guard import admit_next,epoch
ledger=collect(parent)
jobs={row['job_id']:row for row in ledger['jobs']}
if (set(jobs)!={849300,849407} or ledger['all_known_allocations_terminal'] is not True
        or ledger['maximum_simultaneous_allocated_gpus']!=4
        or jobs[849300]['charged_seconds']!=231 or jobs[849407]['charged_seconds']!=2004
        or any(row['gpu_count']!=4 for row in jobs.values())
        or abs(ledger['reserved_gpu_hours_total']-(231+2004)*4/3600)>1e-12):
    raise ValueError('Actual prior allocation charges/terminal status differ; no cost reset')
prior=driver_prior(ledger)
archive=regular(parent,'staging/code-frozen-r3.tar.gz')
if sha(archive)!=expected['bundle_sha256'] or archive.stat().st_size!=expected['archive_bytes']:
    raise ValueError('R3 bundle transfer differs')
members=tar_files(archive)
if hashlib.sha256(members['freeze-manifest.json']).hexdigest()!=expected['code_manifest_sha256']:
    raise ValueError('R3 code inventory differs before extraction/import')
if hashlib.sha256(members['execution/frozen-identities.json']).hexdigest()!=expected['frozen_identities_sha256']:
    raise ValueError('R3 frozen controls differ before extraction/import')
manifest=json.loads(members['freeze-manifest.json']);entries=manifest['files']
code_rows={row['path']:{'bytes':row['bytes'],'sha256':row['sha256']} for row in entries}
if len(code_rows)!=len(entries) or set(members)!=set(code_rows)|{'freeze-manifest.json','execution/frozen-identities.json'}:
    raise ValueError('R3 exact code member set differs')
root.mkdir(parents=True);code=root/'code';code.mkdir()
for label,body in members.items():write_new(owned_path(code,label),body)
for label,row in code_rows.items():regular(code,label,row)
controls=json.loads((code/'execution/frozen-identities.json').read_bytes())
for field in ('code_manifest_sha256','policy_sha256','input_manifest_sha256','resume_manifest_sha256','resume_approval_sha256',
              'secondary_S2_enabled','secondary_S2_input_manifest_sha256','secondary_S2_plan_sha256'):
    if controls.get(field)!=expected[field]:raise ValueError('R3 external/frozen identity differs: '+field)
if sha(code/'plan/campaign-policy.json')!=controls['policy_sha256']:raise ValueError('Original policy differs')
migration_path=regular(code,'plan/resume-migration.json')
if sha(migration_path)!=controls['resume_manifest_sha256']:raise ValueError('R3 migration control differs')
migration=json.loads(migration_path.read_bytes())
if len(migration['source_files'])!=682 or migration.get('source_allocation_id')!='849407':
    raise ValueError('Unexpected closed R2 source inventory')
old=owned_path(parent,'attempts/r2')
if (old/'results/freezes/candidate-reviewed.json').exists():raise ValueError('No original R2 approval token may be invented')
copy_rows(old,root/'resume-source',migration['source_files'])
prepared_rows={label[len('prepared-v2/'):]:row for label,row in migration['source_files'].items() if label.startswith('prepared-v2/')}
copy_rows(root/'resume-source/prepared-v2',root/'prepared-v2',prepared_rows)
if sha(root/'prepared-v2/prepared-manifest.json')!=migration['complete_prepared_manifest_sha256'] or sha(root/'prepared-v2/input-manifest.json')!=controls['input_manifest_sha256']:
    raise ValueError('Fresh original prepared identities differ')
approval_source=regular(parent,'staging/resume-approval-r3.json')
if sha(approval_source)!=controls['resume_approval_sha256']:raise ValueError('Prospective R3 approval transfer differs')
write_new(root/'resume-approval.json',approval_source.read_bytes())
approval=json.loads((root/'resume-approval.json').read_bytes())
if (approval.get('approved_before_allocation') is not True or approval.get('approved_before_empirical') is not True
        or epoch(approval['approved_utc'])>=time.time()
        or approval.get('prior_reserved_gpu_hours_minimum')!=ledger['reserved_gpu_hours_total']):
    raise ValueError('Approval chronology or whole-grant charge binding differs')
# All imported code is byte-verified before any of its modules are imported.
sys.path.insert(0,str(code/'harness'))
import resume as resume_tools
resume_tools.verify(root/'resume-source',code,migration_path,controls['resume_manifest_sha256'],root/'resume-approval.json',controls['resume_approval_sha256'])
if controls['secondary_S2_enabled'] is not True:raise ValueError('Expected separately frozen optional S2 control')
secondary=hydrate_secondary(old/'prepared-v2',root/'secondary-prepared',regular(parent,'staging/secondary-inputs-r3.tar.gz'),controls,expected)
execution=root/'execution';execution.mkdir()
write_json_new(execution/'prior-ledger.json',prior)
write_json_new(execution/'prior-resource-ledger.json',ledger)
write_json_new(execution/'secondary-input-reconstruction.json',secondary)
old_identity=json.loads((root/'resume-source/code-identity.json').read_bytes())
write_json_new(root/'code-identity.json',{'public_commit':commit,'revision':'r3','parent_source_commit':old_identity['public_commit'],
    'prior_job_ids':[849300,849407],'source_resume_manifest_sha256':controls['resume_manifest_sha256'],**expected})
authority=json.loads((code/'plan/authority.json').read_bytes());now=time.time()
seconds=min(33720,36000,math.floor(prior['remaining_reserved_gpu_hours']*3600/4+1e-9),math.floor(epoch(authority['gpu_hard_stop_utc'])-now))
seconds=seconds//60*60
admit_next(ledger,now,epoch(authority['gpu_hard_stop_utc']),epoch(authority['latest_full_budget_actual_start_utc']),seconds,32040)
jobname='epd-sel4-r3-'+expected['code_manifest_sha256'][:8]
existing=subprocess.run(['squeue','--me','--noheader','--format=%j'],capture_output=True,text=True,check=True,timeout=20)
if jobname in existing.stdout.splitlines():raise ValueError('Possible unrecorded R3 task job')
hours,remainder=divmod(seconds,3600);minutes,secs=divmod(remainder,60)
args=['sbatch','--parsable','--account='+os.environ['EPD_ACCOUNT'],'--partition=normal','--nodes=1','--ntasks=1',
      '--cpus-per-task=32','--mem=96G','--gpus-per-node=4',f'--time={hours:02}:{minutes:02}:{secs:02}',
      '--deadline=2026-12-05T03:30:00','--signal=B:TERM@30','--job-name='+jobname,
      '--output='+str(root/'job-%j.out'),str(code/'execution/campaign.sbatch')]
submission_time=time.time()
if epoch(approval['approved_utc'])>=submission_time:raise ValueError('Approval must precede submission')
intent={'status':'SUBMITTING_ACCEPTANCE_UNKNOWN','revision':'r3','prior_job_ids':list(registry['job_ids']),
        'charged_prior_reserved_gpu_hours':ledger['reserved_gpu_hours_total'],'remaining_reserved_gpu_hours':prior['remaining_reserved_gpu_hours'],
        'requested_seconds':seconds,'job_name':jobname,'source_commit':commit,'code_manifest_sha256':expected['code_manifest_sha256'],
        'resume_manifest_sha256':controls['resume_manifest_sha256'],'resume_approval_sha256':controls['resume_approval_sha256'],
        'attempt_relative_root':'attempts/r3','recorded_utc_epoch':submission_time,'automatic_retry_allowed':False}
intent_path=owned_path(parent,'execution/submission-intent-r3.json')
with intent_path.open('x') as stream:
    json.dump(intent,stream,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno())
fsync_directory(intent_path.parent)
environment={**os.environ,'EPD_CAMPAIGN_ROOT':str(root)}
try:result=subprocess.run(args,capture_output=True,text=True,env=environment,timeout=30)
except subprocess.TimeoutExpired:
    write_json_new(execution/'submission-ambiguous.json',{'status':'AMBIGUOUS_ACCEPTANCE','automatic_retry_allowed':False})
    raise SystemExit('R3 acceptance unknown; explicit squeue+sacct reconciliation required, never automatically resubmit')
if result.returncode:
    write_json_new(execution/'submission-rejected.json',{'returncode':result.returncode,'stderr':result.stderr,'automatic_retry_allowed':False})
    raise SystemExit('R3 submission rejected; private error retained and no automatic retry')
raw=result.stdout.strip().split(';')[0]
if not raw.isdigit():raise ValueError('Ambiguous R3 receipt; durable intent retained')
job=int(raw)
if job in registry['job_ids']:raise ValueError('Repeated task job receipt; intent retained')
registry['job_ids'].append(job);registry['active_attempt']='attempts/r3'
registry['attempts'].append({'job_id':job,'relative_root':'attempts/r3','source_commit':commit,'requested_seconds':seconds})
with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=registry_path.parent,delete=False) as stream:
    json.dump(registry,stream,indent=2);stream.write('\n');stream.flush();os.fsync(stream.fileno());temporary=stream.name
os.replace(temporary,registry_path);fsync_directory(registry_path.parent)
write_json_new(execution/'task-jobs.json',{'job_ids':[job],'global_job_registry_relative_to_attempt':'../../execution/task-jobs.json','requested_seconds':seconds})
print(json.dumps({'submitted_job_id':job,'revision':'r3','prior_reserved_gpu_hours_charged':prior['charged_reserved_gpu_hours'],
                  'maximum_new_reserved_gpu_hours':seconds*4/3600,'cumulative_reserved_gpu_hours_cap':40,'source_commit':commit,
                  'resume_source_files':len(migration['source_files']),'secondary_input_reconstruction':secondary}))
PY
