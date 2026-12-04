"""Re-run the frozen independent checker against a private closed checkpoint."""
import argparse,hashlib,json,subprocess,sys
from pathlib import Path
r=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--stage',choices=('candidate','all-methods','final'),required=True);p.add_argument('--secondary',action='store_true');a=p.parse_args()
root=a.root.resolve();code=root/'code';out=root/'independent-replay/client-audits';out.mkdir(parents=True,exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
paths=[]
if a.stage=='candidate':
 for w in ('frontend_png_o8','decoder_jpeg_o64'):
  base=root/'results/profiles'/w/'common'
  paths.extend([(base/'A','profile_serial','serial',root/f'prepared-v2/profiles/{w}/serial/manifest.json'),
                (base/'B','profile_backlog','backlog',root/f'prepared-v2/profiles/{w}/backlog/manifest.json')])
  paths.extend((base/'B','open-'+l,'open-'+l,root/f'prepared-v2/profiles/{w}/open-{l}/manifest.json') for l in ('low','high'))
elif a.stage=='all-methods':
 for w in ('frontend_png_o8','decoder_jpeg_o64'):
  for config in ('e1m4','e2m1','e2m4'):
   dep=root/'results/profiles'/w/'empirical'/config
   paths.extend((dep,'open-'+l,'open-'+l,root/f'prepared-v2/profiles/{w}/open-{l}/manifest.json') for l in ('low','high'))
else:
 for family in ('validation','diagnostics'):
  for dep in sorted((root/'results'/family).glob('b*/*/*')):
   relative=dep.relative_to(root/'results'/family);b,w,config=relative.parts
   paths.extend((dep,l,l,root/f'prepared-v2/windows/{w}/{b}/{l}/manifest.json') for l in ('low','high') if (dep/(l+'-audit.json')).exists())
 if a.secondary:
  for dep in sorted((root/'results-s2/validation').glob('b*/*/*')):
   b,w,config=dep.relative_to(root/'results-s2/validation').parts
   paths.extend((dep,l,l,root/f'secondary-prepared/windows/{w}/{b}/{l}/manifest.json') for l in ('low','high') if (dep/(l+'-audit.json')).exists())
reports=[]
for dep,phase,label,manifest in paths:
 original=dep/(label+'-audit.json');target=out/(dep.relative_to(root).as_posix().replace('/','--')+'--'+label+'.json')
 prepared=root/('secondary-prepared' if dep.is_relative_to(root/'results-s2') else 'prepared-v2')
 command=[sys.executable,'-B',str(code/'validator/selection_audit_v2.py'),'--run-dir',str(dep/phase),'--inputs',str(prepared),
  '--manifest',str(manifest),'--client-source',str(code/'harness/client_v2.py'),'--source-qualification',str(dep/'source-qualification.json'),
  '--artifact-root',str(dep),'--output',str(target)]
 for trace in sorted((dep/'traces').rglob('*.jsonl')):command+=['--lightweight-trace',str(trace)]
 for trace in sorted(dep.glob('ec-audit-*.jsonl')):command+=['--cache-trace',str(trace)]
 result=subprocess.run(command,capture_output=True,text=True,timeout=180)
 if result.returncode:raise RuntimeError('Closed-checkpoint auditor execution failed: '+str(dep.relative_to(root)))
 prior=json.loads(original.read_bytes());replayed=json.loads(target.read_bytes())
 if prior!=replayed:raise ValueError('Independent checker replay differs from captured audit: '+str(original.relative_to(root)))
 reports.append({'audit':original.relative_to(root).as_posix(),'captured_sha256':sha(original),'replayed_sha256':sha(target),'audit_verdict':prior['audit_verdict'],'exact_JSON_replay_equal':True})
 print(json.dumps({'replayed_audits':len(reports),'audit_verdict':prior['audit_verdict']}),flush=True)
record={'audit_verdict':'PASS','scope':'Exact offline replay of every present declared closed-phase client audit; each per-window verdict retained, not a scientific PASS',
 'scientific_campaign_verdict':'INCONCLUSIVE','stage':a.stage,'frozen_auditor_source_sha256':sha(code/'validator/selection_audit_v2.py'),'reports':reports}
(out/(a.stage+'-replay-summary.json')).write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps({'audits_replayed':len(reports),'all_exact_replay_equal':True}))
