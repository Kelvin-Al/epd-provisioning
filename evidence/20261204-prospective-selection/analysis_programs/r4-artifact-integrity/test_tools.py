"""Synthetic closed-capture tests only; no campaign outcome/remote/GPU access."""
import copy
import io
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import capture_r4 as c
import reconstruct_r4 as r
import replay_r4 as q


def put(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(data if isinstance(data,bytes) else (json.dumps(data,sort_keys=True)+'\n').encode())


def inventory(root,exclude=()):return [{'path':label,'bytes':(root/label).stat().st_size,'sha256':value} for label,value in sorted(r.tree(root).items()) if label not in exclude]


def fixture(test):
    temp=tempfile.TemporaryDirectory();test.addCleanup(temp.cleanup);parent=Path(temp.name);source=parent/'source';frozen=parent/'frozen';images=parent/'original';source.mkdir();frozen.mkdir();images.mkdir()
    put(frozen/'validator/selection_audit_v2.py',b'# synthetic inert auditor\n');put(frozen/'harness/client_v2.py',b'# synthetic client\n')
    put(frozen/'freeze-manifest.json',{'files':inventory(frozen)});core=r.sha(frozen/'freeze-manifest.json')
    put(frozen/'execution/frozen-identities.json',{'code_manifest_sha256':core});core_control=r.sha(frozen/'execution/frozen-identities.json')
    put(frozen/'supplement-decoder-r4/plan.json',b'synthetic plan\n');plan=r.sha(frozen/'supplement-decoder-r4/plan.json')
    for i in range(96):put(images/f'images/{i:03d}.bin',('synthetic image '+str(i)).encode())
    image_rows=inventory(images);put(images/'prepared-manifest.json',{'files':image_rows});original=r.sha(images/'prepared-manifest.json')
    prepared=source/'prepared-decoder-r4';shutil.copytree(images/'images',prepared/'images');put(prepared/'metadata.json',{'logical_block':4,'native_block':1});put(prepared/'prepared-manifest.json',{'files':inventory(prepared)});prepared_sha=r.sha(prepared/'prepared-manifest.json')
    put(source/'forecasts/candidate-freeze.json',{'candidate':'synthetic'});put(source/'forecasts/all-methods-freeze.json',{'all_methods':'synthetic'});candidate=r.sha(source/'forecasts/candidate-freeze.json');methods=r.sha(source/'forecasts/all-methods-freeze.json')
    put(source/'r4-approval.json',{'kind':'synthetic approval'});approval=r.sha(source/'r4-approval.json')
    put(frozen/'aux-code-manifest.json',{'files':inventory(frozen)});aux=r.sha(frozen/'aux-code-manifest.json')
    put(frozen/'aux-frozen-identities.json',{'kind':'decoder_r4_frozen_execution_control','aux_manifest_sha256':aux,'approval_sha256':approval,'core_manifest_sha256':core,'core_control_sha256':core_control,'plan_sha256':plan,'prepared_manifest_sha256':prepared_sha,'candidate_sha256':candidate,'all_methods_sha256':methods});control=r.sha(frozen/'aux-frozen-identities.json')
    for name in ('CORE_MANIFEST','CORE_CONTROL','PLAN','PREPARED','CANDIDATE','ALL_METHODS'):
        value={'CORE_MANIFEST':core,'CORE_CONTROL':core_control,'PLAN':plan,'PREPARED':prepared_sha,'CANDIDATE':candidate,'ALL_METHODS':methods}[name];patcher=patch.object(c,name,value);patcher.start();test.addCleanup(patcher.stop)
    patcher=patch.object(r,'ORIGINAL_PREPARED',original);patcher.start();test.addCleanup(patcher.stop)
    patcher=patch.object(q,'AUDITOR',r.sha(frozen/'validator/selection_audit_v2.py'));patcher.start();test.addCleanup(patcher.stop)
    shutil.copytree(frozen,source/'code')
    put(source/'results-decoder-r4/status.json',{'execution':'completed','phase':'finished','logical_block':4,'native_block':1,'finished_mono_ns':9})
    put(source/'execution/container-finished.json',{'kind':'independent_decoder_R4_container_closure','source_control_sha256':control,'postflight_audit_verdict':'INCONCLUSIVE'})
    put(source/'execution/host-finished.json',{'container_returncode':0,'stop_reason':'container_exit'})
    put(source/'qualification/preflight/runtime.json',{'synthetic':True})
    for dep,level,mode in q.slots(source):
        put(dep/level/'run.json',{'phase':'service','mode':mode});put(dep/level/'events.jsonl',b'{}\n');put(dep/(level+'-audit.json'),{'audit_verdict':'PASS','qualified':True,'capture_complete':True})
    return SimpleNamespace(parent=parent,source=source,frozen=frozen,images=images,aux=aux,control=control,approval=approval)


def make_archive(f):
    archive=f.parent/'captured.tar.gz';names=[]
    with tarfile.open(archive,'w:gz') as target:
        for path in sorted(f.source.rglob('*')):
            if not path.is_file():continue
            label=path.relative_to(f.source).as_posix()
            if label.startswith('code/') and label not in c.CODE_FILES:continue
            if label.startswith('prepared-decoder-r4/images/'):continue
            target.add(path,arcname=label,recursive=False);names.append(label)
    closure=('results-decoder-r4/status.json','execution/container-finished.json','execution/host-finished.json',*c.CODE_FILES,'r4-approval.json')
    document={'kind':'R4_closed_byte_capture','complete':True,'stage':'finished','sha256':r.sha(archive),'bytes':archive.stat().st_size,'regular_members':len(names),'excluded_image_leaves':96,'closure_sha256':{label:r.sha(f.source/label) for label in closure},'aux_manifest_sha256':f.aux,'control_sha256':f.control,'approval_sha256':f.approval};receipt=f.parent/'receipt.json';put(receipt,document)
    return SimpleNamespace(archive=archive,receipt=receipt,receipt_sha256=r.sha(receipt),frozen_code=f.frozen,image_source=f.images,output=f.parent/'reconstructed',aux_manifest_sha256=f.aux,control_sha256=f.control,approval_sha256=f.approval)


class BoundaryTests(unittest.TestCase):
    def test_unsafe_labels_rejected(self):
        for name in ('','/x','../x','a/../x','a//b','a/./b','a\\b','C:x'):
            with self.assertRaises(ValueError):c.parts(name)
    def test_closed_success_and_failed_phase_transport_label_preserves_source(self):
        host={'stop_reason':'closed','container_returncode':1};container={'kind':'independent_decoder_R4_container_closure','source_control_sha256':'x'};state={'execution':'failed','phase':'offline_audit','finished_mono_ns':1,'logical_block':4,'native_block':1};original=copy.deepcopy(state)
        self.assertEqual(c.closed_stage(state,container,host,'x'),'stopped');self.assertEqual(state,original);state.update(execution='completed',phase='finished');self.assertEqual(c.closed_stage(state,container,host,'x'),'finished')
    def test_running_missing_host_or_wrong_source_never_closed(self):
        state={'execution':'running','phase':'science','finished_mono_ns':1,'logical_block':4,'native_block':1};container={'kind':'independent_decoder_R4_container_closure','source_control_sha256':'x'};host={'container_returncode':None,'stop_reason':'stopped'}
        for st,co,ho in [(state,container,host),(dict(state,execution='failed'),container,{}),(dict(state,execution='failed'),dict(container,source_control_sha256='wrong'),host)]:
            with self.assertRaises(ValueError):c.closed_stage(st,co,ho,'x')
    def test_closed_failed_host_requires_integer_exit_returncode(self):
        state={'execution':'failed','phase':'offline_audit','finished_mono_ns':1,'logical_block':4,'native_block':1};container={'kind':'independent_decoder_R4_container_closure','source_control_sha256':'x'}
        for value in (None,False,'0'):
            with self.assertRaises(ValueError):c.closed_stage(state,container,{'stop_reason':'closed','container_returncode':value},'x')
    def test_control_external_pins_required(self):
        f=fixture(self);doc=r.load(f.frozen/'aux-frozen-identities.json');doc['aux_manifest_sha256']='0'*64
        with self.assertRaises(ValueError):c.control_graph(doc,f.aux,f.approval)
    def test_explicit10_slots_only_separate_native1_r4_namespace(self):
        rows=q.slots(Path('ROOT'));self.assertEqual(len(rows),10);self.assertEqual(sum(mode=='off' for _,_,mode in rows),8);self.assertTrue(all('results-decoder-r4' in str(dep) and '/b1/' in dep.as_posix() for dep,_,_ in rows));self.assertEqual(rows[-1][0].as_posix(),'ROOT/results-decoder-r4/on/b1/decoder_jpeg_o64/e2m1')
    def test_missing_diagnostic_preserves_off8_but_never_overall_PASS(self):
        rows=[{'mode':mode,'captured_audit_present':True,'exact_JSON_replay_equal':mode=='off','captured_qualified':True,'replay_produced':mode=='off'} for _,_,mode in q.slots(Path('ROOT'))];d=q.summarize(rows,[]);self.assertTrue(d['off_eight_exact_and_qualified']);self.assertFalse(d['diagnostic_two_exact_and_qualified']);self.assertEqual(d['audit_verdict'],'INCONCLUSIVE')
    def test_nonfinite_or_nonpositive_timeout_rejected_before_capture_read(self):
        for value in ('nan','inf','0','-1'):
            with self.assertRaises(ValueError):q.main(['--root','MISSING','--output','UNUSED','--aux-manifest-sha256','a','--control-sha256','c','--approval-sha256','p','--timeout',value])
    def test_empty_missing_or_unexpected_never_vacuous_PASS(self):
        self.assertEqual(q.summarize([],[])['audit_verdict'],'INCONCLUSIVE');rows=[{'mode':mode,'captured_audit_present':True,'exact_JSON_replay_equal':True,'captured_qualified':True} for _,_,mode in q.slots(Path('ROOT'))];self.assertEqual(q.summarize(rows,['unexpected'])['audit_verdict'],'INCONCLUSIVE');rows.pop();self.assertEqual(q.summarize(rows,[])['audit_verdict'],'INCONCLUSIVE')


class ReconstructionTests(unittest.TestCase):
    def test_fresh_full_reconstruction_restores96_exact_bytes(self):
        f=fixture(self);args=make_archive(f);record=r.reconstruct(args);self.assertEqual(record['restored_images'],96);self.assertEqual(record['scientific_campaign_verdict'],'INCONCLUSIVE');self.assertEqual(r.tree(args.output/'code'),r.tree(f.frozen));self.assertEqual(r.tree(args.output/'prepared-decoder-r4'),r.tree(f.source/'prepared-decoder-r4'))
    def test_receipt_or_archive_change_rejected_before_output(self):
        for name in ('receipt','archive'):
            f=fixture(self);args=make_archive(f);getattr(args,name).write_bytes(getattr(args,name).read_bytes()+b'X')
            with self.assertRaises((ValueError,json.JSONDecodeError)):r.reconstruct(args)
            self.assertFalse(args.output.exists())
    def test_frozen_source_extra_or_tamper_rejected(self):
        f=fixture(self);args=make_archive(f);put(f.frozen/'extra.py',b'forbidden')
        with self.assertRaises(ValueError):r.reconstruct(args)
    def test_wrong_original_image_bytes_rejected_and_partial_retained(self):
        f=fixture(self);args=make_archive(f);put(f.images/'images/005.bin',b'changed')
        with self.assertRaises(ValueError):r.reconstruct(args)
        self.assertTrue(args.output.exists());self.assertFalse((args.output/'independent-replay/r4-reconstruction.json').exists())
    def test_reconstruction_never_overwrites_existing_output(self):
        f=fixture(self);args=make_archive(f);args.output.mkdir()
        with self.assertRaises(ValueError):r.reconstruct(args)
    def test_reconstruction_never_writes_beneath_or_around_readonly_input_roots(self):
        f=fixture(self);args=make_archive(f)
        for source in (f.frozen,f.images):
            before=r.tree(source);args.output=source/'forbidden-output'
            with self.assertRaisesRegex(ValueError,'read-only'):r.reconstruct(args)
            self.assertEqual(before,r.tree(source));self.assertFalse(args.output.exists())
            with self.assertRaisesRegex(ValueError,'read-only'):r.disjoint_output(source.parent,source)
    def test_malicious_archive_members_rejected(self):
        for label,kind in [('results/old.json','file'),('../escape','file'),('prepared-decoder-r4/images/x','file'),('execution/x','symlink'),('execution/x','hardlink'),('execution/x','duplicate')]:
            with tempfile.TemporaryDirectory() as temporary:
                root=Path(temporary);archive=root/'bad.tar.gz';out=root/'out';out.mkdir()
                with tarfile.open(archive,'w:gz') as target:
                    info=tarfile.TarInfo(label);info.size=1
                    if kind in ('symlink','hardlink'):info.type=tarfile.SYMTYPE if kind=='symlink' else tarfile.LNKTYPE;info.linkname='../escape';info.size=0
                    target.addfile(info,io.BytesIO(b'x'))
                    if kind=='duplicate':target.addfile(info,io.BytesIO(b'x'))
                with self.assertRaises(ValueError):r.extract(archive,out)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture(self);self.rebuild=make_archive(self.f);r.reconstruct(self.rebuild);self.args=SimpleNamespace(root=self.rebuild.output,output=self.f.parent/'replay',aux_manifest_sha256=self.f.aux,control_sha256=self.f.control,approval_sha256=self.f.approval,timeout=10);self.calls=[]
    def runner(self,command,**kwargs):
        self.calls.append(command);self.assertEqual(kwargs['env']['PYTHONDONTWRITEBYTECODE'],'1');self.assertIn('-B',command);self.assertTrue(Path(command[2]).as_posix().endswith('validator/selection_audit_v2.py'));run=Path(command[command.index('--run-dir')+1]);target=Path(command[command.index('--output')+1]);original=run.parent/(run.name+'-audit.json');put(target,r.load(original) if original.is_file() else {'audit_verdict':'INCONCLUSIVE','qualified':False});return SimpleNamespace(returncode=0)
    def test_exact_all10_original_auditor_invocations_and_originals_unchanged(self):
        before=r.tree(self.args.root);report=q.replay(self.args,self.runner);self.assertEqual(len(self.calls),10);self.assertEqual(report['audit_verdict'],'PASS');self.assertEqual(report['scientific_campaign_verdict'],'INCONCLUSIVE');self.assertEqual(before,r.tree(self.args.root))
    def test_missing_captured_audit_kept_missing_even_if_raw_replayed(self):
        path=q.slots(self.args.root)[0][0]/'low-audit.json';path.unlink();report=q.replay(self.args,self.runner);self.assertEqual(report['audits_replayed'],10);self.assertEqual(report['present_audits'],9);self.assertFalse(report['off_eight_exact_and_qualified']);self.assertEqual(report['audit_verdict'],'INCONCLUSIVE')
    def test_original_INCONCLUSIVE_replays_equal_but_not_qualified(self):
        dep,level,_=q.slots(self.args.root)[-1];put(dep/(level+'-audit.json'),{'audit_verdict':'INCONCLUSIVE','qualified':False,'capture_complete':False});report=q.replay(self.args,self.runner);self.assertTrue(report['off_eight_exact_and_qualified']);self.assertFalse(report['diagnostic_two_exact_and_qualified']);self.assertEqual(report['audit_verdict'],'INCONCLUSIVE')
    def test_malformed_captured_report_list_or_scalar_keeps_all10_slots(self):
        for (dep,level,_),value in zip(q.slots(self.args.root),([1],0)):put(dep/(level+'-audit.json'),value)
        report=q.replay(self.args,self.runner);self.assertEqual(len(report['reports']),10);self.assertEqual(len(self.calls),8);self.assertEqual(report['audit_verdict'],'INCONCLUSIVE')
        for row in report['reports'][:2]:self.assertEqual(row['reason'],'captured_audit_unparseable');self.assertIn('captured_sha256',row);self.assertTrue(row['raw_source_sha256'])
    def test_malformed_replayed_report_keeps_original_and_other_slot_rows(self):
        def malformed(command,**kwargs):
            self.calls.append(command);target=Path(command[command.index('--output')+1]);put(target,[1]);return SimpleNamespace(returncode=0)
        report=q.replay(self.args,malformed);self.assertEqual(len(report['reports']),10);self.assertEqual(len(self.calls),10);self.assertEqual(report['audit_verdict'],'INCONCLUSIVE');self.assertTrue(all('replayed_sha256' in row for row in report['reports']))
    def test_raw_change_during_replay_refuses_qualification(self):
        def change(command,**kwargs):
            result=self.runner(command,**kwargs);run=Path(command[command.index('--run-dir')+1]);put(run/'events.jsonl',b'changed');return result
        report=q.replay(self.args,change);self.assertEqual(report['audit_verdict'],'INCONCLUSIVE');self.assertTrue(any(row.get('reason')=='raw_capture_changed_during_replay' for row in report['reports']))
    def test_auditor_source_tamper_prevents_any_execution(self):
        put(self.args.root/'code/validator/selection_audit_v2.py',b'changed')
        with self.assertRaises(ValueError):q.replay(self.args,self.runner)
        self.assertEqual(self.calls,[])
    def test_existing_output_or_output_inside_capture_rejected(self):
        for inside in (False,True):
            args=copy.copy(self.args);args.output=self.args.root/'bad-output' if inside else self.f.parent/'exists'
            if not inside:args.output.mkdir()
            with self.assertRaises(ValueError):q.replay(args,self.runner)
        self.assertEqual(self.calls,[])
    def test_unexpected_namespace_rejects_overall_and_off_coverage(self):
        put(self.args.root/'results-decoder-r4/off/b2/decoder_jpeg_o64/e1m1/x',b'extra');report=q.replay(self.args,self.runner);self.assertEqual(report['audit_verdict'],'INCONCLUSIVE');self.assertFalse(report['off_eight_exact_and_qualified'])


@unittest.skipUnless(all(hasattr(os,k) for k in ('O_DIRECTORY','O_NOFOLLOW','O_NONBLOCK')),'Requires real POSIX no-follow directory descriptors; Windows suite does not certify these syscalls')
class PosixCaptureTests(unittest.TestCase):
    def test_real_closed_dirfd_capture_complete_and_immutable(self):
        f=fixture(self);fd=os.open(f.source,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            result=c.capture(fd,f.aux,f.control,f.approval);self.assertTrue(result['complete']);self.assertEqual(result['excluded_image_leaves'],96)
            with self.assertRaises(FileExistsError):c.capture(fd,f.aux,f.control,f.approval)
        finally:os.close(fd)
    def test_symlink_or_changed_source_never_complete(self):
        f=fixture(self);(f.source/'execution/escape').symlink_to(f.frozen/'harness/client_v2.py');fd=os.open(f.source,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            with self.assertRaises(ValueError):c.capture(fd,f.aux,f.control,f.approval)
            receipt=r.load(f.source/'checkpoints/closed-r4.json');self.assertFalse(receipt['complete'])
        finally:os.close(fd)


if __name__=='__main__':unittest.main()
