"""Synthetic subgroup/zero-denominator checks, no real campaign data."""
import importlib.util
from pathlib import Path
import unittest

p=Path(__file__).with_name('compare_e2_parent.py')
spec=importlib.util.spec_from_file_location('postseal_error_accounting',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class Tests(unittest.TestCase):
    def test_pooled_mean_does_not_replace_B4_subgroup(self):
        B1=[(10,10)]*6;B4=[(11.6,10)]*6
        self.assertAlmostEqual(m.average_error(B1+B4)['MAPE_percent'],8)
        self.assertAlmostEqual(m.average_error(B4)['MAPE_percent'],16)
        self.assertEqual(m.average_error(B4)['finite_cell_pairs'],6)

    def test_zero_observation_or_missing_prediction_is_not_imputed_ratio(self):
        result=m.average_error([(3,0),(None,10),(10,10)])
        self.assertEqual(result['finite_cell_pairs'],2)
        self.assertEqual(result['positive_observed_denominator_cells'],1)
        self.assertEqual(result['observed_zero_denominator_cells'],1)
        self.assertEqual(result['MAPE_percent'],0)
        self.assertEqual(result['MAE_rps'],1.5)

    def test_change_zero_baseline_undefined_and_decline_retained(self):
        self.assertIsNone(m.relative_change(0,5))
        self.assertEqual(m.relative_change(100,90),-10)

    def test_direct_is_same_layout_only_and_abstention_stays_missing(self):
        method={'same_layout':{'response_prediction_rps':5},'conditional_hybrid':{'scores':[]}}
        self.assertEqual(m.reference(method,'direct_calibration_response_polynomial','1:3'),5)
        self.assertIsNone(m.reference(method,'direct_calibration_response_polynomial','2:2'))
        self.assertIsNone(m.average_error([(None,10)])['MAPE_percent'])


if __name__=='__main__':unittest.main(verbosity=2)
