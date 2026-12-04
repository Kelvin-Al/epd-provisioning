"""Synthetic-only tests; no real validation outcome is opened."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import compare_frozen as c

FIXTURE=Path(__file__).parent.parent/"predictor_implementation/selftest_evidence"


def freezes():
    return json.loads((FIXTURE/"freeze-a.json").read_text()),json.loads((FIXTURE/"freeze-b.json").read_text())


def synthetic_arms():
    arms=[]
    for p,k in c.CELLS:
        for seed in c.SEEDS:
            arms.append({"arm_id":f"synthetic-{seed}-{p}{k}","placement":p,"pool_workers":k,"seed":seed,"status":"success","eligible":True,
                         "primary_completion_rps":10+2*(k==4)+(3 if p=="P" else 1 if p=="X" else 0),
                         "primary_sse_completion_rps":10+2*(k==4)+(3 if p=="P" else 1 if p=="X" else 0)-.1,
                         "isolated_e_ingress_to_ready_ms":20+(5 if p=="P" else 8 if p=="X" else 0),
                         "isolated_encoder_api_elapsed_ms":21+(5 if p=="P" else 8 if p=="X" else 0),
                         "isolated_sse_e2e_ms":40+(7 if p=="P" else 9 if p=="X" else 0)})
    return {"synthetic_fixture":True,"arms":arms}


class ReplayTests(unittest.TestCase):
    def test_a_independent_arithmetic_and_identity(self):
        result=c.replay(FIXTURE/"freeze-a.json",[FIXTURE/"profiles/N1.json",FIXTURE/"unit.json"],source_root=FIXTURE.parent.parent,
                        rule_freeze=FIXTURE/"rule.json")
        self.assertTrue(result["matched"])
        self.assertGreater(result["check_count"],100)
        self.assertFalse(result["validation_outcomes_read"])

    def test_b_all_six_methods_and_curves(self):
        result=c.replay(FIXTURE/"freeze-b.json",list((FIXTURE/"profiles").glob("*.json")),source_root=FIXTURE.parent.parent)
        self.assertTrue(result["matched"])
        self.assertGreater(result["check_count"],300)

    def test_input_tamper_retained_as_mismatch(self):
        with tempfile.TemporaryDirectory() as temp:
            destination=Path(temp)/"N1.json"
            data=json.loads((FIXTURE/"profiles/N1.json").read_text());data["unrelated_mutation"]="detect me"
            destination.write_text(json.dumps(data))
            result=c.replay(FIXTURE/"freeze-a.json",[destination,FIXTURE/"unit.json"])
            self.assertFalse(result["matched"])
            self.assertTrue(any(row["check"].endswith("/sha256") and not row["matched"] for row in result["checks"]))

    def test_prediction_tamper_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            f,_=freezes();f["predictions"][0]["methods"]["components"]["rate_bound_rps"]+=1
            path=Path(temp)/"changed.json";path.write_text(json.dumps(f))
            result=c.replay(path,[FIXTURE/"profiles/N1.json",FIXTURE/"unit.json"])
            self.assertFalse(result["matched"])

    def test_paired_block_contrasts_not_requests(self):
        a,b=freezes();out=c.compare(a,b,synthetic_arms())
        self.assertEqual(len(out["arms"]),12)
        self.assertEqual(len(out["contrasts"]),12)
        self.assertEqual(len(out["same_basis_equivalence"]),12)
        self.assertTrue(all(abs(x["difference_rps"])<1e-10 for x in out["same_basis_equivalence"]))
        iso=next(x for x in out["contrasts"] if x["kind"]=="P_minus_X_isolated")
        self.assertEqual(iso["isolated_e_ingress_to_ready_ms"],-3)
        self.assertEqual(iso["isolated_sse_e2e_ms"],-2)
        self.assertEqual(iso["predicted_e_only_ms"]["A"],0)
        self.assertIsNone(iso["predicted_sse_ms"])
        self.assertTrue(all(x["observed_rate_response_rps"]==0 for x in out["contrasts"] if x["kind"]=="placement_by_pool_interaction"))

    def test_missing_and_ineligible_not_dropped(self):
        a,b=freezes();arms=synthetic_arms();arms["arms"].pop();arms["arms"][0]["eligible"]=False
        out=c.compare(a,b,arms)
        self.assertEqual(len(out["arms"]),12)
        self.assertEqual(sum(x["status"]=="not_run" for x in out["arms"]),1)
        self.assertEqual(sum(x["eligible"] for x in out["arms"]),10)
        row=next(x for x in out["error_summaries"] if x["freeze"]=="B" and x["method"]=="direct_saturation")
        self.assertEqual(row["qualified_numeric_prediction_slots"],10)
        self.assertEqual(row["planned_slots"],12)

    def test_zero_rate_keeps_absolute_error(self):
        a,b=freezes();arms=synthetic_arms();arms["arms"][0]["primary_completion_rps"]=0
        out=c.compare(a,b,arms);row=out["arms"][0]["methods"]["B"]["components"]
        self.assertIsNotNone(row["absolute_error_rps"])
        self.assertIsNone(row["absolute_relative_error"])
        self.assertTrue(row["relative_error_undefined_at_zero_observed_rate"])

    def test_duplicate_slot_fails_instead_of_result_selection(self):
        a,b=freezes();arms=synthetic_arms();arms["arms"].append(copy.deepcopy(arms["arms"][0]))
        with self.assertRaises(ValueError):c.compare(a,b,arms)

    def test_a_directsat_abstention_preserved(self):
        a,b=freezes();out=c.compare(a,b,synthetic_arms())
        row=next(x for x in out["error_summaries"] if x["freeze"]=="A" and x["method"]=="direct_saturation")
        self.assertEqual(row["qualified_numeric_prediction_slots"],0)
        self.assertIsNone(row["mean_absolute_relative_error"])

    def test_api_return_is_not_native_ready(self):
        audit={"phase":"service","cell":"P4","placement":"P","pool_workers":4,"seed":9120401,
               "qualification":{"capture_complete":True,"consistency_audit_verdict":"PASS","attainment_verdict":"INCONCLUSIVE"},
               "observed":{"primary":{"interval_s":[60,240],"fixed_seconds":180,"e_ready_completion_rps":15,"sse_success_completion_rps":14.9}},
               "isolated":{"e_ingress_ready_mean_ms":27,"sse_e2e_mean_ms":50}}
        out=c.audit_to_arm(audit)
        self.assertTrue(out["eligible"])
        self.assertIsNone(out["isolated_e_ingress_to_ready_ms"])
        self.assertEqual(out["isolated_encoder_api_elapsed_ms"],27)
        self.assertEqual(out["qualification"]["attainment_verdict"],"INCONCLUSIVE")

    def test_unhashed_real_report_not_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"index.json";path.write_text(json.dumps({"arms":[synthetic_arms()["arms"][0]]}))
            with self.assertRaises(ValueError):c.load_arm_index(path)

    def test_audit_report_and_deployment_raw_sha(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);deployment=root/"validation/9120401-N1/service";deployment.mkdir(parents=True)
            run={"input_manifest_sha256":"a"*64,"generation":{"max_tokens":8},"source_sha256":"b"*64,
                 "requested_visual_tokens":2304,"concurrency":32,"duration_s":300,"phase":"service"}
            raw=json.dumps(run).encode();(deployment/"run.json").write_bytes(raw)
            audit={"phase":"service","cell":"N1","placement":"N","pool_workers":1,"seed":9120401,
                "qualification":{"capture_complete":True,"consistency_audit_verdict":"PASS","attainment_verdict":"INCONCLUSIVE"},
                "observed":{"primary":{"interval_s":[60,240],"fixed_seconds":180,"e_ready_completion_count":180,"e_ready_completion_rps":1,"sse_success_completion_count":180,"sse_success_completion_rps":1}},
                "isolated":{"native_output_ready_mean_ms":20,"api_elapsed_mean_ms":21,"sse_e2e_mean_ms":40},
                "source_sha256":{"service/run.json":c.digest(raw)}}
            report=root/"report.json";report.write_text(json.dumps(audit))
            index=root/"index.json";index.write_text(json.dumps({"arms":[{"file":"report.json","sha256":c.digest(report.read_bytes())}]}))
            result,_=c.load_arm_index(index,root,root/"validation")
            self.assertEqual(result["arms"][0]["isolated_e_ingress_to_ready_ms"],20)
            self.assertEqual(result["arms"][0]["isolated_encoder_api_elapsed_ms"],21)
            self.assertTrue(result["raw_source_identity_checks"][0]["checked"])
            (deployment/"run.json").write_bytes(raw+b" ")
            with self.assertRaises(ValueError):c.load_arm_index(index,root,root/"validation")

    def test_audited_count_rate_mismatch_rejected(self):
        audit={"phase":"service","cell":"N1","placement":"N","pool_workers":1,"seed":9120401,
            "qualification":{"capture_complete":True,"consistency_audit_verdict":"PASS"},
            "observed":{"primary":{"interval_s":[60,240],"fixed_seconds":180,"e_ready_completion_count":180,"e_ready_completion_rps":2}}}
        with self.assertRaises(ValueError):c.audit_to_arm(audit)


if __name__=="__main__":unittest.main()
