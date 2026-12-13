"""Synthetic CPU known answers, source firewall and legacy preservation tests."""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

import freeze_forecast as variant
import nonnegative_lstsq as nnls
from test_original_ols import Fixture, write


HERE = Path(__file__).parent
ORIGINAL_SHA = "41fd2b744db42b73e156532f0314ef505e5e06ae82eb1339880bf95b597cd72b"


def load_copy(root):
    folder = root / "variant-model"
    folder.mkdir()
    for name in variant.SOURCE_NAMES:
        (folder / name).write_bytes((HERE / name).read_bytes())
    entry = folder / "freeze_forecast.py"
    module = types.ModuleType("_synthetic_variant")
    module.__file__ = str(entry)
    exec(compile(entry.read_bytes(), str(entry), "exec"), module.__dict__)
    return module


def lock_sources(module, fixture):
    files = {}
    for name in module.SOURCE_NAMES:
        path = Path(module.__file__).with_name(name)
        files[name] = {"path": path.relative_to(fixture.root).as_posix(),
                       "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    lock = {"schema_version": 1, "estimator_id": module.ESTIMATOR_ID, "files": files}
    fixture.args.source_lock = fixture.root / "variant-source-lock.json"
    fixture.args.source_lock_sha256 = write(fixture.args.source_lock, lock)
    fixture.args.primary_nonnegative_e2 = False
    fixture.index["prospective_variant_source_lock_sha256"] = fixture.args.source_lock_sha256
    fixture.save_index()


class SolverTests(unittest.TestCase):
    def test_identity_known_answer_and_KKT(self):
        result = nnls.solve(np.eye(3), [-1, 2, -3])
        np.testing.assert_array_equal(result["coefficients"], [0, 2, 0])
        self.assertEqual(result["chosen_free_columns"], [1])
        self.assertGreaterEqual(min(result["normalized_gradient"]), 0)

    def test_decreasing_affine_known_constant_projection(self):
        result = nnls.solve([[1, 0], [1, 1], [1, 2]], [3, 2, 1])
        np.testing.assert_allclose(result["coefficients"], [2, 0], atol=1e-14)
        self.assertEqual(result["chosen_free_columns"], [0])

    def test_nonorthogonal_boundary_is_refit_on_support_not_clipped_OLS(self):
        matrix = np.array([[1., 0.], [1., 1.], [1., 2.]])
        y = np.array([.1, 1., 3.])
        old = np.linalg.lstsq(matrix, y, rcond=None)[0]
        result = nnls.solve(matrix, y)
        self.assertLess(old[0], 0)
        np.testing.assert_allclose(result["coefficients"], [0, 1.4], atol=1e-14)
        self.assertNotAlmostEqual(result["coefficients"][1], old[1])

    def test_raw_V_squared_conditioning_and_positive_known_answer(self):
        tokens = np.asarray([64, 256, 1024, 4096, 16384], dtype=np.float64)
        matrix = np.column_stack([np.ones(5), tokens, tokens**2])
        wanted = np.array([2., .003, .0000002])
        result = nnls.solve(matrix, matrix @ wanted)
        np.testing.assert_allclose(result["coefficients"], wanted, rtol=2e-12, atol=2e-12)
        self.assertGreater(result["column_l2_scales"][2], 1e8)

    def test_rank_deficient_duplicate_columns_have_deterministic_tie(self):
        matrix = [[1, 1], [2, 2], [3, 3]]
        first = nnls.solve(matrix, [2, 4, 6])
        self.assertEqual(first, nnls.solve(matrix, [2, 4, 6]))
        self.assertEqual(first["chosen_support_mask"], 1)
        self.assertIn(3, first["singular_support_masks"])
        self.assertEqual(first["exact_objective_tie_masks"], [1, 2])

    def test_zero_response_and_zero_column_canonical_empty_support(self):
        result = nnls.solve([[1, 0], [2, 0]], [0, 0])
        self.assertEqual(result["coefficients"], [0., 0.])
        self.assertEqual(result["chosen_support_mask"], 0)

    def test_tiny_positive_response_not_erased_by_objective_underflow(self):
        result = nnls.solve([[1], [2]], [1e-250, 2e-250])
        self.assertAlmostEqual(result["coefficients"][0] / 1e-250, 1.)
        self.assertEqual(result["chosen_free_columns"], [0])

    def test_nonfinite_or_bad_shapes_fail_explicitly(self):
        for matrix, y in (([[1, float("nan")]], [1]), ([[1]], [float("inf")]),
                          ([[1, 2, 3, 4]], [1]), ([[1]], []), ([], [])):
            with self.subTest(matrix=matrix):
                with self.assertRaises(nnls.FitError):
                    nnls.solve(matrix, y)

    def test_solver_failure_is_explicit(self):
        with mock.patch.object(nnls.np.linalg, "lstsq", side_effect=np.linalg.LinAlgError):
            with self.assertRaisesRegex(nnls.FitError, "NNLS_linear_algebra_failure"):
                nnls.solve([[1], [2]], [1, 2])


class PolynomialTests(unittest.TestCase):
    def test_degrees_and_raw_scaled_nonnegative_coefficients(self):
        tokens = [1, 100, 1600, 4096, 7744]
        for degree in (1, 2):
            values = [2 + .003*v + (.0000002*v*v if degree == 2 else 0) for v in tokens]
            fit = variant.fit_polynomial(tokens, values, degree)
            self.assertTrue(all(c >= 0 for c in fit["raw_coefficients_abc"]))
            np.testing.assert_allclose(fit["raw_coefficients_abc"], [2, .003, .0000002 if degree == 2 else 0], atol=2e-12)
            self.assertEqual(fit["anchor_weighting"], "equal_per_anchor")
            self.assertEqual(fit["nonnegative_solver"]["enumerated_support_count"], 2**(degree + 1))

    def test_original_negative_point_abstains_while_new_model_is_distinct(self):
        tokens = [1, 100, 1600, 4096, 7744]
        values = [.1, .1, .1, 10., 20.]
        old = variant.ols.fit_polynomial(tokens, values, 1)
        new = variant.fit_polynomial(tokens, values, 1)
        with self.assertRaises(variant.ols.Invalid):
            variant.ols.expectation(old, [196])
        self.assertGreater(variant.ols.expectation(new, [196]), 0)
        self.assertNotEqual(old["scaled_coefficients_abc"], new["scaled_coefficients_abc"])
        with self.assertRaises(variant.ols.Invalid):
            variant.ols.expectation(new, [8000])

    def test_bad_degree_or_unidentifiable_support_abstains(self):
        for tokens, values, degree in (([1, 2], [1, 2], 2), ([1, 2, 3], [1, 2, 3], 3),
                                       ([1, 2, 3], [1, 2, 3], True)):
            with self.assertRaises(variant.ols.Invalid):
                variant.fit_polynomial(tokens, values, degree)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE)
        self.root = Path(self.temp.name)
        self.module = load_copy(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def fixture(self, stage="e2"):
        fixture = Fixture(self.root, stage)
        lock_sources(self.module, fixture)
        return fixture

    def test_legacy_snapshot_exact_and_OLS_output_unchanged(self):
        self.assertEqual(hashlib.sha256((HERE / "original_ols.py").read_bytes()).hexdigest(), ORIGINAL_SHA)
        fixture = self.fixture()
        class FixedDatetime:
            @staticmethod
            def now(_):
                return datetime(2000, 1, 1, tzinfo=timezone.utc)
        with mock.patch.object(self.module.ols, "datetime", FixedDatetime):
            expected = self.module.ols.freeze(fixture.args)
            result = self.module.freeze(fixture.args)
        self.assertEqual(expected, result["estimators"]["original_ols"])
        self.assertEqual(result["outputs"], [])
        self.assertEqual(len(result["estimators"][variant.ESTIMATOR_ID]["forecasts"]), 4)
        for name in variant.SOURCE_NAMES:
            self.assertIn(f"variant-model/{name}", result["source_sha256"])

    def test_partial_anchor_source_failure_cannot_rescue_variant(self):
        fixture = self.fixture()
        path = self.root / fixture.index["profiles"][0]["serial_file"]
        path.write_bytes(path.read_bytes() + b" ")
        result = self.module.freeze(fixture.args)
        for name in ("original_ols", variant.ESTIMATOR_ID):
            self.assertEqual(result["estimators"][name]["fit_models"]["B1"], {})
            self.assertEqual(result["estimators"][name]["forecasts"][0]["methods"]["full_lane"]["conditional_hybrid"]["status"], "ABSTAIN")

    def test_forbidden_outcome_profile_never_read(self):
        fixture = self.fixture()
        fixture.index["profiles"][0]["backlog_file"] = "validation/forbidden.json"
        fixture.save_index()
        result = self.module.freeze(fixture.args)
        self.assertNotIn("validation/forbidden.json", result["source_sha256"])
        self.assertEqual(result["estimators"][variant.ESTIMATOR_ID]["fit_models"]["B1"], {})

    def test_forbidden_calibration_index_before_read(self):
        fixture = self.fixture()
        fixture.args.calibration_index = self.root / "heldout/forbidden.json"
        result = self.module.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")
        self.assertNotIn("heldout/forbidden.json", result["source_sha256"])

    def test_forbidden_source_lock_before_read(self):
        fixture = self.fixture()
        fixture.args.source_lock = self.root / "results-forbidden/lock.json"
        result = self.module.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")
        self.assertEqual(result["source_sha256"], {})

    def test_source_lock_mismatch_and_missing_index_binding_abstain(self):
        fixture = self.fixture()
        fixture.args.source_lock_sha256 = "0" * 64
        self.assertEqual(self.module.freeze(fixture.args)["status"], "ABSTAIN")
        lock_sources(self.module, fixture)
        fixture.index.pop("prospective_variant_source_lock_sha256")
        fixture.save_index()
        self.assertEqual(self.module.freeze(fixture.args)["status"], "ABSTAIN")

    def test_loaded_helper_change_detected_even_with_new_disk_lock(self):
        fixture = self.fixture()
        helper = Path(self.module.__file__).with_name("nonnegative_lstsq.py")
        helper.write_bytes(helper.read_bytes() + b"\n# changed after load\n")
        lock_sources(self.module, fixture)
        result = self.module.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")
        self.assertEqual(result["abstentions"][0]["reason"], "variant_loaded_source_SHA_mismatch")

    def test_source_mutation_after_legacy_freeze_discards_both_estimators(self):
        fixture = self.fixture()
        original_freeze = self.module.ols.freeze
        def changing(args):
            result = original_freeze(args)
            path = self.root / fixture.index["profiles"][0]["backlog_file"]
            path.write_bytes(path.read_bytes() + b" ")
            return result
        with mock.patch.object(self.module.ols, "freeze", side_effect=changing):
            result = self.module.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")
        self.assertEqual(result["estimators"], {})

    def test_NNLS_failure_no_partial_lane_model_and_OLS_retained(self):
        fixture = self.fixture()
        with mock.patch.object(self.module.nnls, "solve", side_effect=self.module.nnls.FitError("NNLS_linear_algebra_failure")):
            result = self.module.freeze(fixture.args)
        self.assertIn("worker_X", result["estimators"]["original_ols"]["fit_models"]["B1"])
        self.assertEqual(result["estimators"][variant.ESTIMATOR_ID]["fit_models"]["B1"], {})

    def test_explicit_E2_projection_retains_both_and_source_fields(self):
        fixture = self.fixture()
        fixture.args.primary_nonnegative_e2 = True
        result = self.module.freeze(fixture.args)
        self.assertEqual(result["kind"], "e2_frozen_forecast")
        self.assertEqual(result["primary_estimator"], variant.ESTIMATOR_ID)
        self.assertEqual(result["forecasts"], result["named_estimators"][variant.ESTIMATOR_ID]["forecasts"])
        self.assertEqual(result["fit_models"], result["named_estimators"][variant.ESTIMATOR_ID]["fit_models"])
        self.assertEqual(result["runtime_descriptor"], result["named_estimators"]["original_ols"]["runtime_descriptor"])
        self.assertEqual(result["outputs"], [])
        self.assertIn("calibration_index_sha256", result)
        self.assertEqual(result["predictor_source_sha256"], hashlib.sha256(self.module.SOURCE_BYTES["freeze_forecast.py"]).hexdigest())

    def test_E3_projection_rejected_before_calibration_reads(self):
        fixture = self.fixture("e3")
        fixture.args.primary_nonnegative_e2 = True
        result = self.module.freeze(fixture.args)
        self.assertEqual(result["status"], "ABSTAIN")
        self.assertEqual(result["source_sha256"], {})
        self.assertEqual(result["estimators"], {})

    def test_cli_fresh_output_only(self):
        fixture = self.fixture()
        output = self.root / "synthetic-sensitivity.json"
        argv = ["--stage", "e2", "--campaign-root", str(self.root), "--calibration-index", str(fixture.index_path),
                "--prepared", str(fixture.prepared), "--token-log", str(fixture.token_path),
                "--source-lock", str(fixture.args.source_lock), "--source-lock-sha256", fixture.args.source_lock_sha256,
                "--primary-nonnegative-e2", "--output", str(output)]
        self.assertEqual(self.module.main(argv), 0)
        with self.assertRaises(self.module.ols.Invalid):
            self.module.main(argv)


if __name__ == "__main__":
    unittest.main(verbosity=2)
