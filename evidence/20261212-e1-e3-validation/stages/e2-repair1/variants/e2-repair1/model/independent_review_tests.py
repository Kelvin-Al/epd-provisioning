"""Independent rational NNLS oracle and synthetic wrapper checks; CPU only."""
from datetime import datetime,timezone
from fractions import Fraction
import hashlib
from pathlib import Path
import random
import tempfile
import unittest
from unittest import mock

import numpy as np

import freeze_forecast as variant
import nonnegative_lstsq as solver
from test_original_ols import Fixture
from test_nonnegative_variant import load_copy,lock_sources

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]


def exact_solve(matrix,rhs):
    a=[list(map(Fraction,row))+[Fraction(value)] for row,value in zip(matrix,rhs)]
    n=len(a)
    for col in range(n):
        pivot=next((i for i in range(col,n) if a[i][col]),None)
        if pivot is None:return None
        a[col],a[pivot]=a[pivot],a[col]
        scale=a[col][col];a[col]=[v/scale for v in a[col]]
        for row in range(n):
            if row!=col:
                scale=a[row][col];a[row]=[x-scale*y for x,y in zip(a[row],a[col])]
    return [row[-1] for row in a]


def exact_nnls_objective(matrix,response):
    """Exhaustive rational normal-equation oracle, no NumPy/solver imports."""
    width=len(matrix[0]);candidates=[]
    for mask in range(1<<width):
        free=[j for j in range(width) if mask&(1<<j)];coef=[Fraction(0)]*width
        if free:
            gram=[[sum(Fraction(row[a])*row[b] for row in matrix) for b in free] for a in free]
            rhs=[sum(Fraction(row[a])*y for row,y in zip(matrix,response)) for a in free]
            fitted=exact_solve(gram,rhs)
            if fitted is None or any(c<0 for c in fitted):continue
            for j,c in zip(free,fitted):coef[j]=c
        objective=sum((sum(Fraction(x)*c for x,c in zip(row,coef))-y)**2 for row,y in zip(matrix,response))
        candidates.append(objective)
    return min(candidates)


class IndependentModelTests(unittest.TestCase):
    def test_200_integer_problems_match_exact_rational_NNLS_objective(self):
        rng=random.Random(9130047)
        for case in range(200):
            width=2+case%2;matrix=[[rng.randrange(5) for _ in range(width)] for _ in range(5)]
            y=[rng.randrange(-3,11) for _ in range(5)]
            result=solver.solve(matrix,y);beta=result['coefficients']
            self.assertTrue(all(np.isfinite(beta)));self.assertTrue(all(c>=0 for c in beta))
            actual=sum((sum(x*c for x,c in zip(row,beta))-value)**2 for row,value in zip(matrix,y))
            exact=float(exact_nnls_objective(matrix,y))
            self.assertAlmostEqual(actual,exact,delta=2e-10*max(1,exact),msg=f'case{case}')
    def test_positive_column_and_response_rescaling_preserve_solution(self):
        a=np.array([[1,x,x*x] for x in range(1,6)],dtype=float);y=np.array([.1,.6,2.,5.,10.])
        original=solver.solve(a,y);scales=np.array([1e-5,2e4,1e8])
        changed=solver.solve(a*scales,y*7.5)
        np.testing.assert_allclose(np.array(changed['coefficients'])*scales/7.5,original['coefficients'],rtol=1e-10,atol=1e-11)
        self.assertEqual(changed,solver.solve(a*scales,y*7.5))
    def test_original_snapshot_and_legacy_test_assertions_are_exact(self):
        self.assertEqual(hashlib.sha256((HERE/'original_ols.py').read_bytes()).hexdigest(),'41fd2b744db42b73e156532f0314ef505e5e06ae82eb1339880bf95b597cd72b')
        original=(ROOT/'predictor/test_freeze_forecast.py').read_bytes()
        self.assertEqual(original.replace(b'import freeze_forecast as f',b'import original_ols as f'),(HERE/'test_original_ols.py').read_bytes())
    def test_projected_original_nested_output_is_byte_equal_and_separate(self):
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            root=Path(temp);module=load_copy(root);fixture=Fixture(root);lock_sources(module,fixture)
            class FixedTime:
                @staticmethod
                def now(_):return datetime(2000,1,1,tzinfo=timezone.utc)
            with mock.patch.object(module.ols,'datetime',FixedTime):
                expected=module.ols.freeze(fixture.args)
                fixture.args.primary_nonnegative_e2=True;result=module.freeze(fixture.args)
            self.assertEqual(module.ols.encoded(expected),module.ols.encoded(result['named_estimators']['original_ols']))
            self.assertEqual(result['forecasts'],result['named_estimators'][module.ESTIMATOR_ID]['forecasts'])
            self.assertEqual(result['primary_estimator'],'nonnegative_coefficients_v1');self.assertEqual(result['outputs'],[])
    def test_rehashed_missing_anchor_still_cannot_rescue_any_fit(self):
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            root=Path(temp);module=load_copy(root);fixture=Fixture(root);lock_sources(module,fixture)
            fixture.index['profiles'].pop();fixture.save_index();fixture.args.primary_nonnegative_e2=True
            result=module.freeze(fixture.args)
            self.assertFalse(result.get('forecasts'))
            self.assertEqual(result['status'],'ABSTAIN')
            self.assertFalse(result.get('outputs'))
    def test_solver_failure_never_falls_back_to_OLS_as_NNLS_primary(self):
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            root=Path(temp);module=load_copy(root);fixture=Fixture(root);lock_sources(module,fixture)
            fixture.args.primary_nonnegative_e2=True
            with mock.patch.object(module.nnls,'solve',side_effect=module.nnls.FitError('synthetic_failure')):
                result=module.freeze(fixture.args)
            self.assertTrue(result['named_estimators']['original_ols']['fit_models']['B1'])
            self.assertTrue(all(not models for models in result['fit_models'].values()))
            self.assertTrue(all(row['methods']['full_lane']['conditional_hybrid']['status']=='ABSTAIN' for row in result['forecasts']))
            self.assertEqual(result['scientific_verdict'],'INCONCLUSIVE')


if __name__=='__main__':unittest.main(verbosity=2)
