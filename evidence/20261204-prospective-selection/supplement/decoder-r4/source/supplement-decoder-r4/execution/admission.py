"""R4-only closed-ledger and6300s admission. No network or scientific search."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import tempfile
import os

CORE_MANIFEST = '0eaaa5f125f6de7ea19b1901c32c753027eb9f1e7ca36a5c5261eaaf2dc62b7c'
CORE_CONTROL = '1a9966eaf720373d33df299df7ddb3bbc1844a52b4d11b23ac7d5e86c2dad836'
POLICY = 'a07570b84f39297c097e04565331084121ea39e737bc8dc439ccea6360d5d13e'
CANDIDATE = '7f1cdc2f462d158e56d625d59fcdbb902a587e685303e6af33ae2b2739da5b7a'
ALL_METHODS = 'b41438775c4a7073dca8a76e69530764af78fe2e13d9667a9c178b4ad8df8991'
FORECAST_PUBLIC_COMMIT = '51054e809fd19a7d06c03f91a0a4049ff99f1563'
RUNTIME = '90772fea7415d8b796dde0d20acf79b79cbf010d879cc3a36732e894d49b21dc'
ORDER = (('e2m4', 'off'), ('e1m1', 'off'), ('e1m4', 'off'), ('e2m1', 'off'), ('e2m1', 'on'))
TERMINAL = {'COMPLETED', 'CANCELLED', 'FAILED', 'TIMEOUT', 'OUT_OF_MEMORY', 'NODE_FAIL', 'PREEMPTED', 'BOOT_FAIL', 'DEADLINE', 'REVOKED'}
LATEST = '2026-12-05T01:45:00Z'
HARD_END = '2026-12-05T03:30:00Z'


def require(value, message):
    if not value:
        raise ValueError(message)


def load(path):
    return json.loads(Path(path).read_bytes())


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def epoch(value, scheduler_UTC=False):
    require(isinstance(value, str), 'Timestamp missing')
    date = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if date.tzinfo is None:
        require(scheduler_UTC, 'Timezone required outside the explicitly UTC scheduler records')
        date = date.replace(tzinfo=timezone.utc)
    return date.timestamp()


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def write_atomic(path, value):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
        temporary = stream.name
    os.replace(temporary, path)


def safe(root, label):
    require(isinstance(label, str) and label and '\\' not in label and ':' not in label
            and not Path(label).is_absolute() and not any(p in ('', '.', '..') for p in label.split('/')), 'Unsafe inventory path')
    root = Path(root).resolve()
    path = root.joinpath(*label.split('/'))
    require(path.resolve().is_relative_to(root) and not any(p.is_symlink() for p in [path, *path.parents] if p.is_relative_to(root)),
            'Aliased or escaping task path')
    return path


def inventory(root, manifest, expected, exact=False, exclusions=()):
    root = Path(root).resolve(); manifest = Path(manifest)
    require(sha(manifest) == expected, 'Manifest identity differs')
    rows = load(manifest).get('files')
    require(isinstance(rows, list) and rows, 'Nonempty leaf inventory required')
    names = [r['path'] for r in rows]
    require(len(set(names)) == len(names), 'Duplicate inventory leaf')
    for row in rows:
        path = safe(root, row['path'])
        require(path.is_file() and sha(path) == row['sha256'] and path.stat().st_size == row['bytes'], 'Inventory leaf differs')
    if exact:
        require(not root.is_symlink() and not any(p.is_symlink() for p in root.rglob('*')), 'Source symlink forbidden')
        require({p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file()} == set(names) | set(exclusions), 'Exact source leaf set differs')
    return rows


def validate_plan(plan):
    require(plan.get('kind') == 'OPTIONAL_postplanned_independent_decoder_logical_block4'
            and plan.get('logical_block') == 4 and plan.get('native_block') == 1 and plan.get('new_fit') is False,
            'Not the declared independent R4 stage')
    require(plan.get('original_candidate_sha256') == CANDIDATE and plan.get('original_all_methods_sha256') == ALL_METHODS,
            'Frozen original recommendations differ')
    require(plan.get('duration_s') == 300 and plan.get('primary_interval_s') == [60, 240]
            and plan.get('max_inflight') == 256 and plan.get('drain_s') == 30 and plan.get('output_tokens') == 64,
            'Scientific window/generation changed')
    require(plan.get('rates_rps') == {'low': 22.480000000000004, 'high': 30.910000000000004}
            and plan.get('slo') == {'ttft_ms': 2000, 'tpot_ms': 50, 'e2e_ms': None, 'ttft_clock': 'planned_offer'},
            'Original frozen offered rates/reference SLO changed')
    rows = plan.get('deployments')
    require(isinstance(rows, list) and len(rows) == 5, 'Five fixed deployments required')
    for i, (row, (config, mode)) in enumerate(zip(rows, ORDER), 1):
        require(all(row.get(k) == v for k, v in {'ordinal': i, 'config_id': config, 'mode': mode,
                'native_block': 1, 'logical_block': 4, 'relative_result': f'{mode}/b1/decoder_jpeg_o64/{config}',
                'duration_cap_s': 900, 'setup_warm_cap_s': 180, 'load_order': ['low', 'high']}.items()), 'R4 order or complete deployment cap differs')
    a = plan['allocation']
    require(a.get('cumulative_reserved_GPUh_cap') == 40 and a.get('fixed_request_seconds') == 6300
            and a.get('fixed_max_reserved_GPUh') == 7 and a.get('admission_remaining_reserved_GPUh_at_least') == 7.05
            and a.get('latest_actual_start_utc') == LATEST and a.get('hard_release_utc') == HARD_END
            and a.get('envelope_seconds') == {'fresh_source_model_qualification': 600, 'five_inclusive_deployments': 4500,
                                            'offline_audit': 600, 'teardown': 600}, 'R4 grant envelope differs')
    ids = a.get('required_prior_job_ids')
    require(isinstance(ids, list) and len(ids) == 3 and len(set(ids)) == 3 and all(type(i) is int and i > 0 for i in ids), 'Exact three prior jobs required')
    return rows


def prior_ledger(ledger, expected_jobs):
    require(ledger.get('authority') == 'sacct' and ledger.get('grant_reserved_gpu_hours_cap') == 40
            and ledger.get('all_known_allocations_terminal') is True, 'Authoritative whole-grant terminal ledger required')
    rows = ledger.get('jobs')
    require(isinstance(rows, list) and len(rows) == 3 and {r.get('job_id') for r in rows} == set(expected_jobs), 'Missing/duplicate/foreign prior allocation')
    costs, events = [], []
    for row in rows:
        require(row.get('state') in TERMINAL and row.get('gpu_count') == 4
                and type(row.get('elapsed_seconds')) is int and row['elapsed_seconds'] >= 0, 'Prior allocation is not a closed four-GPU job')
        start, end = epoch(row['start_utc'], True), epoch(row['end_utc'], True)
        require(end >= start, 'Prior allocation clock reversed')
        seconds = max(row['elapsed_seconds'], end - start, 1)
        require(finite(row.get('charged_seconds')) and abs(row['charged_seconds'] - seconds) <= 1e-6
                and finite(row.get('reserved_gpu_hours')) and abs(row['reserved_gpu_hours'] - seconds * 4 / 3600) <= 1e-9,
                'Prior allocation costs reset or miscomputed')
        if row['job_id'] in (849300, 849407):
            require(seconds >= {849300: 231, 849407: 2004}[row['job_id']], 'Known failed-attempt charge was lost')
        costs.append(seconds * 4 / 3600); events += [(start, 4), (end, -4)]
    used = math.fsum(costs); remaining = 40 - used
    require(used <= 40 and all(finite(ledger.get(k)) for k in ('reserved_gpu_hours_total', 'remaining_reserved_gpu_hours'))
            and abs(ledger['reserved_gpu_hours_total'] - used) <= 1e-9
            and abs(ledger['remaining_reserved_gpu_hours'] - remaining) <= 1e-9, 'Global grant summary reset or mismatch')
    active = peak = 0
    for _, change in sorted(events, key=lambda x: (x[0], x[1])):
        active += change; peak = max(peak, active)
    require(peak <= 4 and ledger.get('maximum_simultaneous_allocated_gpus') == 4, 'Prior allocations overlap or peak is unknown')
    require(remaining >= 7.05, 'NOT_RUN: fewer than7.05 prior remaining GPUh')
    return used, remaining


def parse_allocation(text, job_id, ledger, plan, now):
    validate_plan(plan)
    used, remaining = prior_ledger(ledger, plan['allocation']['required_prior_job_ids'])
    values = dict(re.findall(r'(?:^|\s)([A-Za-z][A-Za-z0-9_]*)=(\S+)', text))
    require(values.get('JobId') == str(job_id) and values.get('JobState') == 'RUNNING', 'Current job is not RUNNING')
    require(values.get('NumCPUs') == '32' and values.get('NumNodes') == '1', 'Fresh32-logical-CPU one-node allocation required')
    tres = {}
    for field in values.get('AllocTRES', '').split(','):
        require('=' in field, 'Incomplete allocation TRES')
        key, value = field.split('=', 1)
        require(key not in tres, 'Duplicate allocation TRES')
        tres[key] = value
    generic = tres.get('gres/gpu')
    typed_values = [v for k, v in tres.items() if k.startswith('gres/gpu:')]
    require((generic is None or generic.isdigit()) and all(v.isdigit() for v in typed_values), 'Invalid GPU TRES count')
    typed = list(map(int, typed_values))
    count = int(generic) if generic is not None else sum(typed)
    require(count == 4 and (not typed or sum(typed) == 4), 'Exactly four allocated GPUs required')
    start, scheduler_end = epoch(values.get('StartTime'), True), epoch(values.get('EndTime'), True)
    require(finite(now) and start <= now < scheduler_end and start <= epoch(LATEST), 'Actual start/calendar invalid')
    require(start >= max(epoch(row['end_utc'], True) for row in ledger['jobs']), 'Current allocation overlaps an already terminal prior allocation')
    require(values.get('TimeLimit') in ('01:45:00', '0-01:45:00'), 'Require the fixed105-minute reservation request')
    # Whole-second scheduler displays may differ by one second. The request must
    # still be105min; only preflight slack absorbs that clock quantization.
    require(6299 <= scheduler_end - start <= 6301, 'Scheduler interval contradicts the fixed6300s request')
    end = min(scheduler_end, start + 6300, epoch(HARD_END), start + remaining * 3600 / 4)
    # Preflight includes host startup: never reset its600s clock at host entry.
    qualification_end = min(start + 600, end - 5700)
    require(qualification_end > now and end - start >= 5700, 'Complete4500s science+600s audit+600s cleanup cannot fit')
    return {'job_id': str(job_id), 'state': 'RUNNING', 'gpu_count': 4, 'cpu_count': 32, 'node_count': 1,
            'start_utc': iso(start), 'end_utc': iso(end), 'scheduler_end_utc': iso(scheduler_end),
            'source_qualification_passed': False, 'recorded_at_utc': iso(now), 'qualification_deadline_epoch': qualification_end,
            'prior_charged_reserved_gpu_hours': used, 'prior_remaining_reserved_gpu_hours': remaining,
            'maximum_new_reserved_gpu_hours': 7, 'maximum_cumulative_reserved_gpu_hours': used + 7,
            'clock_note': 'Scheduler timestamps interpreted in explicitly exported UTC. Preflight startup cost is included, not added to the6300s reservation.'}


def source_contract(root, code, control_sha):
    root, code = Path(root).resolve(), Path(code).resolve()
    require(code == root / 'code', 'Fixed task-owned code root required')
    control_path = code / 'aux-frozen-identities.json'
    require(sha(control_path) == control_sha, 'Externally pinned R4 control differs')
    c = load(control_path)
    require(c.get('kind') == 'decoder_r4_frozen_execution_control' and c.get('core_manifest_sha256') == CORE_MANIFEST
            and c.get('core_control_sha256') == CORE_CONTROL and c.get('policy_sha256') == POLICY
            and c.get('candidate_sha256') == CANDIDATE and c.get('all_methods_sha256') == ALL_METHODS, 'C1 preservation contract differs')
    inventory(code, code / 'aux-code-manifest.json', c['aux_manifest_sha256'], exact=True,
              exclusions=('aux-code-manifest.json', 'aux-frozen-identities.json'))
    inventory(code, code / 'freeze-manifest.json', CORE_MANIFEST)
    require(sha(code / 'execution/frozen-identities.json') == CORE_CONTROL and sha(code / 'plan/campaign-policy.json') == POLICY,
            'Original C1 controls/policy changed')
    plan_path = code / 'supplement-decoder-r4/plan.json'
    require(sha(plan_path) == c['plan_sha256'], 'R4 plan changed')
    plan = load(plan_path); validate_plan(plan)
    approval = root / 'r4-approval.json'
    require(sha(approval) == c['approval_sha256'], 'New prospective source/input approval missing')
    a = load(approval)
    require(a.get('kind') == 'decoder_r4_source_input_approval' and a.get('audit_verdict') == 'PASS' and all(a.get(k) == c[k] for k in
            ('aux_manifest_sha256', 'plan_sha256', 'prepared_manifest_sha256', 'core_manifest_sha256', 'core_control_sha256',
             'policy_sha256', 'candidate_sha256', 'all_methods_sha256'))
            and a.get('forecast_public_commit') == FORECAST_PUBLIC_COMMIT, 'R4 approval source/forecast graph differs')
    for label, expected in (('candidate-freeze.json', CANDIDATE), ('all-methods-freeze.json', ALL_METHODS)):
        require(sha(root / 'forecasts' / label) == expected, 'Original published prediction bytes changed')
    require(epoch(a['approved_utc']) <= epoch(LATEST), 'Prospective approval calendar invalid')
    return c, plan, a


def verify_active_allocation(allocation, ledger, plan, approval, now):
    used, remaining = prior_ledger(ledger, plan['allocation']['required_prior_job_ids'])
    start, end = epoch(allocation['start_utc']), epoch(allocation['end_utc'])
    require(start >= max(epoch(row['end_utc'], True) for row in ledger['jobs']), 'Fresh allocation overlaps prior charged reservations')
    require(str(allocation.get('job_id', '')).isdigit() and int(allocation['job_id']) not in plan['allocation']['required_prior_job_ids']
            and allocation.get('state') == 'RUNNING' and allocation.get('gpu_count') == 4
            and allocation.get('cpu_count') == 32 and allocation.get('node_count') == 1, 'Fresh allocation identity/resources differ')
    require(start <= now < end and start <= epoch(LATEST) and epoch(approval['approved_utc']) < start
            and end <= min(start + 6300, epoch(HARD_END), epoch(allocation['scheduler_end_utc']), start + remaining * 3600 / 4),
            'Fresh allocation calendar/reservation bounds differ')
    require(allocation.get('prior_charged_reserved_gpu_hours') == used
            and allocation.get('prior_remaining_reserved_gpu_hours') == remaining
            and allocation.get('maximum_new_reserved_gpu_hours') == 7
            and allocation.get('maximum_cumulative_reserved_gpu_hours') == used + 7,
            'Fresh allocation would reset the three prior charges')
    return end
