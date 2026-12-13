"""Create/check a source-bound *closed* probe prerequisite, never run a job."""
import argparse
import hashlib
import json
from pathlib import Path
import re

PROBE_FREEZE='f6e49345892a89dfd4568df589c27ebc158b0564bf5c9d447177cde9fb3a2e40'
PROBE_PACKAGE='2432f5948cbc4e0cfe217fed9542386df264e8e694f8fe6d68cb499c3d467550'
FILES={'audit':'plan/probe-audit.json','controller':'plan/probe-controller-final.json','status':'plan/probe-deployment-status.json'}
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def require(ok,message):
    if not ok:raise ValueError(message)
def check_reports(audit,controller,status,audit_sha):
    require(audit.get('kind')=='InternVL2_5_stage0_mechanical_runtime_probe' and audit.get('probe_verdict')=='PASS' and audit.get('issues')==[],'Probe audit did not pass')
    rows=audit.get('requests',[])
    require(len(rows)==6 and {(r.get('expected_T'),r.get('output_tokens')) for r in rows}=={(t,o) for t in (1,6,13) for o in (8,64)} and all(r.get('probe_verdict')=='PASS' and r.get('actual_T')==r.get('expected_T') and r.get('actual_V')==256*r.get('expected_T') for r in rows),'Six actual native probe witnesses not qualified')
    require(controller.get('execution')=='completed' and controller.get('probe_verdict')=='PASS' and controller.get('audit_sha256')==audit_sha,'Probe controller not closed/linked')
    require(status.get('execution')=='completed' and status.get('encoders')==1 and status.get('pd')==1 and all(status.get(k) is True for k in ('allocated_gpus_idle','children_reaped','ec_directory_removed','metrics_collector_stopped')) and status.get('cleanup_deadline_reached') is False,'Probe deployment cleanup unverified')
def generate(code,job_id,source_commit):
    require(type(job_id) is int and job_id>0 and re.fullmatch('[0-9a-f]{40}',source_commit) is not None,'Explicit probe job/publicsource identity required')
    require(job_id==881261 and source_commit=='9f4dce718b9c19361be434debd897da3bc31173a','Verified retry provenance')
    docs={k:json.loads((code/v).read_bytes()) for k,v in FILES.items()};pins={v:sha(code/v) for v in FILES.values()}
    check_reports(docs['audit'],docs['controller'],docs['status'],pins[FILES['audit']])
    return {'schema_version':1,'stage':'iv25-probe-v2','job_id':job_id,'source_commit':source_commit,'source_freeze_sha256':PROBE_FREEZE,'package_manifest_sha256':PROBE_PACKAGE,'probe_verdict':'PASS','closed':True,'source_files':pins,'scientific_verdict':'INCONCLUSIVE','scope':'Six fixed mechanical probe witnesses and cleanup only, not full transfer/performance acceptance'}
def verify(code,record):
    require(record.get('source_freeze_sha256')==PROBE_FREEZE and record.get('package_manifest_sha256')==PROBE_PACKAGE and record.get('stage')=='iv25-probe-v2' and record.get('probe_verdict')=='PASS' and record.get('closed') is True,'Wrong probe/source prerequisite')
    expected=generate(code,record['job_id'],record['source_commit'])
    require(record.get('source_files')==expected['source_files'],'Probe prerequisite raw report hashes differ')
    return expected
if __name__=='__main__':
    p=argparse.ArgumentParser(__doc__);p.add_argument('--code',type=Path,required=True);p.add_argument('--job-id',type=int,required=True);p.add_argument('--source-commit',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    record=generate(a.code,a.job_id,a.source_commit)
    with a.output.open('x',encoding='utf-8',newline='\n') as f:json.dump(record,f,indent=2);f.write('\n')
    print(sha(a.output))
