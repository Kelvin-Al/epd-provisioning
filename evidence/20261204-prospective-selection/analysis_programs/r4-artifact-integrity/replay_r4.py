"""Explicit ten-slot original cc8 audit replay in an isolated R4 namespace."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import capture_r4 as c
import reconstruct_r4 as r

AUDITOR='cc8b24dce2ba469189165ddbf96f7394cb04756beac4144d9b228a43ab28e5cc'
ORDER=(('e2m4','off'),('e1m1','off'),('e1m4','off'),('e2m1','off'),('e2m1','on'))


def slots(root):
    return [(root/f'results-decoder-r4/{mode}/b1/decoder_jpeg_o64/{cfg}',level,mode) for cfg,mode in ORDER for level in ('low','high')]


def trust(root,aux_sha,control_sha,approval_sha):
    code=root/'code';r.controls(code,aux_sha,control_sha,approval_sha)
    c.require(r.sha(code/'validator/selection_audit_v2.py')==AUDITOR,'Original cc8 auditor differs; nothing executed')
    reconstruction=r.load(root/'independent-replay/r4-reconstruction.json')
    c.require(reconstruction.get('kind')=='R4_exact_closed_reconstruction' and reconstruction.get('checkpoint_complete') is True and reconstruction.get('input_identities_verified') is True
              and all(reconstruction.get(k)==v for k,v in {'aux_manifest_sha256':aux_sha,'control_sha256':control_sha,'approval_sha256':approval_sha,'prepared_manifest_sha256':c.PREPARED}.items()),'Exact source-bound closed reconstruction required')
    c.require(r.sha(root/'r4-approval.json')==approval_sha,'Approval bytes differ')
    c.closed_stage(r.load(root/'results-decoder-r4/status.json'),r.load(root/'execution/container-finished.json'),r.load(root/'execution/host-finished.json'),control_sha)
    r.inventory(root/'prepared-decoder-r4',root/'prepared-decoder-r4/prepared-manifest.json',c.PREPARED,True,('prepared-manifest.json',))
    return code


def summarize(rows,issues):
    def complete(selected):return len(selected)>0 and all(row.get('exact_JSON_replay_equal') is True and row.get('captured_qualified') is True for row in selected)
    off=[row for row in rows if row['mode']=='off'];on=[row for row in rows if row['mode']=='on']
    return {'expected_audits':10,'present_audits':sum(row.get('captured_audit_present') is True for row in rows),'audits_replayed':sum(row.get('replay_produced') is True for row in rows),
            'all10_declared_slots_present':len(rows)==10 and all(row.get('captured_audit_present') is True for row in rows),
            'off_eight_exact_and_qualified':len(off)==8 and complete(off) and not issues,
            'diagnostic_two_exact_and_qualified':len(on)==2 and complete(on) and not issues,
            'audit_verdict':'PASS' if len(rows)==10 and complete(rows) and not issues else 'INCONCLUSIVE',
            'scientific_campaign_verdict':'INCONCLUSIVE'}


def replay(args,runner=subprocess.run):
    root=Path(args.root).absolute();code=trust(root,args.aux_manifest_sha256,args.control_sha256,args.approval_sha256)
    output=Path(args.output).absolute();c.require(not output.exists() and not output.is_relative_to(root),'Fresh replay output outside immutable capture required');r.safe(output.parent,output.name);output.mkdir(parents=True,exist_ok=False)
    expected={dep for dep,_,_ in slots(root)};actual={p for p in (root/'results-decoder-r4').glob('*/*/*/*') if p.is_dir()}
    issues=['unexpected_R4_deployment_namespace'] if actual-expected else []
    rows=[];prepared=root/'prepared-decoder-r4'
    for dep,level,mode in slots(root):
        label=dep.relative_to(root).as_posix();original=dep/(level+'-audit.json');target=output/(label.replace('/','--')+'--'+level+'.json')
        row={'deployment':label,'load_id':level,'mode':mode,'native_block':1,'logical_block':4,'captured_audit_present':original.is_file(),'replay_produced':False,'exact_JSON_replay_equal':False,'captured_qualified':False}
        before=r.tree(dep) if dep.exists() else {};row['raw_source_sha256']=before
        if original.is_file():
            try:
                row['captured_sha256']=r.sha(original);prior=r.load(original);c.require(isinstance(prior,dict),'Captured audit must be a JSON object')
                row.update(captured_audit_verdict=prior.get('audit_verdict'),captured_qualified=prior.get('qualified') is True and prior.get('capture_complete') is True and prior.get('audit_verdict')=='PASS')
            except (OSError,ValueError,TypeError):row['reason']='captured_audit_unparseable';rows.append(row);continue
        if not (dep/level/'run.json').is_file() or not (dep/level/'events.jsonl').is_file():row['reason']='raw_window_missing';rows.append(row);continue
        manifest=prepared/f'windows/decoder_jpeg_o64/b1/{level}/manifest.json'
        command=[sys.executable,'-B',str(code/'validator/selection_audit_v2.py'),'--run-dir',str(dep/level),'--inputs',str(prepared),'--manifest',str(manifest),'--client-source',str(code/'harness/client_v2.py'),'--source-qualification',str(dep/'source-qualification.json'),'--artifact-root',str(dep),'--output',str(target)]
        for path in sorted((dep/'traces').rglob('*.jsonl')):command+=['--lightweight-trace',str(path)]
        for path in sorted(dep.glob('ec-audit-*.jsonl')):command+=['--cache-trace',str(path)]
        try:
            finished=runner(command,capture_output=True,text=True,timeout=args.timeout,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
            row['replay_returncode']=finished.returncode
            if finished.returncode!=0:row['reason']='original_auditor_process_failed'
            elif target.is_file():
                row['replayed_sha256']=r.sha(target);report=r.load(target);c.require(isinstance(report,dict),'Replayed audit must be a JSON object')
                row.update(replay_produced=True,replayed_audit_verdict=report.get('audit_verdict'),exact_JSON_replay_equal=original.is_file() and prior==report)
            else:row['reason']='auditor_output_missing'
        except subprocess.TimeoutExpired:row['reason']='offline_auditor_timeout'
        except (OSError,ValueError,TypeError):row['reason']='offline_auditor_or_report_failure'
        after=r.tree(dep);row['raw_source_sha256']=before
        if after!=before:row.update(exact_JSON_replay_equal=False,captured_qualified=False,reason='raw_capture_changed_during_replay')
        rows.append(row)
    record=summarize(rows,issues)|{'schema_version':1,'kind':'R4_explicit_ten_slot_exact_audit_replay','scope':'Original auditor arithmetic/qualification JSON replay and declared slot coverage only; source chronology and score qualification remain the separate03eaca evaluator responsibility.',
        'source_program_sha256':r.sha(__file__),'auditor_source_sha256':AUDITOR,'aux_manifest_sha256':args.aux_manifest_sha256,'control_sha256':args.control_sha256,'approval_sha256':args.approval_sha256,'integrity_issues':issues,'reports':rows,
        'limits':['No C1 original b1 namespace is scanned or pooled. All10 R4 slots remain explicit even when missing.','Timing-on diagnostic gaps do not erase independently replayed off-eight coverage; overall never PASS with either family missing or unqualified.','Captured original FAIL/INCONCLUSIVE reports remain unchanged. Exact JSON equality is separate from qualification.','This is offline same-observer client replay, not a second network observer, gain/quality proof or resource-release accounting. Final four-job ledger is supplied/reviewed separately.']}
    with (output/'r4-replay-summary.json').open('x',encoding='utf-8') as stream:json.dump(record,stream,indent=2,allow_nan=False);stream.write('\n')
    return record


def main(argv=None):
    parser=argparse.ArgumentParser(__doc__);parser.add_argument('--root',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--timeout',type=float,default=180)
    for name in ('aux-manifest-sha256','control-sha256','approval-sha256'):parser.add_argument('--'+name,required=True)
    args=parser.parse_args(argv);c.require(math.isfinite(args.timeout) and args.timeout>0,'Finite positive offline timeout required');record=replay(args)
    print(json.dumps({k:record[k] for k in ('audit_verdict','expected_audits','present_audits','audits_replayed','off_eight_exact_and_qualified','diagnostic_two_exact_and_qualified')}))


if __name__=='__main__':main()
