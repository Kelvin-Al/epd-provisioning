"""Final pinned replay guard: all60 required slots and conditional8 S2 slots."""
import argparse,hashlib,json,subprocess,sys
from pathlib import Path
CODE='0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c'
CONTROL='1a9966eaf720373d33df299df7ddb3bbc1844a52b4d11b23ac7d5e86c2dad836'
PROTOTYPE='0aa1decebd0d557c9948c43060a8b8470ca3c9bf32124329869fe4690508d7a9'
WORKLOADS=('frontend_png_o8','decoder_jpeg_o64');CONFIGS=('e1m1','e1m4','e2m1','e2m4');DIAG={'frontend_png_o8':'e2m4','decoder_jpeg_o64':'e2m1'}
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(8*1024*1024),b''):h.update(b)
 return h.hexdigest()
def trust(root):
 code=root/'code'
 if code.is_symlink() or any(p.is_symlink() for p in code.rglob('*')):raise ValueError('Source symlink')
 if sha(code/'freeze-manifest.json')!=CODE or sha(code/'execution/frozen-identities.json')!=CONTROL:raise ValueError('Unapproved final code; no program executed')
 rows=load(code/'freeze-manifest.json')['files'];labels={x['path'] for x in rows}
 if len(labels)!=len(rows) or {p.relative_to(code).as_posix() for p in code.rglob('*') if p.is_file()}!=labels|{'freeze-manifest.json','execution/frozen-identities.json'}:raise ValueError('Source leaf set differs')
 for row in rows:
  f=code/row['path']
  if sha(f)!=row['sha256'] or f.stat().st_size!=row['bytes']:raise ValueError('Source bytes differ')
 reconstruction=load(root/'independent-replay/final-reconstruction.json');q=load(root/'qualification/preflight/runtime.json');identity=load(root/'code-identity.json')
 if reconstruction.get('checkpoint_complete') is not True or reconstruction.get('input_identities_verified') is not True or reconstruction.get('code_manifest_sha256')!=CODE:raise ValueError('Exact closed reconstruction required')
 if q.get('audit_verdict')!='PASS' or q.get('code_manifest_sha256')!=CODE or identity.get('code_manifest_sha256')!=CODE or identity.get('public_commit')!='c75a6968a2f59fdb836a8334f19be211659a05f5':raise ValueError('Actual source/runtime binding differs')
 state=load(root/'results/status.json');final=load(root/'execution/container-finished.json')
 if state.get('phase') not in ('finished','stopped'):raise ValueError('Require closed final state')
 for folder,expected in [('prepared-v2','0ecad04c6130f161c026116e327b20bfb00026ef3a9509c40f5e8a352bde9f48'),('secondary-prepared','2316b054e0e47de5e8d8fe9ef36ec54a4f9de9474145f82b177651eaa991e505')]:
  manifest=root/folder/'prepared-manifest.json'
  if sha(manifest)!=expected:raise ValueError('Frozen prepared namespace differs')
  for row in load(manifest)['files']:
   f=root/folder/row['path']
   if f.is_symlink() or sha(f)!=row['sha256'] or f.stat().st_size!=row['bytes']:raise ValueError('Prepared source leaf differs')
 return code,state,final
