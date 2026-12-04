"""CPU-only R4 operator verification; never run generated scheduler body."""
import ast
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
spec = importlib.util.spec_from_file_location('R4_operator_builder_subject', HERE / 'build_supplement_r4.py')
builder = importlib.util.module_from_spec(spec); spec.loader.exec_module(builder)
PYTHON = builder.REMOTE_TEMPLATE.split("python3 -B - <<'PY'\n", 1)[1].rsplit('\nPY', 1)[0]
syntax = ast.parse(PYTHON)
helpers = {'hashlib': hashlib, 'json': json, 'Path': Path, 'PurePosixPath': PurePosixPath, 'os': os,
           'shutil': shutil, 'stat': stat, 'tarfile': tarfile, 'math': math, 're': __import__('re'),
           'datetime': datetime, 'timezone': timezone}
exec(compile(ast.Module(body=[n for n in syntax.body if isinstance(n, ast.FunctionDef)], type_ignores=[]), 'R4_helpers_only', 'exec'), helpers)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')


def archive(path, entries):
    with tarfile.open(path, 'w:gz') as target:
        for label, body in entries.items():
            member = tarfile.TarInfo(label); member.size = len(body)
            target.addfile(member, io.BytesIO(body))


def ledger(third_seconds=27000):
    rows = []; start = helpers['epoch']('2026-12-04T05:00:00Z')
    for job, seconds in zip((849300, 849407, 850989), (231, 2004, third_seconds)):
        end = start + seconds
        rows.append({'job_id': job, 'state': 'COMPLETED', 'gpu_count': 4, 'elapsed_seconds': seconds,
                     'charged_seconds': seconds, 'reserved_gpu_hours': seconds * 4 / 3600,
                     'start_utc': datetime.fromtimestamp(start, timezone.utc).isoformat(),
                     'end_utc': datetime.fromtimestamp(end, timezone.utc).isoformat()})
        start = end + 60
    used = sum(r['reserved_gpu_hours'] for r in rows)
    return {'authority': 'sacct', 'grant_reserved_gpu_hours_cap': 40, 'reserved_gpu_hours_total': used,
            'remaining_reserved_gpu_hours': 40 - used, 'maximum_simultaneous_allocated_gpus': 4,
            'all_known_allocations_terminal': True, 'jobs': rows}


