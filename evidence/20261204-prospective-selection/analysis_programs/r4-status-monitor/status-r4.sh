source /etc/profile >/dev/null 2>&1
module load slurm
set -euo pipefail
export TZ=UTC PYTHONDONTWRITEBYTECODE=1
python3 -B - <<'PY'
import json,os,sys,subprocess
from pathlib import Path
r=Path(os.environ['EPD_CAMPAIGN_ROOT']);registry=r/'execution/task-jobs.json'
assert registry.is_file() and not registry.is_symlink(), 'Explicit fourth-attempt registry required'
report={'new_task_job_registry_exists':True};current=None
if registry.exists():
 reg=json.loads(registry.read_bytes());ids=reg['job_ids'];active=reg.get('active_attempt','.');current=(r/active).resolve()
 if not current.is_relative_to(r.resolve()):raise ValueError('Active attempt escapes the task root')
 assert active=='attempts/r4' and len(ids)==4 and ids[:3]==[849300,849407,850989], 'Require explicit fourth-attempt registry'
 report['active_attempt']=active;sys.path.insert(0,str(r/'code/execution'))
 from accounting import collect
 try:
  ledger=collect(r);report['ledger']={k:v for k,v in ledger.items() if k!='jobs'};report['jobs']=ledger['jobs']
 except Exception as e:report['accounting_exception']=type(e).__name__
 queue=subprocess.run(['squeue','-h','-j',','.join(map(str,ids)),'-o','%i|%T|%M|%l|%C|%b'],capture_output=True,text=True,timeout=20)
 report['queue_rows']=queue.stdout.splitlines()
for relative in ['execution/allocation.json','qualification/preflight/runtime.json','results-decoder-r4/status.json','execution/container-finished.json','execution/host-finished.json']:
 p=current/relative
 if p.exists():
  try:
   d=json.loads(p.read_bytes());keys=['audit_verdict','execution','phase','source_qualification_passed','job_id','start_utc','end_utc','review_deadline_utc','freeze_ready_file','error_category','postflight_audit_verdict','postflight_exception_category','container_returncode','stop_reason']
   info={k:d[k] for k in keys if k in d}
   if 'attempts' in d:info['attempts']=[{k:a.get(k) for k in ('deployment','status','error_category','cap_seconds')} for a in d['attempts']]
   report[relative]=info
  except (ValueError,OSError):report[relative]={'snapshot':'write_in_progress_or_unreadable'}
print(json.dumps(report,indent=2))
PY
