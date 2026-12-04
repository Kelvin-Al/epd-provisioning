"""Normalize only explicitly recorded jobs belonging to this resource grant."""
import argparse
import json
from pathlib import Path
import subprocess
import time
from resource_guard import normalize_sacct,summarize


def collect(root):
    jobs=json.loads((root/'execution/task-jobs.json').read_bytes())['job_ids']
    if any(type(job) is not int or job<=0 for job in jobs) or len(set(jobs))!=len(jobs):raise ValueError('Invalid explicit job registry')
    text=''
    if jobs:
        query=subprocess.run(['sacct','-X','-n','-P','-j',','.join(map(str,jobs)),
          '--format=JobIDRaw,State,ElapsedRaw,AllocTRES,Start,End'],capture_output=True,text=True,check=True,timeout=30)
        text=query.stdout
    now=time.time();rows=normalize_sacct(text,jobs,now)
    ledger=summarize(rows,now_epoch=now)
    (root/'execution/resource-ledger.json').write_text(json.dumps(ledger,indent=2)+'\n')
    return ledger


def driver_prior(ledger):
    if ledger['all_known_allocations_terminal'] is not True:raise ValueError('No replacement while task jobs active')
    return {'cap_reserved_gpu_hours':ledger['grant_reserved_gpu_hours_cap'],
            'charged_reserved_gpu_hours':ledger['reserved_gpu_hours_total'],
            'remaining_reserved_gpu_hours':ledger['remaining_reserved_gpu_hours'],
            'all_prior_allocations_terminal':True,'source':'Explicit task top-level sacct ledger before the current allocation'}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',type=Path,required=True);args=parser.parse_args()
    print(json.dumps(collect(args.root)))
