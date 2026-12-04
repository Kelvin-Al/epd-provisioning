"""Privacy, namespaces, exact gzip and closed-source tests; synthetic data only."""
import copy
import gzip
import hashlib
import importlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import publish_projection_r4 as p


def put(path,data):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data if isinstance(data,bytes) else (json.dumps(data,sort_keys=True)+'\n').encode())


def fixture(test):
    temp=tempfile.TemporaryDirectory();test.addCleanup(temp.cleanup);base=Path(temp.name);root=base/'input-capture';root.mkdir()
    for name,data in [('code/aux-code-manifest.json',{'files':[]}),('code/freeze-manifest.json',{'original':'synthetic'}),('code/execution/frozen-identities.json',{'control':'synthetic'}),('prepared-decoder-r4/prepared-manifest.json',{'files':[]}),('prepared-decoder-r4/plan.json',{'logical_block':4}),('forecasts/candidate-freeze.json',{'kind':'synthetic frozen candidate','scientific_campaign_verdict':'INCONCLUSIVE'}),('forecasts/all-methods-freeze.json',{'kind':'synthetic frozen methods','scientific_campaign_verdict':'INCONCLUSIVE'})]:put(root/name,data)
    values={key:p.sha(root/label) for key,label in [('AUX','code/aux-code-manifest.json'),('CORE','code/freeze-manifest.json'),('CORE_CONTROL','code/execution/frozen-identities.json'),('PREPARED','prepared-decoder-r4/prepared-manifest.json'),('PLAN','prepared-decoder-r4/plan.json'),('CANDIDATE','forecasts/candidate-freeze.json'),('METHODS','forecasts/all-methods-freeze.json')]}
    put(root/'r4-approval.json',{'kind':'synthetic source approval'});values['APPROVAL']=p.sha(root/'r4-approval.json')
    control={'kind':'decoder_r4_frozen_execution_control','aux_manifest_sha256':values['AUX'],'approval_sha256':values['APPROVAL'],'core_manifest_sha256':values['CORE'],'core_control_sha256':values['CORE_CONTROL'],'plan_sha256':values['PLAN'],'prepared_manifest_sha256':values['PREPARED'],'policy_sha256':p.POLICY,'candidate_sha256':values['CANDIDATE'],'all_methods_sha256':values['METHODS']};put(root/'code/aux-frozen-identities.json',control);values['CONTROL']=p.sha(root/'code/aux-frozen-identities.json')
    for key,value in values.items():patcher=patch.object(p,key,value);patcher.start();test.addCleanup(patcher.stop)
    pins={label:p.sha(root/label) for label in p.PINS};patcher=patch.object(p,'PINS',pins);patcher.start();test.addCleanup(patcher.stop)
    put(root/'results-decoder-r4/status.json',{'execution':'completed','phase':'finished','logical_block':4,'native_block':1,'allocation_id':'999999','finished_mono_ns':1})
    put(root/'execution/allocation.json',{'job_id':'999999'})
    put(root/'execution/container-finished.json',{'kind':'independent_decoder_R4_container_closure','source_control_sha256':values['CONTROL'],'postflight_audit_verdict':'INCONCLUSIVE'})
    put(root/'execution/host-finished.json',{'container_returncode':0,'stop_reason':'container_exit'})
    labels={'results-decoder-r4/status.json','execution/container-finished.json','execution/host-finished.json','r4-approval.json','forecasts/candidate-freeze.json','forecasts/all-methods-freeze.json','code/aux-code-manifest.json','code/aux-frozen-identities.json','code/freeze-manifest.json','code/execution/frozen-identities.json'}
    receipt=base/'receipt-area/receipt.json';put(receipt,{'kind':'R4_closed_byte_capture','complete':True,'stage':'finished','sha256':'a'*64,'bytes':1234,'aux_manifest_sha256':values['AUX'],'control_sha256':values['CONTROL'],'approval_sha256':values['APPROVAL'],'closure_sha256':{label:p.sha(root/label) for label in labels}})
    ledger=base/'ledger-area/ledger.json';put(ledger,{'authority':'sacct','grant_reserved_gpu_hours_cap':40,'all_known_allocations_terminal':True,'jobs':[{'job_id':ident,'state':'COMPLETED'} for ident in [849300,849407,850989,999999]]})
    dep=root/'results-decoder-r4/off/b1/decoder_jpeg_o64/e1m1';put(dep/'low/events.jsonl',b'{"event":"offered","request_id":"synthetic-id"}\n');put(dep/'low/run.json',{'phase':'service','status':'completed'});put(dep/'low-audit.json',{'audit_verdict':'INCONCLUSIVE','qualified':False,'capture_complete':False})
    return SimpleNamespace(capture_root=root,receipt=receipt,ledger=ledger,output=base/'public-output',review=[],code_identity=None,source_publication=None),base


