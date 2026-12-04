"""Synthetic provenance tests only; imports no experiment observations."""
import copy
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result


migrated=module('migration_adapter',Path(__file__).with_name('evaluate_selection_migrated.py'))
base_tests=module('legacy_synthetic',ROOT/'validator/test_evaluate_selection.py')
put=base_tests.put


class MigrationFixture:
    def __init__(self,root):
        self.f=base_tests.Fixture(root)
        self.root=root;self.code=self.f.code;self.folder=self.f.results;self.prov=self.folder/'resume-provenance'
        shutil.copyfile(ROOT/'validator/evaluate_selection.py',self.code/'validator/evaluate_selection.py')
        shutil.copyfile(Path(__file__).with_name('evaluate_selection_migrated.py'),self.code/'validator/evaluate_selection_migrated.py')
        for label in migrated.PROTECTED:
            path=self.code/label
            if label=='plan/campaign-policy.json':shutil.copyfile(self.f.policy,path) if path.parent.is_dir() else None
            if not path.exists():
                path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(('synthetic protected source '+label).encode())
        (self.code/'harness/driver.py').write_bytes(b'# synthetic actual R3 controller source\n')
        (self.code/'harness/resume.py').write_bytes(b'# synthetic R3 resume helper source\n')
        self.f.code_manifest.write_bytes(base_tests.enc({'files':[{'path':p.relative_to(self.code).as_posix(),'sha256':migrated.sha(p)} for p in self.code.rglob('*') if p.is_file()]}))
        self.f.approve();self.args=self.f.args;self.args.code_manifest_sha256=migrated.sha(self.f.code_manifest)
        ready=self.folder/'freezes/candidate-ready.json';r=base_tests.ev.load(ready);r['driver_sha256']=migrated.SOURCE_DRIVER_SHA256;put(ready,r)
        self.args.candidate_ready_sha256=migrated.sha(ready)
        for w in base_tests.ev.WORKLOADS:
            for cell in ('A','B'):put(self.folder/'profiles'/w/'common'/cell/'status.json',{'execution':'completed'})
        put(self.folder/'common-index.json',{'kind':'synthetic common index'})
        original_status={'allocation_id':migrated.SOURCE_ALLOCATION,'attempts':[{'deployment':'results/profiles/'+w+'/common/'+cell,'status':'completed','config_id':'e1m1'} for w in base_tests.ev.WORKLOADS for cell in ('A','B')]}
        put(self.prov/'source-status.json',original_status)
        old_identity={'code_manifest_sha256':'a'*64,'policy_sha256':self.args.policy_sha256,'input_manifest_sha256':migrated.sha(self.f.prepared/'input-manifest.json')}
        put(self.prov/'source-code-identity.json',old_identity)
        imported={}
        for path in [self.f.candidate,ready,self.folder/'common-index.json',*sorted((self.folder/'profiles').rglob('status.json'))]:
            imported[path.relative_to(root).as_posix()]={'sha256':migrated.sha(path),'bytes':path.stat().st_size}
        source_files=copy.deepcopy(imported)
        for name,label in [('source-status.json','results/status.json'),('source-code-identity.json','code-identity.json')]:
            p=self.prov/name;source_files[label]={'sha256':migrated.sha(p),'bytes':p.stat().st_size}
        for label in migrated.PROTECTED:
            p=self.code/label;source_files['code/'+label]={'sha256':migrated.sha(p),'bytes':p.stat().st_size}
        source_files['code/harness/driver.py']={'sha256':migrated.SOURCE_DRIVER_SHA256,'bytes':123}
        self.manifest={'kind':'closed_common_only_resume_v1','source_allocation_id':migrated.SOURCE_ALLOCATION,'source_driver_sha256':migrated.SOURCE_DRIVER_SHA256,'original_candidate_approval_issued':False,'validation_outcome_access':False,'new_approval_required_before_allocation':True,
            'r3_driver_sha256':migrated.sha(self.code/'harness/driver.py'),'resume_helper_sha256':migrated.sha(self.code/'harness/resume.py'),'policy_sha256':self.args.policy_sha256,'candidate_sha256':self.args.candidate_sha256,'candidate_ready_sha256':self.args.candidate_ready_sha256,
            'static_input_manifest_sha256':migrated.sha(self.f.prepared/'input-manifest.json'),'complete_prepared_manifest_sha256':migrated.sha(self.f.prepared/'prepared-manifest.json'),'source_files':source_files,'import_files':imported,'source_code_manifest_sha256':'a'*64}
        put(root/'execution/allocation.json',{'job_id':'synthetic-r3','start_utc':'2026-12-04T18:00:00+00:00'})
        self.refresh_migration()

    def refresh_migration(self):
        mpath=self.prov/'migration.json';put(mpath,self.manifest);self.args.resume_manifest_sha256=migrated.sha(mpath)
        self.approval={'kind':'r3_common_resume_candidate_approval','audit_verdict':'PASS','resume_manifest_sha256':self.args.resume_manifest_sha256,'ready_sha256':self.args.candidate_ready_sha256,'artifact_sha256':self.args.candidate_sha256,'source_driver_sha256':migrated.SOURCE_DRIVER_SHA256,
            'resumed_driver_sha256':migrated.sha(self.code/'harness/driver.py'),'source_allocation_id':migrated.SOURCE_ALLOCATION,'approved_before_allocation':True,'approved_before_empirical':True,'approved_utc':'2026-12-04T17:59:00+00:00','prior_reserved_gpu_hours_minimum':migrated.PRIOR_RESERVED_GPU_HOURS_MINIMUM}
        self.refresh_approval()

    def refresh_approval(self):
        p=self.prov/'migration-approved.json';put(p,self.approval);shutil.copyfile(p,self.folder/'freezes/candidate-reviewed.json');self.args.resume_approval_sha256=migrated.sha(p);self.args.candidate_reviewed_sha256=migrated.sha(p)
        state=base_tests.ev.load(self.folder/'status.json');r=next(x for x in state['approved_freezes'] if x['stage']=='candidate');r.update(ready_sha256=self.args.candidate_ready_sha256,token_sha256=self.args.resume_approval_sha256,artifact_sha256=self.args.candidate_sha256,approval_context='r3_migrated_common_only',resume_manifest_sha256=self.args.resume_manifest_sha256,source_allocation_id=migrated.SOURCE_ALLOCATION)
        state['resume']={'manifest_sha256':self.args.resume_manifest_sha256,'approval_sha256':self.args.resume_approval_sha256,'source_allocation_id':migrated.SOURCE_ALLOCATION,'fresh_allocation_id':'synthetic-r3','original_R2_approval_issued':False,'source_driver_sha256':migrated.SOURCE_DRIVER_SHA256,'prior_charged_gpu_hours':migrated.PRIOR_RESERVED_GPU_HOURS_MINIMUM}
        put(self.folder/'status.json',state)

    def evaluate(self):return migrated.evaluate(self.args)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='selection-migration-');self.addCleanup(self.temp.cleanup);self.f=MigrationFixture(Path(self.temp.name))
    def test_exact_new_migration_approval_retains_all48_scoring(self):
        self.assertEqual(migrated.PRIOR_RESERVED_GPU_HOURS_MINIMUM,(231+2004)*4/3600)
        self.assertEqual(self.f.approval['prior_reserved_gpu_hours_minimum'],2.4833333333333334)
        result=self.f.evaluate();self.assertEqual(result['qualified_windows'],48);self.assertTrue(result['complete_qualified_main_comparison']);self.assertTrue(result['evaluation_adapter']['migration_used'])
        self.assertEqual(result['blocks'][0]['methods']['components_joint']['baseline_ratio'],4)
    def test_old_candidate_driver_without_migration_rejected(self):
        self.f.args.resume_manifest_sha256=None;self.f.args.resume_approval_sha256=None
        with self.assertRaisesRegex(ValueError,'source/policy'):self.f.evaluate()
    def test_tampered_published_migration_rejected(self):
        p=self.f.prov/'migration.json';d=base_tests.ev.load(p);d['source_allocation_id']='another';put(p,d)
        with self.assertRaisesRegex(ValueError,'identity differs'):self.f.evaluate()
    def test_imported_common_tamper_rejected_even_without_audit_change(self):
        p=next((self.f.folder/'profiles').rglob('status.json'));put(p,{'execution':'edited'})
        with self.assertRaisesRegex(ValueError,'original bytes'):self.f.evaluate()
    def test_current_allmethods_cannot_use_old_driver_even_with_matching_token(self):
        p=self.f.folder/'freezes/all-methods-ready.json';d=base_tests.ev.load(p);d['driver_sha256']=migrated.SOURCE_DRIVER_SHA256;put(p,d);self.f.args.all_methods_ready_sha256=migrated.sha(p)
        p=self.f.folder/'freezes/all-methods-reviewed.json';d=base_tests.ev.load(p);d['ready_sha256']=self.f.args.all_methods_ready_sha256;put(p,d);self.f.args.all_methods_reviewed_sha256=migrated.sha(p)
        p=self.f.folder/'status.json';d=base_tests.ev.load(p);row=next(x for x in d['approved_freezes'] if x['stage']=='all-methods');row.update(ready_sha256=self.f.args.all_methods_ready_sha256,token_sha256=self.f.args.all_methods_reviewed_sha256);put(p,d)
        with self.assertRaisesRegex(ValueError,'source/policy'):self.f.evaluate()
    def test_source_approval_cannot_be_backdated_into_old_allocation(self):
        self.f.approval['approved_utc']='2026-12-04T18:00:01+00:00';self.f.refresh_approval()
        with self.assertRaisesRegex(ValueError,'precede fresh allocation'):self.f.evaluate()
    def test_original_R2_approval_cannot_be_invented(self):
        self.f.manifest['original_candidate_approval_issued']=True;self.f.refresh_migration()
        with self.assertRaisesRegex(ValueError,'scope'):self.f.evaluate()
    def test_prior_resource_charges_cannot_reset(self):
        p=self.f.folder/'status.json';d=base_tests.ev.load(p);d['resume']['prior_charged_gpu_hours']=0;put(p,d)
        with self.assertRaisesRegex(ValueError,'prior allocation charge'):self.f.evaluate()


if __name__=='__main__':unittest.main()
