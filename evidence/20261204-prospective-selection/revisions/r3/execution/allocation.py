"""Read only nonidentifying fields from the current scheduler allocation."""
from datetime import datetime, timezone
import math
import re
from resource_guard import epoch, gpu_count


def stop_reason(now, end, preflight_end, qualified, finished, interrupted):
    if interrupted or now >= end - 10:return 'allocation_or_calendar_stop'
    if now >= preflight_end and qualified is not True:return 'preflight_timeout'
    if finished:return 'finished_record'
    return None


def parse_allocation(text, job_id, prior, authority, now):
    values = dict(re.findall(r'(?:^|\s)([A-Za-z][A-Za-z0-9_]*)=(\S+)', text))
    if values.get('JobId') != str(job_id) or values.get('JobState') != 'RUNNING':
        raise ValueError('Current scalar task job is not RUNNING')
    if int(values.get('NumCPUs', '-1')) != 32 or int(values.get('NumNodes', '-1')) != 1:
        raise ValueError('Expected one node and32 logical CPUs')
    count = gpu_count(values.get('AllocTRES', ''))
    if count != 4:
        raise ValueError('Expected exactly four allocated GPUs')
    charged, remaining = prior['charged_reserved_gpu_hours'], prior['remaining_reserved_gpu_hours']
    if (prior.get('all_prior_allocations_terminal') is not True or prior.get('cap_reserved_gpu_hours') != 40
            or any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in (charged, remaining))
            or abs(charged + remaining - 40) > 1e-9):
        raise ValueError('Invalid authoritative prior ledger')
    start, scheduler_end = epoch(values.get('StartTime', '')), epoch(values.get('EndTime', ''))
    if start is None or scheduler_end is None or not start <= now < scheduler_end:
        raise ValueError('Allocation clocks are unavailable or reversed')
    if start > epoch(authority['latest_full_budget_actual_start_utc']):
        raise ValueError('Latest complete-budget start has passed')
    end = min(scheduler_end, epoch(authority['gpu_hard_stop_utc']), epoch(authority['deadline_utc']),
              start + remaining * 3600 / 4, start + authority['allocation_minutes_total_max'] * 60)
    # Full qualification+scientific maxima+postflight, excluding optional reserve.
    if end - now < 600 + 3840 + 30 * 900 + 600:
        raise ValueError('Full frozen experiment and integrity cleanup cannot fit')
    iso = lambda v: datetime.fromtimestamp(v, timezone.utc).isoformat()
    return {'job_id': str(job_id), 'state': 'RUNNING', 'gpu_count': 4, 'cpu_count': 32,
            'node_count': 1, 'start_utc': iso(start), 'end_utc': iso(end),
            'scheduler_end_utc': iso(scheduler_end), 'source_qualification_passed': False,
            'recorded_at_utc': iso(now), 'deadline_policy': 'minimum of actual scheduler end, calendar hard stop, and remaining charged grant'}
