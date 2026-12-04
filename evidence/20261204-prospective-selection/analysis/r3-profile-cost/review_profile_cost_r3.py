import hashlib,json
from pathlib import Path
r=Path(__file__).resolve().parents[1];report_path=r/'analysis/r3-profile-cost-accounting.json';report=json.loads(report_path.read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
observed=[]
for revision,stage,job,count,freeze_label in [('r2','candidate','849407',4,'freeze-candidate'),('r3','all-methods','850989',6,'freeze-empirical')]:
 root=r/'private/captures'/revision/stage/'root';s=json.loads((root/'results/status.json').read_bytes());a=json.loads((root/'execution/allocation.json').read_bytes())
 if str(a['job_id'])!=job or a['gpu_count']!=4 or len(s['attempts'])!=count or any(x['status']!='completed' for x in s['attempts']):raise ValueError('Declared complete profile stage differs')
 intervals=s['cost_intervals']
 if len(intervals)!=count or any(x['allocated_gpu_count']!=4 for x in intervals):raise ValueError('Physical profiling intervals differ')
 deployment_seconds=sum((x['end_mono_ns']-x['start_mono_ns'])/1e9 for x in intervals)
 commands=[json.loads(f.read_bytes()) for f in (root/'results/commands').glob('*.json')]
 freeze=[x for x in commands if x['label']==freeze_label]
 if len(freeze)!=1 or freeze[0]['returncode']!=0:raise ValueError('Unique successful source freeze required')
 inclusive=(freeze[0]['finished_mono_ns']-s['started_mono_ns'])/1e9
 if inclusive<deployment_seconds:raise ValueError('Nested timing envelope invalid')
 observed.append({'allocation_id':job,'status_sha256':sha(root/'results/status.json'),'deployment_seconds':deployment_seconds,'inclusive_controller_to_freeze_seconds':inclusive})
expected=report['profiling_only_summary']
if abs(sum(x['deployment_seconds'] for x in observed)-expected['sum_physical_deployment_seconds'])>1e-9 or abs(sum(x['inclusive_controller_to_freeze_seconds'] for x in observed)-expected['sum_separate_inclusive_controller_to_freeze_envelope_seconds'])>1e-9:raise ValueError('Owner stage attribution does not match independent arithmetic')
ledger_path=r/'private/resource-ledger-r3-all-methods.json';ledger=json.loads(ledger_path.read_bytes())
if sum(j['reserved_gpu_hours'] for j in ledger['jobs'])!=ledger['reserved_gpu_hours_total'] or report['whole_grant_reserved_accounting']['ledger_snapshot_sha256']!=sha(ledger_path):raise ValueError('Full independent ledger binding differs')
record={'audit_verdict':'PASS','scope':'Independent stage timing/4GPU multiplication and complete ledger-binding arithmetic only; no minimal standalone cost or performance claim',
 'scientific_campaign_verdict':'INCONCLUSIVE','owner_report_sha256':sha(report_path),'reviewer_source_sha256':sha(__file__),'independent_stage_values':observed,
 'sum_profile_envelope_minutes':sum(x['inclusive_controller_to_freeze_seconds'] for x in observed)/60,
 'full_reserved_ledger_snapshot_gpu_hours':ledger['reserved_gpu_hours_total'],'full_ledger_not_final':True,'cross_allocation_monotonic_subtraction':False,
 'limits':['Stage sums and inclusive envelopes overlap; neither replaces billing. Shared method attributions cannot be summed.',
 'Conservative common-input exposure plus additional empiricals is not a measured standalone minimum-cost algorithm comparison.']}
out=r/'analysis/r3-profile-cost-independent-review.json'
with out.open('x',encoding='utf-8') as f:json.dump(record,f,indent=2);f.write('\n')
print(json.dumps(record))
