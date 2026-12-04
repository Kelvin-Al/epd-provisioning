"""Task-scoped allocation accounting; no credentials, network or scheduler mutations."""
from datetime import datetime,timezone
import math
import re

TERMINAL={'COMPLETED','CANCELLED','FAILED','TIMEOUT','OUT_OF_MEMORY','NODE_FAIL','PREEMPTED','BOOT_FAIL','DEADLINE','REVOKED'}

def epoch(value):
    if value in ('Unknown','None','N/A',''):return None
    date=datetime.fromisoformat(value.replace('Z','+00:00'))
    return (date.replace(tzinfo=timezone.utc) if date.tzinfo is None else date).timestamp()

def gpu_count(tres):
    entries={}
    for part in tres.split(','):
        if not part:continue
        key,value=part.split('=',1)
        if key in entries:raise ValueError('Duplicate TRES key')
        entries[key]=value
    typed=[v for k,v in entries.items() if k.startswith('gres/gpu:')]
    counts=([entries['gres/gpu']] if 'gres/gpu' in entries else [])+typed
    if any(not str(v).isdigit() for v in counts):raise ValueError('Invalid GPU allocation count')
    if 'gres/gpu' in entries:
        total=int(entries['gres/gpu'])
        if typed and sum(map(int,typed))!=total:raise ValueError('Generic and typed GPU allocation counts contradict')
        return total
    return sum(map(int,typed))

def normalize_sacct(text,expected_jobs,now_epoch):
    expected=set(map(int,expected_jobs));rows=[];seen=set()
    if not math.isfinite(now_epoch):raise ValueError('Nonfinite accounting time')
    for line in text.splitlines():
        if not line.strip():continue
        fields=line.split('|')
        if len(fields)<6:raise ValueError('Incomplete accounting row')
        job,state,elapsed,tres,start,end=fields[:6]
        if not re.fullmatch('[0-9]+',job) or not elapsed.isdigit():raise ValueError('Only top-level scalar jobs and integer elapsed accepted')
        job=int(job);state=state.split()[0]
        if job not in expected or job in seen:raise ValueError('Unknown or duplicate task job')
        seen.add(job);gpus=gpu_count(tres);lo,hi=epoch(start),epoch(end)
        if hi is not None and lo is None and int(elapsed):raise ValueError('Allocated interval has no start')
        if lo is not None and hi is not None and hi<lo:raise ValueError('Reversed allocation interval')
        if state in TERMINAL and gpus and (lo is None or hi is None):raise ValueError('Terminal allocation lacks authoritative interval')
        seconds=int(elapsed)
        if lo is not None:
            stop=hi if hi is not None else now_epoch
            if stop<lo and (gpus or seconds):raise ValueError('Accounting time precedes allocation')
            seconds=max(seconds,max(0,stop-lo))
        if gpus:seconds=max(seconds,1)  # conservative one-second floor for subsecond allocated failures
        if seconds and gpus!=4:raise ValueError('Nonzero allocation requires the declared four GPUs')
        if gpus not in (0,4):raise ValueError('Unexpected GPU count')
        rows.append({'job_id':job,'state':state,'elapsed_seconds':int(elapsed),'charged_seconds':seconds,'gpu_count':gpus,
                     'reserved_gpu_hours':seconds*gpus/3600,'start_utc':start,'end_utc':end})
    if seen!=expected:raise ValueError('Known task accounting rows missing')
    return rows

def summarize(rows,cap_gpu_hours=40,max_gpus=4,now_epoch=None):
    if type(cap_gpu_hours) not in (int,float) or not math.isfinite(cap_gpu_hours) or cap_gpu_hours<=0:raise ValueError('Invalid grant cap')
    events=[];total=0;ids=set()
    for row in rows:
        if row['job_id'] in ids:raise ValueError('Duplicate normalized job')
        ids.add(row['job_id']);total+=row['reserved_gpu_hours']
        lo,hi=epoch(row['start_utc']),epoch(row['end_utc'])
        if row['gpu_count']:
            if hi is None:hi=now_epoch
            if lo is None or hi is None:raise ValueError('Interval required for peak accounting')
            events.extend([(lo,row['gpu_count']),(hi,-row['gpu_count'])])
    active=peak=0
    for _,change in sorted(events,key=lambda item:(item[0],item[1])):
        active+=change;peak=max(peak,active)
    peak=max([peak]+[r['gpu_count'] for r in rows])
    if total>cap_gpu_hours+1e-12 or peak>max_gpus:raise ValueError('Task allocation cap exceeded')
    return {'authority':'sacct','grant_reserved_gpu_hours_cap':cap_gpu_hours,'reserved_gpu_hours_total':total,'remaining_reserved_gpu_hours':cap_gpu_hours-total,
            'maximum_simultaneous_allocated_gpus':peak,'all_known_allocations_terminal':all(r['state'] in TERMINAL for r in rows),'jobs':rows}

def admit_next(ledger,now_epoch,gpu_hard_stop_epoch,latest_actual_start_epoch,requested_seconds,required_stage_seconds):
    numeric=(now_epoch,gpu_hard_stop_epoch,latest_actual_start_epoch,requested_seconds,required_stage_seconds,
             ledger.get('reserved_gpu_hours_total'),ledger.get('remaining_reserved_gpu_hours'),ledger.get('grant_reserved_gpu_hours_cap'))
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in numeric):raise ValueError('Finite numeric allocation and accounting values required')
    used,remaining,cap=(ledger[k] for k in ('reserved_gpu_hours_total','remaining_reserved_gpu_hours','grant_reserved_gpu_hours_cap'))
    if used<0 or remaining<0 or cap!=40 or abs(used+remaining-cap)>1e-9:raise ValueError('Ledger does not bind this forty-hour grant')
    if any(v!=int(v) for v in (requested_seconds,required_stage_seconds)):raise ValueError('Whole reservation/stage seconds required')
    if ledger['all_known_allocations_terminal'] is not True:raise ValueError('An existing task allocation is nonterminal')
    if now_epoch>latest_actual_start_epoch:raise ValueError('Latest actual allocation start passed')
    if requested_seconds<=0 or required_stage_seconds<=0 or requested_seconds<required_stage_seconds:raise ValueError('Next complete frozen stage cannot fit')
    limit=min(math.floor(remaining*3600/4+1e-9),math.floor(gpu_hard_stop_epoch-now_epoch))
    if requested_seconds>limit:raise ValueError('Next allocation exceeds remaining cost or calendar')
    return {'maximum_four_gpu_reservation_seconds':limit,'requested_seconds':requested_seconds,'required_stage_seconds':required_stage_seconds}
