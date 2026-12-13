"""Pure synthetic interval/point verification, no campaign data."""
import importlib.util
import itertools
from pathlib import Path
import random
import unittest

p=Path(__file__).with_name('compare_and_diagnose.py')
spec=importlib.util.spec_from_file_location('postseal_diagnostic',p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class Tests(unittest.TestCase):
    def test_matching_exists_but_does_not_imply_unique_identity(self):
        result=m.feasible_match([(0,10),(0,10)],[2,3])
        self.assertTrue(result['feasible']);self.assertEqual(result['matched'],2)

    def test_missing_extra_or_impossible_points_reject(self):
        for intervals,points in [([(0,1)],[]),([],[0]),([(0,1)],[2]),([(0,1),(4,5)],[1,3])]:
            self.assertFalse(m.feasible_match(intervals,points)['feasible'])

    def test_random_small_cases_equal_bruteforce(self):
        rng=random.Random(4120443)
        for _ in range(500):
            n=rng.randrange(1,6)
            intervals=[tuple(sorted((rng.randrange(7),rng.randrange(7)))) for i in range(n)]
            points=[rng.randrange(7) for i in range(n)]
            expected=any(all(lo<=point<=hi for (lo,hi),point in zip(intervals,order))
                         for order in itertools.permutations(points))
            self.assertEqual(m.feasible_match(intervals,points)['feasible'],expected)


if __name__=='__main__':unittest.main(verbosity=2)
