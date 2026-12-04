"""Semantics and readiness-contract tests using synthetic objects only."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import compare_frozen as original
import compare_frozen_v2 as revised
from test_compare_frozen import freezes,synthetic_arms


def audit_fixture(version=2,complete=True):
    return {"schema_version":version,"phase":"service","cell":"N1","placement":"N","pool_workers":1,"seed":9120401,
            "capabilities":{"service_readiness_conservation_checked":True,"service_readiness_conservation_complete":complete,
                            "current_capture_consistency_binding_checked":True,"current_capture_consistency_binding_complete":True},
            "qualification":{"capture_complete":True,"consistency_audit_verdict":"PASS","attainment_verdict":"INCONCLUSIVE"},
            "observed":{"primary":{"interval_s":[60,240],"fixed_seconds":180,
                "e_ready_completion_count":0,"e_ready_completion_rps":0,"sse_success_completion_count":180,"sse_success_completion_rps":1}},
            "isolated":{"native_output_ready_mean_ms":20,"api_elapsed_mean_ms":21,"sse_e2e_mean_ms":40}}


def write_index(root,audit):
    report=root/"audit.json";report.write_text(json.dumps(audit))
    index=root/"index.json";index.write_text(json.dumps({"arms":[{"file":"audit.json","sha256":original.digest(report.read_bytes())}]}))
    return index


class SemanticsTests(unittest.TestCase):
    def result(self,arms=None):
        a,b=freezes();return revised.compare_semantics(a,b,synthetic_arms() if arms is None else arms)

    def test_A_simpleX_is_tightness_not_point_failure(self):
        out=self.result();row=out["arms"][0]["methods"]["A"]["simple_X"]
        self.assertEqual(row["frozen_status"],"incomplete_resource_bound")
        self.assertFalse(row["point_accuracy_eligible"])
        self.assertIn("bound_tightness",row)
        self.assertNotIn("conditioned_sse_forecast_error",row)
        summary=next(s for s in out["point_accuracy_summary"] if s["freeze"]=="A" and s["method"]=="simple_X")
        self.assertEqual(summary["numeric_frozen_values"],12)
        self.assertEqual(summary["declared_point_forecast_slots"],0)
        self.assertIsNone(summary["point_mean_absolute_relative_error"])

    def test_all_component_and_trace_bounds_never_point_MAPE(self):
        out=self.result()
        for arm in out["arms"]:
            for phase in ("A","B"):
                for method in revised.BOUND_METHODS:
                    row=arm["methods"][phase][method]
                    self.assertFalse(row["point_accuracy_eligible"])
                    self.assertIn("bound_tightness",row)
                    self.assertEqual(row["attainment_verdict"],"INCONCLUSIVE")

    def test_directsat_B_is_SSE_empirical_forecast(self):
        out=self.result();arm=out["arms"][0];row=arm["methods"]["B"]["direct_saturation"]
        self.assertTrue(row["point_accuracy_eligible"])
        expected=row["frozen_value_rps"]-arm["primary_sse_completion_rps"]
        self.assertAlmostEqual(row["conditioned_sse_forecast_error"]["signed_error_rps"],expected)
        self.assertEqual(row["encoder_ready_cross_endpoint_reference_deviation"]["observed_rps"],arm["primary_completion_rps"])

    def test_A_directsat_abstains_without_failure(self):
        out=self.result();row=out["arms"][0]["methods"]["A"]["direct_saturation"]
        self.assertIsNone(row["frozen_value_rps"])
        self.assertFalse(row["abstention"]["counted_as_point_failure"])

    def test_inverse_elapsed_is_diagnostic(self):
        out=self.result();row=out["arms"][0]["methods"]["B"]["isolated_elapsed_diagnostic"]
        self.assertIn("diagnostic_reference_deviation",row)
        self.assertFalse(row["point_accuracy_eligible"])
        self.assertEqual(len(out["diagnostic_deviation_summary"]),4)

    def test_all_frozen_values_exactly_preserved(self):
        a,b=freezes();tables={"A":original.freeze_index(a),"B":original.freeze_index(b)};out=self.result()
        for arm in out["arms"]:
            for phase in ("A","B"):
                for method in original.METHODS:
                    self.assertEqual(arm["methods"][phase][method]["frozen_value_rps"],original.point(tables[phase][(arm["placement"],arm["pool_workers"])],method))
        self.assertNotIn("error_summaries",out)
        self.assertFalse(out["frozen_prediction_values_modified"])

    def test_bound_response_is_not_capacity_delta_bound(self):
        arms=synthetic_arms()
        next(a for a in arms["arms"] if a["placement"]=="P" and a["pool_workers"]==4 and a["seed"]==9120401)["primary_sse_completion_rps"]+=7
        out=self.result(arms)
        row=next(c for c in out["contrasts"] if c["kind"]=="pool4_minus_pool1" and c["placement"]=="P" and c["seed"]==9120401)
        self.assertNotIn("predicted_rate_response_rps",row)
        self.assertEqual(row["observed_encoder_ready_response_rps"],2)
        self.assertAlmostEqual(row["observed_sse_response_rps"],9)
        self.assertAlmostEqual(row["methods"]["B"]["direct_saturation"]["conditioned_sse_forecast_response_error_rps"],-9)
        self.assertIn("not itself a bound",row["methods"]["A"]["components"]["interpretation"])

    def test_missing_and_ineligible_stay_visible(self):
        arms=synthetic_arms();arms["arms"].pop();arms["arms"][0]["eligible"]=False
        out=self.result(arms)
        self.assertEqual(len(out["arms"]),12)
        self.assertEqual(sum(a["eligible"] for a in out["arms"]),10)
        summary=next(s for s in out["point_accuracy_summary"] if s["freeze"]=="B" and s["method"]=="direct_saturation")
        self.assertEqual(summary["capture_qualified_numeric_point_forecasts"],10)
        self.assertEqual(summary["planned_slots"],12)

    def test_unqualified_contrast_keeps_raw_response_not_scored_error(self):
        arms=synthetic_arms()
        next(a for a in arms["arms"] if a["placement"]=="P" and a["pool_workers"]==4 and a["seed"]==9120401)["eligible"]=False
        out=self.result(arms)
        contrast=next(c for c in out["contrasts"] if c["kind"]=="pool4_minus_pool1" and c["placement"]=="P" and c["seed"]==9120401)
        self.assertEqual(contrast["reference_qualification"],"unqualified_raw_reference_only")
        self.assertAlmostEqual(contrast["observed_sse_response_rps"],2)
        self.assertIsNone(contrast["methods"]["B"]["direct_saturation"]["conditioned_sse_forecast_response_error_rps"])
        self.assertIsNone(contrast["methods"]["A"]["components"]["bound_response_minus_observed_encoder_response_rps"])
        self.assertIsNotNone(contrast["methods"]["B"]["direct_saturation"]["unqualified_raw_sse_response_difference_rps"])

    def test_legacy_report_cannot_certify_actual_completeness(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);index=write_index(root,audit_fixture(version=1))
            with self.assertRaisesRegex(ValueError,"v2 readiness-conservation"):revised.load_v2_arm_index(index)

    def test_v2_missing_ready_is_retained_ineligible(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);index=write_index(root,audit_fixture(complete=False))
            arms,_=revised.load_v2_arm_index(index)
            self.assertEqual(len(arms["arms"]),1)
            self.assertFalse(arms["arms"][0]["eligible"])
            self.assertEqual(arms["arms"][0]["primary_completion_rps"],0)
            out=self.result(arms)
            row=out["arms"][0]["methods"]["A"]["components"]["bound_tightness"]["encoder_ready"]
            self.assertIsNone(row["absolute_gap_rps"])

    def test_v2_complete_contract_preserves_attainment_INCONCLUSIVE(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);index=write_index(root,audit_fixture())
            arms,_=revised.load_v2_arm_index(index)
            self.assertTrue(arms["arms"][0]["eligible"])
            self.assertEqual(arms["arms"][0]["qualification"]["attainment_verdict"],"INCONCLUSIVE")


if __name__=="__main__":unittest.main()
