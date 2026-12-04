"""R3-only provenance adapter; unchanged legacy evaluator owns all scoring.

The sole exception is an explicitly approved, exact R2 common-only candidate
whose original ready record names the original driver. No old approval is
invented. All-methods ready must still name the actual R3 driver.
"""
import argparse
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import types

VERSION = 'selection-evaluation-r3-migration-1.0.0'
LEGACY_SHA256 = '01e3e4d35c63a4d74bbdf3bcdec22dfa3fbe67bb114473e5edd7db9523bee971'
SOURCE_ALLOCATION = '849407'
SOURCE_DRIVER_SHA256 = '03f4b379f5ac5bf91141bfd48db24f871207ac6110112b71ef8cdf41d9b53da4'
PRIOR_RESERVED_GPU_HOURS_MINIMUM = (231 + 2004) * 4 / 3600
PROTECTED = (
    'plan/authority.json', 'plan/campaign-policy.json', 'harness/runtime_adapter.py',
    'harness/runtime_hook.py', 'harness/pool.py', 'harness/qualification.py',
    'harness/client_v2.py', 'harness/wire_v2.py', 'harness/pd_profile.py',
    'harness/ownership.py', 'validator/selection_audit_v2.py',
    'predictor/predict.py', 'predictor/reduce_common.py',
    'predictor/reduce_empirical.py', 'predictor/rules-v1.json',
    'input-identities/profile-schedules-manifest.json',
)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def legacy(code):
    path = Path(code)/'validator/evaluate_selection.py'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != LEGACY_SHA256:
        raise ValueError('approved legacy evaluator identity differs')
    module = types.ModuleType('immutable_selection_evaluator')
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


