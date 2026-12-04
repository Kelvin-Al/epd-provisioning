import unittest
from run_container import secondary_window


class SecondaryAdmission(unittest.TestCase):
    def test_missing_primary_never_runs_even_with_time(self):
        self.assertIsNone(secondary_window(100,10000,False))
    def test_full_deployments_alone_are_not_a_whole_stage(self):
        self.assertIsNone(secondary_window(100,3760,True))
    def test_offline_audit_allowance_is_inclusive(self):
        self.assertEqual(secondary_window(100,4960,True),4960)
    def test_one_second_short_not_truncated(self):
        self.assertIsNone(secondary_window(100,4959,True))
    def test_surplus_does_not_expand_secondary(self):
        self.assertEqual(secondary_window(100,20000,True),4960)


if __name__=='__main__':unittest.main()