class Tests(unittest.TestCase):
    def workspace(self):
        tmp = tempfile.TemporaryDirectory(prefix='R4-operator-CPU-', dir=HERE)
        self.assertTrue(Path(tmp.name).resolve().is_relative_to(HERE.resolve()))
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def test_builder_template_parse_without_remote_body_execution(self):
        ast.parse((HERE / 'build_supplement_r4.py').read_bytes())
        ast.parse(PYTHON)
        self.assertNotIn('admit_next(', PYTHON)
        self.assertNotIn('driver_prior(', PYTHON)
        self.assertIn("guard.prior_ledger(ledger", PYTHON)
        self.assertIn("'--time=01:45:00'", PYTHON)

    def test_actual_identity_and_source_receipt_validated(self):
        expected = builder.validate_identity(json.loads((HERE / 'frozen-bundle-identity-r4.json').read_bytes()))
        receipt = json.loads((HERE / 'public-source-commit-r4.json').read_bytes())
        self.assertEqual(builder.validate_publication(receipt, expected), receipt)
        bad = dict(receipt); bad['aux_control_sha256'] = '0' * 64
        with self.assertRaises(ValueError): builder.validate_publication(bad, expected)

    def test_old_accounting_source_pins_exact(self):
        for label, value in builder.LEDGER_SOURCES.items():
            self.assertEqual(helpers['sha'](HERE / 'frozen-code' / label), value)

    def test_registry_requires_all3_exact_and_active_R3(self):
        registry = {'active_attempt': 'attempts/r3', 'job_ids': [849300, 849407, 850989],
                    'attempts': [{'job_id': i, 'relative_root': root} for i, root in ((849300, '.'), (849407, 'attempts/r2'), (850989, 'attempts/r3'))]}
        helpers['check_registry'](registry)
        for mutation in ('active', 'job', 'attempt'):
            bad = json.loads(json.dumps(registry))
            if mutation == 'active': bad['active_attempt'] = 'attempts/r2'
            elif mutation == 'job': bad['job_ids'][-1] = 999999
            else: bad['attempts'].pop()
            with self.assertRaises(ValueError): helpers['check_registry'](bad)

    def test_dry_budget_scenario_and_costreset_active_overlap_staleclock(self):
        now = helpers['epoch']('2026-12-05T00:00:00Z'); original = ledger()
        used, remaining = helpers['check_ledger'](original, now)
        self.assertLessEqual(used + 7, 40); self.assertGreaterEqual(remaining, 7.05)
        for mutation in ('reset', 'lost_old', 'active', 'overlap', 'shortbudget', 'late'):
            value = json.loads(json.dumps(original)); clock = now
            if mutation == 'reset': value['reserved_gpu_hours_total'] = 0; value['remaining_reserved_gpu_hours'] = 40
            elif mutation == 'lost_old': value['jobs'][0]['charged_seconds'] = 0
            elif mutation == 'active': value['jobs'][2]['state'] = 'RUNNING'
            elif mutation == 'overlap':
                row = value['jobs'][1]; start = helpers['epoch'](value['jobs'][0]['start_utc']) + 10
                row['start_utc'] = datetime.fromtimestamp(start, timezone.utc).isoformat()
                row['end_utc'] = datetime.fromtimestamp(start + row['charged_seconds'], timezone.utc).isoformat()
            elif mutation == 'shortbudget': value = ledger(27421)
            else: clock = helpers['epoch']('2026-12-05T01:45:01Z')
            with self.subTest(mutation=mutation), self.assertRaises(ValueError): helpers['check_ledger'](value, clock)

    def test_safe_paths_tar_symlink_hardlink_duplicate_traversal(self):
        root = self.workspace()
        for label in ('../x', '/x', 'a\\b', 'C:drive', 'a//b', './x'):
            with self.assertRaises(ValueError): helpers['owned_path'](root, label)
        with patch.object(Path, 'is_symlink', autospec=True, side_effect=lambda path: path == root):
            with self.assertRaisesRegex(ValueError, 'Aliased source root'):
                helpers['owned_path'](root, 'valid')
        for kind in ('symlink', 'hardlink', 'duplicate', 'traversal'):
            path = root / (kind + '.tar.gz')
            with tarfile.open(path, 'w:gz') as target:
                member = tarfile.TarInfo('../escape' if kind == 'traversal' else 'same')
                if kind in ('symlink', 'hardlink'):
                    member.type = tarfile.SYMTYPE if kind == 'symlink' else tarfile.LNKTYPE
                    member.linkname = 'other'
                target.addfile(member)
                if kind == 'duplicate': target.addfile(member)
            with self.subTest(kind=kind), self.assertRaises(ValueError): helpers['tar_files'](path)

    def test_durable_intent_duplicate_rejected_with_original_bytes_retained(self):
        root = self.workspace(); path = root / 'intent.json'
        # Directory fsync is POSIX; file fsync and no-overwrite are real here.
        original = helpers['fsync_directory']
        if os.name != 'posix': helpers['fsync_directory'] = lambda _: None
        try:
            helpers['durable_intent'](path, {'automatic_retry_allowed': False, 'status': 'SUBMITTING_ACCEPTANCE_UNKNOWN'})
            before = path.read_bytes()
            with self.assertRaises(FileExistsError): helpers['durable_intent'](path, {'duplicate': True})
            self.assertEqual(path.read_bytes(), before)
        finally:
            helpers['fsync_directory'] = original

    def test_actual_frozen_bundle_and_badsource_before_import(self):
        expected = builder.validate_identity(json.loads((HERE / 'frozen-bundle-identity-r4.json').read_bytes()))
        members, control = helpers['verify_code_bundle'](HERE / 'code-frozen-r4.tar.gz', expected)
        self.assertEqual(control['aux_manifest_sha256'], expected['aux_manifest_sha256'])
        self.assertEqual(len(members), expected['source_leaves'] + 2)
        root = self.workspace(); members['harness/driver.py'] += b'\n# unauthorized source mutation\n'
        path = root / 'bad.tar.gz'; archive(path, members)
        changed = dict(expected, bundle_sha256=helpers['sha'](path), archive_bytes=path.stat().st_size)
        with self.assertRaises(ValueError): helpers['verify_code_bundle'](path, changed)

    def test_actual_delta_physical116_reuse6_new_manifest(self):
        root = self.workspace(); expected = builder.validate_identity(json.loads((HERE / 'frozen-bundle-identity-r4.json').read_bytes()))
        old = HERE / 'captures/r3/all-methods/root/prepared-v2'
        report = helpers['hydrate_inputs'](old, root / 'prepared', HERE / 'decoder-inputs-r4.tar.gz', expected)
        self.assertEqual((report['reused_original_files'], report['delta_files'], report['total_files']), (116, 6, 123))
        source = old / 'entities/decoder_jpeg_o64/heldout.jsonl'; copied = root / 'prepared/entities/decoder_jpeg_o64/heldout.jsonl'
        self.assertEqual(source.read_bytes(), copied.read_bytes()); self.assertNotEqual(source.stat().st_ino, copied.stat().st_ino)
        with self.assertRaises(ValueError): helpers['hydrate_inputs'](old, root / 'prepared', HERE / 'decoder-inputs-r4.tar.gz', expected)

    def test_delta_unlisted_extra_member_cannot_be_ignored(self):
        root = self.workspace(); expected = builder.validate_identity(json.loads((HERE / 'frozen-bundle-identity-r4.json').read_bytes()))
        members = helpers['tar_files'](HERE / 'decoder-inputs-r4.tar.gz'); members['undeclared-extra.txt'] = b'not authorized'
        path = root / 'extra.tar.gz'; archive(path, members)
        expected.update(decoder_inputs_bundle_sha256=helpers['sha'](path), decoder_inputs_bundle_bytes=path.stat().st_size)
        with self.assertRaisesRegex(ValueError, 'delta member'):
            helpers['hydrate_inputs'](HERE / 'captures/r3/all-methods/root/prepared-v2', root / 'bad-prepared', path, expected)

    def checkpoint(self, root):
        old = root / 'attempts/r3'; archive_path = old / 'checkpoints/finished.tar.gz'
        archive_path.parent.mkdir(parents=True)
        archive_path.write_bytes(b'explicit synthetic closed-archive identity; not scientific data')
        expected = {'complete': True, 'stage': 'finished', 'attempt_relative_root': 'attempts/r3',
                    'path': 'attempts/r3/checkpoints/finished.tar.gz', 'sha256': helpers['sha'](archive_path), 'bytes': archive_path.stat().st_size,
                    'closure': {'container_finished': True}}
        put(old / 'checkpoints/finished.json', expected)
        put(old / 'results/status.json', {'phase': 'finished', 'execution': 'completed'})
        put(old / 'execution/container-finished.json', {'postflight_audit_verdict': 'PASS', 'environment_unchanged': True})
        for label in ('freeze-manifest.json', 'execution/frozen-identities.json'):
            target = old / 'code' / label; target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE / 'frozen-code-r3' / label, target)
        return old, expected

    def test_final_checkpoint_source_closure_SHA_and_partial_rejected(self):
        root = self.workspace(); old, expected = self.checkpoint(root)
        builder.validate_checkpoint(expected); helpers['check_closed_r3'](root, expected)
        for mutation in ('partial', 'archive', 'closure', 'stage'):
            if mutation == 'partial':
                changed = dict(expected, complete=False)
                with self.assertRaises(ValueError): builder.validate_checkpoint(changed)
            elif mutation == 'archive':
                with self.assertRaises(ValueError): helpers['check_closed_r3'](root, dict(expected, sha256='0' * 64))
            elif mutation == 'closure':
                put(old / 'execution/container-finished.json', {'postflight_audit_verdict': 'INCONCLUSIVE', 'environment_unchanged': False})
                with self.assertRaises(ValueError): helpers['check_closed_r3'](root, expected)
                put(old / 'execution/container-finished.json', {'postflight_audit_verdict': 'PASS', 'environment_unchanged': True})
            else:
                with self.assertRaises(ValueError): builder.validate_checkpoint(dict(expected, stage='awaiting_all-methods_review'))

    def test_local_build_writes_only_LF_script_and_never_resubmits_output(self):
        root = self.workspace(); _, checkpoint = self.checkpoint(root)
        checkpoint_path = root / 'external-final-receipt.json'; put(checkpoint_path, checkpoint)
        target = root / 'operator.sh'
        builder.build(HERE / 'frozen-bundle-identity-r4.json', HERE / 'public-source-commit-r4.json', checkpoint_path, target)
        text = target.read_text(encoding='utf-8'); body = text.split("python3 -B - <<'PY'\n", 1)[1].rsplit('\nPY', 1)[0]
        ast.parse(body); self.assertNotIn(b'\r\n', target.read_bytes())
        bash = Path('C:/Program Files/Git/bin/bash.exe') if os.name == 'nt' else Path(shutil.which('bash'))
        if bash.is_file():
            result = subprocess.run([str(bash), '-n', str(target)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("'EPD_R4_CONTROL_SHA'", text)
        before = target.read_bytes()
        with self.assertRaises(FileExistsError): builder.build(HERE / 'frozen-bundle-identity-r4.json', HERE / 'public-source-commit-r4.json', checkpoint_path, target)
        self.assertEqual(target.read_bytes(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