def slots(root,secondary,final):
 paths=[];expected_deps=set();issues=[]
 for family in ('validation','diagnostics'):
  for b in (1,2,3):
   for w in WORKLOADS:
    for c in CONFIGS if family=='validation' else (DIAG[w],):
     dep=root/f'results/{family}/b{b}/{w}/{c}';expected_deps.add(dep)
     paths.extend(dep/(l+'-audit.json') for l in ('low','high'))
 actual={p for family in ('validation','diagnostics') for p in (root/'results'/family).glob('b*/*/*') if p.is_dir()}
 if actual-expected_deps:issues.append('unexpected_main_or_diagnostic_deployment')
 optional={'requested':secondary,'status':'NOT_REQUESTED'}
 if secondary:
  admission_path=root/'execution/secondary-S2-admission.json';admission=load(admission_path) if admission_path.is_file() else {}
  s2=root/'results-s2';not_run=(not s2.exists() and admission.get('status')=='NOT_RUN' and final.get('secondary_S2',{}).get('status')=='NOT_RUN')
  optional={'requested':True,'status':'EXPLICIT_NOT_RUN' if not_run else 'ATTEMPTED_OR_NOT_PROVEN_NOT_RUN','planned_windows_if_admitted':8}
  if not not_run:
   expected_s2=set()
   for b in (1,2):
    for c in ('e2m1','e2m4'):
     dep=s2/f'validation/b{b}/frontend_png_o8/{c}';expected_s2.add(dep);paths.extend(dep/(l+'-audit.json') for l in ('low','high'))
   if {p for p in (s2/'validation').glob('b*/*/*') if p.is_dir()}-expected_s2:issues.append('unexpected_S2_deployment')
 return paths,optional,issues
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);parser.add_argument('--secondary',action='store_true');args=parser.parse_args()
 root=args.root.resolve();code,state,final=trust(root);paths,optional,issues=slots(root,args.secondary,final)
 if not args.secondary:raise ValueError('R3 final requires conditional S2 accounting; pass --secondary')
 original_candidate=root/'results/candidate-freeze.json'
 if not original_candidate.is_file() or sha(original_candidate)!='7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a':issues.append('original_candidate_missing_or_changed')
 missing=[f.relative_to(root).as_posix() for f in paths if not f.is_file()]
 out=root/'independent-replay/client-audits';summary=out/'final-complete-replay-summary.json'
 if summary.exists() or (out/'final-replay-summary.json').exists():raise ValueError('Preserve existing final replay')
 if out.exists() and any(out.iterdir()):raise ValueError('Preserve partial replay artifacts; require an explicit fresh replay root')
 prototype=Path(__file__).with_name('replay_client_audits.py')
 if sha(prototype)!=PROTOTYPE:raise ValueError('Pinned replay implementation changed')
 command=[sys.executable,'-B',str(prototype),'--root',str(root),'--stage','final']
 if args.secondary:command+=['--secondary']
 # The child is a pinned exact-replay implementation; this wrapper owns
 # source trust and complete explicit planned-slot qualification.
 completed=subprocess.run(command,check=False)
 base=load(out/'final-replay-summary.json') if completed.returncode==0 and (out/'final-replay-summary.json').is_file() else {}
 reports=base.get('reports',[]);exact=bool(reports) and all(x.get('exact_JSON_replay_equal') is True for x in reports)
 qualified=[]
 for f in paths:
  if not f.is_file():continue
  try:a=load(f);qualified.append(a.get('audit_verdict')=='PASS' and a.get('qualified') is True and a.get('capture_complete') is True)
  except (OSError,ValueError):qualified.append(False)
 complete=not missing and not issues and len(reports)==len(paths)
 record={'audit_verdict':'PASS' if complete and exact and all(qualified) else 'INCONCLUSIVE','scientific_campaign_verdict':'INCONCLUSIVE',
  'scope':'Trusted exact original auditor replay and explicit complete final slot accounting only; no scientific gain PASS',
  'expected_audits':len(paths),'present_audits':len(paths)-len(missing),'audits_replayed':len(reports),'complete_declared_slot_coverage':complete,
  'missing_planned_slots':missing,'integrity_issues':issues,'secondary':optional,'all_present_exact_replay':exact,'all_present_captured_qualified':bool(qualified) and all(qualified),
  'frozen_code_manifest_sha256':CODE,'frozen_auditor_source_sha256':sha(code/'validator/selection_audit_v2.py'),'replay_implementation_sha256':PROTOTYPE,
  'review_wrapper_sha256':sha(__file__),'inner_exact_replay_summary_sha256':sha(out/'final-replay-summary.json') if base else None,
  'inner_program_succeeded':completed.returncode==0,'reports':reports,
  'limits':['Every missing slot remains missing; no zero imputation or empty-tree PASS. Explicit unattempted optional S2 is separate from mandatory60.',
   'The inner report concerns present-file equality only; this outer report governs final completeness. All original per-window qualification verdicts are retained.']}
 out.mkdir(parents=True,exist_ok=True)
 with summary.open('x',encoding='utf-8') as f:json.dump(record,f,indent=2);f.write('\n')
 print(json.dumps({k:record[k] for k in ('audit_verdict','expected_audits','present_audits','audits_replayed','complete_declared_slot_coverage')}))
if __name__=='__main__':main()