class PrivacyTests(unittest.TestCase):
    def test_explicit_compute_identity_fields_not_only_login_canary(self):
        for key in ('hostname','node_name','NodeName','nodename','node_list','login_host','username','home','cwd','host'):
            self.assertIsNotNone(p.value_issue({key:'compute-canary.example.invalid'},('login-canary.example.invalid',)))
    def test_DAG_node_loopback_and_placeholders_allowed(self):
        for item in ({'node':'encoder_resource'},{'hostname':'localhost'},{'host':'127.0.0.1'},{'username':'<USER>'},{'node_name':'<COMPUTE_HOST>'},{'home':'<HOME>'}):self.assertIsNone(p.value_issue(item,()))
        self.assertIsNone(p.text_issue('http://127.0.0.1:1234/metrics',()))
        self.assertIsNone(p.text_issue('https://example.invalid/public',()))
    def test_nested_or_unknown_identity_shapes_failclosed(self):
        for value in ({'name':'synthetic-compute'},[['localhost']],['localhost',{'name':'synthetic-compute'}],123,True):
            self.assertEqual(p.value_issue({'hostname':value},()),'explicit_private_identity_field')
        self.assertIsNone(p.value_issue({'hostname':None,'node_name':['localhost','<HOST>']},()))
    def test_generic_Windows_absolute_and_UNC_paths_withheld(self):
        for value in ('Z:/private-task/artifact',r'Z:\private-task\artifact',r'\\synthetic-server\share\artifact'):
            self.assertIsNotNone(p.text_issue(value,()))
        self.assertIsNone(p.text_issue('Z:/Users/<USER>/work',()))
    def test_decoded_unicode_canary_and_private_paths_caught(self):
        self.assertIsNotNone(p.value_issue(json.loads('{"key":"synthetic-\\u0075ser"}'),('synthetic-user',)))
        for text in ('/home/synthetic-person/work','/scratch/synthetic-task/source',r'Z:\Users\synthetic-person\work','name@synthetic.example.invalid'):
            self.assertIsNotNone(p.text_issue(text,()))
    def test_nested_request_bodies_and_secrets_withheld(self):
        for key in ('prompt','messages','image_url','content','request_body','password','access_token','requestBody','accessToken'):
            self.assertIsNotNone(p.value_issue({'nested':[{key:'synthetic'}]},()))
        self.assertIsNone(p.value_issue({'prompt_sha256':'a'*64,'content_chunk_count':4},()))
    def test_malformed_JSONL_withheld_whole(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'data';put(path,b'{"ok":1}\n{"partial":');self.assertEqual(p.inspect(path,'.jsonl',()),'malformed_structured_or_partial_capture')
    def test_duplicate_hidden_identity_and_nonfinite_JSON_failclosed(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'data'
            for data in (b'{"hostname":"hidden-compute.example.invalid","hostname":"localhost"}\n',b'{"metric":NaN}\n',b'{"metric":1e999}\n'):
                put(path,data);self.assertEqual(p.inspect(path,'.jsonl',()),'malformed_structured_or_partial_capture')
    def test_import_is_inert_no_real_canary_loading(self):
        with patch.object(p,'runtime_canaries',side_effect=AssertionError('must not read private metadata')):
            self.assertTrue(callable(p.project));self.assertIsNone(p.value_issue({'safe':1},()))
    def test_snapshot_preserves_binary_CRLF_and_control_Z_on_Windows(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);data=b'{"safe":1}\r\n\x1a';source=root/'source';put(source,data);row=p.snapshot(source,root/'snapshot');self.assertEqual((root/'snapshot').read_bytes(),data);self.assertEqual(row['sha256'],hashlib.sha256(data).hexdigest())


class NamespaceTests(unittest.TestCase):
    def test_only_R4_decoder_native1_expected_modes_configs(self):
        self.assertTrue(p.selected('results-decoder-r4/off/b1/decoder_jpeg_o64/e2m4/low/events.jsonl'))
        self.assertTrue(p.selected('results-decoder-r4/on/b1/decoder_jpeg_o64/e2m1/traces/encoder-2/selection-123.jsonl'))
        for label in ('results/validation/b1/decoder_jpeg_o64/e1m1/low/run.json','results-decoder-r4/off/b2/decoder_jpeg_o64/e1m1/low/run.json','results-decoder-r4/on/b1/decoder_jpeg_o64/e1m4/low/run.json','results-decoder-r4/off/b1/frontend_png_o8/e1m1/low/run.json'):
            self.assertFalse(p.selected(label))
    def test_configs_logs_models_images_entities_never_selected(self):
        for label in ('prepared-decoder-r4/images/x.png','prepared-decoder-r4/entities/decoder_jpeg_o64/heldout.jsonl','results-decoder-r4/off/b1/decoder_jpeg_o64/e1m1/configs/run.json','results-decoder-r4/off/b1/decoder_jpeg_o64/e1m1/server.log','results-decoder-r4/off/b1/decoder_jpeg_o64/e1m1/source_captures/run.json','models/weights.json'):
            self.assertFalse(p.selected(label))
    def test_prepared_windows_only_exact_decoder_b1_two_loads(self):
        self.assertTrue(p.selected('prepared-decoder-r4/windows/decoder_jpeg_o64/b1/high/requests.jsonl'))
        self.assertFalse(p.selected('prepared-decoder-r4/windows/decoder_jpeg_o64/b4/high/requests.jsonl'));self.assertFalse(p.selected('prepared-decoder-r4/profiles/decoder_jpeg_o64/serial/requests.jsonl'))
    def test_unsafe_labels_rejected(self):
        for label in ('../x','/x','a//b','a/./b',r'a\b','C:x'):
            with self.assertRaises(ValueError):p.selected(label)


class ProjectionTests(unittest.TestCase):
    def test_exact_safe_projection_and_missing_audits_explicit(self):
        args,_=fixture(self);before={x.relative_to(args.capture_root).as_posix():p.sha(x) for x in p.input_files(args.capture_root)};report=p.project(args,('synthetic-user',));self.assertTrue(report['projection_complete']);self.assertEqual(report['scientific_campaign_verdict'],'INCONCLUSIVE');self.assertFalse(report['all10_original_window_audits_qualified']);self.assertEqual(len(report['required_window_audits']),10);self.assertEqual(report['original_closure_verdicts']['container_postflight'],'INCONCLUSIVE')
        after={x.relative_to(args.capture_root).as_posix():p.sha(x) for x in p.input_files(args.capture_root)};self.assertEqual(before,after)
        for row in report['public_files']:
            if row['origin']=='closed_input_tree':self.assertEqual((args.output/row['stored_path']).read_bytes(),(args.capture_root/row['path']).read_bytes())
    def test_private_computehost_and_body_whole_file_withheld_hash(self):
        args,_=fixture(self);dep=args.capture_root/'results-decoder-r4/off/b1/decoder_jpeg_o64/e1m1';put(dep/'low/events.jsonl',b'{"event":"x","hostname":"compute-canary.example.invalid"}\n');put(dep/'high/run.json',{'messages':[{'content':'synthetic prompt'}]});report=p.project(args,('login-canary.example.invalid',));withheld={row['path']:row for row in report['withheld_selected_files']}
        for label in ('low/events.jsonl','high/run.json'):
            key=dep.relative_to(args.capture_root).as_posix()+'/'+label;self.assertIn(key,withheld);self.assertEqual(withheld[key]['sha256'],p.sha(dep/label));self.assertFalse((args.output/key).exists())
    def test_unsafe_required_forecast_fails_before_public_output(self):
        args,_=fixture(self)
        with self.assertRaisesRegex(ValueError,'forecast'):p.project(args,('synthetic frozen candidate',))
        self.assertFalse(args.output.exists())
    def test_forecast_change_between_preflight_and_copy_rejected(self):
        args,_=fixture(self);original=p.snapshot;seen=0
        def changed(source,target):
            nonlocal seen
            if Path(source)==args.capture_root/'forecasts/candidate-freeze.json':
                seen+=1
                if seen==2:put(source,{'changed_but_privacy_safe':True})
            return original(source,target)
        with patch.object(p,'snapshot',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'changed'):p.project(args,())
        self.assertFalse((args.output/'forecasts/candidate-freeze.json').exists());self.assertFalse((args.output/'public-artifact-manifest.json').exists())
    def test_wrong_source_pin_or_stale_closure_rejected(self):
        for change in ('source','receipt'):
            args,_=fixture(self)
            if change=='source':put(args.capture_root/'code/aux-code-manifest.json',{'changed':1})
            else:
                data=p.read(args.receipt);data['closure_sha256']={};put(args.receipt,data)
            with self.assertRaises(ValueError):p.project(args,())
            self.assertFalse(args.output.exists())
    def test_final_ledger_exact_old3_plus_actual4_terminal(self):
        for change in ('wrong4','active','empty'):
            args,_=fixture(self);data=p.read(args.ledger)
            if change=='wrong4':data['jobs'][-1]['job_id']=999998
            elif change=='active':data['jobs'][-1]['state']='RUNNING'
            else:data['jobs']=[]
            put(args.ledger,data)
            with self.assertRaises(ValueError):p.project(args,())
    def test_diagnostic_missing_does_not_falsify_off_qualified_metadata(self):
        args,_=fixture(self)
        for cfg in ('e1m1','e1m4','e2m1','e2m4'):
            for level in ('low','high'):put(args.capture_root/f'results-decoder-r4/off/b1/decoder_jpeg_o64/{cfg}/{level}-audit.json',{'audit_verdict':'PASS','qualified':True,'capture_complete':True})
        report=p.project(args,());self.assertTrue(report['off_eight_original_audits_qualified']);self.assertFalse(report['diagnostic_two_original_audits_qualified']);self.assertFalse(report['all10_original_window_audits_qualified']);self.assertEqual(report['scientific_campaign_verdict'],'INCONCLUSIVE')
    def test_ledger_reviews_privacy_checked_and_external_bytes_exact(self):
        args,base=fixture(self);review=base/'review-area/note.json';put(review,{'hostname':'unlisted-compute.example.invalid'});args.review=[review];data=p.read(args.ledger);data['hostname']='unlisted-compute.example.invalid';put(args.ledger,data);report=p.project(args,());labels={x['path'] for x in report['withheld_selected_files']};self.assertIn('global-resource-ledger.json',labels);self.assertIn('reviews/001.json',labels)
    def test_external_metadata_not_claimed_archived(self):
        args,base=fixture(self);pub=base/'metadata-area/source-publication.json';value={'published_commit':p.PUBLIC_COMMIT,'aux_manifest_sha256':p.AUX,'aux_control_sha256':p.CONTROL,'approval_sha256':p.APPROVAL,'source_bundle_sha256':p.SOURCE_BUNDLE};put(pub,value)
        with patch.object(p,'PUBLICATION',p.sha(pub)):
            identity=base/'metadata-area/code-identity.json';put(identity,{'revision':'r4','public_commit':p.PUBLIC_COMMIT,'aux_manifest_sha256':p.AUX,'frozen_identities_sha256':p.CONTROL,'approval_sha256':p.APPROVAL,'source_publication_receipt_sha256':p.sha(pub)});args.source_publication=pub;args.code_identity=identity;report=p.project(args,())
        for label in ('code-identity.json','source-publication.json'):
            row=next(x for x in report['public_files'] if x['path']==label);self.assertEqual(row['origin'],'external_creation_metadata');self.assertFalse(row['present_in_capture_archive']);self.assertEqual(row['remote_relative_origin'],'attempts/r4/'+label);self.assertEqual((args.output/label).read_bytes(),(base/'metadata-area'/label).read_bytes())
    def test_local_reconstruction_record_not_claimed_in_original_archive(self):
        args,_=fixture(self);put(args.capture_root/'independent-replay/r4-reconstruction.json',{'kind':'local derivative'});report=p.project(args,());row=next(x for x in report['public_files'] if x['path']=='independent-replay/r4-reconstruction.json');self.assertEqual(row['origin'],'local_reconstruction_or_replay');self.assertFalse(row['present_in_capture_archive'])
    def test_output_fresh_disjoint_and_review_names_unique(self):
        for change in ('capture','external-input-parent','existing'):
            args,base=fixture(self)
            if change=='capture':args.output=args.capture_root/'forbidden'
            elif change=='external-input-parent':args.output=args.ledger.parent/'forbidden'
            else:args.output.mkdir()
            with self.assertRaises(ValueError):p.project(args,())
    def test_duplicate_captured_external_metadata_still_has_readonly_parent(self):
        args,base=fixture(self);pub=base/'metadata-area/source-publication.json';value={'published_commit':p.PUBLIC_COMMIT,'aux_manifest_sha256':p.AUX,'aux_control_sha256':p.CONTROL,'approval_sha256':p.APPROVAL,'source_bundle_sha256':p.SOURCE_BUNDLE};put(pub,value);put(args.capture_root/'source-publication.json',value);args.source_publication=pub;args.output=pub.parent/'forbidden'
        with patch.object(p,'PUBLICATION',p.sha(pub)):
            with self.assertRaisesRegex(ValueError,'overlaps'):p.project(args,())
        self.assertFalse(args.output.exists())
    def test_symlink_source_refused_when_platform_allows(self):
        args,base=fixture(self);target=base/'safe.json';put(target,{'safe':1});link=args.capture_root/'aliased.json'
        try:link.symlink_to(target)
        except OSError:self.skipTest('Local Windows account cannot create symlinks')
        with self.assertRaises(ValueError):p.project(args,())
    def test_gzip_exact_deterministic_mtime0_both_hashes(self):
        stored=[]
        for _ in range(2):
            args,_=fixture(self);path=args.capture_root/'results-decoder-r4/off/b1/decoder_jpeg_o64/e1m1/metrics.jsonl';data=b'{"metric":"safe","value":1}\n'*100;put(path,data)
            with patch.object(p,'GZIP_THRESHOLD',128):report=p.project(args,())
            row=next(x for x in report['public_files'] if x['path'].endswith('metrics.jsonl'));raw=(args.output/row['stored_path']).read_bytes();self.assertTrue(row['stored_path'].endswith('.gz'));self.assertEqual(gzip.decompress(raw),data);self.assertEqual(raw[4:8],b'\x00'*4);self.assertEqual(hashlib.sha256(raw).hexdigest(),row['stored_sha256']);self.assertEqual(hashlib.sha256(data).hexdigest(),row['sha256']);stored.append(raw)
        self.assertEqual(*stored)
    def test_compressed_cap_failure_requires_chunking_no_complete_manifest(self):
        args,_=fixture(self);put(args.capture_root/'results-decoder-r4/off/b1/decoder_jpeg_o64/e1m1/metrics.jsonl',b'{"metric":1}\n'*100)
        with patch.object(p,'GZIP_THRESHOLD',1),patch.object(p,'MAX_STORED_GZIP',1):
            with self.assertRaisesRegex(ValueError,'chunking'):p.project(args,())
        self.assertFalse((args.output/'public-artifact-manifest.json').exists())
    def test_default_real_storage_thresholds_retained(self):self.assertEqual(p.GZIP_THRESHOLD,32*1024*1024);self.assertEqual(p.MAX_STORED_GZIP,90*1024*1024)


if __name__=='__main__':unittest.main()
