"""New synthetic coverage/binding regressions; preserves all v1 source bytes."""
import copy
import hashlib
import json
import unittest

import qualify_attainment as v1
import qualify_attainment_v2 as v2
import test_qualify_attainment as fixture_module


class AttainmentV2Tests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture_module.AttainmentTests(methodName="test_fixed_windows_and_three_isolated_boundaries")
        self.fixture.setUp();self.root=self.fixture.root
        run=json.loads((self.root/"service/run.json").read_text())
        run.update(end_mono_ns=self.fixture.start+330*10**9,input_manifest_sha256="c"*64,source_sha256=v2.CLIENT_SHA256)
        self.fixture.write_json("service/run.json",run)
        self.audit()

    def tearDown(self):self.fixture.tearDown()

    def audit(self, composed=False):
        source={"run.json":v2.sha(self.root/"service/run.json"),"events.jsonl":v2.sha(self.root/"service/events.jsonl"),
                "input_manifest":"c"*64,"client_source":v2.CLIENT_SHA256}
        if not composed:value={"audit_verdict":"PASS","validator_sha256":v2.CHECKER_SHA256,"source_sha256":source}
        else:
            value={"kind":"explicit_wire_contract_supplement_composition","supplement_source_sha256":v2.SUPPLEMENT_SHA256,
                "base_validator_sha256":v2.CHECKER_SHA256,"base_report_sha256":"d"*64,"composed_consistency_verdict":"PASS",
                "base_audit_verdict_retained":"FAIL","replaced_check_id_only":v2.REPLACED_CHECK,
                "original_check_retained":[{"id":v2.REPLACED_CHECK,"verdict":"FAIL"}],
                "all_other_base_checks_retained":[{"id":name,"verdict":"PASS"} for name in sorted(v2.CHECKS-{v2.REPLACED_CHECK})],
                "wire_supplement":{"wire_verdict":"PASS","source_sha256":{**source,"actual_frozen_client":source["client_source"]}},
                "composition_reasons":[],"campaign_verdict":"INCONCLUSIVE"}
        self.fixture.write_json("audit.json",value)

    def report(self):return v2.diagnose(self.root,consistency_audit=self.root/"audit.json",bindings=["media_pool"])

    def test_v1_bug_reproduced_and_v2_isolated_cannot_mask_service_missing(self):
        self.fixture.write_lines("epd-profile/native.jsonl",[row for row in self.fixture.native if row["stage"]!="output_ready" or row["start_ns"]<self.fixture.start])
        old=v1.diagnose(self.root,consistency_audit=self.root/"audit.json",bindings=["media_pool"])
        self.assertTrue(old["qualification"]["capture_complete"])
        self.assertEqual(old["observed"]["full"]["e_ready_completion_count"],0)
        new=self.report()
        self.assertFalse(new["qualification"]["capture_complete"])
        self.assertIsNone(new["observed"]["full"]["e_ready_completion_count"])
        self.assertEqual(new["observed"]["full"]["unqualified_native_ready_completion_count"],0)
        self.assertEqual(new["isolated"]["native_output_ready_mean_ms"],26)

    def test_complete_service_ready_is_conserved(self):
        report=self.report()
        self.assertTrue(report["qualification"]["capture_complete"],report["qualification"])
        self.assertTrue(report["capabilities"]["service_readiness_conservation_complete"])
        self.assertEqual(report["service_native_ready_coverage"]["feasibly_matched_points"],2)
        self.assertEqual(report["observed"]["primary"]["e_ready_completion_count"],1)

    def test_extra_ready_cannot_qualify(self):
        self.fixture.write_lines("epd-profile/native.jsonl",self.fixture.native+[self.fixture.native[0]])
        report=self.report()
        self.assertFalse(report["capabilities"]["service_readiness_conservation_complete"])
        self.assertEqual(report["observed"]["full"]["unqualified_native_ready_completion_count"],3)

    def test_impossible_ready_before_worker_end_cannot_qualify(self):
        rows=copy.deepcopy(self.fixture.native)
        rows[0]["start_ns"]=rows[0]["end_ns"]=self.fixture.start+1_015_000_000
        self.fixture.write_lines("epd-profile/native.jsonl",rows)
        report=self.report()
        self.assertFalse(report["qualification"]["capture_complete"])
        self.assertIsNone(report["observed"]["primary"]["e_ready_completion_count"])

    def test_no_positive_primary_throughput_gate(self):
        chains=[{"api_pid":1,"start_ns":1,"worker_end_ns":5,"end_ns":8}]
        native=[{"stage":"output_ready","pid":1,"start_ns":6,"end_ns":6}]
        result=v2.readiness_conservation(chains,native,{"start_mono_ns":0,"end_mono_ns":300*10**9},{1})
        self.assertEqual(result["status"],"observed_aggregate_conservation")
        self.assertEqual(sum(60*10**9<=row["start_ns"]<240*10**9 for row in native),0)

    def test_E_completed_but_SSE_failed_still_counts(self):
        path=self.root/"service/events.jsonl";rows=[json.loads(line) for line in path.read_text().splitlines()]
        next(row for row in rows if row["event"]=="result")["status"]="failed"
        self.fixture.write_lines("service/events.jsonl",rows);self.audit()
        report=self.report()
        self.assertTrue(report["capabilities"]["service_readiness_conservation_complete"])
        self.assertEqual(report["observed"]["full"]["e_ready_completion_count"],2)
        self.assertEqual(report["observed"]["full"]["sse_success_completion_count"],1)

    def test_composition_PASS_preserves_original_FAIL(self):
        self.audit(composed=True)
        report=self.report()
        self.assertEqual(report["qualification"]["consistency_audit_verdict"],"PASS")
        self.assertEqual(report["consistency_binding"]["original_base_audit_verdict_retained"],"FAIL")
        self.assertTrue(report["qualification"]["capture_complete"],report["qualification"])

    def test_composition_input_or_client_binding_mismatch_is_unknown(self):
        for key in ("input_manifest","actual_frozen_client"):
            self.audit(composed=True)
            value=json.loads((self.root/"audit.json").read_text());value["wire_supplement"]["source_sha256"][key]="0"*64
            self.fixture.write_json("audit.json",value)
            report=self.report()
            self.assertEqual(report["qualification"]["consistency_audit_verdict"],"INCONCLUSIVE")
            self.assertFalse(report["qualification"]["capture_complete"])

    def test_plain_audit_wrong_run_binding_cannot_qualify(self):
        value=json.loads((self.root/"audit.json").read_text());value["source_sha256"]["events.jsonl"]="0"*64
        self.fixture.write_json("audit.json",value)
        self.assertFalse(self.report()["qualification"]["capture_complete"])

    def test_drain_ready_after_admissions_is_included(self):
        at=301*10**9
        chains=[{"api_pid":1,"start_ns":at-5,"worker_end_ns":at,"end_ns":at+5}]
        native=[{"stage":"output_ready","pid":1,"start_ns":at+1,"end_ns":at+1}]
        result=v2.readiness_conservation(chains,native,{"start_mono_ns":0,"end_mono_ns":330*10**9},{1})
        self.assertEqual(result["status"],"observed_aggregate_conservation")


if __name__=="__main__":unittest.main(verbosity=2)