def epoch(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('timezone-aware migration approval required')
    return result.timestamp()


def migration_binding(base, args, root, code):
    folder = Path(args.candidate).parent
    provenance = folder/'resume-provenance'
    manifest_path = provenance/'migration.json'
    approval_path = provenance/'migration-approved.json'
    if sha(manifest_path) != args.resume_manifest_sha256 or sha(approval_path) != args.resume_approval_sha256:
        raise ValueError('published migration/approval identity differs')
    m, approval = base.load(manifest_path), base.load(approval_path)
    state = base.load(folder/'status.json')
    if (m.get('kind') != 'closed_common_only_resume_v1'
            or m.get('source_allocation_id') != SOURCE_ALLOCATION
            or m.get('source_driver_sha256') != SOURCE_DRIVER_SHA256
            or m.get('original_candidate_approval_issued') is not False
            or m.get('validation_outcome_access') is not False
            or m.get('new_approval_required_before_allocation') is not True):
        raise ValueError('unsupported common-only migration scope')
    current_driver = sha(code/'harness/driver.py')
    if (m.get('r3_driver_sha256') != current_driver
            or m.get('resume_helper_sha256') != sha(code/'harness/resume.py')
            or m.get('policy_sha256') != args.policy_sha256):
        raise ValueError('migration current implementation/policy differs')
    if (m.get('candidate_sha256') != args.candidate_sha256
            or m.get('candidate_ready_sha256') != args.candidate_ready_sha256
            or m.get('static_input_manifest_sha256') != sha(Path(args.prepared)/'input-manifest.json')
            or m.get('complete_prepared_manifest_sha256') != sha(Path(args.prepared)/'prepared-manifest.json')):
        raise ValueError('migration candidate/inputs differ')
    required_approval = {
        'kind':'r3_common_resume_candidate_approval', 'audit_verdict':'PASS',
        'resume_manifest_sha256':args.resume_manifest_sha256,
        'ready_sha256':m['candidate_ready_sha256'], 'artifact_sha256':m['candidate_sha256'],
        'source_driver_sha256':m['source_driver_sha256'], 'resumed_driver_sha256':current_driver,
        'source_allocation_id':SOURCE_ALLOCATION, 'approved_before_allocation':True,
        'approved_before_empirical':True,
    }
    if any(approval.get(k) != v for k,v in required_approval.items()):
        raise ValueError('exact prospective R3 migration approval missing')
    allocation = base.load(root/'execution/allocation.json')
    if str(allocation['job_id']) == SOURCE_ALLOCATION or epoch(approval['approved_utc']) >= epoch(allocation['start_utc']):
        raise ValueError('migration approval does not precede fresh allocation')
    resume = state.get('resume', {})
    for key,value in {'manifest_sha256':args.resume_manifest_sha256,
                      'approval_sha256':args.resume_approval_sha256,
                      'source_allocation_id':SOURCE_ALLOCATION,
                      'fresh_allocation_id':str(allocation['job_id']),
                      'original_R2_approval_issued':False,
                      'source_driver_sha256':m['source_driver_sha256']}.items():
        if resume.get(key) != value:
            raise ValueError('controller migration record differs')
    floor = approval.get('prior_reserved_gpu_hours_minimum')
    charged = resume.get('prior_charged_gpu_hours')
    if (type(floor) not in (int,float) or not math.isfinite(floor) or floor != PRIOR_RESERVED_GPU_HOURS_MINIMUM
            or type(charged) not in (int,float) or not math.isfinite(charged) or charged < floor):
        raise ValueError('prior allocation charge is not preserved')
    source_files, imported = m.get('source_files'), m.get('import_files')
    if not isinstance(source_files, dict) or not isinstance(imported, dict) or not imported:
        raise ValueError('complete source/import inventory required')
    for label,row in imported.items():
        path = base.safe(root,label)
        if source_files.get(label) != row or path.stat().st_size != row['bytes'] or sha(path) != row['sha256']:
            raise ValueError('imported evidence differs from original bytes')
    required_imports = {'results/candidate-freeze.json','results/freezes/candidate-ready.json','results/common-index.json'}
    if not required_imports <= set(imported):
        raise ValueError('required original prediction/import records missing')
    for workload in base.WORKLOADS:
        prefix = 'results/profiles/'+workload+'/common/'
        actual = {p.relative_to(root).as_posix() for p in (root/prefix).rglob('*') if p.is_file()}
        if not actual or actual != {x for x in imported if x.startswith(prefix)}:
            raise ValueError('imported common leaf set differs')
    for name,original in [('source-status.json','results/status.json'),('source-code-identity.json','code-identity.json')]:
        path = provenance/name
        if original not in source_files or sha(path) != source_files[original]['sha256'] or path.stat().st_size != source_files[original]['bytes']:
            raise ValueError('original status/code identity differs')
    old_state = base.load(provenance/'source-status.json')
    old_identity = base.load(provenance/'source-code-identity.json')
    expected_attempts = {'results/profiles/'+w+'/common/'+cell for w in base.WORKLOADS for cell in ('A','B')}
    attempts = old_state.get('attempts', [])
    if (str(old_state.get('allocation_id')) != SOURCE_ALLOCATION or old_state.get('approved_freezes')
            or len(attempts) != 4 or {x.get('deployment') for x in attempts} != expected_attempts
            or any(x.get('status') != 'completed' or x.get('config_id') != 'e1m1' for x in attempts)):
        raise ValueError('original common-only unapproved history differs')
    if (old_identity.get('code_manifest_sha256') != m.get('source_code_manifest_sha256')
            or old_identity.get('policy_sha256') != args.policy_sha256
            or old_identity.get('input_manifest_sha256') != m['static_input_manifest_sha256']):
        raise ValueError('original frozen source/input identity differs')
    if source_files.get('code/harness/driver.py',{}).get('sha256') != m['source_driver_sha256']:
        raise ValueError('old driver not bound to original source inventory')
    for label in PROTECTED:
        if source_files.get('code/'+label,{}).get('sha256') != sha(code/label):
            raise ValueError('protected scientific source changed during migration')
    if sha(folder/'freezes/candidate-reviewed.json') != args.resume_approval_sha256:
        raise ValueError('new R3 approval token differs from migration approval')
    return m, approval, state


def freeze_bindings(base, args, root, code):
    manifest, approval, state = migration_binding(base,args,root,code)
    folder = Path(args.candidate).parent/'freezes'
    result = {}
    for name,path,expected in [('candidate',Path(args.candidate),args.candidate_sha256),('all-methods',Path(args.all_methods),args.all_methods_sha256)]:
        ready,reviewed = folder/(name+'-ready.json'),folder/(name+'-reviewed.json')
        ready_sha,token_sha = sha(ready),sha(reviewed)
        if ready_sha != getattr(args,name.replace('-','_')+'_ready_sha256') or token_sha != getattr(args,name.replace('-','_')+'_reviewed_sha256'):
            raise ValueError('published freeze review identity differs')
        r,t = base.load(ready),base.load(reviewed)
        expected_driver = manifest['source_driver_sha256'] if name=='candidate' else sha(code/'harness/driver.py')
        if (r.get('stage')!=name or base.safe(root,r['artifact'])!=path.resolve() or r.get('artifact_sha256')!=expected
                or r.get('policy_sha256')!=args.policy_sha256 or r.get('driver_sha256')!=expected_driver or r.get('validation_started') is not False):
            raise ValueError('freeze ready artifact/source/policy differs')
        if t.get('audit_verdict')!='PASS' or t.get('ready_sha256')!=ready_sha or t.get('artifact_sha256')!=expected:
            raise ValueError('freeze approval does not bind artifact')
        records = [x for x in state.get('approved_freezes',[]) if x.get('stage')==name]
        expected_record = {'ready_sha256':ready_sha,'token_sha256':token_sha,'artifact_sha256':expected}
        if name=='candidate':
            expected_record.update(approval_context='r3_migrated_common_only',resume_manifest_sha256=args.resume_manifest_sha256,source_allocation_id=SOURCE_ALLOCATION)
        if len(records)!=1 or any(records[0].get(k)!=v for k,v in expected_record.items()):
            raise ValueError('controller approved-freeze record differs')
        result[name] = {'ready_sha256':ready_sha,'reviewed_sha256':token_sha,'artifact_sha256':expected}
    result['controller_status_sha256'] = sha(Path(args.candidate).parent/'status.json')
    result['migration'] = {'manifest_sha256':args.resume_manifest_sha256,'approval_sha256':args.resume_approval_sha256,
                           'source_allocation_id':SOURCE_ALLOCATION,'original_R2_approval_issued':False,
                           'approval_context':'r3_migrated_common_only'}
    return result


def evaluate(args):
    base = legacy(args.code_root)
    one = getattr(args,'resume_manifest_sha256',None)
    two = getattr(args,'resume_approval_sha256',None)
    if bool(one) != bool(two):
        raise ValueError('both published migration identities are required')
    if one:
        manifest = base.load(args.code_manifest)
        program_rows = {row['path']:row['sha256'] for row in manifest['files']}
        if (program_rows.get('validator/evaluate_selection.py') != LEGACY_SHA256
                or program_rows.get('validator/evaluate_selection_migrated.py') != sha(__file__)):
            raise ValueError('frozen manifest omits migration evaluator identities')
        base.freeze_bindings = lambda a,r,c: freeze_bindings(base,a,r,c)
    result = base.evaluate(args)
    result['evaluation_adapter'] = {'version':VERSION,'source_sha256':sha(__file__),'legacy_source_sha256':LEGACY_SHA256,
                                  'migration_used':bool(one),'scope':'Candidate original driver provenance only; legacy data qualification and all scoring unchanged.'}
    return result


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('command',choices=['evaluate'])
    for name in ('campaign-root','index','prepared','candidate','all-methods','policy','code-root','code-manifest','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    for name in ('candidate-sha256','all-methods-sha256','policy-sha256','code-manifest-sha256','candidate-ready-sha256','candidate-reviewed-sha256','all-methods-ready-sha256','all-methods-reviewed-sha256'):
        parser.add_argument('--'+name,required=True)
    parser.add_argument('--resume-manifest-sha256')
    parser.add_argument('--resume-approval-sha256')
    args = parser.parse_args()
    result = evaluate(args)
    base = legacy(args.code_root)
    if any(args.output.resolve().is_relative_to(base.safe(args.campaign_root,label)) for label in result['full_raw_deployment_leaf_sha256']):
        raise ValueError('output must not modify captured deployment')
    base.write(args.output,result)
    print(json.dumps({'output_sha256':sha(args.output),'qualified_windows':result['qualified_windows']}))


if __name__=='__main__':
    main()
