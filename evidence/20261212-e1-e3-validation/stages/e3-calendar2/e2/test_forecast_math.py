"""Known-answer synthetic CPU tests; no model/runtime/remote/GPU operations."""
import math
import unittest

import forecast_math as f


class MathTests(unittest.TestCase):
    def test_quadratic_and_second_moment(self):
        fit = f.fit_quadratic([100, 400, 1600, 4096, 7744],
                              [2+3*v/f.SCALE+4*(v/f.SCALE)**2 for v in (100, 400, 1600, 4096, 7744)])
        tokens = [196, 2304, 6084]
        wanted = sum(2+3*v/f.SCALE+4*(v/f.SCALE)**2 for v in tokens)/3
        self.assertAlmostEqual(f.expected_demand(fit, tokens, [1, 1, 1]), wanted)

    def test_max_of_expectations_not_expectation_of_max(self):
        low, high = 100, 400
        a = f.fit_quadratic([100, 250, 400], [1, 5, 9])
        b = f.fit_quadratic([100, 250, 400], [9, 5, 1])
        w = f.fit_quadratic([100, 250, 400], [2, 2, 2])
        got = f.encoder_reference({"media_pool": a, "processor": b, "worker_X": w}, [low, high], [1, 1])
        self.assertAlmostEqual(got["rps"], 200)
        self.assertNotAlmostEqual(got["rps"], 1000/9)

    def test_no_implicit_batch_cap_division(self):
        fits = {k: f.fit_quadratic([100, 250, 400], [v, v, v])
                for k, v in (("media_pool", 10), ("processor", 20), ("worker_X", 90))}
        got = f.encoder_reference(fits, [200], [1])
        self.assertAlmostEqual(got["rps"], 1000/90)

    def test_out_of_support_abstains_by_explicit_error(self):
        fit = f.fit_quadratic([100, 250, 400], [1, 2, 3])
        with self.assertRaises(ValueError):
            f.expected_demand(fit, [99], [1])

    def test_nonpositive_prediction_is_not_clipped(self):
        fit = {"coefficients": [-1, 0, 0], "calibration_range": [1, 100]}
        with self.assertRaises(ValueError):
            f.expected_demand(fit, [10], [1])

    def test_PD_finite_reference_not_HTTP_inverse(self):
        r = f.finite_single_pd_reference(240)
        self.assertEqual(r["rps"], 12)
        self.assertFalse(r["physical_capacity_or_bound"])

    def test_PD_reference_preserves_zero(self):
        self.assertEqual(f.finite_single_pd_reference(0)["rps"], 0)
        self.assertIsNone(f.joint_hybrid(10, 0)["recommended_split"])

    def test_PD_unknown_is_not_E_only_recommendation(self):
        q = f.joint_hybrid(10, None)
        self.assertEqual(q["status"], "ABSTAIN")
        self.assertEqual(q["scores"], [])

    def test_all_splits_and_tie_order(self):
        q = f.joint_hybrid(30, 10)
        self.assertEqual([x["conditional_response_reference_rps"] for x in q["scores"]], [30, 20, 10])
        self.assertEqual(q["recommended_split"], "1:3")
        self.assertEqual(f.joint_hybrid(20, 10)["recommended_split"], "1:3")

    def test_Eq16_exact_values(self):
        self.assertEqual(f.kv_token_steps(1600, 64, 512), 109152)
        self.assertEqual(f.kv_token_steps(64, 8, 512), 612)

    def test_Eq17_is_separate_and_requires_packing_slack(self):
        q = f.paper_pd_packing(10000, 10, 512, [(1600, 64)], [1])
        self.assertAlmostEqual(q["lower_rps"], (10000-1664)/(.01*109152))
        with self.assertRaises(ValueError):
            f.paper_pd_packing(1664, 10, 512, [(1600, 64)], [1])

    def test_false_nonfinite_and_zero_weights_rejected(self):
        for x in (True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                f.number(x)
        with self.assertRaises(ValueError):
            f.weighted([1, 2], [0, 0])

    def test_zero_response_retained_not_infinite_gain(self):
        q = f.response_gap(10, 0, "hybrid_response_error")
        self.assertEqual(q["absolute_rps_gap"], 10)
        self.assertIsNone(q["signed_relative_gap"])


if __name__ == "__main__":
    unittest.main()
