"""Reviewer-owned synthetic probes; no actual campaign capture access."""
import copy
import importlib.util
from pathlib import Path
import random
import sys
import unittest

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sys.path.insert(0, str(HARNESS))
fixtures = load('review_author_fixture', HARNESS / 'test_serial_clock.py')
new, old = fixtures.new, fixtures.old
NS = 10**9


class IndependentBoundaryTests(unittest.TestCase):
    def test_positive_actual_interval_can_use_original_drain_but_not_extend_it(self):
        run, *_ = fixtures.serial_fixture()
        before = copy.deepcopy(run)
        run['end_mono_ns'] = run['drain_deadline_mono_ns']
        self.assertEqual(new.observation_interval(run, 'serial'), (run['start_mono_ns'], run['drain_deadline_mono_ns']))
        self.assertEqual(before['admission_cutoff_mono_ns'], run['admission_cutoff_mono_ns'])
        self.assertEqual(before['duration_s'], run['duration_s'])
        for bad in [True, float(run['end_mono_ns']), run['drain_deadline_mono_ns']+1, run['start_mono_ns']-1]:
            with self.subTest(bad=bad), self.assertRaises(new.InvalidEvidence):
                new.observation_interval({**run, 'end_mono_ns': bad}, 'serial')

    def test_brackets_with_only_one_interior_sample_still_unknown(self):
        run, *_ = fixtures.serial_fixture()
        lo, hi = new.observation_interval(run, 'serial')
        result = new.queue_summary(fixtures.metrics(run, [-1, 3, 18]), fixtures.ROLES, lo, hi)
        self.assertEqual(result['capture_qualification'], 'INCONCLUSIVE')
        self.assertTrue(all(x['brackets_primary'] for x in result['roles'].values()))
        self.assertTrue(all(x['primary_samples'] == 1 for x in result['roles'].values()))

    def test_errors_inside_actual_population_fail_but_later_population_not_silently_included(self):
        run, *_ = fixtures.serial_fixture()
        lo, hi = new.observation_interval(run, 'serial')
        base = fixtures.metrics(run, [-1, 2, 9, 16, 18, 76])
        for offset, expected in [(10, 'INCONCLUSIVE'), (40, 'PASS')]:
            error = {'kind':'collector_error', 'end_ns':lo+offset*NS}
            result = new.queue_summary(base+[error], fixtures.ROLES, lo, hi)
            self.assertEqual(result['capture_qualification'], expected)
        before = old.queue_summary(base, fixtures.ROLES, lo, run['admission_cutoff_mono_ns'])
        self.assertEqual(before['capture_qualification'], 'INCONCLUSIVE')

    def test_shortened_clock_cannot_hide_terminal_after_actual_end(self):
        run, events, known, outputs = fixtures.serial_fixture()
        last_done = max(x.get('done_mono_ns', 0) for x in events)
        run['end_mono_ns'] = last_done-1
        with self.assertRaisesRegex(new.InvalidEvidence, 'terminal_clock_outside_capture'):
            new.journal_account(run, events, known, outputs, 'serial')

    def test_failure_or_fixed_generation_deviation_is_not_rescued(self):
        data = fixtures.serial_fixture()
        failed = copy.deepcopy(data)
        next(x for x in failed[1] if x['event']=='result')['status'] = 'failed'
        journal = new.journal_account(*failed, 'serial')
        self.assertFalse(journal['calibration_outcome_eligible'])
        self.assertEqual(journal['counts']['strict_fixed_output_success'], 23)
        wrong_output = copy.deepcopy(data)
        wrong_output[3][next(iter(wrong_output[3]))] = 64
        journal = new.journal_account(*wrong_output, 'serial')
        self.assertFalse(journal['calibration_outcome_eligible'])
        self.assertEqual(journal['counts']['protocol_success_with_typed_usage_DONE'], 24)
        self.assertEqual(journal['counts']['generation_deviation'], 1)

    def test_E3_240_second_timeout_remains_distinct_from_actual_interval(self):
        run, events, known, outputs = fixtures.serial_fixture()
        run.update(duration_s=240, primary_end_s=240,
                   admission_cutoff_mono_ns=run['start_mono_ns']+240*NS,
                   drain_deadline_mono_ns=run['start_mono_ns']+270*NS)
        new.validate_window(run, 'e3', 'serial')
        journal = new.journal_account(run, events, known, outputs, 'serial')
        self.assertTrue(journal['calibration_outcome_eligible'])
        self.assertAlmostEqual(journal['windows']['primary']['seconds'], 17.358512436)
        for window in journal['windows'].values():
            self.assertIsNone(window['SSE_success_DONE_rps'])
            self.assertIsNone(window['SSE_protocol_DONE_rps'])
        self.assertEqual(run['admission_cutoff_mono_ns']-run['start_mono_ns'], 240*NS)

    def test_nonserial_kernel_equivalence_100_random_window_probes(self):
        rng = random.Random(1201317)
        for i in range(100):
            data = fixtures.parent.fixture(multi_E=bool(i%2))
            data[0]['primary_start_s'] = rng.uniform(0, 9)
            data[0]['primary_end_s'] = rng.uniform(30, 39)
            data[0]['end_mono_ns'] += rng.randrange(0, NS)
            phase = 'backlog' if i%2 else 'heldout'
            a,b = copy.deepcopy(data),copy.deepcopy(data)
            ja = old.journal_account(*a[:4], phase)
            jb = new.journal_account(*b[:4], phase)
            ra = old.resource_account(a[0],ja,a[4],a[5],a[6],4,{})
            rb = new.resource_account(b[0],jb,b[4],b[5],b[6],4,{})
            self.assertEqual(ja,jb)
            self.assertEqual(ra,rb)


if __name__ == '__main__':
    unittest.main(verbosity=2)
